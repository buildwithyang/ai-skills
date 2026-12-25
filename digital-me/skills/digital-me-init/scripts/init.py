"""Set up a Digital Me workspace step by step. Never replace existing files."""
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

assets = Path(__file__).resolve().parents[1] / "assets"
package = Path(__file__).resolve().parents[3]
templates = package / "skills/llm-wiki/assets"


def instructions(root):
    config = root / "config.yaml"
    if config.is_symlink() or not config.is_file():
        raise SystemExit("Create config.yaml with wiki_index first")
    index = command(config, "wiki_index")
    if not index:
        raise SystemExit("Set one wiki_index in config.yaml: a command or a local file path")
    query = command(config, "wiki_query")
    rule = (assets / "AGENTS.md").read_text(encoding="utf-8").replace("{{wiki_index}}", index)
    if not query:
        rule = re.sub(r" [^.]*\{\{wiki_query\}\}[^.]*\.", "", rule)
    return rule.replace("{{wiki_query}}", query or "")


def command(config, name):
    values = re.findall(rf"^{name}:[ \t]*(\S.*?)[ \t]*$", config.read_text(encoding="utf-8"), re.M)
    if not values:
        return None
    value = values[0]
    if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
        value = value[1:-1]
    if len(values) > 1 or not value or "`" in value:
        raise SystemExit(f"Invalid {name}")
    return value


CLI = """安装 weknora CLI (官方目前只支持从源码构建, 需要 Git 和 Go 1.26 以上, 见 https://go.dev/dl):
  git clone --depth 1 https://github.com/Tencent/WeKnora.git
  cd WeKnora/cli && mkdir -p ~/.local/bin && go build -o ~/.local/bin/weknora .
  确认 ~/.local/bin 在 PATH 中."""
SERVER = """在本机启动 WeKnora (需要 Docker 和 Docker Compose):
  git clone --depth 1 https://github.com/Tencent/WeKnora.git  # 已有源码可跳过
  cd WeKnora && cp .env.example .env  # 按注释修改密码和端口
  docker compose pull && docker compose up -d
  打开 http://localhost 完成引导: 配置模型, 新建知识库, 启用 Wiki, 关闭 Wiki 自动生成."""
LOCAL = "weknora profile add local --host http://localhost:8080 --use"
REMOTE = """向 WeKnora 所在机器的管理员要 API 地址, 网页地址和账号. 地址须能从本机访问, 建议走私有网络或 HTTPS:
  weknora profile add remote --host <API 地址> --use"""
LOGIN = "在自己的终端登录, 不要把密码发给 Agent: weknora auth login"


def weknora(*args):
    try:
        run = subprocess.run(["weknora", "--format", "json", *args], capture_output=True, text=True,
                             timeout=20, stdin=subprocess.DEVNULL)
        reply = json.loads(run.stdout)
        return reply.get("data") if reply.get("ok") else None
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        return None


def healthy(url):
    try:
        with urlopen(url + "/health", timeout=3) as reply:
            return reply.status == 200
    except (OSError, ValueError):
        return False


def field(config, name):
    if not config.is_file():
        return None
    found = re.search(rf"^{name}:[ \t]*(\S.*?)[ \t]*$", config.read_text(encoding="utf-8"), re.M)
    value = found[1].strip("'\"") if found else ""
    return None if not value or value.startswith("<") else value


def detect(root):
    """Report what this machine has and the single next step. Read only, no credentials."""
    config = root / "config.yaml"
    state = {"cli": bool(shutil.which("weknora")), "next": "ready"}
    if not state["cli"]:
        state.update({tool: bool(shutil.which(tool)) for tool in ("git", "go", "docker")})
        state.update(local_server=healthy("http://localhost:8080"), next="install")
        return state
    active = next((p for p in weknora("profile", "list") or [] if p.get("current")), None)
    if not active:
        state.update(docker=bool(shutil.which("docker")), local_server=healthy("http://localhost:8080"), next="connect")
        return state
    state.update(profile=active["name"], host=active["host"])
    checks = {c["name"]: c["status"] for c in (weknora("doctor", "--no-cache") or {}).get("checks", [])}
    if checks.get("base_url_reachable") != "ok":
        state["next"] = "unreachable"
    elif checks.get("auth_credential") != "ok":
        state["next"] = "login"
    elif not all(field(config, n) for n in ("knowledge_base_id", "wiki_profile", "wiki_host", "wiki_web")):
        state["knowledge_bases"] = [{"id": k["id"], "name": k["name"]} for k in weknora("kb", "list") or []]
        state["next"] = "configure"
    return state


