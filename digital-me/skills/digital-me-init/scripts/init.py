"""Set up a Digital Me workspace step by step. Never replace existing files."""
import argparse
import json
import os
import platform
import plistlib
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unicodedata
from pathlib import Path

assets = Path(__file__).resolve().parents[1] / "assets"
package = Path(__file__).resolve().parents[3]
templates = package / "skills/llm-wiki/assets"


CHOOSE = """还没有工作区. 先确认这台机器的个人数据从哪里来 (--start):

   new   第一次使用, 任何机器上都没有数据. 生成空白页面.
         已有笔记文件夹 (例如 Obsidian) 时另加 --from <文件夹>, 复制一份作为原件, 不改动原文件夹.
   join  别的机器已经有数据, 或马上会在别的机器导入. 这里只建空目录, 等同步过来.
   import  手上有导出的文件夹或 .tar.gz, 在这台机器导入, 另加 --from <路径>.
   只有一台机器用 new 或 import, 其余都用 join. 否则空白页面会在同步时盖掉真实内容.

例如: init.py --target ~/digital_me --start join"""
CONFIG = """digital_me_version: 1
# 个人数据的位置, 相对这个文件夹或绝对路径. 每台机器一份, 不同步
wiki_path: wiki
"""
IGNORE = "// 每台机器各自一份, Syncthing 不同步本文件\n.obsidian/workspace*\n.git\n.trash\n.DS_Store\n._*\n*.part\n"
# New notes and dropped files land in inbox, and links stay readable outside Obsidian.
OBSIDIAN = {"useMarkdownLinks": True, "newLinkFormat": "relative", "alwaysUpdateLinks": True,
            "newFileLocation": "folder", "newFileFolderPath": "inbox", "attachmentFolderPath": "inbox"}
# Only what the tools rely on. Topic folders are agreed with the user and written in SCHEMA.
FOLDERS = ("system", "sources", "inbox")
RADAR_HOURS = (8, 12, 18)


def location(root):
    config = root / "config.yaml"
    found = re.search(r"^wiki_path:[ \t]*(\S.*?)[ \t]*$", config.read_text(encoding="utf-8"), re.M)
    value = found[1].strip("'\"") if found else ""
    if not value:
        raise SystemExit(f"{config} 没有 wiki_path. 这里只支持 Markdown 文件夹, 没有改动任何文件")
    folder = root / Path(value).expanduser()
    real = Path(os.path.realpath(root))
    if Path(os.path.realpath(folder)) in (real, *real.parents):  # --sync would share code/ and .local/ too.
        raise SystemExit(f"{config} 的 wiki_path 要是单独的文件夹, 不能是整个工作区")
    return folder


def visible(folder):
    return [p for p in folder.iterdir() if not p.name.startswith(".")] if folder.is_dir() else []


def complete(names, folder):
    """macOS and Windows treat a.md and A.md as one file, so one would silently replace the other."""
    if sum(p.is_file() for p in folder.rglob("*")) >= len(names):
        return
    seen = {}
    for name in sorted(names):
        seen.setdefault(unicodedata.normalize("NFC", name.as_posix()).casefold(), []).append(name.as_posix())
    clashes = "\n".join("  " + ", ".join(same) for same in seen.values() if len(same) > 1)
    raise SystemExit(f"这台机器不区分文件名大小写, 下面的文件会互相覆盖, 已停止. 先在原来的机器上改名再重新导出:\n{clashes}")


