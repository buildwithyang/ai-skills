---
name: digital-me-init
description: 初始化, 检查或调整 Digital Me 工作区, 包括在新机器上安装, 导入已有数据, 多台机器同步和定时整理. 也响应 digital-init.
---

# 初始化 Digital Me

带着用户一步一步完成. 每次只做一步: 说明要做什么, 问清需要用户决定的事, 执行, 验证后再进入下一步. 用户说过的和已完成的直接跳过, 只要求检查时不修改文件.

以下 `init.py` 指本 Skill 的 `scripts/init.py`, 用绝对路径运行, 默认 `--target ~/digital_me`. 随时可以用 `--status` 查看进度, 按返回的 `next` 决定下一步.

1. **数据从哪里来**: `next` 为 `choose` 时, 问用户其他机器上是否已有数据, 或手上有没有导出的文件, 再选一个:
   - `--start new`: 第一次使用, 哪里都没有数据.
   - `--start join`: 数据在别的机器上, 或马上会在别的机器导入.
   - `--start import --from <文件夹或 .tar.gz>`: 在这台机器导入.

   **只有一台机器用 new 或 import, 其余都用 join.** 拿不准就用 join, 否则空白页面会在同步时盖掉真实内容. 默认存为普通 Markdown 文件夹. 用户已经在用 WeKnora 时改读 [WeKnora](references/weknora.md).
2. **个人内容**: `next` 为 `identity` 或 `schema` 时才做, 导入或同步来的直接沿用.
   - 只问两三个问题, 例如 "你主要做什么" 和 "最想达成什么", 写入 `wiki/system/IDENTITY.md`, 没回答的留空.
   - 确认健康, 情感和财务记不记, 对话存摘要还是原文, 能否记录待确认的推断, 写入 `wiki/system/SCHEMA.md`.
   - 目录划分以 `AGENTS.md` 为准, 用户想改时才改.
3. **多台机器同步**: 只有一台机器就跳过. 运行 `--sync`, 按提示安装和启动 Syncthing, 取得本机 ID. 两台机器各运行一次 `--sync <对方 ID>`. 安装软件和连接机器前先征得同意, 需要 sudo 的命令请用户在自己的终端运行. 说明三点:
   - 同步的机器上都是明文, 只连自己信任的机器.
   - 至少一台要常开, 否则两台不同时在线就不会同步.
   - 同步不是备份, 误删也会传过去. 旧版本在其他机器的 `wiki/.stversions/`.

   `next` 仍为 `wait_sync` 时等同步完成, 不要自己新建系统页.
4. **定时整理**: 问用户要不要每晚自动整理, 只在一台常开的 Linux 机器上启用. 先问是否同意读取今后在工作区里的对话, 同意后运行 `python3 tools/conversations.py --enable`. 再按 `--cron` 的提示手动跑一次, 成功后请用户加入 crontab. 它只能读到这台机器上的对话, 其他机器上重要的事要当场说 "记住".
5. **验证**: 在工作区运行 `python3 tools/notes.py list` 和 `check`. 用用户认可的一条真实信息验证写入, 不写样例. 有多台机器时, 确认另一台也能看到.

最后告诉用户怎么开始: 在 `~/digital_me` 启动 Claude 或 Codex, 首次启动选择信任这个目录, 否则不会加载 `AGENTS.md`. 想自己看和改时, 用 Obsidian 打开 `~/digital_me/wiki`. 再给一句符合用户场景的示例.

不覆盖已有的 `config.yaml`, `AGENTS.md` 和 Wiki 页面, 不写入凭据.
