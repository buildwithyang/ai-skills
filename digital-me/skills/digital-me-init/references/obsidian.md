# 用 Obsidian 查看

Obsidian 只用来看和随手改, 不装也不影响 Agent. 带用户做完下面三步:

1. **安装**: 从 https://obsidian.md/download 下载, 需要 1.9 以上才有总览表.
2. **打开**: 首次启动选 "Open folder as vault" (打开本地仓库), 选中 `wiki` 文件夹, 默认是 `~/digital_me/wiki`, 不是 `digital_me`. 已经在用 Obsidian 时, 点左下角的仓库名, 选 Manage Vaults, 再选 Open folder as vault.
3. **看总览**: 在左侧点 "总览". 它自动列出全部页面, 按目录分组, 不用维护. 点表格左上角的 "全部页面" 可以换成最近更新, 待整理和同步冲突.

然后用用户自己的一页内容示范:

| 想做什么 | 怎么做 |
| --- | --- |
| 找一页 | `Ctrl/Cmd + O` 输入文件名 |
| 搜全部内容 | `Ctrl/Cmd + Shift + F` |
| 看一页从哪来 | 点页面末尾 "来源" 里的链接 |
| 看页面之间的关系 | 左侧的 "Open graph view" |
| 查看哪些页面提到这一页 | `Ctrl/Cmd + P`, 输入 backlinks |
| 收进新资料 | 把文件拖到 `inbox`, 再对 Agent 说 "整理 inbox" |

- **可以直接改页面**, Agent 会保留你的修改. `sources` 里的原件不要改.
- 总览打不开时, 在设置的 Core plugins (核心插件) 里开启 Bases, 并检查版本.
- 不需要社区插件. 已经用 Syncthing 同步时, 不要再开 Obsidian Sync 或 Remotely Save.
- 保存网页可以装官方的 Obsidian Web Clipper 浏览器扩展, 保存位置设为 `inbox`.
- 手机上查看需要另外同步, 不在默认流程里.
