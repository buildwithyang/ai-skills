#!/usr/bin/env python3
"""Read only the user-facing text in an opted-in workspace and anchor thread."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
from uuid import UUID


# Claude Desktop puts these blocks in front of what the user typed.
# It also marks quoted replies with <!-- reply -->.
WRAPPER = re.compile(r"(?s)<system-reminder>.*?</system-reminder>|<!-- reply[^>]*-->")
NOT_USER_TEXT = ("<", "# AGENTS.md", "# Instructions", "[DM-DIGEST]", "[Request interrupted",
                 "This session is being continued")


def instant(text):
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Timezone required")
    return value


def message(record, provider):
    if provider == "Codex":
        if record.get("type") != "response_item":
            return
        msg = record["payload"]
        if msg.get("type") != "message":
            return
        if msg.get("role") == "assistant" and msg.get("phase") != "final_answer":
            return
    else:
        if record.get("isSidechain") or record.get("isMeta"):
            return
        queued = record.get("attachment") or {}
        if (record.get("type") == "attachment" and queued.get("type") == "queued_command"
                and (queued.get("origin") or {}).get("kind") == "human"):
            # The user typed this while the assistant was still working.
            msg = dict(role="user", content=queued.get("prompt") or [])
        elif record.get("type") in ("user", "assistant"):
            msg = record.get("message", {})
        else:
            return
        if msg.get("role") == "assistant" and msg.get("stop_reason") == "tool_use":
            return
    if msg.get("role") not in ("user", "assistant"):
        return
    parts = msg.get("content", [])
    if isinstance(parts, str):
        text = parts
    else:
        text = "\n".join(x.get("text", "") for x in parts if x.get("type") in ("text","input_text","output_text"))
    text = text.split("<oai-mem-citation>")[0]
    if msg["role"] == "user":
        text = WRAPPER.sub("", text)
    text = text.strip()
    if not text or text.startswith(NOT_USER_TEXT):
        return
    # Only the user's own words can opt a conversation out, not the assistant or a quote of it.
    own = re.sub(r"(?m)^>.*$", "", text)
    if msg["role"] == "user" and re.search(r'(?i)不要记|别记|不记录|不要保存|不入库|do not (?:save|remember)|off the record|-----BEGIN .*PRIVATE KEY', own):
        return ("skip", "")
    text = re.sub(r'(?s)```.*?```', '[omitted block]', text)
    text = re.sub(r'(?im)^.*(?:password|api[-_ ]?key|bearer |token|secret|密码|密钥|验证码|[\w.+-]@\w+\.|https?://\S+\?).*$', '[redacted]', text)
    text = re.sub(r'(?<![\w-])[A-Za-z0-9_+/=-]{32,}', '[redacted]', text)
    return msg["role"], text


def records(path, provider, root, since, until):
    rows = []
    # A Claude session joins the workspace at its first record there. Its later records
    # may carry another cwd, because the shell can move while the session stays.
    joined = provider != "Claude"
    with path.open(encoding="utf8") as file:
        for line in file:
            if not line.endswith("\n"):
                if time.time() - path.stat().st_mtime < 600:
                    raise SystemExit("会话仍在写入, 请稍后重试")
                break  # A crash cut this line off. It will never be completed.
            row = json.loads(line)
            joined = joined or row.get("cwd") == str(root)
            if not joined or not row.get("timestamp"):
                continue
            event = message(row, provider)
            if event is None:
                continue
            # An opt-out covers the whole chat, also when it was said before the last digest.
            if event[0] == "skip":
                return []
            when = instant(row["timestamp"])
            if when <= since or when > until:
                continue
            rows.append([row["timestamp"], *event])
    return rows if any(row[1] == "user" for row in rows) else []


def sources(root, anchor, start, since):
    home = Path.home()
    codex = Path(os.environ.get("CODEX_HOME", home/".codex"))
    db = codex/"state_5.sqlite"
    found = anchor is None
    # A machine without Codex has no database, and that is fine unless a thread was named.
    if not db.is_file():
        if anchor:
            raise SystemExit("未找到 Codex 对话记录")
        yield from claude_sources(root, home, since)
        return
    with sqlite3.connect(db.as_uri()+"?mode=ro", uri=True) as conn:
        sql = """SELECT id,rollout_path FROM threads WHERE id=? OR
            (cwd=? AND created_at>=? AND updated_at>=? AND first_user_message<>'' AND agent_role IS NULL
             AND source NOT LIKE '%subagent%')"""
        for ident, name in conn.execute(sql, (anchor, str(root), int(start.timestamp()), int(since.timestamp())-1)):
            path = Path(name).resolve()
            if not any(path.is_relative_to((codex/d).resolve()) for d in ("sessions","archived_sessions")):
                raise SystemExit("意外的 Codex 会话路径")
            if ident == anchor:
                found = True
            yield "Codex", str(UUID(ident)), path
    if not found:
        raise SystemExit("未找到已授权的主对话")
    yield from claude_sources(root, home, since)


def claude_sources(root, home, since):
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR", home/".claude"))/"projects"
    for name in {re.sub('[^a-zA-Z0-9]', '-', str(root)), str(root).replace('/','-')}:
        folder = base/name
        if folder.is_symlink():
            raise SystemExit("拒绝读取链接目录")
        for path in folder.glob("*.jsonl"):
            if path.is_symlink() or path.stat().st_mtime < since.timestamp() - 2:
                continue
            try:
                ident = str(UUID(path.stem))
            except ValueError:
                continue
            yield "Claude", ident, path


def enable(root, settings):
    """Opt this workspace in from now on. Earlier chats stay unread."""
    if settings.exists():
        raise SystemExit("已经启用过, 配置在 .local/digest.json")
    now = datetime.now(timezone.utc).isoformat()
    settings.parent.mkdir(mode=0o700, exist_ok=True)
    settings.write_text(json.dumps(dict(workspace=str(root), enabled=True, consent=now, cursor=now), indent=2)+"\n")
    settings.chmod(0o600)
    print("已启用, 只读取从现在起在这个目录里的对话")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ack", metavar="UNTIL", help="全部整理成功或确认没有新知识后, 把进度推进到本次返回的 until")
    cli.add_argument("--enable", action="store_true", help="用户同意后启用, 只读取从现在起的对话")
    args = cli.parse_args()
    root = Path.cwd()
    settings = root/".local/digest.json"
    if settings.is_symlink() or settings.parent.is_symlink():
        raise SystemExit("配置路径异常")
    if args.enable:
        if os.environ.get("DIGITAL_ME_UNATTENDED"):
            raise SystemExit("无人值守时不能启用, 要用户同意")
        return enable(root, settings)
    if not settings.exists():
        raise SystemExit("还没有启用对话整理. 用户同意后运行 --enable")
    config = json.loads(settings.read_text())
    if config["workspace"] != str(root) or config["enabled"] is not True:
        raise SystemExit("未启用或工作区不匹配")
    now = datetime.now(timezone.utc)
    start = instant(config["consent"])
    since = max(start, instant(config["cursor"]))
    if args.ack:
        end = instant(args.ack)
        if not since <= end <= now:
            raise SystemExit("时间范围无效")
        config["cursor"] = end.isoformat()
        with tempfile.TemporaryDirectory(dir=settings.parent) as tmp:
            new = Path(tmp)/"digest.json"
            new.write_text(json.dumps(config,indent=2)+"\n")
            new.chmod(0o600)
            new.replace(settings)
        return
    batches = []
    seen = set()
    for provider, ident, path in sources(root, config.get("anchor") and str(UUID(config["anchor"])), start, since):
        # A forked session copies its parent's history, so report each message once.
        rows = [row for row in records(path, provider, root, since, now) if (provider, *row) not in seen]
        seen.update((provider, *row) for row in rows)
        if rows:
            batches.append(dict(provider=provider, source=ident.replace("-","")[:16], messages=rows))
    print(json.dumps(dict(since=since.isoformat(), until=now.isoformat(), batches=batches), ensure_ascii=False, indent=1))  # Lines, so a long result can be read in parts.


if __name__ == "__main__":
    main()
