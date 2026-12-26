# AI Skills

个人 AI Skill 仓库. Skill 按用途分类存储, 同时通过扁平兼容索引供 Codex, Claude Code 和其他兼容 Agent Skills 的工具加载.

## Directory Layout

```text
.
|-- dev/
|   `-- skills/                 Development skills
|       |-- code-review/
|       |-- codebase-design/
|       |-- domain-modeling/
|       |-- grill-me/
|       |-- grill-with-docs/
|       |-- grilling/
|       |-- implement/
|       |-- setup-dev-workflow/
|       |-- shape-idea/
|       |-- tdd/
|       |-- to-spec/
|       `-- to-tickets/
|-- digital-me/
|   `-- skills/                 Personal AI assistant package
|       |-- digital-me/
|       |-- digital-me-init/
|       `-- llm-wiki/
|-- life/
|   `-- skills/                 Personal and daily-life skills
|       |-- latest-news/
|       `-- english-speech-practice/
|-- productivity/
|   `-- skills/                 Agent workflow and productivity skills
|       |-- delegate/
|       |-- get-to-the-point/
|       `-- handoff/
|-- work/
|   `-- skills/                 Work and domain skills
|-- .agents/
|   `-- skills/                 Codex discovery index
|       |-- code-review -> ../../dev/skills/code-review
|       |-- codebase-design -> ../../dev/skills/codebase-design
|       |-- delegate -> ../../productivity/skills/delegate
|       |-- digital-me -> ../../digital-me/skills/digital-me
|       |-- digital-me-init -> ../../digital-me/skills/digital-me-init
|       |-- domain-modeling -> ../../dev/skills/domain-modeling
|       |-- get-to-the-point -> ../../productivity/skills/get-to-the-point
|       |-- grill-me -> ../../dev/skills/grill-me
|       |-- grill-with-docs -> ../../dev/skills/grill-with-docs
|       |-- grilling -> ../../dev/skills/grilling
|       |-- handoff -> ../../productivity/skills/handoff
|       |-- implement -> ../../dev/skills/implement
|       |-- latest-news -> ../../life/skills/latest-news
|       |-- llm-wiki -> ../../digital-me/skills/llm-wiki
|       |-- setup-dev-workflow -> ../../dev/skills/setup-dev-workflow
|       |-- shape-idea -> ../../dev/skills/shape-idea
|       |-- tdd -> ../../dev/skills/tdd
|       |-- to-spec -> ../../dev/skills/to-spec
|       `-- to-tickets -> ../../dev/skills/to-tickets
|-- .claude/
|   `-- skills/                 Claude Code discovery index
|       |-- code-review -> ../../dev/skills/code-review
|       |-- codebase-design -> ../../dev/skills/codebase-design
|       |-- delegate -> ../../productivity/skills/delegate
|       |-- digital-me -> ../../digital-me/skills/digital-me
|       |-- digital-me-init -> ../../digital-me/skills/digital-me-init
|       |-- domain-modeling -> ../../dev/skills/domain-modeling
|       |-- get-to-the-point -> ../../productivity/skills/get-to-the-point
|       |-- grill-me -> ../../dev/skills/grill-me
|       |-- grill-with-docs -> ../../dev/skills/grill-with-docs
|       |-- grilling -> ../../dev/skills/grilling
|       |-- handoff -> ../../productivity/skills/handoff
|       |-- implement -> ../../dev/skills/implement
|       |-- latest-news -> ../../life/skills/latest-news
|       |-- llm-wiki -> ../../digital-me/skills/llm-wiki
|       |-- setup-dev-workflow -> ../../dev/skills/setup-dev-workflow
|       |-- shape-idea -> ../../dev/skills/shape-idea
|       |-- tdd -> ../../dev/skills/tdd
|       |-- to-spec -> ../../dev/skills/to-spec
|       `-- to-tickets -> ../../dev/skills/to-tickets
|-- LICENSES/
|   `-- mattpocock-skills-MIT.txt
`-- scripts/
    |-- sync-skill-links.sh
    `-- test-sync-skill-links.py
```

## Source Of Truth

真实 Skill 源码只存放在以下分类目录:

- `dev/skills/<skill-name>/`
- `digital-me/skills/<skill-name>/`
- `life/skills/<skill-name>/`
- `productivity/skills/<skill-name>/`
- `work/skills/<skill-name>/`

`.agents/skills/` 和 `.claude/skills/` 是由软链接组成的发现索引. 它们不是 Skill 源码目录.

当前 Skill 的真实位置:

- `code-review`: `dev/skills/code-review/`
- `codebase-design`: `dev/skills/codebase-design/`
- `delegate`: `productivity/skills/delegate/`
- `digital-me`: `digital-me/skills/digital-me/`
- `digital-me-init`: `digital-me/skills/digital-me-init/`
- `domain-modeling`: `dev/skills/domain-modeling/`
- `get-to-the-point`: `productivity/skills/get-to-the-point/`
- `grill-me`: `dev/skills/grill-me/`
- `grill-with-docs`: `dev/skills/grill-with-docs/`
- `grilling`: `dev/skills/grilling/`
- `handoff`: `productivity/skills/handoff/`
- `implement`: `dev/skills/implement/`
- `latest-news`: `life/skills/latest-news/`
- `llm-wiki`: `digital-me/skills/llm-wiki/`
- `setup-dev-workflow`: `dev/skills/setup-dev-workflow/`
- `shape-idea`: `dev/skills/shape-idea/`
- `tdd`: `dev/skills/tdd/`
- `to-spec`: `dev/skills/to-spec/`
- `to-tickets`: `dev/skills/to-tickets/`

