#!/usr/bin/env python3
"""List, search, check, file and back up a Wiki kept as plain Markdown files.

Pages are read and edited directly. This only covers what an Agent cannot do well by hand.
"""
import argparse
from datetime import datetime
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
from urllib.parse import unquote

sys.dont_write_bytecode = True

SYSTEM = ("IDENTITY", "SCHEMA", "NOTEBOOK")
RAW = ("sources", "inbox")
TEXT = (".md", ".txt")
CONFLICT = ".sync-conflict-"
LINK = re.compile(r"\]\((?:<([^>]+)>|((?:[^()\s]|\([^()\s]*\))+))(?:\s+\"[^\"]*\")?\)")
WIKILINK = re.compile(r"\[\[([^\]|#]+)[^\]]*\]\]")
CHAT = re.compile(r"^- (?:本人口述, \d{4}-\d{2}-\d{2}|(?:Claude|Codex|ChatGPT|Gemini) · \d{4}-\d{2}-\d{2} · [a-f0-9]{8,32})$", re.M)
# Values need a digit, so prose such as "token: see below" is not flagged. Dates are not values.
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|\b(?:AKIA|LTAI|AIza|gh[pousr]_|github_pat_|glpat-|xox[abprs]-|sk-)[A-Za-z0-9_-]{12,}"
    r"|\beyJ[\w-]{10,}\.[\w-]{10,}(?:\.[\w-]+)?|(?i:\bbearer[ \t]+)[\w.~+/=-]{16,}"
    r"|://[^\s/:@]+:[^\s/@]+@"
    r"|(?i:pass(?:word|wd)|app[-_ ]?key|api[-_ ]?key|secret|access[-_ ]?key|token|密码|密钥|口令)[\w-]*?[ \t\"'`*]*(?:[:=：|]|是|为)"
    r"[ \t\"'`*|]*(?!\d{4}-\d{2}-\d{2}(?!\S))(?=[^\s|\u4e00-\u9fff]*\d)[^\s|\u4e00-\u9fff]{8,}")
KEEP_SNAPSHOTS = 14


def workspace():
    """The project around the current directory, else the one holding these tools."""
    for root in (Path.cwd(), *Path.cwd().parents, Path(os.path.abspath(__file__)).parents[1]):
        config = root / "config.yaml"
        if config.is_file() and config.read_text(encoding="utf-8").startswith("digital_me_version:"):
            return root
    raise SystemExit("找不到 config.yaml, 请在工作区目录里运行, 首次使用先初始化 Digital Me")


def wiki(root):
    found = re.search(r"^wiki_path:[ \t]*(\S.*?)[ \t]*$", (root / "config.yaml").read_text(encoding="utf-8"), re.M)
    if not found:
        raise SystemExit("config.yaml 没有 wiki_path, 这个工作区没有使用本地 Markdown")
    path = (root / Path(found[1].strip("'\"")).expanduser()).resolve()
    if not path.is_dir():
        raise SystemExit(f"Wiki 目录不存在: {path}")
    return path


def files(base):
    """Every visible file. Hidden folders hold sync versions and editor state."""
    for folder, folders, names in os.walk(base):
        folders[:] = sorted(n for n in folders if not n.startswith("."))
        for name in sorted(names):
            if not name.startswith("."):
                yield Path(folder, name).relative_to(base)


def is_page(path):
    return path.suffix == ".md" and path.parts[0] not in RAW and CONFLICT not in path.name


def read(path):
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding).replace("\r\n", "\n")
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def header(text):
    """title and summary from the front matter."""
    block = re.match(r"---\n(.*?)\n---\n", text, re.S)
    pairs = re.findall(r"^(title|summary):[ \t]*(.*?)[ \t]*$", block[1], re.M) if block else []
    return {k: v[1:-1].replace('\\"', '"') if len(v) > 1 and v[0] == v[-1] == '"' else v.strip("'") for k, v in pairs}


def session():
    """The provenance line for this chat, so Agents need not read the environment."""
    for name, var in (("Claude", "CLAUDE_CODE_SESSION_ID"), ("Codex", "CODEX_THREAD_ID")):
        ident = os.environ.get(var, "").replace("-", "")[:16]
        if re.fullmatch(r"[a-f0-9]{16}", ident):
            return f"- {name} · {datetime.now():%Y-%m-%d} · {ident}"
    return None


