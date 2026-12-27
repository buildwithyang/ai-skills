#!/usr/bin/env python3
"""List, search, check, file and back up a Wiki kept as plain Markdown files.

Pages are read and edited directly. This only covers what an Agent cannot do well by hand.
"""
import argparse
from datetime import datetime
import filecmp
import io
import mimetypes
import os
import platform
from pathlib import Path
import re
import secrets
import shutil
import stat
import sys
import tarfile
import time
import unicodedata
from urllib.parse import unquote

sys.dont_write_bytecode = True

SYSTEM = ("IDENTITY", "SCHEMA", "NOTEBOOK", "WATCH", "REVIEW")
RAW = ("sources", "inbox")
LOG = Path("system/log")
RADAR = Path("system/radar")  # Daily briefs from the web. Unverified, so never counted as pages.
UNATTENDED = bool(os.environ.get("DIGITAL_ME_UNATTENDED"))  # Set for the nightly agent.
OBEYED = ("claude.md", "claude.local.md", "agents.md", "agents.override.md")  # Agents follow these on their own.
ENTRY = re.compile(r"^- \d{4}-\d{2}-\d{2} \d{2}:\d{2} .+$", re.M)
TEXT = (".md", ".txt")
CONFLICT = ".sync-conflict-"
LINK = re.compile(r"\]\((?:<([^>]+)>|((?:[^()\s]|\([^()\s]*\))+))(?:\s+\"[^\"]*\")?\)")
WIKILINK = re.compile(r"\[\[([^\]|#]+)[^\]]*\]\]")
CHAT = re.compile(r"^- (?:本人口述, \d{4}-\d{2}-\d{2}|(?:Claude|Codex|ChatGPT|Gemini) · \d{4}-\d{2}-\d{2} · [a-f0-9]{8,32})$", re.M)
# Values need a digit, so prose such as "token: see below" is not flagged. Dates are not values.
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY(?s:.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z))"
    r"|\b(?:AKIA|LTAI|AIza|gh[pousr]_|github_pat_|glpat-|xox[abprs]-|sk-)[A-Za-z0-9_-]{12,}"
    r"|\beyJ[\w-]{10,}\.[\w-]{10,}(?:\.[\w-]+)?|(?i:\bbearer[ \t]+)[\w.~+/=-]{16,}"
    r"|://[^\s/:@]+:[^\s/@]+@"
    r"|(?i:pass(?:word|wd)|\bpwd|app[-_ ]?key|api[-_ ]?key|secret|access[-_ ]?key|token|密码|密钥|口令)[\w-]*?[ \t\"'`*]*(?:[:=：|]|是|为|[ \t]is[ \t])"
    r"[ \t\"'`*|]*(?!\d{4}-\d{2}-\d{2}(?!\S))(?=[^\s|\u4e00-\u9fff]*\d)[^\s|\u4e00-\u9fff]{8,}"
    r"|(?:密码|口令)[ \t]+(?=[^\s|\u4e00-\u9fff]*\d)(?=[^\s|\u4e00-\u9fff]*[A-Za-z])[^\s|\u4e00-\u9fff]{8,}")
KEEP_SNAPSHOTS = 14
INCOMPLETE = 3  # Exit code when the pages were saved but some files could not be read.


def workspace():
    """The project around the current directory, else the one holding these tools."""
    for root in (Path.cwd(), *Path.cwd().parents, Path(os.path.abspath(__file__)).parents[1]):
        config = root / "config.yaml"
        if config.is_file() and config.read_text(encoding="utf-8").startswith("digital_me_version:"):
            return root
    raise SystemExit("找不到 config.yaml, 请在工作区目录里运行, 首次使用先初始化 Digital Me")


def wiki(root):
    found = re.search(r"^wiki_path:[ \t]*(\S.*?)[ \t]*$", (root / "config.yaml").read_text(encoding="utf-8"), re.M)
    value = found[1].strip("'\"") if found else ""
    if not value:
        raise SystemExit("config.yaml 没有 wiki_path")
    path = (root / Path(value).expanduser()).resolve()
    if not path.is_dir():
        raise SystemExit(f"Wiki 目录不存在: {path}")
    return path


def files(base, onerror=None):
    """Every visible file. Hidden folders hold sync versions and editor state.

    The nightly agent sees neither the unchecked briefs nor links, which can lead out of the Wiki.
    """
    for folder, folders, names in os.walk(base, onerror=onerror):
        folders[:] = sorted(n for n in folders if not n.startswith("."))
        for name in sorted(names):
            path = Path(folder, name)
            if not name.startswith(".") and not (UNATTENDED and (path.is_symlink() or is_radar(path.relative_to(base)))):
                yield path.relative_to(base)