def unpack(source, folder):
    """Copy an export. Only plain files and folders inside it are accepted."""
    names, beside = set(), None
    if source.is_dir():
        if (source / "config.yaml").is_file() and (source / "wiki/system").is_dir():
            raise SystemExit(f"这是整个工作区, 请改用 --from {source / 'wiki'}")
        saved = sorted(source.glob("wiki-????-??-??-??????*.tar.gz"))
        if saved and not (source / "system").is_dir():
            raise SystemExit(f"这是快照文件夹, 请改用 --from {saved[-1]}")
        for path in source.rglob("*"):
            if path.is_symlink():
                raise SystemExit(f"导入内容里有链接, 已停止: {path.relative_to(source)}")
            if path.is_file():
                names.add(path.relative_to(source))
        shutil.copytree(source, folder, dirs_exist_ok=True)
    elif source.is_file() and tarfile.is_tarfile(source):
        with tarfile.open(source) as tar:
            for item in tar:
                name = Path(item.name)
                if name.is_absolute() or ".." in name.parts or not (item.isfile() or item.isdir()):
                    raise SystemExit(f"导入内容不安全, 已停止: {item.name}")
                target = folder / name
                if item.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                names.add(name)
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(item) as read, target.open("wb") as write:
                    shutil.copyfileobj(read, write)
                os.utime(target, (item.mtime, item.mtime))
        if re.match(r"wiki-\d{4}-\d\d-\d\d-\d{6}\b", source.name):
            beside = source.parent / "sources"
    else:
        raise SystemExit(f"找不到可导入的文件夹或 .tar.gz: {source}")
    complete(names, folder)
    if not (folder / "sources").exists():
        if beside and beside.is_dir():  # A snapshot keeps the originals next to the archive.
            shutil.copytree(beside, folder / "sources")
            print(f"已从 {beside} 恢复 {sum(p.is_file() for p in beside.rglob('*'))} 份原件")
        else:
            print("导入的内容只有页面, 没有原件. 原来有的话, 从原机器的 .local/snapshots/sources/ 复制到这里的 wiki/sources/")
    if not (folder / "system/IDENTITY.md").is_file():
        raise SystemExit("这不是 Digital Me 导出的内容 (没有 system/IDENTITY.md). 普通笔记文件夹请用 --start new --from <文件夹>")


SKIP = {"node_modules", "__pycache__"}


def collect(source, folder):
    """Copy existing notes as originals. Hidden files, links, app settings and code stay behind."""
    if not source.is_dir():
        raise SystemExit(f"--start new 的 --from 要是一个笔记文件夹: {source}")
    copied, repos, links = set(), [], []

    def unreadable(error):
        raise SystemExit(f"读不了, 已停止. 修好权限或移走后再运行: {error.filename}")

    for current, folders, names in os.walk(source, onerror=unreadable):
        # The notes folder itself may be kept in Git. Repositories inside it are code.
        if Path(current) != source and (".git" in folders or ".git" in names):
            repos.append(Path(current).relative_to(source))
            folders[:] = []
            continue
        folders[:] = [n for n in folders if not n.startswith(".") and n not in SKIP]
        links += [p.relative_to(source) for p in (Path(current, n) for n in folders + names) if os.path.islink(p)]
        for name in names:
            path = Path(current, name)
            if name.startswith("."):
                continue
            try:
                # Path.is_file() hides permission errors since Python 3.14.
                if not stat.S_ISREG(path.lstat().st_mode):
                    continue
                target = folder / path.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
            except PermissionError as error:
                unreadable(error)
            copied.add(path.relative_to(source))
    if not copied:
        inner = "".join(f"\n  {path.as_posix()}" for path in sorted(repos + links))
        raise SystemExit(f"文件夹里没有可复制的笔记: {source}"
                         + (inner and f"\n跳过了这些 Git 仓库和链接. 里面是笔记的话, 用 --from 直接指向它:{inner}"))
    complete(copied, folder)
    return len(copied), sorted(repos), sorted(links)


