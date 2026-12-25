#!/usr/bin/env python3
"""Unpack ChatGPT and Claude data exports for reading on this machine only.

Everything goes to .local/chats, which is neither synced nor part of the Wiki. An Agent then
picks what is worth keeping and writes that into the Wiki.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import sys
import zipfile

sys.dont_write_bytecode = True
from notes import SECRET, workspace

BLOCK = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)
CHAT_FILE = re.compile(r"conversations(?:[-_]\d+)?\.json$")
CITATION = re.compile("\ue200.*?\ue201|[\ue200-\ue2ff]", re.S)
LONG_REPLY = 1500


def clean(text):
    return SECRET.sub("[已遮盖]", BLOCK.sub("[已遮盖]", CITATION.sub("", text))).strip()


def day(value):
    """ChatGPT stores seconds, Claude stores ISO text."""
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%d")
        return re.match(r"\d{4}-\d{2}-\d{2}", value or "")[0]
    except (TypeError, ValueError, OverflowError, OSError):
        return "0000-00-00"


def unzip(file, depth=0):
    """Read members in memory, so a hostile path in the archive never reaches the disk."""
    with zipfile.ZipFile(file) as archive:
        for name in sorted(archive.namelist()):
            if name.lower().endswith((".json", ".md")):
                yield name, archive.read(name)
            elif name.lower().endswith(".zip") and depth < 2:
                # Some ChatGPT downloads wrap the chats in a second zip.
                yield from unzip(io.BytesIO(archive.read(name)), depth + 1)


def sources(path):
    """(name, bytes) of every readable file in an export: a zip, a folder or one file."""
    if path.is_dir():
        for file in sorted(path.rglob("*")):
            if file.is_symlink() or not file.is_file():
                continue
            if file.suffix.lower() == ".zip":
                yield from unzip(file)
            elif file.suffix.lower() in (".json", ".md"):
                yield file.relative_to(path).as_posix(), file.read_bytes()
    elif zipfile.is_zipfile(path):
        yield from unzip(path)
    elif path.is_file():
        yield path.name, path.read_bytes()
    else:
        raise SystemExit(f"找不到导出文件: {path}")


def number(value):
    return value if isinstance(value, (int, float)) else 0


def chatgpt(chat):
    """Follow the branch the user last saw, from its end back to the start."""
    nodes = {k: n or {} for k, n in (chat.get("mapping") or {}).items()}
    rows, profile, seen = [], [], set()
    key = chat.get("current_node")
    if key not in nodes:
        # Without current_node, take the newest message nobody replied to.
        parents = {n.get("parent") for n in nodes.values()}
        key = max((k for k in nodes if k not in parents),
                  key=lambda k: number((nodes[k].get("message") or {}).get("create_time")), default=None)
    while key in nodes and key not in seen:
        seen.add(key)
        message = nodes[key].get("message") or {}
        key = nodes[key].get("parent")
        content, meta = message.get("content") or {}, message.get("metadata") or {}
        role = (message.get("author") or {}).get("role")
        if content.get("content_type") == "user_editable_context":
            profile += [content[k] for k in ("user_profile", "user_instructions") if content.get(k)]
            continue
        about = meta.get("user_context_message_data") or {}
        profile += [about[k] for k in ("about_user_message", "about_model_message") if about.get(k)]
        if role not in ("user", "assistant") or meta.get("is_visually_hidden_from_conversation"):
            continue
        if role == "assistant" and message.get("recipient") not in (None, "all"):
            continue
        if content.get("content_type") not in ("text", "multimodal_text"):
            continue
        parts = [p if isinstance(p, str) else p.get("text") or "" for p in content.get("parts") or []
                 if isinstance(p, (str, dict))]
        text = "\n".join(p for p in parts if p.strip())
        if text:
            rows.append((role, text))
    return rows[::-1], profile


def claude(chat):
    """Exports hold every branch. The newest message marks the one the user last saw."""
    messages, rows = chat.get("chat_messages") or [], []
    known = {m.get("uuid"): m for m in messages}
    if any(m.get("parent_message_uuid") in known for m in messages):
        message, branch, seen = max(messages, key=lambda m: m.get("created_at") or ""), [], set()
        while message and message.get("uuid") not in seen:
            seen.add(message.get("uuid"))
            branch.append(message)
            message = known.get(message.get("parent_message_uuid"))
        messages = branch[::-1]
    for message in messages:
        blocks = [b.get("text") or "" for b in message.get("content") or [] if isinstance(b, dict) and b.get("type") == "text"]
        text = "\n".join(b for b in blocks if b.strip()) or message.get("text") or ""
        names = [f.get("file_name") for f in message.get("attachments") or [] if isinstance(f, dict) and f.get("file_name")]
        text = "\n".join(filter(None, [text.strip(), "附件: " + ", ".join(names) if names else ""]))
        if text:
            rows.append(("user" if message.get("sender") == "human" else "assistant", text))
    return rows


def memories(data):
    """Any text in memories.json, whatever its nesting."""
    if isinstance(data, str):
        return [data] if data.strip() else []
    if isinstance(data, dict):
        return [t for k, v in data.items() if not k.endswith(("uuid", "_at", "path")) for t in memories(v)]
    return [t for v in data for t in memories(v)] if isinstance(data, list) else []


def project(data):
    """A Claude project: its purpose, instructions and attached documents."""
    if not isinstance(data, dict) or data.get("is_starter_project") or not data.get("name"):
        return None
    parts = [f"# {data['name']}", f"创建: {day(data.get('created_at'))}", data.get("description"), data.get("prompt_template")]
    for doc in data.get("docs") or []:
        parts.append(f"## 文档: {doc.get('filename')}\n\n{doc.get('content') or ''}")
    return data.get("uuid") or data["name"], "\n\n".join(p for p in parts if p)


def save(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exports can contain half an emoji, which UTF-8 cannot store.
    path.write_text(text, encoding="utf-8", errors="replace")
    path.chmod(0o600)


def remember(path, title, texts):
    """Add to what an earlier import saved, since the user may have deleted that export."""
    kept = path.read_text(encoding="utf-8") if path.is_file() else f"# {title}\n"
    for text in dict.fromkeys(map(clean, texts)):
        text = text.encode("utf-8", "replace").decode("utf-8")
        if text and text not in kept:
            kept += f"\n<!-- 导入于 {datetime.now():%Y-%m-%d} -->\n\n{text}\n"
    save(path, kept)


def convert(chat):
    """(provider, id, updated, profile, text) of one conversation. text is None without the user's words."""
    if "mapping" in chat:
        provider, ident, title = "ChatGPT", chat.get("conversation_id") or chat.get("id"), chat.get("title")
        rows, profile = chatgpt(chat)
        # A workspace merge can overwrite create_time, the messages keep the real date.
        times = [((n or {}).get("message") or {}).get("create_time") for n in (chat["mapping"] or {}).values()]
        created = min(filter(None, map(number, [chat.get("create_time"), *times])), default=chat.get("create_time"))
        updated = chat.get("update_time") or created
    elif "chat_messages" in chat:
        provider, ident, title, profile = "Claude", chat.get("uuid"), chat.get("name"), []
        rows, created = claude(chat), chat.get("created_at")
        updated = chat.get("updated_at") or created
    else:
        raise ValueError("unknown format")
    ident = re.sub(r"[^a-f0-9]", "", (ident or "").lower())[:16]
    mine = sum(role == "user" for role, _ in rows)
    if not mine or len(ident) < 8:
        return provider, ident, day(updated), profile, None
    title = clean(re.sub(r"\s+", " ", title or "")) or "无标题"
    body = "\n\n".join(f"## {'我' if role == 'user' else '助手'}\n\n{clean(text)}" for role, text in rows)
    head = f"# {title}\n\n来源行: - {provider} · {day(created)} · {ident}\n更新: {day(updated)} · 我说了 {mine} 次\n\n"
    return provider, ident, day(updated), profile, head + body + "\n"