def is_log(path):
    return path.parts[:2] == LOG.parts


def is_radar(path):
    return path.parts[:2] == RADAR.parts


def is_page(path):
    return (path.suffix == ".md" and path.parts[0] not in RAW and not is_log(path) and not is_radar(path)
            and CONFLICT not in path.name)


def briefs(base, until="9999"):
    """Daily briefs, oldest first."""
    return sorted(p for p in (base / RADAR).glob("*.md") if re.fullmatch(r"\d{4}-\d\d-\d\d", p.stem) and p.stem <= until)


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
            try:
                head = header(read(base / page))
            except OSError as error:
                head = {"summary": f"读不了, {error.strerror}"}
            out.append(f"- {name}/{page.as_posix()} | {head.get('title', page.stem)}: {head.get('summary', '')}")
    counts = {raw: sum(p.parts[0] == raw for p in every) for raw in RAW}
    out.append(f"\n原件 {name}/sources/ {counts['sources']} 份, 待整理 {name}/inbox/ {counts['inbox']} 份")
    review = base / "system/REVIEW.md"
    try:
        waiting = re.findall(r"^(?:[-*]|\d+\.) .+$", read(review).split("\n## 来源")[0], re.M)
    except OSError:
        waiting = []
    if waiting:
        out += [f"\n## 等用户处理的事, 共 {len(waiting)} 条, 相关时顺便问", *(line[:120] for line in waiting[:5])]
    for last in [] if UNATTENDED else briefs(base, f"{datetime.now():%Y-%m-%d}")[-1:]:
        try:
            about, days = header(read(last)).get("summary", ""), (datetime.now() - datetime.fromisoformat(last.stem)).days
        except (OSError, ValueError) as error:
            about, days = f"读不了, {getattr(error, 'strerror', error)}", 0
        if days > 2 and (base / "system/WATCH.md").exists():
            about += f". 已经 {days} 天没有更新, 请用户检查定时任务"
        out += ["\n## 每日动态, 来自网上, 没有核实", f"- {name}/{last.relative_to(base).as_posix()} | {last.stem}: {about}"]
    recorded = []
    for path in (p for p in every if is_log(p) and CONFLICT not in p.name):
        try:
            recorded += ENTRY.findall(read(base / path))
        except OSError:
            continue
    if recorded:
        out += ["\n## 最近的整理记录", *(line[:120] for line in sorted(recorded)[-5:])]
    clashes = [p for p in every if CONFLICT in p.name]
    if clashes:
        out += ["\n## 同步冲突, 先合并再改这些页面", *(f"- {name}/{p.as_posix()}" for p in clashes)]
    if session() and not UNATTENDED:  # At night the source is the chat it reads, not its own.
        out += ["\n## 本次会话来源, 写入时原样抄到 \"来源\" 一节", session()]
    return "\n".join(out)


def search(base, name, words):
    """Files matching most of the words first, Wiki pages before originals."""
    words = list(dict.fromkeys(w.lower() for w in words if w.strip()))
    if not words:
        raise SystemExit("请给出关键词")
    hits, closed = {"Wiki 页面": [], "原件": [], "每日动态 (来自网上, 没有核实)": []}, []
    for path in files(base):
        if path.suffix.lower() not in TEXT or is_log(path):
            continue
        try:
            lines = (path.stem + "\n" + read(base / path)).split("\n")
        except OSError as error:
            closed.append(f"{name}/{path.as_posix()}: 读不了, {error.strerror}")
            continue
        found = [(n, line) for n, line in enumerate(lines) if any(w in line.lower() for w in words)]
        if found:
            whole = "\n".join(line for _, line in found).lower()
            matched = sum(w in whole for w in words)
            # Show the lines that carry the most of the asked words.
            best = sorted(found, key=lambda f: -sum(w in f[1].lower() for w in words))[:4]
            kind = "Wiki 页面" if is_page(path) else "每日动态 (来自网上, 没有核实)" if is_radar(path) else "原件"
            hits[kind].append((-matched, -len(found), path.as_posix(), sorted(best)))
    out = []
    for kind, limit in zip(hits, (5, 8, 3)):
        ranked = sorted(hits[kind])
        if not ranked and kind.startswith("每日"):
            continue
        out.append(f"## {kind}, 命中 {len(ranked)} 份" + (f", 列出最相关的 {limit} 份" if len(ranked) > limit else ""))
        for matched, _, path, best in ranked[:limit]:
            out.append(f"\n{name}/{path} (命中 {-matched}/{len(words)} 个词)")
            out += [f"  {n or '文件名'}: {SECRET.sub('[已遮盖]', line).strip()[:200]}" for n, line in best]
        out.append("")
    if not any(hits.values()):
        out.append("没有命中. 换同义词, 缩写或英文再搜一次, 仍没有再说明没有记录.")
    return "\n".join(out + closed).rstrip()