def fill(folder, source):
    """Blank system pages, plus a copy of existing notes as originals."""
    if source:
        # A leading dot would hide the copy from every tool.
        name = source.name.lstrip(".") or "notes"
        count, repos, links = collect(source, folder / "sources" / name)
        print(f"已复制 {count} 份笔记到 wiki/sources/{name}/, 原文件夹没有改动")
        if repos:
            print(f"有 {len(repos)} 个代码仓库没有复制. 代码放到 code/, 那里不同步也搜不到. 里面的笔记不带 .git 复制到 wiki/inbox/:")
            print("\n".join(f"  {repo.as_posix()}" for repo in repos))
        if links:
            print(f"有 {len(links)} 个链接没有复制, 需要的内容请另外放进 wiki/inbox/:")
            print("\n".join(f"  {link.as_posix()}" for link in links))
    for name in ("identity", "schema", "notebook"):
        page = folder / "system" / f"{name.upper()}.md"
        page.parent.mkdir(exist_ok=True)
        page.write_text((templates / f"{name}.md").read_text(encoding="utf-8"), encoding="utf-8")


def inside(root, source):
    """Compare real folders, so links and letter case on macOS cannot hide an overlap."""
    real = Path(os.path.realpath(root))
    return any(p.exists() and os.path.samefile(p, source) for p in (real, *real.parents))


def create(root, start, source):
    """Write config.yaml and the Wiki folder. Data that is already there is never touched."""
    folder = root / "wiki"
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise SystemExit(f"Path conflict: {folder}")
    if start != "join" and visible(folder):
        raise SystemExit(f"{folder} 里已有内容. 要沿用它就用 --start join, 不会改动里面的文件")
    if source and source.is_dir() and inside(root, source):
        raise SystemExit("来源文件夹不能包含工作区, 请换一个目录")
    root.mkdir(parents=True, exist_ok=True)
    # Build everything aside first, so a crash or a bad import never leaves half a Wiki.
    with tempfile.TemporaryDirectory(dir=root, prefix=".setup-") as temp:
        staged = Path(temp) / "wiki"
        staged.mkdir()
        if start == "import":
            unpack(source, staged)
            repos = sorted(p.parent.relative_to(staged).as_posix() for p in staged.rglob(".git") if p.parent != staged)
            if repos:
                print(f"导入内容里有 {len(repos)} 个代码仓库, 会跟 wiki/ 一起同步, 建议移到 code/:")
                print("\n".join(f"  {repo}" for repo in repos))
        if start == "new":
            fill(staged, source)
        if start != "join":
            for name in FOLDERS:
                (staged / name).mkdir(exist_ok=True)
            if not (staged / "总览.base").exists():
                shutil.copyfile(assets / "overview.base", staged / "总览.base")
            if not (staged / ".obsidian").exists():
                (staged / ".obsidian").mkdir()
                (staged / ".obsidian/app.json").write_text(json.dumps(OBSIDIAN, indent=2) + "\n", encoding="utf-8")
        if not (staged / ".stignore").exists():
            (staged / ".stignore").write_text(IGNORE, encoding="utf-8")
        if not folder.exists():
            staged.rename(folder)
        else:
            for path in staged.iterdir():
                if not (folder / path.name).exists():
                    path.rename(folder / path.name)
    config = root / "config.yaml"
    with config.open("x", encoding="utf-8") as output:
        output.write(CONFIG)
    config.chmod(0o600)


def same(file, template):
    return file.is_file() and file.read_bytes() == template.read_bytes()