def guide(state, mode):
    step = state["next"]
    if step in ("install", "connect"):
        if mode is None and sys.stdin.isatty():
            mode = {"1": "local", "2": "remote"}.get(input("WeKnora 放在哪里? 1 本机  2 远程: ").strip())
        if mode is None:
            return ("没有安装 weknora CLI. " if step == "install" else "还没有连接 WeKnora. ") + \
                "先选择 WeKnora 放在哪里, 再加上参数运行: --mode local (本机) 或 --mode remote (远程)"
        parts = [CLI] if step == "install" else []
        if mode == "local":
            parts += [] if state["local_server"] else [SERVER]
            parts += ["连接本机服务 (端口改过就换成实际端口):\n  " + LOCAL]
        else:
            parts.append(REMOTE)
        return "\n\n".join([*parts, LOGIN, "完成后再次运行 init.py."])
    if step == "unreachable":
        return f"连不上 {state['host']}. 检查服务是否启动, 以及本机到这个地址的网络. 换地址就用 weknora profile add 重新添加."
    if step == "login":
        return LOGIN
    if step == "configure":
        listed = "\n".join(f"  {k['id']}  {k['name']}" for k in state["knowledge_bases"]) or "  (没有, 请先在网页新建)"
        return f"已连接 {state['host']}. 选择知识库:\n{listed}\n再运行: --kb <ID> --web <WeKnora 网页地址>"
    return ""


def configure(root, state, kb, web):
    """Fill config.yaml from the active connection. A filled config is kept."""
    config = root / "config.yaml"
    if kb not in [k["id"] for k in state["knowledge_bases"]]:
        raise SystemExit("当前账号下没有这个知识库 ID")
    if not re.fullmatch(r"https?://[^\s/]+(/\S*)?", web):
        raise SystemExit("--web 需要完整地址, 例如 http://localhost")
    if config.is_symlink():
        raise SystemExit(f"Path conflict: {config}")
    text = (config if config.exists() else package / "config.example.yaml").read_text(encoding="utf-8")
    values = dict(knowledge_base_id=kb, wiki_profile=state["profile"], wiki_host=state["host"], wiki_web=web.rstrip("/"))
    for name, value in values.items():
        if re.search(rf"^{name}:[ \t]*<", text, re.M):
            text = re.sub(rf"^{name}:.*$", lambda _: f"{name}: {value}", text, flags=re.M)
        elif not re.search(rf"^{name}:", text, re.M):
            raise SystemExit(f"config.yaml 缺少 {name}, 请补上")
    root.mkdir(parents=True, exist_ok=True)
    config.write_text(text, encoding="utf-8")
    config.chmod(0o600)


CHOOSE = """还没有工作区. 先确认两件事:

1. 这台机器的个人数据从哪里来 (--start):
   new   第一次使用, 任何机器上都没有数据. 生成空白页面.
         已有笔记文件夹 (例如 Obsidian) 时另加 --from <文件夹>, 复制一份作为原件, 不改动原文件夹.
   join  别的机器已经有数据, 或马上会在别的机器导入. 这里只建空目录, 等同步过来.
   import  手上有导出的文件夹或 .tar.gz, 在这台机器导入, 另加 --from <路径>.
   只有一台机器用 new 或 import, 其余都用 join. 否则空白页面会在同步时盖掉真实内容.
2. 存储 (--backend): 默认 markdown, 即普通文件夹. 已经在用 WeKnora 才选 weknora.

例如: init.py --target ~/digital_me --start join"""
IGNORE = "// 每台机器各自一份, Syncthing 不同步本文件\n.obsidian/workspace*\n.trash\n.DS_Store\n._*\n*.part\n"
# New notes and dropped files land in inbox, and links stay readable outside Obsidian.
OBSIDIAN = {"useMarkdownLinks": True, "newLinkFormat": "relative", "alwaysUpdateLinks": True,
            "newFileLocation": "folder", "newFileFolderPath": "inbox", "attachmentFolderPath": "inbox"}
FOLDERS = ("system", "project", "study", "life", "daily", "sources", "inbox")


