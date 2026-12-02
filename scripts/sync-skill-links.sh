#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "usage: $0 [--global]" >&2
  echo "  --global  also install global skills and get-to-the-point instructions" >&2
  echo '            honors CODEX_HOME and CLAUDE_CONFIG_DIR; requires python3' >&2
}

sync_global=false

for arg in "$@"; do
  case "$arg" in
    --global) sync_global=true ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      usage
      exit 1
      ;;
  esac
done

repo_root="$(cd "$(dirname "$0")/.." && pwd)"
categories=(dev life productivity work)
skill_names=()
skill_sources=()

# Repo-local indexes use relative links, global indexes use absolute links.
destinations=("$repo_root/.agents/skills" "$repo_root/.claude/skills")
link_prefixes=("../.." "../..")

if [ "$sync_global" = true ]; then
  codex_dir="${CODEX_HOME:-$HOME/.codex}"
  claude_dir="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
  destinations+=("$claude_dir/skills" "$codex_dir/skills")
  link_prefixes+=("$repo_root" "$repo_root")
fi

for category in "${categories[@]}"; do
  category_dir="$repo_root/$category/skills"

  while IFS= read -r -d '' skill_file; do
    skill_dir="${skill_file%/SKILL.md}"
    skill_name="${skill_dir##*/}"

    for existing_name in "${skill_names[@]-}"; do
      if [ "$existing_name" = "$skill_name" ]; then
        echo "error: duplicate skill name: $skill_name" >&2
        exit 1
      fi
    done

    skill_names+=("$skill_name")
    skill_sources+=("${skill_dir#"$repo_root/"}")
  done < <(find "$category_dir" -mindepth 2 -maxdepth 2 -name SKILL.md -print0)
done

if [ "$sync_global" = true ]; then
  command -v python3 >/dev/null || {
    echo "error: global installation requires python3" >&2
    exit 1
  }
  has_default_skill=false
  for skill_name in "${skill_names[@]-}"; do
    if [ "$skill_name" = get-to-the-point ]; then
      has_default_skill=true
      break
    fi
  done
  if [ "$has_default_skill" = false ]; then
    echo "error: global installation requires the get-to-the-point skill" >&2
    exit 1
  fi
fi

is_managed_link() {
  local link_target="$1"
  local prefix="$2"
  local category

  for category in "${categories[@]}"; do
    case "$link_target" in
      "$prefix/$category/skills/"*) return 0 ;;
    esac
  done

  return 1
}

for d in "${!destinations[@]}"; do
  destination="${destinations[$d]}"
  prefix="${link_prefixes[$d]}"
  mkdir -p "$destination"

  for i in "${!skill_names[@]}"; do
    skill_name="${skill_names[$i]}"
    relative_source="${skill_sources[$i]}"
    target="$destination/$skill_name"

    if [ -L "$target" ]; then
      if ! is_managed_link "$(readlink "$target")" "$prefix"; then
        echo "error: refusing to replace unmanaged symlink: $target" >&2
        exit 1
      fi
    elif [ -e "$target" ]; then
      echo "error: refusing to replace existing path: $target" >&2
      exit 1
    fi

    ln -sfn "$prefix/$relative_source" "$target"
    echo "linked $skill_name -> $relative_source ($destination)"
  done

  for target in "$destination"/*; do
    [ -L "$target" ] || continue

    if is_managed_link "$(readlink "$target")" "$prefix" && [ ! -e "$target/SKILL.md" ]; then
      rm "$target"
      echo "removed stale link: ${target##*/} ($destination)"
    fi
  done
done

if [ "$sync_global" = true ]; then
  python3 - "$codex_dir" "$claude_dir" <<'PY'
import os
from pathlib import Path
import stat
import sys
import tempfile

codex_dir, claude_dir = (Path(arg).absolute() for arg in sys.argv[1:])
targets = [
    (codex_dir / "AGENTS.md", codex_dir),
    (claude_dir / "CLAUDE.md", claude_dir),
]
override = codex_dir / "AGENTS.override.md"
if override.is_file() and override.read_bytes().strip():
    targets.append((override, codex_dir))

start = b"<!-- ai-skills:get-to-the-point:start -->"
end = b"<!-- ai-skills:get-to-the-point:end -->"
updates = []
for path, config_dir in targets:
    if path.is_symlink() and not path.is_file():
        raise SystemExit(f"error: instruction symlink does not point to a file: {path}")
    original = path.read_bytes() if path.exists() else b""
    skill_path = config_dir / "skills/get-to-the-point/SKILL.md"
    instruction = (
        f"每个新会话首次回答前, 读取并遵循 `{skill_path}` (get-to-the-point). "
        "后续回复持续遵循."
    ).encode("utf-8")
    block = start + b"\n" + instruction + b"\n" + end
    if start in original or end in original:
        if original.count(start) != 1 or original.count(end) != 1:
            raise SystemExit(f"error: invalid get-to-the-point instruction block: {path}")
        before, _, rest = original.partition(start)
        _, found_end, after = rest.partition(end)
        if not found_end:
            raise SystemExit(f"error: invalid get-to-the-point instruction block: {path}")
        updated = before + block + after
    else:
        separator = b"" if not original else b"\n" if original.endswith(b"\n") else b"\n\n"
        updated = original + separator + block + b"\n"
    updates.append((path, original, updated))

# Validate all blocks first; replace the actual file so existing symlinks survive.
for path, original, updated in updates:
    if original == updated:
        print(f"instructions unchanged: {path}")
        continue
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(updated)
        if target.exists():
            temporary.chmod(stat.S_IMODE(target.stat().st_mode))
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    print(f"updated instructions: {path}")
PY
fi