def inspect(root):
    """What is done and the single next step. Read only."""
    folder = location(root)
    identity = folder / "system/IDENTITY.md"
    schema = folder / "system/SCHEMA.md"
    text = re.sub(r"(?s)<!--.*?-->|^---\n.*?\n---\n", "", identity.read_text(encoding="utf-8")) if identity.is_file() else ""
    state = {
        "system": platform.system(), "wiki": str(folder),
        "pages": sum(1 for p in folder.rglob("*.md") if p.relative_to(folder).parts[0] not in ("sources", "inbox")
                     and p.relative_to(folder).parts[:2] not in (("system", "log"), ("system", "radar"))
                     and not any(part.startswith(".") for part in p.relative_to(folder).parts)),
        "agents": [n for n in ("claude", "codex") if shutil.which(n)],
        "syncthing_installed": bool(shutil.which("syncthing")),
        "sync_folder_added": (folder / ".stfolder").exists(),
        "conflicts": sum(1 for p in folder.rglob("*.sync-conflict-*") if ".stversions" not in p.parts),
        "digest_enabled": (root / ".local/digest.json").is_file(),
        "rules": "current" if same(root / "AGENTS.md", assets / "AGENTS.md") else "differs",
        "watching": (folder / "system/WATCH.md").is_file(),
        "last_brief": max((p.stem for p in (folder / "system/radar").glob("????-??-??.md")), default=None),
    }
    if not identity.is_file():
        state["next"] = "wait_sync"
    elif not [line for line in text.splitlines() if line.strip() and not line.startswith("#")]:
        state["next"] = "identity"
    elif schema.is_file() and "<!-- 待用户确认" in schema.read_text(encoding="utf-8"):
        state["next"] = "schema"
    elif state["conflicts"]:
        state["next"] = "conflicts"
    else:
        state["next"] = "ready"
    return state


NEXT = {
    "wait_sync": "这里还没有数据. 运行 init.py --sync 连接有数据的机器, 等 system/IDENTITY.md 出现后再检测一次. 不要在这里新建系统页.",
    "identity": "IDENTITY 还是空的. 按 digital-me-init 的 \"认识用户\" 问, 写入 system/IDENTITY.md.",
    "schema": "SCHEMA 还没确认. 写好用途, 主题目录和敏感内容记不记, 给用户看过后, 删掉 \"待用户确认\" 那一行.",
    "conflicts": "有同步冲突文件. 运行 python3 tools/notes.py list 查看, 合并后再继续.",
    "ready": "可以使用了. 连接其他机器用 --sync, 定时任务用 --cron.",
}


SYNC_INSTALL = {
    "Linux": """安装 Syncthing (Ubuntu/Debian, 用官方源, 系统自带的版本太旧):
  sudo mkdir -p /etc/apt/keyrings
  sudo curl -L -o /etc/apt/keyrings/syncthing-archive-keyring.gpg https://syncthing.net/release-key.gpg
  echo "deb [signed-by=/etc/apt/keyrings/syncthing-archive-keyring.gpg] https://apt.syncthing.net/ syncthing stable-v2" | sudo tee /etc/apt/sources.list.d/syncthing.list
  sudo apt-get update && sudo apt-get install syncthing""",
    "Darwin": "安装 Syncthing (需要 Homebrew):\n  brew install syncthing",
}
SYNC_START = {
    "Linux": "启动, 并在退出终端和重启后保持运行:\n  systemctl --user enable --now syncthing.service\n  sudo loginctl enable-linger $USER",
    "Darwin": "启动, 并在登录后自动运行:\n  brew services start syncthing",
}
DEVICE = r"(?:[A-Z2-7]{7}-){7}[A-Z2-7]{7}"