def location(root):
    value = field(root / "config.yaml", "wiki_path")
    return (root / Path(value).expanduser()) if value else None


def visible(folder):
    return [p for p in folder.iterdir() if not p.name.startswith(".")] if folder.is_dir() else []


def unpack(source, folder):
    """Copy an export. Only plain files and folders inside it are accepted."""
    if source.is_dir():
        for path in source.rglob("*"):
            if path.is_symlink():
                raise SystemExit(f"导入内容里有链接, 已停止: {path.name}")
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
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(item) as read, target.open("wb") as write:
                    shutil.copyfileobj(read, write)
                os.utime(target, (item.mtime, item.mtime))
    else:
        raise SystemExit(f"找不到可导入的文件夹或 .tar.gz: {source}")
    if not (folder / "system/IDENTITY.md").is_file():
        raise SystemExit("这不是 Digital Me 导出的内容 (没有 system/IDENTITY.md). 普通笔记文件夹请用 --start new --from <文件夹>")


SKIP = {"node_modules", "__pycache__"}


def collect(source, folder):
    """Copy existing notes as originals. Hidden files, links and app settings stay behind."""
    if not source.is_dir():
        raise SystemExit(f"--start new 的 --from 要是一个笔记文件夹: {source}")
    count = 0
    for current, folders, names in os.walk(source):
        folders[:] = [n for n in folders if not n.startswith(".") and n not in SKIP]
        for name in names:
            path = Path(current, name)
            if name.startswith(".") or path.is_symlink() or not path.is_file():
                continue
            target = folder / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            count += 1
    if not count:
        raise SystemExit(f"文件夹里没有可复制的笔记: {source}")
    return count


def fill(folder, source):
    """Blank system pages, plus a copy of existing notes as originals."""
    if source:
        # A leading dot would hide the copy from every tool.
        name = source.name.lstrip(".") or "notes"
        count = collect(source, folder / "sources" / name)
        print(f"已复制 {count} 份笔记到 wiki/sources/{name}/, 原文件夹没有改动")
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
    if start == "new" and source and source.is_dir() and inside(root, source):
        raise SystemExit("笔记文件夹不能包含工作区, 请换一个目录")
    root.mkdir(parents=True, exist_ok=True)
    # Build everything aside first, so a crash or a bad import never leaves half a Wiki.
    with tempfile.TemporaryDirectory(dir=root, prefix=".setup-") as temp:
        staged = Path(temp) / "wiki"
        staged.mkdir()
        if start == "import":
            unpack(source, staged)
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
        output.write((package / "config.markdown.yaml").read_text(encoding="utf-8"))
    config.chmod(0o600)


