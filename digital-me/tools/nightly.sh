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
# The agent reads untrusted files with nobody watching, so everything is refused unless it is allowed here.
# It edits Markdown in the Wiki, runs the commands in gate.py, and never goes online. --restricted ignores
# the user's own settings, which may allow more, so the Skills come in as text.
wiki="$(python3 -I -c 'import sys; from pathlib import Path; sys.path.insert(0, "tools"); import notes; print(notes.wiki(Path.cwd()))')"
case "$wiki" in *[]\[*?{}\\]*) echo "Wiki 路径里有 [ ] { } * ? 这类字符, 权限规则认不出, 请换一个目录"; exit 1;; esac
skills="$(cd -P tools/.. && cat skills/llm-wiki/SKILL.md skills/digital-me/SKILL.md)"
# A hook that fails must refuse, and only exit code 2 does that.
gate='{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"python3 -I \"$CLAUDE_PROJECT_DIR/tools/gate.py\" || exit 2"}]}]}}'
refused=(WebSearch WebFetch "Read(./.local/**)" "Read(./code/**)" "Read(/$wiki/system/radar/**)" "Edit(~/.claude/**)")
# Originals, pages that only the user or a command changes, and files that later sessions would obey.
for path in "inbox/**/*.md" "sources/**/*.md" system/SCHEMA.md system/IDENTITY.md system/WATCH.md "system/log/**" "system/radar/**" \
  "**/CLAUDE.md" "**/CLAUDE.local.md" "**/AGENTS.md" "**/AGENTS.override.md" "**/.*" "**/.*/**"; do
  refused+=("Edit(/$wiki/$path)")
done
# Only the user can turn this on, and a conversation could ask for it.
chats=", 不整理对话"
if [ -f .local/digest.json ]; then chats="和新增对话"; fi
# conversations.py ignores chats that start with this marker.
DIGITAL_ME_UNATTENDED=1 CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ${limit[@]+"${limit[@]}"} claude -p "[DM-DIGEST] 先读 AGENTS.md. 按 llm-wiki 整理 inbox$chats. 再按 digital-me 回顾, 找出最多 3 件值得关注的变化, 没有就不写. 现在无人值守, 这些变化和需要用户判断的事都写进 REVIEW, 不要执行. 对话里用户说到的身份, 兴趣和目标, IDENTITY 还没有的也写进 REVIEW, 等用户确认. 只能改 $wiki 里的页面, 只能单独运行 tools/notes.py 和 tools/conversations.py 的命令, 别的会被拒绝. 最后写简报: 改了哪些页面, 哪些没有成功.$extra" \
  --append-system-prompt "$skills" --restricted --strict-mcp-config --disable-slash-commands --tools "Read,Edit,Write,Glob,Grep,Bash" \
  --permission-mode dontAsk --settings "$gate" --add-dir "$wiki" \
  --allowedTools "Edit(/$wiki/**/*.md)" "Edit(/$wiki/**/*.pdf.txt)" --disallowedTools "${refused[@]}" </dev/null