def syncthing(*args):
    try:
        run = subprocess.run(["syncthing", *args], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return run.stdout.strip() if run.returncode == 0 else None


def sync(root, peer):
    """Share only the Wiki folder with one other machine."""
    folder = location(root)
    system = platform.system()
    if not shutil.which("syncthing"):
        raise SystemExit("\n\n".join(filter(None, [
            SYNC_INSTALL.get(system, "安装 Syncthing: https://syncthing.net/downloads/"), SYNC_START.get(system), "完成后再次运行."])))
    if syncthing("cli", "show", "system") is None:
        raise SystemExit(SYNC_START.get(system, "先启动 Syncthing") + "\n完成后再次运行.")
    own = syncthing("device-id") or ""
    if not re.fullmatch(DEVICE, own):
        raise SystemExit("读不到本机的设备 ID, 请检查 Syncthing 版本, 需要 v2")
    if not peer:
        print(f"本机的设备 ID (不是密码, 但只给自己的机器用):\n  {own}\n\n在另一台机器上也这样取得 ID, 然后两边各运行一次:\n  init.py --target {root} --sync <对方的设备 ID>")
        return
    peer = peer.strip().upper()
    if not re.fullmatch(DEVICE, peer) or peer == own:
        raise SystemExit("设备 ID 不对, 要填对方机器的 ID")
    if inspect(root)["next"] == "identity":
        raise SystemExit("IDENTITY 还是空白模板, 同步后可能盖掉对方的真实内容. 先填好, 或者在这台机器上改用 --start join 重新创建")
    if not (folder / ".stignore").exists():
        (folder / ".stignore").write_text(IGNORE, encoding="utf-8")
    add = ("cli", "config", "folders", "digital-me")
    if peer not in (syncthing("cli", "config", "devices", "list") or "").split():
        run_sync("cli", "config", "devices", "add", "--device-id", peer)
    if "digital-me" not in (syncthing("cli", "config", "folders", "list") or "").split():
        run_sync("cli", "config", "folders", "add", "--id", "digital-me", "--label", "Digital Me", "--path", str(folder))
    elif os.path.realpath(syncthing(*add, "path", "get") or "") != os.path.realpath(folder):
        raise SystemExit("Syncthing 里已有另一个叫 digital-me 的文件夹, 已停止")
    # Syncthing keeps no old versions by default, and a deletion spreads to every machine.
    run_sync(*add, "versioning", "type", "set", "staggered")
    run_sync(*add, "versioning", "params", "set", "maxAge", "31536000")
    if peer not in (syncthing(*add, "devices", "list") or "").split():
        run_sync(*add, "devices", "add", "--device-id", peer)
    print("本机已设置好. 对方机器也运行过同样的命令后就会开始同步, 用 --status 查看.")


def run_sync(*args):
    if syncthing(*args) is None:
        raise SystemExit("Syncthing 设置失败: " + " ".join(args[1:5]))


def cron(root):
    """Print how to schedule. Only a draft inside .local/ is written, never the system."""
    system, private = platform.system(), root / ".local"
    private.mkdir(mode=0o700, exist_ok=True)  # The logs go here, and cron does not create it.
    if system == "Darwin":
        name = "com.digital-me.radar"
        draft = private / f"{name}.plist"
        path = f"{Path.home()}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        draft.write_bytes(plistlib.dumps({
            "Label": name, "RunAtLoad": True, "WorkingDirectory": str(root), "EnvironmentVariables": {"PATH": path},
            "ProgramArguments": ["/usr/bin/caffeinate", "-i", "/usr/bin/env", "python3", str(root / "tools/radar.py")],
            "StartCalendarInterval": [{"Hour": hour, "Minute": 7} for hour in RADAR_HOURS],
            "StandardOutPath": str(private / "radar.log"), "StandardErrorPath": str(private / "radar.log")}))
        print(f"""每日动态: 每天试三次, 写好一次就不再运行. 睡眠时错过的, 醒来后补上. 多台机器只在一台上启用:
  mkdir -p ~/Library/LaunchAgents && cp {shlex.quote(str(draft))} ~/Library/LaunchAgents/
  launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/{name}.plist
启用后马上运行一次. 几分钟后看 {private / "radar.log"}, 写出了动态才算设好. 今天已经有动态时它会跳过, 要等明天的.
停用:
  launchctl bootout gui/$(id -u)/{name} && rm ~/Library/LaunchAgents/{name}.plist

每晚整理只放在常开的 Linux 机器上. 这台机器先同意启用对话整理, 之后说 "整理新对话" 即可, 启用前的读不到.""")
        return
    if system != "Linux":
        raise SystemExit("定时任务只支持 Linux 和 Mac")
    if " " in str(root):
        raise SystemExit("工作区路径里有空格, 请换一个目录")
    print(f"""两个任务按需要加. 先手动各跑一次, 没问题再运行 crontab -e, 加入对应的一行 (按本机时区). 多台机器只在一台上启用.

每日动态, 每天试三次, 写好一次就不再运行. 今天手动跑过的, 明天有新的一页才算设好:
  python3 {root}/tools/radar.py
  7 {",".join(map(str, RADAR_HOURS))} * * * /usr/bin/env python3 {root}/tools/radar.py >> {root}/.local/radar.log 2>&1

每晚整理:
  bash {root}/tools/nightly.sh
  7 22 * * * /bin/bash {root}/tools/nightly.sh >> {root}/.local/nightly.log 2>&1""")