## Agent Compatibility

- Codex 通过 `.agents/skills/` 发现 Skill.
- Claude Code 通过 `.claude/skills/` 发现 Skill.

所有入口最终指向同一份分类源码, 不需要复制 Skill 内容.

## Add A Skill

先在合适的分类目录创建 Skill. 例如开发类 Skill:

```bash
mkdir -p dev/skills/my-skill
```

创建 `dev/skills/my-skill/SKILL.md`:

```markdown
---
name: my-skill
description: Explain when this skill should be used.
---

Skill instructions.
```

然后更新扁平兼容索引:

```bash
./scripts/sync-skill-links.sh
```

新增, 移动或删除 Skill 后都需要运行该脚本.

如果需要在其他项目中也能使用这些 Skill, 加上 `--global`:

```bash
./scripts/sync-skill-links.sh --global
```

全局安装需要 Python 3. 在终端中用上下方向键移动, 空格勾选或取消, `a` 全选或清空, 回车安装, `q` 退出. 默认不勾选, 未选中的已有 Skill 保持原样. 只使用 Digital Me 时, 勾选 `digital-me`, `digital-me-init` 和 `llm-wiki`.

使用 `--global --all` 跳过菜单并安装全部. 为兼容已有脚本, 无交互终端时 `--global` 也会安装全部.

只有选中 `get-to-the-point` 或安装全部时, 才会更新以下全局回答设置:

| 工具 | Skill 索引 | 默认生效方式 |
| --- | --- | --- |
| Codex | `${CODEX_HOME:-~/.codex}/skills/` | 在 `AGENTS.md` 写入一条短规则, 要求首次回复前读取并持续遵循 |
| Claude Code | `${CLAUDE_CONFIG_DIR:-~/.claude}/skills/` | 生成 output style `output-styles/get-to-the-point.md`, 并在 `settings.json` 设置 `outputStyle` |

Claude Code 的 output style 直接进入 system prompt, 不依赖模型主动读取文件. 它由 `SKILL.md` 正文生成, 并加上 `keep-coding-instructions: true` 以保留默认编码规范. 修改 `SKILL.md` 后需要重跑 `--global` 刷新. 生成的文件带 `generated-by: ai-skills` 标记, 同名但无标记的 style 不会被覆盖. `settings.json` 中原有的其他 `outputStyle` 会被替换, 脚本会打印旧值. 旧版本写入 `CLAUDE.md` 的规则块会被自动移除.

Codex 规则放在 `ai-skills:get-to-the-point` 标记块内, 重跑只更新该块并保留其余用户内容. Codex 已有非空 `AGENTS.override.md` 时, 也会同步该文件, 以覆盖实际生效的入口.

所有文件先校验再写入, 任一校验失败时不修改任何配置. 修改在新的会话中生效. 全局目录中的其他 Skill 不受影响; 全量同步时会清理指向本仓库但已失效的 Skill 链接. 全局链接依赖此仓库路径, 请保留安装时的仓库位置. 从另一份仓库运行 `--global` 会把同名 Skill 切换到那一份, 移动仓库后在新位置重跑一次, 每个 Digital Me 工作区也再运行一次 `init.py --target <工作区>`. 缺少 `get-to-the-point/SKILL.md` 时, 全量全局安装会失败, 不写入失效引用.

不带 `--global` 只同步仓库内索引, 不修改全局指令或全局 Skill 目录.

安装脚本回归检查:

```bash
python3 scripts/test-sync-skill-links.py
python3 scripts/test-digital-me-init.py
```

测试使用临时仓库和配置目录, 不修改真实的用户配置.

## Constraints

- 不要直接在 `.agents/skills/` 或 `.claude/skills/` 下创建真实 Skill 目录.
- 不同分类中的 Skill 名称必须全局唯一.
- 同步脚本遇到重复名称或现有非托管路径时会停止, 不会直接覆盖.
- Shared Skill 使用标准的 `SKILL.md` 格式, Agent 专属配置放在 Skill 自己的可选目录中.

## Upstream Sources

- `digital-me/skills/llm-wiki/` 参考 [Karpathy 的 LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) 和 [jackwener/llm-wiki](https://github.com/jackwener/llm-wiki) 重新编写.
- `dev/skills/code-review/`, `dev/skills/codebase-design/`, `dev/skills/grilling/`, `dev/skills/grill-me/`, `dev/skills/domain-modeling/`, `dev/skills/grill-with-docs/`, `dev/skills/implement/`, `dev/skills/setup-dev-workflow/`, `dev/skills/tdd/`, `dev/skills/to-spec/` 和 `dev/skills/to-tickets/` 基于 [mattpocock/skills](https://github.com/mattpocock/skills) 定制.
