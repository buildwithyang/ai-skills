# Project Structure

新项目编码前, 参考下面的结构, 给出适合当前项目的目录树, 标注模块职责和依赖方向, 与用户确认. 已有项目沿用约定, 只讨论本次需要的结构变化.

## Directory Example

按业务模块聚合, 模块内按职责组织文件. 示例按实际需要取舍, 不要求凑齐文件或创建空目录.

两种语言统一职责命名: `api` 表示接口入口, `schema` 表示数据结构, `service` 表示业务逻辑, `repository` 表示数据访问, `core/database` 表示数据库连接等基础设施. 文件扩展名, 包布局和测试命名遵循各语言约定.

### Go

```text
project/
|-- backend/
|   |-- cmd/server/main.go        # 程序入口
|   |-- internal/
|   |   |-- auth/                 # 认证模块
|   |   |   |-- api.go            # HTTP 入口
|   |   |   |-- api_test.go
|   |   |   |-- schema.go         # 数据结构
|   |   |   |-- service.go        # 业务逻辑
|   |   |   |-- service_test.go
|   |   |   |-- repository.go     # 数据访问
|   |   |   `-- repository_test.go
|   |   |-- device/               # 设备模块, 沿用同类职责命名
|   |   `-- core/                 # 技术基础设施
|   |       `-- database.go       # 数据库连接
|   |-- migrations/              # 数据库迁移
|   |-- tests/                   # 跨模块集成和 E2E 测试
|   `-- go.mod
|-- frontend/
|-- deploy/                      # 项目部署配置
`-- docs/                        # 项目文档
```

### Python

参考 SparkDevice 的 `cloud/` 结构, 顶层改为 `backend/`, 文件名按上述职责统一. `<package>` 替换为项目实际包名:

```text
project/
|-- backend/
|   |-- src/<package>/
|   |   |-- __init__.py
|   |   |-- main.py              # 应用入口和组装
|   |   |-- config.py            # 配置
|   |   |-- core/
|   |   |   |-- __init__.py
|   |   |   `-- database.py      # 数据库连接
|   |   `-- modules/
|   |       |-- __init__.py
|   |       |-- auth/            # 认证模块
|   |       |   |-- __init__.py
|   |       |   |-- api.py       # HTTP 入口
|   |       |   |-- schema.py    # 数据结构
|   |       |   |-- service.py   # 业务逻辑
|   |       |   `-- README.md    # 模块说明
|   |       |-- ai_conversation/ # AI 对话模块
|   |       |   |-- __init__.py
|   |       |   |-- agent.py     # Agent 实现
|   |       |   |-- schema.py
|   |       |   |-- service.py
|   |       |   |-- repository.py # 数据访问
|   |       |   `-- README.md
|   |       |-- device/          # 设备模块
|   |       `-- file_manager/    # 文件管理模块
|   |-- tests/                  # 按被测模块组织测试
|   |   |-- test_auth_api.py
|   |   `-- test_ai_conversation.py
|   |-- pyproject.toml
|   `-- README.md
|-- frontend/
|-- deploy/
`-- docs/
```

## File And Test Organization

- 默认扩展已有同职责文件. 相关功能和测试放在一起, 不为每个函数, 功能或 ticket 单独建文件.
- 模块测试和测试辅助代码就近放置, 同一职责的多个场景放在已有测试文件中. 应用组装目录不作为所有功能测试的默认落点.
- 只有独立职责, 依赖或测试环境需要隔离, 或文件确实难以维护时才拆分. 不按行数或目录内文件数量机械拆分或合并.

## Record And Apply

确认后将目录树, 职责和依赖约定写入现有架构文档, 默认 `docs/architecture.md`, 并在项目 `AGENTS.md` 中简短引用. Planning-only 阶段只返回草稿, 后续实现阶段先落盘再编码. 已确认的决定不重复询问, 普通文件调整按约定执行.
