"""Create only the shared agent instructions. Never replace existing rules."""
import argparse
import re
from pathlib import Path

assets = Path(__file__).resolve().parents[1] / "assets"


def instructions(root):
    config = root / "config.yaml"
    if config.is_symlink() or (config.exists() and not config.is_file()):
        raise SystemExit("Invalid config.yaml")
    if config.exists() and re.search(r"^wiki_cli:[ \t]*\S", config.read_text(encoding="utf-8"), re.M):
        return (assets / "AGENTS.md").read_text(encoding="utf-8")
    # Local Markdown needs no CLI.
    return "开始任何任务前, 先读取 config.yaml 中 wiki_index 指向的个人 Wiki 索引, 再按索引读取相关页面.\n"


def setup(root, check):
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
    args = parser.parse_args()
    setup(args.target.expanduser(), args.check)
