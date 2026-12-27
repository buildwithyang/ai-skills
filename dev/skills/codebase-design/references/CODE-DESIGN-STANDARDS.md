# Code Design Standards

本文件是个人代码设计规范的唯一 source of truth.

这些规则用于 design, implementation 和 code review. 除非 repository 明确规定, 它们是需要结合 context 判断的 design rules, 不是机械 threshold.

## Rules

1. 优先处理 precondition, terminal, rejected, invalid 和 unsupported cases, 然后立即 return 或 raise.
2. `Long Function` 和 `Complicated Conditional` 触发 design review, 但不自动构成 violation.
3. 优先保证代码可读性, 使用语义明确的命名, 让读者无需额外解释就能理解代码意图.

## Directory Naming

An underscore is a valid character in identifiers in most programming languages.
So we can usually use underscores in most situations, unless the framework or tool has its own naming conventions.

## Data Operation Naming

项目自定义的数据操作函数和 API 接口统一使用以下动词加业务对象名, 例如 `createAbc/create_abc`. 避免同类数据操作混用 `read`, `find`, `get`, `fetch`, `list`.

| 操作 | 动词 | 语义 |
| --- | --- | --- |
| 新建 | `create` | 创建新实体 |
| 添加 | `add` | 将已有实体加入集合或建立关系 |
| 删除 | `del` | 删除实体或解除关系 |
| 修改 | `update` | 修改已有数据 |
| 查询 | `get` | 读取数据, 不修改状态 |

## Database Access

Go 项目的关系型数据库操作统一使用 GORM.

## Database Schema

生成或修改表结构时应用以下规范, review 检查本次变更是否符合这些要求.

### Naming And Defaults

- 表名统一使用 `t_{模块}_{功能}` 格式, 例如 `t_user_profile`, `t_product_inventory`.
- 字段使用下划线命名法, 例如 `user_id`, `product_name`, `balance_status`.
- 避免使用 SQL, Go, Python 或 TypeScript 关键字作为字段名, 同时避免直接使用 `name`, `status`, `type`, `order` 这些名称. 使用 `f_` 前缀, 例如 `f_name`, `f_type`, 或替换为同义词, 例如 `status` 改为 `state`.
- `int` 类型默认值为 `0`, `varchar` 类型默认值为 `''`.
- 每张表必须包含 `created_at` 和 `updated_at` 实现创建时间默认值和更新时间自动维护.

### Comments

- 数据库表和字段都必须有注释, 便于用户 review 数据模型. 表注释说明业务用途和每条记录代表什么, 字段注释说明业务含义, 并按需解释取值, 单位, 空值含义和关联关系, 不只重复名称.
- 在项目的 schema 或 migration 中维护注释. 数据库支持原生注释时, 注释应写入数据库元数据, 便于在数据库工具中查看. 不支持时, 在 schema 定义旁保留等价说明.
- 新建或修改表, 字段及其语义时同步维护注释. Review 检查本次涉及的表和字段是否缺少注释, 或注释与实际语义不一致. 全库补齐仅在用户要求时纳入范围.

## Review Test

Readable implementation 应满足:

- Reviewer 不打开下级 function, class, file 也能理解当前代码的主流程.
