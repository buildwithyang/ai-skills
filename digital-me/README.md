# Digital Me

构建一个持续了解我, 记住我, 理解我, 并能协助我思考和行动的个人 AI 分身.

| 层次 | 核心能力 | 具体目标 | 主要由谁负责 |
| --- | --- | --- | --- |
| L1 | 记忆 | 保存资料, 经历, 工作和学习记录 | [llm-wiki](./skills/llm-wiki/SKILL.md) |
| L2 | 理解 | 了解性格, 偏好, 价值观, 能力和长期目标 | [digital-me](./skills/digital-me/SKILL.md) |
| L3 | 思考 | 关联历史经验, 辅助分析, 判断和决策 | [digital-me](./skills/digital-me/SKILL.md) |
| L4 | 主动 | 发现问题, 机会, 风险和待办事项 | [digital-me](./skills/digital-me/SKILL.md) 回顾, 可选每晚整理和每日动态 |
| L5 | 执行 | 在授权范围内代表用户完成任务 | [digital-me](./skills/digital-me/SKILL.md) 调用其他 Skill |

层次表示能力, 不对应命令. 用户只说想解决的问题, 由 Agent 选择 Skill. [digital-me-init](./skills/digital-me-init/SKILL.md) 负责首次设置和后续调整.

## 分工

每条规则只写在一处:

- **Skill** 写目标和做法, 不写个人信息和机器路径. `digital-me` 用知识, `llm-wiki` 维护知识.
- **工作区 `AGENTS.md`** 写每次都要遵守的边界: 先看目录, 记在哪里, 安全, 哪些事先问用户.
- **工作区 `config.yaml`** 只写 Wiki 的位置, 每台机器一份, 不同步.
- **Wiki** 写全部个人内容, 换机器或换 Agent 都能读到. 其中的系统页随使用一起修订:
  - SCHEMA: 目录, 收录标准和页面格式.
  - IDENTITY: 你确认过的身份, 兴趣领域, 短期和长期目标, 协作偏好.
  - NOTEBOOK: 跨项目的经验.
  - WATCH: 每天扫描哪些领域和人. 可选.
  - REVIEW: 等你处理的事, 例如资料矛盾, 对你的推断和值得关注的变化. 有内容时才创建, 看目录时会列出来.

## 数据放在哪里

普通的 Markdown 文件夹, 用 Syncthing 在自己的机器之间同步, 用 Obsidian 或任何编辑器查看.

```text
~/digital_me/
├── AGENTS.md  CLAUDE.md  config.yaml  tools/   每台机器各自生成
├── code/                                       代码仓库, 不同步, 各自用 Git 管理
└── wiki/                                       个人数据, 只同步这个文件夹
    ├── system/     系统页, log/ 里的整理记录, radar/ 里的每日动态
    ├── <主题>/     和 Agent 商量后建, 例如 project/ study/ life/
    ├── inbox/      待整理的资料, 随手放进来
    └── sources/    整理过的原件, 不改不删, 除非你同意遮盖密码或去掉某些内容
```

## 快速开始

需要 Python 3.9 以上, Git, 以及已登录的 Claude Code 或 Codex.

```bash
git clone https://github.com/buildwithyang/ai-skills.git ~/ai-skills
bash ~/ai-skills/scripts/sync-skill-links.sh --global
```

在终端菜单中用上下方向键移动, 按空格勾选 `digital-me`, `digital-me-init` 和 `llm-wiki`. 再按空格可以取消勾选. 按回车安装后启动 Claude Code:

```bash
mkdir -p ~/digital_me && cd ~/digital_me && claude
```

选择信任这个目录, 然后说 "帮我搭个人知识库". Agent 先聊几句认识你: 做什么, 兴趣领域, 短期和长期目标. 不想答可以跳过, 以后从聊天里慢慢了解. 然后按 [Karpathy 的 LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) 建好目录和规则, 用你的第一份资料写出页面, 再回答一个问题来验证.