def listing(base, name, recent=7):
    every = list(files(base))
    groups = {p.name: [] for p in base.iterdir() if p.is_dir() and not p.name.startswith(".") and p.name not in RAW}
    for page in filter(is_page, every):
        groups.setdefault(page.parent.as_posix(), []).append(page)
    out = [f"# Wiki 目录, 共 {sum(map(len, groups.values()))} 页. 直接读写 {name}/ 下的文件."]
    for folder in sorted(groups, key=lambda f: (f != "system", f == "daily", f)):
        pages, note = groups[folder], ""
        if folder == "system":
            pages.sort(key=lambda p: (SYSTEM.index(p.stem) if p.stem in SYSTEM else 9, p.name))
        if folder == "daily":
            pages = pages[::-1]
            if len(pages) > recent:
                note, pages = f" (共 {len(pages)} 页, 列出最近 {recent} 页)", pages[:recent]
        out.append(f"\n## {'根目录' if folder == '.' else folder + '/'}{note}" + ("" if pages else " (还没有页面)"))
        for page in pages:
            head = header(read(base / page))
            out.append(f"- {name}/{page.as_posix()} | {head.get('title', page.stem)}: {head.get('summary', '')}")
    counts = {raw: sum(p.parts[0] == raw for p in every) for raw in RAW}
    out.append(f"\n原件 {name}/sources/ {counts['sources']} 份, 待整理 {name}/inbox/ {counts['inbox']} 份")
    clashes = [p for p in every if CONFLICT in p.name]
    if clashes:
        out += ["\n## 同步冲突, 先合并再改这些页面", *(f"- {name}/{p.as_posix()}" for p in clashes)]
    if session():
        out += ["\n## 本次会话来源, 写入时原样抄到“来源”一节", session()]
    return "\n".join(out)


def search(base, name, words):
    """Files matching most of the words first, Wiki pages before originals."""
    words = list(dict.fromkeys(w.lower() for w in words if w.strip()))
    if not words:
        raise SystemExit("请给出关键词")
    hits = {"Wiki 页面": [], "原件": []}
    for path in files(base):
        if path.suffix.lower() not in TEXT:
            continue
        lines = (path.stem + "\n" + read(base / path)).split("\n")
        found = [(n, line) for n, line in enumerate(lines) if any(w in line.lower() for w in words)]
        if found:
            whole = "\n".join(line for _, line in found).lower()
            matched = sum(w in whole for w in words)
            # Show the lines that carry the most of the asked words.
            best = sorted(found, key=lambda f: -sum(w in f[1].lower() for w in words))[:4]
            hits["Wiki 页面" if is_page(path) else "原件"].append((-matched, -len(found), path.as_posix(), sorted(best)))
    out = []
    for kind, limit in (("Wiki 页面", 5), ("原件", 8)):
        ranked = sorted(hits[kind])
        out.append(f"## {kind}, 命中 {len(ranked)} 份" + (f", 列出最相关的 {limit} 份" if len(ranked) > limit else ""))
        for matched, _, path, best in ranked[:limit]:
            out.append(f"\n{name}/{path} (命中 {-matched}/{len(words)} 个词)")
            out += [f"  {n or '文件名'}: {SECRET.sub('[已遮盖]', line).strip()[:200]}" for n, line in best]
        out.append("")
    if not any(hits.values()):
        out.append("没有命中. 换同义词, 缩写或英文再搜一次, 仍没有再说明没有记录.")
    return "\n".join(out).rstrip()


