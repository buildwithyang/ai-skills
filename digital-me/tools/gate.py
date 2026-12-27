#!/usr/bin/env python3
"""The only shell commands the nightly agent may run. Claude Code asks this hook before each one.

The agent reads untrusted files, so a command is refused unless it is one of these, on its own, with plain or
quoted arguments. That leaves no way to change folders, chain commands, redirect output or expand anything.
"""
import json
import re
import sys

ARG = r"""(?:"[^"$`\\\n]*"|'[^'\n]*'|[^\s"'$`\\;&|<>(){}\[\]*?!~#=^])+"""
ALLOWED = re.compile(rf"python3 tools/(?:notes\.py (?:list|check|(?:search|file|log)(?: {ARG})+)"
                     rf"|conversations\.py(?: --ack {ARG})?)(?: 2>&1)?")
WHY = ("无人值守时只能单独运行 python3 tools/notes.py 的 list, search, check, file, log, 以及 python3 tools/conversations.py. "
       "不接管道和其他命令, 参数带特殊字符时用单引号. 读文件用 Read 和 Grep")

if __name__ == "__main__":
    good = ALLOWED.fullmatch(json.load(sys.stdin)["tool_input"]["command"].strip())
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow" if good else "deny",
                                             "permissionDecisionReason": "" if good else WHY}}))
