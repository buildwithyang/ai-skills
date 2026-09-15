---
name: grilling
description: "通过严格追问检查方案的关键决策并形成 decision-complete plan. 仅在用户明确要求 grilling 或方案质询, 或另一个 Skill 明确调用时使用."
---

# Grilling

## Planning Preferences

- 每轮最多询问 3 个会明显改变方案的决策.
- 每个问题都给出推荐答案和最重要的取舍.
- 单文件或单命令即可确认的事实由当前 Agent 直接检查.
- 涉及多文件, 多模块或关系追踪的调查委派给 sub-agent. sub-agent 只返回结论, 证据位置和仍不确定的点.

## Project Structure

新项目需求基本明确后, 在完成 implementation plan 前调用 `codebase-design`, 按其 Project Structure 流程与用户确认模块职责, 目录划分, 依赖方向和文件拆分规则. 已有项目沿用已确认约定, 仅讨论本次涉及的结构变化.

此阶段只规划, 将具体方案和 architecture document / `AGENTS.md` 草稿纳入 plan, 交给后续写入阶段落盘. 已确认的决定不重复询问.

## Completion

输出 decision-complete plan, 明确已定决策, 默认假设, 范围边界, 验证方式和显式延期项.

将规划结果返回调用方.