def check(base, name):
    every = list(files(base))
    present = set(every)
    known = {p.stem for p in every} | {p.name for p in every}
    urgent, issues, scans = [], [], []
    for path in every:
        shown = f"{name}/{path.as_posix()}"
        if CONFLICT in path.name:
            urgent.append(f"{shown}: 同步冲突, 合并进原页后删除")
            continue
        if path.suffix.lower() == ".pdf" and path.with_name(path.name + ".txt") not in present:
            scans.append(shown)
        if path.suffix.lower() not in TEXT:
            continue
        text = read(base / path)
        for n, line in enumerate(text.split("\n"), 1):
            if SECRET.search(line):
                urgent.append(f"{shown}:{n}: 可能有明文凭据, 请遮盖")
        if not is_page(path):
            continue
        head = header(text)
        issues += [f"{shown}: 缺 {k}" for k in ("title", "summary") if not head.get(k)]
        body = re.sub(r"(?s)```.*?```|`[^`\n]*`|<!--.*?-->", "", text)
        links = [unquote(a or b).split("#")[0] for a, b in LINK.findall(body)]
        for link in links:
            if link and not re.match(r"[a-z][a-z0-9+.-]*:", link, re.I):
                if not (base / path.parent / link).exists():
                    issues.append(f"{shown}: 断链 {link}")
        issues += [f"{shown}: 断链 [[{t}]]" for t in WIKILINK.findall(body) if t.strip(" \\").split("/")[-1] not in known]
        titles = re.findall(r"(?m)^## +(.+?)\s*$", body)
        issues += [f"{shown}: 重复小节 {t}" for t in dict.fromkeys(titles) if titles.count(t) > 1]
        if path.parts[0] != "system":
            source = body.rsplit("\n## 来源\n", 1)[1] if "\n## 来源\n" in body else ""
            if not (LINK.search(source) or CHAT.search(source)):
                issues.append(f"{shown}: 缺来源")
    more = [f"另有 {len(issues) - 60} 个未列出"] if len(issues) > 60 else []
    if scans:
        more.append(f"{len(scans)} 份 PDF 搜不到内容, 用到时用 pdftotext 在旁边存一份 <文件名>.pdf.txt, 例如 {scans[0]}")
    # Credentials and conflicts are never cut from the list.
    total = len(urgent) + len(issues) + len(scans)
    return "\n".join([f"共 {sum(map(is_page, every))} 页, {total} 个问题", *urgent, *issues[:60], *more])


def archive(base, name, item):
    """Move one inbox item to sources/ without ever replacing an original."""
    source = Path(item).expanduser()
    source = (source if source.is_absolute() else base.parent / source).absolute()
    if source.is_symlink() or not source.is_file() or (base / "inbox").resolve() not in source.resolve().parents:
        raise SystemExit(f"只能归档 {name}/inbox/ 里的文件")
    target = base / "sources" / source.name
    if target.exists():
        raise SystemExit(f"{name}/sources/{source.name} 已存在, 内容不同就先改名再归档")
    target.parent.mkdir(exist_ok=True)
    source.rename(target)
    return f"{name}/sources/{source.name}"


def snapshot(root, base):
    """A private archive outside the synced folder. Never replaces an earlier one."""
    folder = root / ".local/snapshots"
    folder.mkdir(parents=True, exist_ok=True)
    (root / ".local").chmod(0o700)
    target = folder / f"wiki-{datetime.now():%Y-%m-%d-%H%M%S}.tar.gz"
    part = target.with_suffix(".part")
    with tarfile.open(part, "w:gz") as tar:
        for path in files(base):
            tar.add(base / path, arcname=path.as_posix())
    part.chmod(0o600)
    part.replace(target)
    saved = sorted(folder.glob("wiki-????-??-??-??????.tar.gz"))
    days = sorted({p.name[5:15] for p in saved})[-KEEP_SNAPSHOTS:]
    for old in saved:
        if old.name[5:15] not in days:
            old.unlink()
    return str(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="按目录列出全部页面, 从这里开始")
    sub.add_parser("search", help="搜全部页面和原件, 多给几种说法").add_argument("words", nargs="+")
    sub.add_parser("check", help="检查断链, 缺来源, 同步冲突和明文凭据")
    sub.add_parser("file", help="把 inbox 里整理完的文件归档到 sources").add_argument("item")
    sub.add_parser("snapshot", help=f"在 .local/snapshots 存一份快照, 保留最近 {KEEP_SNAPSHOTS} 天")
    argv = sys.argv[1:]
    if argv[:1] == ["search"] and argv[1:] not in (["-h"], ["--help"]):
        argv.insert(1, "--")  # Keywords such as --enable-polling are not options.
    args = parser.parse_args(argv)
    root = workspace()
    base = wiki(root)
    name = os.path.relpath(base, root.resolve())
    if args.action == "list":
        print(listing(base, name))
    elif args.action == "search":
        print(search(base, name, args.words))
    elif args.action == "check":
        print(check(base, name))
    elif args.action == "file":
        print(archive(base, name, args.item))
    else:
        print(snapshot(root, base))


if __name__ == "__main__":
    main()