def clashes(every):
    """Names that differ only in letter case. macOS and Windows keep just one of them."""
    seen = {}
    for path in every:
        for part in (path, *path.parents):
            seen.setdefault(unicodedata.normalize("NFC", part.as_posix()).casefold(), set()).add(part.as_posix())
    return [sorted(same) for same in seen.values() if len(same) > 1]


def check(base, name):
    every = list(files(base))
    present = set(every)
    known = {p.stem for p in every} | {p.name for p in every}
    issues, scans, unread, leaked = [], [], [], False
    urgent = [f"{name}/{same[0]}: 和 {', '.join(same[1:])} 只差大小写, 同步到 macOS 会冲突, 请改名" for same in clashes(every)]
    for path in every:
        shown = f"{name}/{path.as_posix()}"
        if CONFLICT in path.name:
            urgent.append(f"{shown}: 同步冲突, 先合并进原页, 用户同意后再删")
            continue
        if path.name.lower() in OBEYED:
            urgent.append(f"{shown}: 给 Agent 的规则文件, 读旁边的文件时会自动生效, 请用户删除或改名")
        if path.suffix.lower() == ".pdf" and path.with_name(path.name + ".txt") not in present:
            scans.append(shown)
        if path.suffix.lower() not in TEXT:
            kind = mimetypes.guess_type(path.name)[0] or ""
            if path.suffix != ".base" and not re.match(r"image/|audio/|video/|application/pdf", kind):
                unread.append(shown)
            continue
        try:
            text = read(base / path)
        except OSError as error:
            urgent.append(f"{shown}: 读不了, {error.strerror}")
            continue
        for n, line in enumerate(text.split("\n"), 1):
            if SECRET.search(line):
                urgent.append(f"{shown}:{n}: 可能有明文凭据, 用户同意后遮盖")
                leaked = True
        if not is_page(path):
            continue
        head = header(text)
        issues += [f"{shown}: 缺 {k}" for k in ("title", "summary") if not head.get(k)]
        body = re.sub(r"(?s)```.*?```|`[^`\n]*`|<!--.*?-->", "", text)
        links = [unquote(a or b).split("#")[0] for a, b in LINK.findall(body)]
        for link in links:
            if link and not re.match(r"[a-z][a-z0-9+.-]*:", link, re.I):
                if not os.path.exists(base / path.parent / link):
                    issues.append(f"{shown}: 断链 {link}")
        issues += [f"{shown}: 断链 [[{t}]]" for t in WIKILINK.findall(body) if t.strip(" \\").split("/")[-1] not in known]
        titles = re.findall(r"(?m)^## +(.+?)\s*$", body)
        issues += [f"{shown}: 重复小节 {t}" for t in dict.fromkeys(titles) if titles.count(t) > 1]
        if path.parts[0] != "system":
            source = body.rsplit("\n## 来源\n", 1)[1] if "\n## 来源\n" in body else ""
            if not (LINK.search(source) or CHAT.search(source)):
                issues.append(f"{shown}: 缺来源")
    more = [f"另有 {len(issues) - 60} 个未列出"] if len(issues) > 60 else []
    if leaked:
        more.append("凭据最好直接换掉. 遮盖后, .local/snapshots/ 和其他机器的 wiki/.stversions/ 里可能还有旧副本")
    if scans:
        more.append(f"{len(scans)} 份 PDF 搜不到内容, 用到时用 pdftotext 在旁边存一份 <文件名>.pdf.txt, 例如 {scans[0]}")
    if unread:
        more.append(f"{len(unread)} 份其他格式的文件没有查凭据, 同步前自己看一眼, 例如 {unread[0]}")
    # Credentials, conflicts and clashing names are never cut from the list.
    total = len(urgent) + len(issues) + len(scans)
    return "\n".join([f"共 {sum(map(is_page, every))} 页, {total} 个问题", *urgent, *issues[:60], *more])