def inspect(root):
    """What is done and the single next step for a Markdown workspace. Read only."""
    folder = location(root)
    identity = folder / "system/IDENTITY.md"
    schema = folder / "system/SCHEMA.md"
    text = re.sub(r"(?s)<!--.*?-->|^---\n.*?\n---\n", "", identity.read_text(encoding="utf-8")) if identity.is_file() else ""
    state = {
        "system": platform.system(), "wiki": str(folder),
        "pages": sum(1 for p in folder.rglob("*.md") if p.relative_to(folder).parts[0] not in ("sources", "inbox")
                     and not any(part.startswith(".") for part in p.relative_to(folder).parts)),
        "agents": [n for n in ("claude", "codex") if shutil.which(n)],
        "syncthing_installed": bool(shutil.which("syncthing")),
        "sync_folder_added": (folder / ".stfolder").exists(),
        "conflicts": sum(1 for p in folder.rglob("*.sync-conflict-*") if ".stversions" not in p.parts),
        "digest_enabled": (root / ".local/digest.json").is_file(),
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
    "identity": "IDENTITY 还是空的. 问用户 \"你主要做什么\" 和 \"最想达成什么\", 写入 system/IDENTITY.md.",
    "schema": "SCHEMA 还没确认. 写好用途和敏感内容记不记, 给用户看过后, 删掉 \"待用户确认\" 那一行.",
    "conflicts": "有同步冲突文件. 运行 python3 tools/notes.py list 查看, 合并后再继续.",
    "ready": "可以使用了. 连接其他机器用 --sync, 定时整理用 --cron.",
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
    if not folder:
        raise SystemExit("只有 Markdown 工作区需要同步")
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
    if platform.system() != "Linux":
        raise SystemExit("定时整理放在常开的 Linux 机器上, 电脑睡眠时不会运行. 这台机器在对话里说 \"整理今天的对话\" 即可.")
    if " " in str(root):
        raise SystemExit("工作区路径里有空格, 请换一个目录")
    print(f"""先手动跑一次, 确认能读写:
  bash {root}/tools/nightly.sh
没问题再运行 crontab -e, 加入下面一行 (按本机时区, 每天 22:07). 多台机器只在一台上启用:
  7 22 * * * /bin/bash {root}/tools/nightly.sh >> {root}/.local/nightly.log 2>&1""")


def prepare(root, check):
    """Link the shared tools."""
    source, link = package / "tools", root / "tools"
    if not source.is_dir():
        return
    if not check and not (link.exists() or link.is_symlink()):
        root.mkdir(parents=True, exist_ok=True)
        link.symlink_to(source, target_is_directory=True)
    print("tools", "OK" if link.exists() and link.resolve() == source.resolve() else "missing or custom, preserved")


def setup(root, check):
    prepare(root, check)
    rule = instructions(root).encode("utf-8")
    if not check:
        root.mkdir(parents=True, exist_ok=True)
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
        template = rule if name == "AGENTS.md" else (assets / name).read_bytes()
        if not file.exists():
            with file.open("xb") as output:
                output.write(template)
        print(name, "OK" if file.read_bytes() == template else "custom rules preserved")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, default=Path.cwd())
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--status", action="store_true", help="只检测, 输出 JSON")
    parser.add_argument("--start", choices=("new", "join", "import"), help="本机的数据从哪里来, 见不带参数时的说明")
    parser.add_argument("--from", dest="source", type=Path, help="import 时是导出的文件夹或 .tar.gz, new 时是已有的笔记文件夹")
    parser.add_argument("--backend", choices=("markdown", "weknora"), help="默认 markdown")
    parser.add_argument("--sync", nargs="?", const="", metavar="DEVICE_ID", help="不带 ID 时显示本机 ID, 带上对方 ID 时连接两台机器")
    parser.add_argument("--cron", action="store_true", help="显示定时整理的设置方法, 不修改系统")
    parser.add_argument("--mode", choices=("local", "remote"), help="WeKnora 放在本机或远程")
    parser.add_argument("--kb", help="WeKnora 知识库 ID")
    parser.add_argument("--web", help="WeKnora 网页地址")
    args = parser.parse_args()
    target = Path(os.path.abspath(args.target.expanduser()))
    existing = target / "config.yaml"
    if (args.start == "import" and not args.source) or (args.source and args.start not in ("new", "import")):
        raise SystemExit("--from <路径> 用于 --start import (必填) 或 --start new (已有笔记文件夹)")
    if args.backend == "weknora" and args.start:
        raise SystemExit("--start 只用于 markdown")
    if args.cron or args.sync is not None:
        if not existing.exists():
            raise SystemExit("先创建工作区")
        cron(target) if args.cron else sync(target, args.sync)
        raise SystemExit
    weknora_wanted = args.backend == "weknora" or args.mode or args.kb
    if existing.exists():
        if args.start:
            raise SystemExit(f"{existing} 已存在, 不会重新创建. 用 --status 查看下一步")
        weknora_wanted = field(existing, "wiki_backend") == "WeKnora"
    elif not weknora_wanted:
        if args.status:
            print(json.dumps({"system": platform.system(), "next": "choose"}, ensure_ascii=False, indent=2))
            raise SystemExit
        if not args.start or args.check:
            raise SystemExit(CHOOSE)
        create(target, args.start, args.source and args.source.expanduser().resolve())
    if weknora_wanted:
        found = detect(target)
        if args.status:
            print(json.dumps(found, ensure_ascii=False, indent=2))
            raise SystemExit
        if found["next"] == "configure" and args.kb and args.web and not args.check:
            configure(target, found, args.kb, args.web)
        elif found["next"] != "ready":
            raise SystemExit(guide(found, args.mode))
    elif args.status:
        print(json.dumps(inspect(target) if location(target) else {"next": "ready"}, ensure_ascii=False, indent=2))
        raise SystemExit
    setup(target, args.check)
    if not weknora_wanted and location(target):
        print("\n下一步: " + NEXT[inspect(target)["next"]])
