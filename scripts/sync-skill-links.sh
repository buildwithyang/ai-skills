#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "usage: $0 [--global [--all]]" >&2
  echo "  --global  select global skills in a terminal, or install all without a terminal" >&2
  echo "  --all     skip the menu and install all skills with --global" >&2
  echo '            honors CODEX_HOME and CLAUDE_CONFIG_DIR; requires python3' >&2
}

sync_global=false
install_all=false
selective=false

for arg in "$@"; do
  case "$arg" in
    --global) sync_global=true ;;
    --all) install_all=true ;;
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

if [ "$install_all" = true ] && [ "$sync_global" = false ]; then
  usage
  exit 1
fi

repo_root="$(CDPATH="" cd "$(dirname "$0")/.." && pwd)"
categories=(dev digital-me life productivity work)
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
  if [ "$install_all" = false ] && [ -t 0 ] && [ -t 2 ]; then
    selective=true
    selection="$(python3 "$repo_root/scripts/select-skills.py" "${skill_sources[@]}")"
    if [ -z "$selection" ]; then
      echo "No skills selected. Nothing changed."
      exit 0
    fi
    for i in "${!skill_names[@]}"; do
      case " $selection " in
        *" $i "*) ;;
        *) unset 'skill_names[i]' 'skill_sources[i]' ;;
      esac
    done
  fi
  default_skill_file=""
  for i in "${!skill_names[@]}"; do
    if [ "${skill_names[$i]}" = get-to-the-point ]; then
      default_skill_file="$repo_root/${skill_sources[$i]}/SKILL.md"
      break
    fi
  done
  if [ "$selective" = false ] && [ -z "$default_skill_file" ]; then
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

