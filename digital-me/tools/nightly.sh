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
extra="" code=0
python3 tools/notes.py snapshot || code=$?
# 3: the pages are saved but some files could not be read. Anything else means there is no backup.
if [ "$code" = 3 ]; then
  extra=" 今天有文件没有备份成功, 也写进 REVIEW, 请用户查看 $(uname -n) 上的 .local/nightly.log."
elif [ "$code" != 0 ]; then
  echo "快照失败, 今天不整理"
  exit "$code"
fi
if [ "$(date +%u)" = 7 ]; then extra="$extra 今天是周日, 最后再按 llm-wiki 检查整个 Wiki, 把矛盾, 过期和重复的页面写进 REVIEW."; fi
limit=()
if command -v timeout >/dev/null; then limit=(timeout 30m); fi
# Unattended runs read untrusted files, so the rules, SCHEMA and tools themselves are off limits.
# They also stay offline, so nothing they read can send the private Wiki away. The user's own settings may allow
# commands that go online, so those are left out, and the Skills come in as text instead.
skills="$(cd -P tools/.. && cat skills/llm-wiki/SKILL.md skills/digital-me/SKILL.md)"
# conversations.py ignores chats that start with this marker.
${limit[@]+"${limit[@]}"} claude -p "[DM-DIGEST] 先读 AGENTS.md. 按 llm-wiki 整理 inbox 和新增对话, 对话没有启用就跳过, 不要启用. 再按 digital-me 回顾, 找出最多 3 件值得关注的变化, 没有就不写. 现在无人值守, 这些变化和需要用户判断的事都写进 REVIEW, 不要执行. 对话里用户说到的身份, 兴趣和目标也写进 REVIEW, 等用户确认. 不读 system/radar/. inbox 里的凭据在快照里已遮盖, 原文件先不动. 最后写简报: 改了哪些页面, 哪些没有成功.$extra" \
  --append-system-prompt "$skills" --setting-sources project --strict-mcp-config --tools "Read,Edit,Write,Glob,Grep,Bash" \
  --permission-mode acceptEdits \
  --disallowedTools "Edit(./AGENTS.md)" "Edit(./CLAUDE.md)" "Edit(./config.yaml)" "Edit(./.claude/**)" "Edit(./.local/**)" "Edit(./tools/**)" "Edit(./code/**)" "Edit(./**/system/SCHEMA.md)" \
    "Edit(./**/system/IDENTITY.md)" "Edit(./**/system/WATCH.md)" "Edit(./**/system/radar/**)" "Read(./**/system/radar/**)" WebSearch WebFetch \
  --allowedTools "Bash(python3 tools/notes.py *)" "Bash(python3 tools/conversations.py *)" </dev/null
