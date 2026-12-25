#!/usr/bin/env bash
# Unattended digest for cron. Run it by hand once before scheduling it.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
mkdir -p .local && chmod 700 .local
if command -v flock >/dev/null; then
  exec 9> .local/nightly.lock
  flock -n 9 || { echo "上一次还没结束, 跳过"; exit 0; }
fi
echo "== $(date '+%F %T')"
if grep -q '^wiki_path:' config.yaml; then python3 tools/notes.py snapshot; fi
limit=()
if command -v timeout >/dev/null; then limit=(timeout 30m); fi
# conversations.py ignores chats that start with this marker.
${limit[@]+"${limit[@]}"} claude -p "[DM-DIGEST] 先读 AGENTS.md, 再按 digital-me-reflect 整理 inbox 和新增对话. 现在无人值守, 需要问用户的事写进简报, 不要执行." \
  --permission-mode acceptEdits \
  --allowedTools "Skill" "Bash(python3 tools/notes.py *)" "Bash(python3 tools/wiki.py *)" "Bash(python3 tools/conversations.py *)" </dev/null
