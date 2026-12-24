"""Read this machine's config.yaml and check the WeKnora connection without displaying secrets."""
import json
import os
from pathlib import Path
import re
import subprocess
from uuid import UUID


def workspace():
    """The project around the current directory, else the one holding these tools."""
    for root in (Path.cwd(), *Path.cwd().parents, Path(os.path.abspath(__file__)).parents[1]):
        config = root / "config.yaml"
        if config.is_file() and not config.is_symlink():
            if config.read_text(encoding="utf-8").startswith("digital_me_version:"):
                return root
    raise SystemExit("找不到 config.yaml, 请在工作区目录里运行, 首次使用先运行 init.py. ")


def setting(name):
    text = (workspace() / "config.yaml").read_text(encoding="utf-8")
    values = re.findall(rf"^{name}:[ \t]*(\S.*?)[ \t]*$", text, re.M)
    if len(values) != 1:
        raise SystemExit(f"请在 config.yaml 填写一个 {name}. ")
    return values[0].strip("'\"")


def workspace_id():
    try:
        return str(UUID(setting("knowledge_base_id")))
    except ValueError:
        raise SystemExit("config.yaml 中的 knowledge_base_id 不是有效的 UUID. ")


def metadata(*args):
    try:
        result = subprocess.run(
            ["weknora", "--profile", setting("wiki_profile"), "--format", "json", *args],
            capture_output=True, text=True, timeout=12, stdin=subprocess.DEVNULL,
        )
        reply = json.loads(result.stdout)
        if result.returncode or not isinstance(reply, dict) or reply.get("ok") is not True:
            raise ValueError
        if not isinstance(reply.get("data"), dict):
            raise ValueError
        return reply["data"]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise SystemExit("无法访问 WeKnora, 请检查 weknora CLI, 登录状态和网络. ")


def check_host():
    if any(name.startswith("WEKNORA_") for name in os.environ):
        raise SystemExit("检测到 WEKNORA_ 环境覆盖, 请在干净的终端中运行. ")
    profile, host = setting("wiki_profile"), setting("wiki_host").rstrip("/")
    config = metadata("config", "view")
    if config.get("active_profile") != profile or config.get("host", "").rstrip("/") != host:
        raise SystemExit(f"weknora 的 {profile} profile 未指向 {host}, 已停止, 未请求知识库. ")


def check_kb():
    kb = workspace_id()
    check_host()
    result = metadata("api", f"/api/v1/knowledge-bases/{kb}")
    info = result.get("data") if "success" in result else result
    if result.get("success", True) is not True or not isinstance(info, dict) or info.get("id") != kb:
        raise SystemExit("知识库 ID 或响应不匹配. ")
    if not info.get("embedding_model_id"):
        raise SystemExit("知识库尚未绑定向量模型. ")
    strategy = info.get("indexing_strategy")
    wiki = info.get("wiki_config")
    if not isinstance(strategy, dict) or strategy.get("wiki_enabled") is not True:
        raise SystemExit("未确认 Wiki 已启用, 请核对知识库设置. ")
    if not isinstance(wiki, dict) or wiki.get("auto_generate") is not False:
        raise SystemExit("未确认 Wiki 自动生成已关闭, 请核对知识库设置. ")
    print("个人库可访问, 向量模型已绑定, Wiki 已启用且自动生成已关闭. ")

    return kb


if __name__ == "__main__":
    check_kb()