def archive(root, base, name, item):
    """Move one inbox file or folder to sources/ without ever replacing an original."""
    inbox = (base / "inbox").resolve()
    source = Path(os.path.abspath(root / Path(item).expanduser()))
    if source.is_symlink() or not (source.is_file() or source.is_dir()) or inbox not in source.resolve().parents:
        raise SystemExit(f"只能归档 {name}/inbox/ 里的文件或文件夹")
    inner = [source, *(source.rglob("*") if source.is_dir() else ())]
    # No tool looks into hidden files, and a repository must not lose a part.
    if (any(p.is_symlink() or p.name.lower() in OBEYED or (p.name.startswith(".") and p.name != ".DS_Store") for p in inner)
            or any((p / ".git").exists() for p in source.resolve().parents if inbox in p.parents)):
        raise SystemExit("这里有代码仓库, 链接, 隐藏文件或给 Agent 的规则文件, 没有归档, 请用户决定怎么处理")
    if source.name.lower().endswith(".pdf.txt") and source.with_suffix("").exists():
        raise SystemExit("先归档旁边的 PDF, 提取的文字要和它同名")
    if UNATTENDED and any(p.is_file() and p.suffix.lower() in TEXT and SECRET.search(read(p)) for p in inner):
        raise SystemExit("里面可能有明文凭据, 没有归档. 写进 REVIEW, 用户同意遮盖后再归档")  # Copies of originals are kept for good.
    # A folder keeps its place, because the notes and attachments inside refer to each other.
    kept = source.resolve().relative_to(inbox) if source.is_dir() else Path(source.name)
    target, count = base / "sources" / kept, 1
    # Nobody is there to pick another name. The text of a PDF is found by name, so those wait for the user.
    while UNATTENDED and ".pdf" not in source.name.lower() and os.path.lexists(target):
        count += 1
        kept = kept.with_name(f"{source.stem}-{count}{source.suffix}")
        target = base / "sources" / kept
    if os.path.lexists(target):
        raise SystemExit(f"{name}/sources/{kept.as_posix()} 已存在, 内容不同就先改名再归档")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(source, target)  # sources/ may be on another disk.
    return f"{name}/sources/{kept.as_posix()}"


def keep_originals(base, originals, folder, stamp, miss):
    """Copy new originals once. They never change, so packing them every day only wastes disk.

    Nothing here is ever deleted. A changed original moves the earlier copy to replaced/ first.
    One that cannot be read is reported to miss, and the rest are still copied.
    """
    store, count = folder / "sources", 0
    part = folder / "original.part"

    def retire(old):
        target = folder / "replaced" / stamp / old.relative_to(folder)
        target.parent.mkdir(parents=True, exist_ok=True)
        old.rename(target)

    for path in originals:
        source, copy = base / path, folder / path
        try:
            # Read the time first, so a change during the copy is noticed on the next run.
            new = source.stat()
            times = (new.st_atime_ns, new.st_mtime_ns)
            if not stat.S_ISREG(new.st_mode):
                continue
            if copy.is_file():
                old = copy.stat()
                # A file swapped in with its old time still has a newer ctime than the copy.
                if (new.st_size, new.st_mtime_ns) == (old.st_size, old.st_mtime_ns) and new.st_ctime_ns <= old.st_ctime_ns:
                    continue
                if filecmp.cmp(source, copy, shallow=False):
                    os.utime(copy, ns=times)
                    continue
            # Content and time only. A copied macOS lock would block every later run.
            shutil.copyfile(source, part)
            os.utime(part, ns=times)
            for parent in [p for p in copy.parents if store in p.parents][::-1]:
                if parent.exists() and not parent.is_dir():
                    retire(parent)
            if copy.exists():
                retire(copy)
            copy.parent.mkdir(parents=True, exist_ok=True)
            part.replace(copy)
            count += 1
        except FileNotFoundError:  # A link that leads nowhere, or a file removed meanwhile.
            continue
        except OSError as error:
            miss(source, error)
        finally:
            part.unlink(missing_ok=True)
    return count