def prepare(root, check):
    """Link the shared tools."""
    source, link = package / "tools", root / "tools"
    if not source.is_dir():
        return
    if not check and not link.exists():
        root.mkdir(parents=True, exist_ok=True)
        if link.is_symlink():  # The repository was moved, so the old link leads nowhere.
            link.unlink()
        link.symlink_to(source, target_is_directory=True)
    print("tools", "OK" if link.exists() and link.resolve() == source.resolve() else "missing or custom, preserved")


def setup(root, check):
    prepare(root, check)
    # Repositories live beside the Wiki, so --sync, which shares only wiki/, never touches them.
    if not check and not os.path.lexists(root / "code"):
        (root / "code").mkdir(parents=True)
    for name in ("AGENTS.md", "CLAUDE.md"):
        file = root / name
        if file.is_symlink() or (file.exists() and not file.is_file()):
            raise SystemExit(f"Path conflict: {file}")
        if file.exists() and not file.read_bytes().strip():
            raise SystemExit(f"Empty file preserved: {file}")
        if check and not file.exists():
            raise SystemExit(f"Missing: {file}")
    for name in ("AGENTS.md", "CLAUDE.md"):
        file = root / name
        template = (assets / name).read_bytes()
        if not file.exists():
            with file.open("xb") as output:
                output.write(template)
        print(name, "OK" if file.read_bytes() == template else f"和模板不同, 已保留. 缺规则时对照 {assets / name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, default=Path.cwd())
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--status", action="store_true", help="只检测, 输出 JSON")
    parser.add_argument("--start", choices=("new", "join", "import"), help="本机的数据从哪里来, 见不带参数时的说明")
    parser.add_argument("--from", dest="source", type=Path, help="import 时是导出的文件夹或 .tar.gz, new 时是已有的笔记文件夹")
    parser.add_argument("--sync", nargs="?", const="", metavar="DEVICE_ID", help="不带 ID 时显示本机 ID, 带上对方 ID 时连接两台机器")
    parser.add_argument("--cron", action="store_true", help="显示每日动态和每晚整理的定时设置方法, 不修改系统")
    args = parser.parse_args()
    target = Path(os.path.abspath(args.target.expanduser()))
    existing = target / "config.yaml"
    if (args.start == "import" and not args.source) or (args.source and args.start not in ("new", "import")):
        raise SystemExit("--from <路径> 用于 --start import (必填) 或 --start new (已有笔记文件夹)")
    if existing.exists():
        location(target)
        if args.start:
            raise SystemExit(f"{existing} 已存在, 不会重新创建. 用 --status 查看下一步")
    elif args.cron or args.sync is not None:
        raise SystemExit("先创建工作区")
    elif args.status:
        print(json.dumps({"system": platform.system(), "next": "choose"}, ensure_ascii=False, indent=2))
        raise SystemExit
    elif not args.start or args.check:
        raise SystemExit(CHOOSE)
    else:
        create(target, args.start, args.source and args.source.expanduser().resolve())
    if args.cron:
        cron(target)
    elif args.sync is not None:
        sync(target, args.sync)
    elif args.status:
        print(json.dumps(inspect(target), ensure_ascii=False, indent=2))
    else:
        setup(target, args.check)
        print("\n下一步: " + NEXT[inspect(target)["next"]])
