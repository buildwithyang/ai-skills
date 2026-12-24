"""Detect WeKnora, then create the workspace. Never replace existing files."""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

assets = Path(__file__).resolve().parents[1] / "assets"
package = Path(__file__).resolve().parents[3]


def instructions(root):
    config = root / "config.yaml"
    if config.is_symlink() or not config.is_file():
        raise SystemExit("Create config.yaml with wiki_index first")
    values = re.findall(r"^wiki_index:[ \t]*(\S.*?)[ \t]*$", config.read_text(encoding="utf-8"), re.M)
    if len(values) != 1:
        raise SystemExit("Set one wiki_index in config.yaml: a command or a local file path")
    value = values[0]
    if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
        value = value[1:-1]
    if not value or "`" in value:
        raise SystemExit("Invalid wiki_index")
    return (assets / "AGENTS.md").read_text(encoding="utf-8").replace("{{wiki_index}}", value)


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
    parser.add_argument("--mode", choices=("local", "remote"), help="WeKnora 放在本机或远程")
    parser.add_argument("--kb", help="知识库 ID")
    parser.add_argument("--web", help="WeKnora 网页地址")
    args = parser.parse_args()
    target = args.target.expanduser()
    existing = target / "config.yaml"
    # Another backend, such as local Markdown, needs no WeKnora.
    if args.status or not existing.exists() or field(existing, "wiki_backend") == "WeKnora":
        found = detect(target)
        if args.status:
            print(json.dumps(found, ensure_ascii=False, indent=2))
            raise SystemExit
        if found["next"] == "configure" and args.kb and args.web and not args.check:
            configure(target, found, args.kb, args.web)
        elif found["next"] != "ready":
            raise SystemExit(guide(found, args.mode))
    setup(target, args.check)
