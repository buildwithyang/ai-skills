---
name: digital-me-init
description: 建立或调整个人知识库, 让 Claude 和 Codex 记住并使用用户的资料. 用于从零新建, 导入已有笔记 (例如 Obsidian) 或 ChatGPT, Claude 里的个人信息, 在新机器上安装, 多台机器同步, 每晚自动整理, 每天扫描兴趣领域的动态和大 V, 以及检查现有工作区. 也响应 "帮我搭个人知识库", "初始化 Digital Me" 和 digital-init.
---

# 建立个人知识库

目标: 用用户的真实资料建好 Wiki, 答出第一个有出处的问题.

运行本 Skill 的 `scripts/init.py --target ~/digital_me --status`, 按返回的 `next` 接着做. 每次都要带 `--target`. 用户说过的和已完成的跳过, 只要求检查时不改文件.

## 先问

数据从哪里来:

| 数据来源 | 参数 |
| --- | --- |
| 全新开始 | `--start new` |
| 已有笔记文件夹 | `--start new --from <文件夹>` |
| Digital Me 的导出, 或快照 `wiki-<时间>.tar.gz` | `--start import --from <路径>` |
| 数据在别的机器上 | `--start join` |

## 认识用户

新建时先聊几句. 说明这能让回答和每日动态更贴合, 每个问题都可以跳过. 一次问一个, 已经知道的不问:

1. 怎么称呼, 主要做什么.
2. 对哪些领域感兴趣, 平时看谁的内容.
3. 短期目标 (几个月内) 和长期目标 (几年).

用户不想答就停, 在 IDENTITY 写一行 "先不问, 从聊天里了解" 和日期, 继续后面的步骤. 最后定主题目录, 以及健康, 情感和财务记不记.

## 保护数据

- **只有一台机器用 new 或 import, 其余都用 join**, 拿不准也用 join. 否则空白页面会在同步时盖掉真实内容. `next` 为 `wait_sync` 时等同步, 不新建系统页.
- 不改动来源文件夹, 不覆盖已有的配置, `AGENTS.md` 和 Wiki 页面. `--status` 的 `rules` 不是 `current` 时, 对照 `assets/AGENTS.md`, 经用户同意后补上缺的规则.
- 导入笔记会跳过里面的代码仓库并列出, import 则会带进来. 告诉用户, 由用户决定: 代码放进 `code/`, 那里不同步也搜不到. 里面的笔记不带 `.git` 复制到 `wiki/inbox/`. 没有提交或推送的内容不能丢, `.git` 是文件时不能直接复制.
- 导入后运行 `python3 tools/notes.py check`. 有凭据只报告位置, 不显示内容. 原件里有凭据或用户不想记的内容时先问, 同意后从 `wiki/` 遮盖或去掉. 处理完再做快照和同步.

## 完成标准

- IDENTITY 只写用户说过的. SCHEMA 写好用途, 主题目录和敏感内容, 删掉待确认那一行.
- 用 [llm-wiki](../llm-wiki/SKILL.md) 把最主要的几个主题写成页面, 其余以后再整理. 没有资料时请用户说一件正在推进的事, 不写样例.
- 用户问一个真实问题, 得到有出处的回答. `check` 的问题已处理或告诉了用户.
- 知道了兴趣领域的, 已经按 `AGENTS.md` 问过要不要每日动态.
- 用户知道: 在 `~/digital_me` 启动并信任这个目录, 说 "记住 ..." 来保存, 文件放进 `wiki/inbox/`. 直接在 `code/<仓库>` 里启动时, 这里的规则通常不加载.

## 可选

- 用户还用 ChatGPT, Claude 或 Gemini: [导入其他 AI](references/import.md).
- 想在图形界面里看: [Obsidian](references/obsidian.md).
- **多台机器同步**: 两台各运行 `--sync`, 再各运行一次 `--sync <对方 ID>`. 安装和连接前先征得同意, sudo 命令请用户自己运行. 告诉用户: 只同步 `wiki/`, 内容是明文, 只连信任的机器, 至少一台常开, 误删也会同步, 不能当备份. 备份用 `python3 tools/notes.py snapshot`.
- **每日动态**: 每天读关注的人的新内容和行业新闻, 写成一页短报. 按 [每日动态](references/radar.md) 设置.
- **每晚整理**: 只在一台常开的 Linux 机器上. 用户同意读取这台机器上今后的工作区对话后, 运行 `python3 tools/conversations.py --enable`, 按 `--cron` 的提示手动跑通一次, 再请用户加入 crontab. 告诉用户: 它只读得到这台机器上直接在 `~/digital_me` 里开始的对话, 别处的重要事情要回到 `~/digital_me` 说 "记住".
