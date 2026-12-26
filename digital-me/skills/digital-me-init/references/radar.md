# 每日动态

目标: 用户每天花两分钟, 就知道自己关心的领域里有什么值得看.

`tools/radar.py` 按 `wiki/system/WATCH.md` 读关注的人的新内容, 搜行业新闻, 每天写一页 `wiki/system/radar/<日期>.md`. 没有 WATCH 时自动跳过, 所以定时任务可以先装, 以后从聊天里知道了兴趣再写 WATCH.

## 关注名单

用户说过的领域直接写进去. 人和媒体由你推荐, 每个领域 5 到 10 个: 先上网确认订阅源属于本人或该媒体, 近期还在更新, 给出网址和一句理由, 用户确认后再写.

```markdown
---
title: "WATCH"
summary: "每天扫描哪些领域和人. 改关注内容时读."
---

# Watch

## 领域

- AI Agent: 编程 Agent, 模型发布, 不看融资

## 关注

- Simon Willison | https://simonwillison.net/atom/everything/

## 来源
- 本人口述, 2026-01-31
```

- 一人一行, 名称后填写博客, 邮件通讯或视频频道的公开 RSS 或 Atom 订阅地址. 多个地址用 `|` 分隔.
- 名单和领域会用于联网搜索. 只写公开话题, 不写用户的目标, 雇主和私事.
- 写好后运行 `python3 tools/radar.py --sources`, 换掉读不到的网址.

## 先告诉用户

- 需要 Claude Code, 每次约用 0.3 美元的额度. 内容没有核实, 重要的先看原文.

## 定时

只在一台机器上启用. 运行 `init.py --target ~/digital_me --cron`, 经用户同意后按提示设置. Linux 和 Mac 都可以, Mac 睡眠时错过的会在醒来后补上. 定时任务自己写出第一页才算设好, 手动跑通不算.

第一页出来后, 问用户太长还是太短, 想多看和少看什么, 据此改 WATCH.