def load(base, paths):
    counts, profiles, remembered, projects, skipped, failed = {}, {}, [], [], 0, 0
    for path in paths:
        found = [(n, raw) for n, raw in sources(path) if "__MACOSX" not in n and not PurePosixPath(n).name.startswith(".")]
        # Claude's memory export is a zip of Markdown files and nothing else.
        only_notes = all(name.lower().endswith(".md") for name, _ in found)
        for name, raw in found:
            file = PurePosixPath(name)
            if file.suffix.lower() == ".md":
                remembered += [raw.decode("utf-8", "replace")] if only_notes else []
                continue
            chats = CHAT_FILE.fullmatch(file.name)
            kind = next((k for k in ("memories", "projects") if file.name == k + ".json" or k in file.parent.parts), None)
            if not chats and not kind and file.name != path.name:
                continue
            try:
                data = json.loads(raw)
            except ValueError:
                raise SystemExit(f"{file.name} 不是完整的 JSON, 请重新下载")
            if isinstance(data, dict) and data.get("data_files"):
                raise SystemExit("这是 Claude 的下载清单, 不是数据. 打开它, 逐个下载里面的链接, 再导入那些 zip")
            if kind == "memories":
                remembered += memories(data)
                continue
            if kind == "projects":
                projects += filter(None, map(project, data if isinstance(data, list) else [data]))
                continue
            for chat in data if isinstance(data, list) else data.get("conversations") or []:
                if not chat:
                    continue
                try:
                    result = convert(chat)
                except (AttributeError, KeyError, TypeError, ValueError):
                    failed += 1
                    continue
                if not result:
                    skipped += 1
                    continue
                provider, ident, updated, profile, text = result
                if profile:
                    profiles[updated] = "\n\n".join(profile)
                if text:
                    save(base / f"{provider}-{ident}.md", text)
                    counts[provider] = counts.get(provider, 0) + 1
                else:
                    skipped += 1
    if profiles:
        remember(base / "记忆-ChatGPT.md", "ChatGPT 里的个人设定", [profiles[max(profiles)]])
    if remembered:
        remember(base / "记忆-Claude.md", "Claude 的记忆", remembered)
    for ident, text in projects:
        name = re.sub(r"[^\w-]+", "-", text.split("\n", 1)[0][2:]).strip("-")[:60] or "未命名"
        mark = hashlib.sha256(ident.encode("utf-8", "replace")).hexdigest()[:6]
        save(base / f"项目-{name}-{mark}.md", clean(text) + "\n")
    if not counts and not remembered and not projects:
        raise SystemExit((f"{failed} 段对话格式不认识. " if failed else "没有找到聊天记录或记忆. ") + "ChatGPT 和 Claude 的导出包里应该有 conversations.json")
    out = ["已解析到 .local/chats, 只在本机, 不会同步:"]
    out += [f"- {provider}: {n} 段对话" for provider, n in sorted(counts.items())]
    out += [f"- {p.name}" for p in sorted([*base.glob("记忆-*.md"), *base.glob("项目-*.md")])]
    if skipped:
        out.append(f"- 跳过 {skipped} 段没有用户发言的对话")
    if failed:
        out.append(f"- {failed} 段格式不认识, 没有导入, 先别删压缩包")
    return "\n".join(out + ["先读记忆文件, 再用 list 按时间挑选."])