已经有笔记的, 告诉它文件夹在哪里, 例如 Obsidian 仓库. 它只复制一份, 不改动原来的, 里面的代码仓库会跳过并列出来. 用过 ChatGPT, Claude 或 Gemini 的, 它会给你一段提示词, 把那边记住的个人信息搬过来, 也能[解析导出的聊天记录](./skills/digital-me-init/references/import.md). 多台机器同步, 每晚自动整理和每日动态是可选的, 以后再加也行.

也可以自己运行脚本, 不带参数时会给出说明:

```bash
python3 ~/ai-skills/digital-me/skills/digital-me-init/scripts/init.py --target ~/digital_me
```

**有多台机器时**: 只在一台上新建或导入数据, 其余都选 "加入已有数据" (`--start join`). 否则空白页面会在同步时盖掉真实内容.

## 每日动态

Agent 知道你的兴趣领域后, 可以每天读关注的人的博客和邮件通讯的公开订阅源, 加上行业新闻, 写一页短报. 每条都有日期和原文链接. 对 Agent 说 "帮我设置每日动态" 开始, 详见[使用说明](./skills/digital-me-init/references/radar.md).

- 上网的 Agent 只拿到 WATCH 里的公开话题和名单, 读不到其他页面. 但 Claude Code 会把你的账号邮箱和用户目录名放进它的上下文.
- 需要 Claude Code. Linux 和 Mac 都能定时运行. 不读 X 和 Facebook 等社交网站.

## 用 Obsidian 查看

用 Obsidian 打开 `~/digital_me/wiki`, 点左侧的 "总览", 就能看到全部页面, 最近更新, 待整理的资料和同步冲突. 不需要插件, 详见[使用说明](./skills/digital-me-init/references/obsidian.md).

## 常用命令

在 `~/digital_me` 里运行:

| 命令 | 用途 |
| --- | --- |
| `python3 tools/notes.py list` | 列出全部页面, 待整理的资料, 等你处理的事和同步冲突 |
| `python3 tools/notes.py search 词1 词2` | 搜页面和原件, 最相关的在前 |
| `python3 tools/notes.py check` | 检查断链, 缺来源, 同步冲突和明文凭据 |
| `python3 tools/notes.py log ingest "说明"` | 记一条整理记录, 每台机器每月一个文件 |
| `python3 tools/notes.py snapshot` | 页面每次打包到 `.local/snapshots/`, 保留 14 天. 原件只复制新增的到 `.local/snapshots/sources/`, 改过的旧副本移到 `replaced/`, 都不会自动删除 |
| `python3 tools/chats.py import <zip>` | 解析 ChatGPT 或 Claude 的导出, 只存在本机的 `.local/chats/` |
| `python3 tools/radar.py` | 立即整理今天的动态, 每天一份. 加 `--sources` 只检查名单能不能读到, 加 `--again` 重做今天的 |
| `bash tools/nightly.sh` | 立即整理一次, 与每晚的定时任务相同 |

恢复快照: 整个工作区丢了时, 把备份的 `snapshots` 文件夹拿过来, 用 `init.py --target ~/digital_me --start import --from <snapshots>/wiki-<时间>.tar.gz`, 页面和原件会一起恢复. 工作区还在时, 在里面运行:

```bash
tar -xzf .local/snapshots/wiki-<时间>.tar.gz -C wiki && mkdir -p wiki/sources .local/snapshots/sources && cp -Rf .local/snapshots/sources/. wiki/sources/
```

快照只在本机. `inbox/` 里的 Markdown 和 txt 在快照里会遮盖常见格式的密码, 不保证全部认出. 密码写进过知识库的, 最好直接换掉. 遮盖密码或去掉不想留的内容后, `.local/snapshots/` 的压缩包, `sources/` 和 `replaced/`, 以及其他机器的 `wiki/.stversions/` 里都可能还有旧副本, 要手动删除, 否则恢复快照时会带回来.

## 参考来源

- [Karpathy: LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f): 原始资料, Wiki 和 Schema 三层, 以及 ingest, query 和 lint. 知识编译一次后持续更新, 好答案存回 Wiki.
- [jackwener/llm-wiki](https://github.com/jackwener/llm-wiki) (Apache-2.0): 收录标准, 回写门槛和检查方法.

这里按上述思路重新编写. 目录由命令实时列出, 不维护索引文件, 避免多台机器同时改写它.
