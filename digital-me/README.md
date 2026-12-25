# Digital Me

构建一个持续了解我, 记住我, 理解我, 并能协助我思考和行动的个人 AI 分身.

| 层次 | 核心能力 | 具体目标 | 主要由谁负责 |
| --- | --- | --- | --- |
| L1 | 记忆 | 保存资料, 经历, 工作和学习记录 | [llm-wiki](./skills/llm-wiki/SKILL.md) |
| L2 | 理解 | 了解性格, 偏好, 价值观, 能力和长期目标 | [digital-me](./skills/digital-me/SKILL.md) |
| L3 | 思考 | 关联历史经验, 辅助分析, 判断和决策 | [digital-me](./skills/digital-me/SKILL.md) |
| L4 | 主动 | 发现问题, 机会, 风险和待办事项 | [digital-me-reflect](./skills/digital-me-reflect/SKILL.md) |
| L5 | 执行 | 在授权范围内代表用户完成任务 | [digital-me](./skills/digital-me/SKILL.md) 调用其他 Skill |

层次表示能力, 不对应命令. 用户只说想解决的问题, 由 Agent 选择 Skill. [digital-me-init](./skills/digital-me-init/SKILL.md) 负责首次设置和后续调整.

## 分工

- Skill 写通用方法, 不写个人信息, 机器路径或指定后端.
- `tools/` 是访问后端的命令, 地址从工作区 `config.yaml` 读取.
- 工作区 `AGENTS.md` 写每次都要遵守的基本要求: 目录划分, 记录方式, 哪些事先问用户.
- 工作区 `config.yaml` 写存储位置和工具路径, 每台机器一份, 不同步.
- Wiki 写全部个人内容, 换机器或换 Agent 都能读到. 目录优先由后端自动列出.
- Wiki 的系统页标题全大写, 随使用一起修订: IDENTITY 写目标和偏好, SCHEMA 写页面格式和收录标准, NOTEBOOK 写跨项目经验.

## 数据放在哪里

默认是普通的 Markdown 文件夹, 用 Syncthing 在自己的机器之间同步, 用 Obsidian 或任何编辑器查看.

```text
~/digital_me/
├── AGENTS.md  CLAUDE.md  config.yaml  tools/   每台机器各自生成
└── wiki/                                       个人数据, 只同步这个文件夹
    ├── system/  project/  study/  life/  daily/
    ├── inbox/      待整理的资料, 随手放进来
    └── sources/    整理过的原件, 只读
```

已经在用 WeKnora 的也可以继续用, 见 [WeKnora 后端](./skills/digital-me-init/references/weknora.md).

## 在新机器上使用

需要 Python 3.9 以上, Git, 以及已登录的 Claude Code 或 Codex.

```bash
git clone https://github.com/buildwithyang/ai-skills.git ~/ai-skills
bash ~/ai-skills/scripts/sync-skill-links.sh --global
mkdir -p ~/digital_me && cd ~/digital_me && claude
```

然后说 "初始化 Digital Me", Agent 会一步一步带你完成: 选择数据来源, 填写个人信息, 连接其他机器, 设置每晚整理.

也可以自己运行脚本, 不带参数时会给出说明:

```bash
python3 ~/ai-skills/digital-me/skills/digital-me-init/scripts/init.py --target ~/digital_me
```

**有多台机器时**: 只在一台上新建或导入数据, 其余都选 "加入已有数据" (`--start join`). 否则空白页面会在同步时盖掉真实内容.

## 常用命令

在 `~/digital_me` 里运行:

| 命令 | 用途 |
| --- | --- |
| `python3 tools/notes.py list` | 列出全部页面, 待整理的资料和同步冲突 |
| `python3 tools/notes.py search 词1 词2` | 搜页面和原件, 最相关的在前 |
| `python3 tools/notes.py check` | 检查断链, 缺来源, 同步冲突和明文凭据 |
| `python3 tools/notes.py snapshot` | 存一份快照到 `.local/snapshots/`, 保留 14 天 |
| `bash tools/nightly.sh` | 立即整理一次, 与每晚的定时任务相同 |

## 参考来源

- [Karpathy: LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f): 原始资料, Wiki 和 Schema 三层, 以及 ingest, query 和 lint. 知识编译一次后持续更新, 好答案存回 Wiki.
- [jackwener/llm-wiki](https://github.com/jackwener/llm-wiki) (Apache-2.0): 按操作拆分流程, 收录标准, 回写门槛, lint 分级和 research 流程.

这里按上述思路重新编写. 目录由命令实时列出, 不维护索引文件, 避免多台机器同时改写它.