def catalog(base):
    done = set((base / "done.txt").read_text().splitlines()) if (base / "done.txt").is_file() else set()
    for path in base.glob("*-*.md"):
        ident = path.stem.rpartition("-")[2]
        if path.name.startswith(("记忆-", "项目-")):
            continue
        text = path.read_text(encoding="utf-8")
        head = re.match(r"# (.*)\n\n来源行: - (\w+) · (\S+) · \S+\n更新: (\S+) · 我说了 (\d+) 次", text)
        if head:
            yield dict(id=ident, title=head[1], provider=head[2], created=head[3], updated=head[4],
                       mine=int(head[5]), text=text, done=f"{ident} {head[4]} {head[5]}" in done)


def line(chat):
    return f"{chat['id']} | {chat['updated']} | {chat['provider']} | 我说 {chat['mine']} 次 | {chat['title'][:80]}"


def show(chat, full):
    """The user's words in full. Long replies are cut, since they are rarely about the user."""
    if full:
        return chat["text"]
    parts = re.split(r"(?m)^(## (?:我|助手))$", chat["text"])
    out = [parts[0]]
    for title, body in zip(parts[1::2], parts[2::2]):
        long = title == "## 助手" and len(body) > LONG_REPLY
        out.append(title + (body[:LONG_REPLY] + "\n... (已截短, 看全文加 --full)\n\n" if long else body))
    return "".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    op = sub.add_parser("import", help="解析官方导出的 zip, 解压后的文件夹或 conversations.json")
    op.add_argument("paths", nargs="+", type=Path)
    op = sub.add_parser("list", help="列出还没整理的对话, 最近的在前")
    op.add_argument("--all", action="store_true", help="包括已整理的")
    op.add_argument("--limit", type=int, default=60)
    op = sub.add_parser("search", help="按关键词找对话, 命中词多的在前")
    op.add_argument("words", nargs="+")
    op = sub.add_parser("read", help="读一段或多段对话")
    op.add_argument("ids", nargs="+")
    op.add_argument("--full", action="store_true")
    op = sub.add_parser("done", help="标记为已整理, 不再列出")
    op.add_argument("ids", nargs="+")
    args = parser.parse_args()
    base = workspace() / ".local/chats"
    if args.action == "import":
        base.mkdir(parents=True, exist_ok=True)
        base.parent.chmod(0o700)
        return print(load(base, [p.expanduser() for p in args.paths]))
    if not base.is_dir():
        raise SystemExit("还没有导入, 先运行 chats.py import <导出文件>")
    chats = sorted(catalog(base), key=lambda c: (c["updated"], c["id"]), reverse=True)
    if args.action == "list":
        left = [c for c in chats if args.all or not c["done"]]
        print(f"共 {len(chats)} 段, 已整理 {sum(c['done'] for c in chats)} 段, 列出 {min(len(left), args.limit)} 段")
        return print("\n".join(map(line, left[:args.limit])))
    if args.action == "search":
        words = [w.lower() for w in args.words]
        ranked = sorted(((sum(w in c["text"].lower() for w in words), c) for c in chats), key=lambda x: -x[0])
        found = [c for n, c in ranked if n]
        print(f"命中 {len(found)} 段" + (", 列出前 20 段" if len(found) > 20 else ""))
        return print("\n".join(map(line, found[:20])))
    known = {c["id"]: c for c in chats}
    missing = [i for i in args.ids if i not in known]
    if missing:
        raise SystemExit("没有这些对话: " + ", ".join(missing))
    if args.action == "read":
        return print("\n\n".join(show(known[i], args.full) for i in args.ids))
    with (base / "done.txt").open("a") as file:
        file.write("".join(f"{i} {known[i]['updated']} {known[i]['mine']}\n" for i in args.ids if not known[i]["done"]))
    print(f"已标记 {len(args.ids)} 段")


if __name__ == "__main__":
    main()
