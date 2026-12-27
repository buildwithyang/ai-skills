---
name: implement
description: "根据 Spec 或 tickets 实现工作."
disable-model-invocation: true
---

实现用户在 Spec 或 tickets 中描述的工作.

根据 ticket 选择实现工作时, 按 `docs/agents/delivery-workflow.md` 的 label mapping 识别 state role, 排除 `deferred` 及存在未解除 blocker 的 tickets. 用户明确要求恢复暂缓的 ticket 时, 先重新评估 readiness 并更新 state role.

编码前读取项目 `AGENTS.md` 和已有 architecture document, 默认位置为 `docs/architecture.md`. 新项目尚未确认结构, 或本次实现需要改变模块职责, 新增顶层目录或改变依赖方向时, 先调用 `codebase-design` 的 Project Structure 流程完成具体方案和确认. 已确认的结构方案先落盘 architecture document 和 `AGENTS.md` 执行约束, 再实现. 已有项目的普通变更沿用约定, 不因为缺少该文档就阻塞或重做全项目设计.

实现时读取并应用 [CODE-DESIGN-STANDARDS.md](../codebase-design/references/CODE-DESIGN-STANDARDS.md), 项目约定优先于个人规范. 涉及 Module design 时, 调用 `codebase-design`, 应用 Deep Module design.

新增或拆分代码文件, 测试文件或目录时, 读取并应用 [File And Test Organization](../codebase-design/references/PROJECT-STRUCTURE.md#file-and-test-organization), 先检查已有归属再决定是否新建. 普通文件调整不触发完整结构确认流程.

尽量调用 `tdd`, 在 pre-agreed Seams 上实现 behavior.

实现期间定期运行 typecheck 和 focused test files. 最后运行 full test suite.

完成后调用 `code-review` 审查本次工作. 根据审查结果完成本次范围内的必要修复, 重新验证并复查受影响的变更.

提交前, 按项目约定对本次变更运行格式化和静态检查 (lint). 修复本次变更引入的错误和警告并重新检查.

只将本次工作 commit 到当前 branch.

## Next Skills

结束时输出当前适用的 1-3 个 next skills. 存在可用项时标记一个 Recommended, 没有时输出 `None`:

- `$implement`: 继续下一个 ready ticket, 或处理用户已接受的 review findings.
- `$to-tickets`: requirements coverage, ticket granularity 或 dependency graph 需要调整.
- `$grill-with-docs`: 实现暴露出新的 domain 或 architecture decision.