# Another copy of this repository, so running the installer here means switching to this one.
# The installer only writes absolute global links. A copy that was moved or deleted leaves dead ones,
# and replacing a dead link loses nothing.
other_copy() {
  local link_target="$1"
  local category
  local root

  for category in "${categories[@]}"; do
    root="${link_target%"/$category/skills/"*}"
    if [[ "$root" != "$link_target" && "$root" = /* ]] &&
      { [ -f "$root/scripts/sync-skill-links.sh" ] || [ ! -e "$link_target" ]; }; then
      echo "$root"
      return 0
    fi
  done

  return 1
}

# Check every link before changing any, so a refusal never leaves skills split between two copies.
for d in "${!destinations[@]}"; do
  for i in "${!skill_names[@]}"; do
    target="${destinations[$d]}/${skill_names[$i]}"

    if [ -L "$target" ]; then
      current="$(readlink "$target")"
      if ! is_managed_link "$current" "${link_prefixes[$d]}" && ! other_copy "$current" >/dev/null; then
        echo "error: refusing to replace unmanaged symlink: $target" >&2
        exit 1
      fi
    elif [ -e "$target" ]; then
      echo "error: refusing to replace existing path: $target" >&2
      exit 1
    fi
  done
done

for d in "${!destinations[@]}"; do
  destination="${destinations[$d]}"
  prefix="${link_prefixes[$d]}"
  mkdir -p "$destination"

  for i in "${!skill_names[@]}"; do
    skill_name="${skill_names[$i]}"
    relative_source="${skill_sources[$i]}"
    target="$destination/$skill_name"

    if [ -L "$target" ] && ! is_managed_link "$(readlink "$target")" "$prefix"; then
      echo "switching $skill_name from $(other_copy "$(readlink "$target")")"
    fi

    ln -sfn "$prefix/$relative_source" "$target"
    echo "linked $skill_name -> $relative_source ($destination)"
  done

  [ "$selective" = false ] || continue
  for target in "$destination"/*; do
    [ -L "$target" ] || continue

    if is_managed_link "$(readlink "$target")" "$prefix" && [ ! -e "$target/SKILL.md" ]; then
      rm "$target"
      echo "removed stale link: ${target##*/} ($destination)"
    fi
  done
done

if [ "$sync_global" = true ] && [ -n "${default_skill_file:-}" ]; then
  python3 - "$codex_dir" "$claude_dir" "$default_skill_file" <<'PY'
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

codex_dir, claude_dir, skill_file = (Path(arg).absolute() for arg in sys.argv[1:])
start = b"<!-- ai-skills:get-to-the-point:start -->"
end = b"<!-- ai-skills:get-to-the-point:end -->"
style_name = "get-to-the-point"
style_marker = b"\ngenerated-by: ai-skills\n"


def read_existing(path):
    if path.is_symlink() and not path.is_file():
        raise SystemExit(f"error: symlink does not point to a file: {path}")
    return path.read_bytes() if path.exists() else b""


def split_block(path, original):
    """Return the content before and after the managed block, or None."""
    if start not in original and end not in original:
        return None
    if original.count(start) != 1 or original.count(end) != 1:
        raise SystemExit(f"error: invalid get-to-the-point instruction block: {path}")
    before, _, rest = original.partition(start)
    _, found_end, after = rest.partition(end)
    if not found_end:
        raise SystemExit(f"error: invalid get-to-the-point instruction block: {path}")
    return before, after


updates = []

# Codex has no output styles, so it keeps a short managed rule.
codex_targets = [codex_dir / "AGENTS.md"]
override = codex_dir / "AGENTS.override.md"
if override.is_file() and override.read_bytes().strip():
    codex_targets.append(override)
for path in codex_targets:
    original = read_existing(path)
    skill_path = codex_dir / "skills/get-to-the-point/SKILL.md"
    instruction = (
        f"每个新会话首次回答前, 读取并遵循 `{skill_path}` (get-to-the-point). "
        "后续回复持续遵循."
    ).encode("utf-8")
    block = start + b"\n" + instruction + b"\n" + end
    parts = split_block(path, original)
    if parts is not None:
        updated = parts[0] + block + parts[1]
    else:
        separator = b"" if not original else b"\n" if original.endswith(b"\n") else b"\n\n"
        updated = original + separator + block + b"\n"
    updates.append((path, original, updated))

# Claude Code loads the skill as an output style instead of a CLAUDE.md rule.
claude_md = claude_dir / "CLAUDE.md"
original = read_existing(claude_md)
parts = split_block(claude_md, original)
if parts is not None:
    before, after = parts
    if after.startswith(b"\n"):
        after = after[1:]
    if not after.strip():
        before = before.rstrip(b"\n") + b"\n" if before.strip() else b""
        after = b""
    updates.append((claude_md, original, before + after))

skill = skill_file.read_bytes()
if not skill.startswith(b"---\n") or b"\n---\n" not in skill[3:]:
    raise SystemExit(f"error: missing frontmatter: {skill_file}")
frontmatter, _, body = skill[4:].partition(b"\n---\n")
descriptions = [
    line for line in frontmatter.split(b"\n") if line.startswith(b"description:")
]
if len(descriptions) != 1:
    raise SystemExit(f"error: expected one description in {skill_file}")
style = (
    b"---\nname: " + style_name.encode() + b"\n" + descriptions[0] + b"\n"
    b"keep-coding-instructions: true" + style_marker + b"---\n\n" + body.lstrip(b"\n")
)
style_path = claude_dir / "output-styles" / f"{style_name}.md"
original = read_existing(style_path)
if original and style_marker not in original.partition(b"\n---\n")[0] + b"\n":
    raise SystemExit(f"error: refusing to replace unmanaged output style: {style_path}")
updates.append((style_path, original, style))

settings_path = claude_dir / "settings.json"
original = read_existing(settings_path)
try:
    settings = json.loads(original) if original.strip() else {}
except json.JSONDecodeError as error:
    raise SystemExit(f"error: invalid JSON in {settings_path}: {error}")
if not isinstance(settings, dict):
    raise SystemExit(f"error: expected a JSON object in {settings_path}")
previous_style = settings.get("outputStyle")
if previous_style == style_name:
    updated = original
else:
    settings["outputStyle"] = style_name
    updated = (json.dumps(settings, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if previous_style is not None:
        print(f"replaced outputStyle {previous_style!r} in {settings_path}")
updates.append((settings_path, original, updated))

# Validate everything first; replace the actual file so existing symlinks survive.
for path, original, updated in updates:
    if original == updated:
        print(f"unchanged: {path}")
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
    print(f"updated: {path}")
PY
fi
