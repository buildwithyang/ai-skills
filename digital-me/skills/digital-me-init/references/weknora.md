# WeKnora 后端

适合已经在用 WeKnora 的人. 每次运行都加 `--backend weknora`, 先加 `--status` 检测, 按 `next` 处理, 每完成一步再检测一次:

- `install` 或 `connect`: 问用户 WeKnora 放在**本机**还是**远程**. `local_server` 为 true 时说明本机可能已有服务. 再加 `--mode local` 或 `--mode remote` 取得步骤. 安装软件和启动服务前先征得同意.
- `unreachable`: 查服务和网络, 不重复安装.
- `login`: 请用户在自己的终端登录, 不索要密码.
- `configure`: 让用户从 `knowledge_bases` 选一个, 问清网页地址, 再加 `--kb` 和 `--web` 运行, 生成工作区.
- `ready`: 已连接. 知识库里没有 IDENTITY, SCHEMA 和 NOTEBOOK 时, 用 [llm-wiki](../../llm-wiki/SKILL.md) 的模板起草并请用户确认.

WeKnora 的 Wiki 自动生成要保持关闭, 它可能改写已有页面. 多台机器连接同一个 WeKnora, 不需要 Syncthing.
