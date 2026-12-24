#!/usr/bin/env python3
"""Read and write the WeKnora Wiki via its official CLI. No document writes."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote
sys.dont_write_bytecode = True
from local_kb import check_host, setting, workspace_id

KB = workspace_id()
check_host()
ROOT = f"/api/v1/knowledgebase/{KB}/wiki/pages"
BASE = ROOT.rsplit("/", 1)[0]
PAGE = f"/platform/knowledge-bases/{KB}"
WEB = setting("wiki_web").rstrip("/") + PAGE
LINK = re.compile(r"\[\[([^\]|#]+)(?:\|[^\]]*)?\]\]")
SOURCE = re.compile(r"\?knowledge_id=([0-9a-f-]{36})")


# Digital Me keeps chat provenance in the Wiki body, without duplicating
# conversations as ordinary documents or inventing document UUIDs.
DAILY = re.compile(r"synthesis/digital-me-\d{4}-\d{2}-\d{2}")
CHAT = re.compile(r"^- (?:Codex|Claude) · (\d{4}-\d{2}-\d{2}) · (?:[a-f0-9]{8,32})$", re.M)


def chat_source(slug, content):
    if "\n## 来源\n" not in content:
        return False
    for day in CHAT.findall(content.rsplit("\n## 来源\n", 1)[1]):
        try:
            datetime.strptime(day, "%Y-%m-%d")
            return True
        except ValueError:
            continue
    return False


def cli(*args, body=None):
    env = {k:v for k,v in os.environ.items() if not k.startswith("WEKNORA_")}
    result = subprocess.run(["weknora", "--profile", setting("wiki_profile"), "--format", "json", *args],
                            env=env, input=json.dumps(body) if body is not None else None,
                            capture_output=True, text=True, timeout=90)
    try:
        reply = json.loads(result.stdout or result.stderr)
    except ValueError:
        raise SystemExit("CLI 返回异常, 请检查 weknora 登录状态和服务")
    if result.returncode or not reply.get("ok"):
        print(json.dumps(reply.get("error", {}), ensure_ascii=False)[:600], file=sys.stderr)
        raise SystemExit(result.returncode or 1)
    return reply["data"]


def pages():
    found = {}
    n = 1
    while True:
        batch = cli("api", f"{ROOT}?page={n}&page_size=100&sort_by=updated_at")
        for p in batch.get("pages") or []:
            found[p["slug"]] = p
        if n >= batch["total_pages"]:
            if len(found) != batch["total"]:
                raise SystemExit("分页结果有变动, 请重读")
            return found
        n += 1


def url(slug):
    if any(part in ("", ".", "..") for part in slug.split("/")) or "\\" in slug:
        raise SystemExit("无效 slug")
    return ROOT + "/" + quote(slug, safe="/")


def get(slug):
    p = cli("api", url(slug))
    if p["slug"] != slug or p["knowledge_base_id"] != KB:
        raise SystemExit("知识库或页面不匹配")
    return p


def read(slugs):
    """Print page text only, so agents do not load unused metadata."""
    for slug in slugs:
        p = get(slug)
        print(f"# {p['title']} ({slug}, v{p['version']})\n{(p.get('content') or '').strip()}\n")


def brief(p):
    return {k:p.get(k) for k in ("slug", "title", "summary", "version", "updated_at", "in_links", "out_links", "source_refs")}


# Old addresses. Refuse writes so old jobs cannot recreate them.
MOVED = {"synthesis/digital-me-identify": "synthesis/digital-me-identity",
         "synthesis/digital-me-index": "自动目录 (wiki.py list --brief), 不用手工维护"}
SYSTEM = ["synthesis/digital-me-" + name for name in ("identity", "schema", "notebook")]


def session_source():
    """The provenance line for this chat, so agents need not read the environment."""
    for name, var in (("Claude", "CLAUDE_CODE_SESSION_ID"), ("Codex", "CODEX_THREAD_ID")):
        ident = os.environ.get(var, "").replace("-", "")[:16]
        if re.fullmatch(r"[a-f0-9]{16}", ident):
            return f"- {name} · {datetime.now():%Y-%m-%d} · {ident}"
    return None


def folders(parent="", prefix=""):
    """Folder path -> id, parents before children."""
    found = {}
    # Empty folders are only listed when several page types are requested.
    kinds = "summary,entity,concept,synthesis,comparison"
    for f in cli("api", f"{BASE}/folders?parent_id={quote(parent)}&page_types={kinds}")["folders"]:
        path = prefix + f["name"]
        found[path] = f["id"]
        if f.get("has_children"):
            found.update(folders(f["id"], path + "/"))
    return found


def folder_id(path, tree):
    if path not in tree:
        raise SystemExit("没有此目录, 可选: " + ", ".join(tree))
    return tree[path]


def mkdir(path):
    """Add one folder under an existing parent."""
    parent, _, name = path.strip("/").rpartition("/")
    tree = folders()
    path = f"{parent}/{name}" if parent else name
    if not name or path in tree:
        raise SystemExit("目录名为空或已存在")
    cli("api", BASE + "/folders", "-X", "POST", "--input", "-",
        body=dict(parent_id=folder_id(parent, tree) if parent else "", name=name))
    if path not in folders():
        raise SystemExit("新建后没有找到目录, 请检查")
    return dict(folder=path)


def move(slug, path):
    target = folder_id(path, folders())
    before = get(slug)
    cli("api", BASE + "/move-page", "-X", "PUT", "--input", "-", "--yes", body=dict(slug=slug, folder_id=target))
    saved = get(slug)
    if "/".join(saved.get("category_path") or []) != path or saved["content"] != before["content"]:
        raise SystemExit("移动后核对不一致, 请检查页面")
    return dict(slug=slug, folder=path)


def directory(catalog, recent=7):
    """Live directory grouped by folder, so no index page has to be maintained by hand."""
    groups = {path: [] for path in folders()}
    for p in catalog.values():
        if p["page_type"] != "index":
            groups.setdefault("/".join(p.get("category_path") or []) or "未归类", []).append(p)
    rank = lambda path: (path != "system", path == "daily", path)
    line = lambda p: f"- {p['slug']} | {p['title']}: {p.get('summary') or ''}"
    out = [f"# Wiki 目录, 共 {sum(map(len, groups.values()))} 页. 读全文: python3 tools/wiki.py read <slug> [<slug>...]"]
    for path in sorted(groups, key=rank):
        found = sorted(groups[path], key=lambda p: (SYSTEM.index(p["slug"]) if p["slug"] in SYSTEM else 9, p["slug"]))
        note = ""
        if path == "daily":
            found = found[::-1]
            if len(found) > recent:
                note = f" (共 {len(found)} 页, 列出最近 {recent} 页)"
                found = found[:recent]
        out += [f"\n## {path}/{note}" + ("" if found else " (还没有页面)"), *map(line, found)]
    source = session_source()
    if source:
        out += ["\n## 本次会话来源, 写入时原样抄到“来源”一节", source]
    return "\n".join(out)


def search(query):
    """One call for a whole question: ranked Wiki pages plus source excerpts."""
    from lookup import lookup
    print(lookup(query, cli, KB, WEB, pages))


def history(slug):
    url(slug)
    data = cli("api", ROOT.rsplit("/", 1)[0] + "/revisions/" + quote(slug, safe="/"))
    return dict(slug=slug, current_version=data["current_version"], revisions=[
        {k:r.get(k) for k in ("version", "title", "summary", "edit_source", "edited_at")}
        for r in data.get("revisions") or []])


def docs():
    return {d["id"]:d for d in cli("doc","list","--kb",KB,"--all-pages","--limit","10000")
            if d["knowledge_base_id"] == KB and d.get("parse_status") == "completed"}


def timestamp(value):
    # The server trims trailing zeros, but Python 3.10 needs exactly 6 digits.
    value = re.sub(r"\.(\d+)", lambda m: "." + m[1][:6].ljust(6, "0"), value.replace("Z", "+00:00"))
    return datetime.fromisoformat(value).timestamp()


def audit(catalog):
    documents = docs()
    linked = set()
    issues = []
    full = {s:get(s) for s in catalog}
    directories = 0
    for slug,p in full.items():
        if p["page_type"] == "index":
            # WeKnora materializes the directory on first web access.
            # Its navigation is populated dynamically by the frontend.
            directories += 1
            continue
        content = p.get("content") or ""
        if not (p.get("summary") or "").strip():
            issues.append([slug, "缺摘要"])
        refs = set(SOURCE.findall(content)) | {i.split("|")[0] for i in p.get("source_refs") or []}
        linked.update(refs)
        if not refs and not chat_source(slug, content):
            issues.append([slug, "缺来源"])
        for doc in sorted(refs):
            if doc not in documents:
                issues.append([slug, "原文不可用", doc])
            elif timestamp(documents[doc]["updated_at"]) > timestamp(p["updated_at"]):
                issues.append([slug, "原文有更新, 需复核", doc])
        out = set(p.get("out_links") or []) | set(LINK.findall(content))
        if not (p.get("in_links") or out):
            issues.append([slug, "孤立页"])
        for target in sorted(out):
            if target not in full:
                issues.append([slug, "断链", target])
            elif slug not in (full[target].get("in_links") or []):
                issues.append([slug, "缺反链", target])
    return dict(pages=len(full)-directories, system_indexes=directories, issues=issues, unlinked_documents=sorted(set(documents)-linked))


def write(args, catalog):
    slug = args.slug
    url(slug)
    create = args.action == "create"
    if slug in MOVED:
        raise SystemExit("此页已停用, 改用 " + MOVED[slug])
    if create and (slug in catalog or not re.fullmatch(r"(concept|entity|synthesis|comparison)/[a-z0-9-]+",slug)):
        raise SystemExit("slug 已存在或不符合 type/name 形式")
    if create and (not args.title.strip() or any(p["title"] == args.title for p in catalog.values())):
        raise SystemExit("标题为空或重复")
    if not create:
        old = get(slug)
        if args.version <= 0 or old["version"] != args.version:
            raise SystemExit("版本冲突, 重读原页后再合并")
    if create:
        args.folder = args.folder or ("daily" if DAILY.fullmatch(slug) else "")
        folder_id(args.folder, folders())
    content = args.file.read_text(encoding="utf-8").strip()
    if not content or "## 来源" not in content:
        raise SystemExit("正文必须保留 Markdown 来源段")
    missing = set(LINK.findall(content))-set(catalog)
    if missing:
        raise SystemExit("请先建目标页或修复链接 "+str(sorted(missing)))
    refs = sorted(set(SOURCE.findall(content)))
    documents = docs() if refs else {}
    if not refs and not chat_source(slug, content):
        raise SystemExit("需要有效的文档引用或 Digital Me 对话出处")
    if not set(refs).issubset(documents):
        raise SystemExit("来源必须指向本库已完成的原文")
    if any(f"{PAGE}?knowledge_id={i}" not in content for i in refs):
        raise SystemExit("来源链接没有指向个人库")
    data = dict(content=content)
    if args.summary is not None:
        data["summary"] = args.summary
    if create:
        data.update(slug=slug, title=args.title, page_type=slug.split("/")[0], status="published",
                    source_refs=[i+"|"+documents[i]["title"] for i in refs])
        cmd = ["api", ROOT, "-X", "POST", "--input", "-"]
    else:
        if all(old.get(k) == v for k,v in data.items()):
            return dict(unchanged=True, **brief(old))
        data["version"] = args.version
        cmd = ["api", url(slug), "-X", "PUT", "--input", "-"]
        if args.approved_update:
            cmd.append("--yes")
    cli(*cmd, body=data)
    saved = get(slug)
    if saved["content"].strip() != content or (not create and saved["version"] <= args.version):
        raise SystemExit("写后读回不一致, 请检查页面, 勿盲目重试")
    if create:
        move(slug, args.folder)
    return dict(url=WEB+"?tab=wiki&slug="+quote(slug), **brief(saved))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    for name in ("list","search","grep","read","get","history","audit","create","update","move","mkdir"):
        op = sub.add_parser(name, help={"mkdir": "新建目录, 先征得用户同意", "list": "列出全部页面, 加 --brief 只看标题和摘要, 从这里开始", "search": "用整句问题一次查出相关 Wiki 页面和原文, 首选",
            "grep": "按关键词逐字查完所有原文和 Wiki 页面, 用于列全部或确认没有遗漏",
            "read": "读一个或多个 Wiki 页面全文"}.get(name))
        if name == "list":
            op.add_argument("--brief", action="store_true", help="每页一行: 标识, 标题, 摘要")
        if name in ("get","history","create","update","move"):
            op.add_argument("slug")
        if name == "mkdir":
            op.add_argument("folder", help="例如 life/sports, 上级目录须已存在")
        if name == "read":
            op.add_argument("slugs", nargs="+")
        if name == "grep":
            op.add_argument("words", nargs="+", help="一个或多个关键词, 任一命中即列出")
        if name == "search":
            op.add_argument("query", help="完整的自然语言问题")
        if name in ("create","update"):
            op.add_argument("--file",type=Path,required=True)
            op.add_argument("--summary")
        if name == "create":
            op.add_argument("--title",required=True)
        if name in ("create","move"):
            op.add_argument("--folder",required=name=="move",help="目录, 例如 study 或 project/tcu, 规则见 SCHEMA. 每日页默认 daily")
        if name == "update":
            op.add_argument("--version",type=int,required=True)
            op.add_argument("--approved-update",action="store_true",help="仅限用户已授权更新此页")
    argv = sys.argv[1:]
    if argv[:1] == ["grep"] and argv[1:] not in (["-h"], ["--help"]):
        argv.insert(1, "--")  # Keywords such as --enable-polling are not options.
    args = parser.parse_args(argv)
    if args.action == "get":
        return get(args.slug)
    if args.action == "read":
        return read(args.slugs)
    if args.action == "history":
        return history(args.slug)
    if args.action == "grep":
        from lookup import grep
        return print(grep(args.words, cli, KB, WEB, pages))
    if args.action == "search":
        return search(args.query)
    if args.action == "mkdir":
        return mkdir(args.folder)
    if args.action == "move":
        return move(args.slug, args.folder)
    catalog = pages()
    if args.action == "audit":
        return audit(catalog)
    if args.action == "list":
        if args.brief:
            return print(directory(catalog))
        return [brief(p) for p in catalog.values()]
    return write(args,catalog)


if __name__ == "__main__":
    result = main()
    if result is not None:
        print(json.dumps(result,ensure_ascii=False,indent=2))