def snapshot(root, base):
    """Private copies outside the synced folder: a dated archive of the pages, and one copy of each original."""
    import fcntl  # Not on Windows, where the other commands still work.
    folder = root / ".local/snapshots"
    folder.mkdir(parents=True, exist_ok=True)
    (root / ".local").chmod(0o700)
    with open(folder / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # A second run waits here.
        return save(base, folder)


def save(base, folder):
    for leftover in folder.glob("*.part"):
        leftover.unlink()
    while True:  # A name of its own, so nothing saved earlier in the same second is replaced.
        stamp = f"{datetime.now():%Y-%m-%d-%H%M%S}"
        target = folder / f"wiki-{stamp}.tar.gz"
        if not target.exists():
            break
        time.sleep(0.1)
    part, missed, masked = target.with_suffix(".part"), {}, 0

    def miss(path, error):
        missed[str(path)] = error.strerror

    def walk(top):
        return list(files(top, lambda error: miss(error.filename, error)))

    try:
        # Linked files are stored as plain ones, because an import refuses links.
        with tarfile.open(part, "w:gz", dereference=True) as tar:
            for path in walk(base):
                page = base / path
                if path.parts[0] == "sources":
                    continue
                try:
                    if not stat.S_ISREG(page.stat().st_mode):
                        continue
                    data = open(page, "rb")
                except FileNotFoundError:  # A link that leads nowhere.
                    continue
                except OSError as error:
                    miss(page, error)
                    continue
                with data:
                    item = tar.gettarinfo(arcname=path.as_posix(), fileobj=data)
                    if path.parts[0] == "inbox" and path.suffix.lower() in TEXT:
                        # New material is not masked yet, and an archive would keep the password for days.
                        text, found = SECRET.subn("[已遮盖]", read(page))
                        if found:
                            masked, clean = masked + 1, text.encode("utf-8")
                            item.size = len(clean)
                            tar.addfile(item, io.BytesIO(clean))
                            continue
                    tar.addfile(item, data)
        part.chmod(0o600)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    # Walked on its own, because sources/ may be a link to a bigger disk.
    originals = [Path("sources") / p for p in walk(base / "sources")] if os.path.lexists(base / "sources") else []
    added = keep_originals(base, originals, folder, stamp, miss)
    if missed:
        # Older archives may hold the only copy of these files, so nothing is pruned.
        print(f"{target}\n有 {len(missed)} 处没有备份, 旧快照先不清理. 修好权限后再运行一次:", file=sys.stderr)
        print("\n".join(f"  {path}: {why}" for path, why in list(missed.items())[:20]), file=sys.stderr)
        raise SystemExit(INCOMPLETE)
    saved = sorted(folder.glob("wiki-????-??-??-??????.tar.gz"))
    days = sorted({p.name[5:15] for p in saved})[-KEEP_SNAPSHOTS:]
    for old in saved:
        if old.name[5:15] not in days:
            old.unlink()
    out = [str(target), f"{folder / 'sources'} 新增 {added} 份原件"]
    if masked:
        out.append(f"inbox 有 {masked} 份可能含明文凭据, 快照里存的是遮盖后的副本, 原文件没有改")
    return "\n".join(out)


def record(root, base, kind, words):
    """Append one line to this machine's log. One file each, so synced machines never edit the same one."""
    text = SECRET.sub("[已遮盖]", " ".join(" ".join(words).split()))
    if not text:
        raise SystemExit("请写明做了什么")
    ident = root / ".local/machine"  # Kept locally, because host names change and can be equal.
    machine = ident.read_text(encoding="utf-8").strip() if ident.is_file() else ""
    if not machine:
        host = re.sub(r"[^a-z0-9]+", "-", platform.node().split(".")[0].lower()).strip("-")[:20] or "machine"
        machine = f"{host}-{secrets.token_hex(2)}"
        ident.parent.mkdir(mode=0o700, exist_ok=True)
        ident.write_text(machine + "\n", encoding="utf-8")
    now = datetime.now()
    path = LOG / f"{now:%Y-%m}-{machine}.md"
    (base / LOG).mkdir(parents=True, exist_ok=True)
    with open(base / path, "a", encoding="utf-8") as out:
        out.write(f"- {now:%Y-%m-%d %H:%M} {kind} | {text}\n")
    return f"{base.name}/{path.as_posix()}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="按目录列出全部页面, 从这里开始")
    sub.add_parser("search", help="搜全部页面和原件, 多给几种说法").add_argument("words", nargs="+")
    sub.add_parser("check", help="检查断链, 缺来源, 同步冲突和明文凭据")
    sub.add_parser("file", help="把 inbox 里整理完的文件或整个文件夹归档到 sources").add_argument("item")
    sub.add_parser("snapshot", help=f"在 .local/snapshots 存一份页面快照, 保留最近 {KEEP_SNAPSHOTS} 天, 原件只存一份, 只增不删")
    log = sub.add_parser("log", help="记一条整理记录, 每台机器每月一个文件")
    log.add_argument("kind", choices=("ingest", "lint"))
    log.add_argument("words", nargs="+")
    argv = sys.argv[1:]
    free = {"search": 1, "log": 2}.get(argv[0] if argv else None)
    if free and not {"-h", "--help"} & set(argv[1:free + 1]):
        argv.insert(free, "--")  # Words such as --enable-polling are not options.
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
    elif args.action == "log":
        print(record(root, base, args.kind, args.words))
    elif args.action == "file":
        print(archive(root, base, name, args.item))
    else:
        print(snapshot(root, base))


if __name__ == "__main__":
    main()
