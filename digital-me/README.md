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
- 工作区 `config.yaml` 写存储位置和工具路径.
- Wiki 写全部个人内容, 换机器或换 Agent 都能读到. 目录优先由后端自动列出.
- Wiki 的系统页标题全大写, 随使用一起修订: IDENTITY 写目标和偏好, SCHEMA 写页面格式和收录标准, NOTEBOOK 写跨项目经验.

## 在新机器上使用

任何机器上的 Claude 或 Codex 都通过同一份 Wiki 工作. `tools/` 目前支持 WeKnora 后端.

1. 安装 Python 3.10 以上. clone 本仓库, 按仓库根目录的说明安装 Skill.
2. 对 Agent 说 "初始化 Digital Me", 或运行 `python3 digital-me/skills/digital-me-init/scripts/init.py --target ~/digital_me`.

它会检测 `weknora` CLI, 连接和登录状态, 每次给出下一步. 没有安装时先选 WeKnora 放在哪里:

- **本机**: 安装 CLI, 并用 Docker 启动 WeKnora.
- **远程**: 只安装 CLI, 连接已有的 WeKnora.

连接后选择知识库, 就会生成 `config.yaml`, `AGENTS.md` 和 `CLAUDE.md`. 在 `~/digital_me` 启动 Agent 即可使用.

## 参考来源

- [Karpathy: LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f): 原始资料, Wiki 和 Schema 三层, 以及 ingest, query 和 lint. 知识编译一次后持续更新, 好答案存回 Wiki.
- [jackwener/llm-wiki](https://github.com/jackwener/llm-wiki) (Apache-2.0): 按操作拆分流程, 收录标准, 回写门槛, lint 分级和 research 流程.

这里按上述思路重新编写, 没有采用固定的本地目录和 CLI. 后端自带目录, 修订历史, 搜索或检查时直接使用.
