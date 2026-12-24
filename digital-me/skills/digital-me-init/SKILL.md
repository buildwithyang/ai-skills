---
name: digital-me-init
description: 初始化, 检查或调整 Digital Me 工作区. 也响应 digital-init.
---

# 初始化 Digital Me

先看现有配置和用户说过的话, 已确定的直接沿用. 只要求检查时不修改文件.

1. **用途**: 问一个具体问题, 例如 "最近最想让我帮你持续跟进什么?" 据此推荐最少的栏目, 让用户增删.
2. **存储**: 选已有知识库或本地 Markdown, 只保留一份权威内容. 查清后端是否自带目录, 历史, 搜索和检查.
3. **系统页**: 和其他知识一起放在 Wiki, 标题全大写, 本地不另存, 这样换机器或换 Agent 也能读到. SCHEMA 用 [模板](../llm-wiki/assets/schema.md) 起草, IDENTITY 记录目标和偏好, NOTEBOOK 记录跨项目经验. 起草时与用户确认目录划分, 收录标准, 对话存原文还是摘要, 能否记录待确认的推断, 健康, 情感和财务等敏感内容记不记, 以及哪些行动要先问.
4. **入口**: 在 config.yaml 记录 wiki_backend (单行名称) 和 wiki_index (查看目录的完整命令, 或本地索引文件的路径). 后端能自动列出页面时用命令, 不手工维护索引页. 按需记录 wiki_cli, wiki_read (读一页的完整命令), wiki_query (一次查完一个问题的完整命令), wiki_grep (按关键词查遍全部内容的命令) 和 conversation_cli, 不写凭据. 用 scripts/init.py --target <目录> 链接 tools, 首次生成待填写的 config.yaml, 填好后再运行一次, 生成 [基本要求](assets/AGENTS.md) 和引用它的 CLAUDE.md, --check 只检查. 不覆盖已有规则. 目录划分以 AGENTS.md 为准, 按用户确认的结果修改, SCHEMA 只写细则.
5. **验证**: 按 [llm-wiki](../llm-wiki/SKILL.md) 创建栏目, 用用户认可的第一条事实验证读写, 不写入样例.
6. **节奏**: 询问是否用 [digital-me-reflect](../digital-me-reflect/SKILL.md) 定时整理. 确认来源, 时间和排除范围, 并核实任务无人值守时能访问 Wiki. 不默认扫描历史.

最后给出入口和一句符合用户场景的示例.
