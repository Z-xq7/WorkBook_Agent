# 个性化练习册系统

本仓库正在实现“基于大语言模型的个性化练习册系统”。当前可运行范围是学生与管理员账号认证，以及 Vue、FastAPI、PostgreSQL 之间的端到端工程骨架。

## 本地前置条件

- Python 3.11 或更高版本
- Node.js 20.19+ 或 22.12+
- PostgreSQL（使用本机安装的二进制，不要求 Docker）

当前阶段只在本机进程和独立 PostgreSQL 数据库中运行，不包含 Docker、SQLite 或 pgvector。开始 RAG 模块前再安装并验证 pgvector，避免现在引入尚不使用的数据库依赖。

## 前端视觉基线

所有前端页面统一参考 `prototype/` 中的视觉稿，并以 `docs/UI视觉规范.md` 作为开发约束。视觉稿使用白底、浅灰页面背景、`#4f46e5` 单一主色、56px 顶栏、1120px 内容宽度和轻阴影白色卡片；新增页面不得自行引入另一套视觉主题。

## 首次准备

在项目根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e "backend[dev]"
.\scripts\bootstrap-local.ps1
Set-Location frontend
npm install
Set-Location ..
```

初始化脚本默认连接本机已经运行的 PostgreSQL `localhost:5432`，使用管理员账号完成一次性建库准备，并在该实例上创建 `workbook_agent_dev`、`workbook_agent_test` 两个数据库。开发库与测试库使用不同角色，均不是超级用户；应用不会使用 `postgres` 超级用户运行。应用角色密码和签名密钥只写入被 Git 忽略的 `.local/`，管理员密码不会落盘。脚本可重复执行，不会重置数据库。

脚本交互读取 PostgreSQL 管理员密码。自动化环境也可以仅在当前进程临时设置 `PGADMIN_PASSWORD`。连接其他本机实例时可覆盖主机、端口和管理员账号：

```powershell
.\scripts\bootstrap-local.ps1 -DatabaseHost localhost -Port 5432 -AdminUser postgres
```

无法自动发现 PostgreSQL 时可显式指定安装目录：

```powershell
.\scripts\bootstrap-local.ps1 -PostgresBin "D:\path\to\PostgreSQL\bin"
```

## 数据库迁移与账号

数据库迁移不会隐式执行：

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m alembic upgrade head
```

账号只能通过显式命令创建。不传 `ACCOUNT_PASSWORD` 时，命令使用不回显的密码输入：

```powershell
..\.venv\Scripts\python.exe -m app.manage create-account --role student --login student@example.com
..\.venv\Scripts\python.exe -m app.manage create-account --role admin --login admin@example.com
```

不要把真实密码作为命令行参数传入。初始化脚本和启动脚本都不会自动创建默认账号。

## 启动与停止

先确认已执行数据库迁移并创建至少一个学生或管理员账号，然后从仓库根目录执行：

```powershell
.\scripts\start-local.ps1
```

默认地址：

- 前端：`http://127.0.0.1:5173`
- 后端：`http://127.0.0.1:8000`
- 存活检查：`GET /healthz`
- 数据库就绪检查：`GET /readyz`

启动日志和进程记录位于 `.local/logs/` 与 `.local/run/`。脚本会拒绝重复启动，也不会结束占用目标端口的其他程序。停止：

```powershell
.\scripts\stop-local.ps1
```

需要测试数据库时可显式使用：

```powershell
.\scripts\start-local.ps1 -UseTestDatabase -Migrate
```

`-Migrate` 是显式迁移选项；启动脚本不会重置数据或创建账号。

## 自动化检查

后端测试使用真实 PostgreSQL 测试数据库：

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\ruff.exe check .
..\.venv\Scripts\mypy.exe app
```

前端单元测试、类型检查与生产构建：

```powershell
Set-Location frontend
npm test -- --run
npm run type-check
npm run build
```

浏览器端到端测试会启动项目专用的测试后端和 Vite，在独立测试数据库中准备两个仅供 E2E 使用的账号，再验证登录、刷新恢复、角色隔离与退出：

```powershell
Set-Location frontend
npm run e2e -- --project=chromium
```

测试结束前先停止手动启动的本地服务，因为 E2E 使用相同的本地端口。若测试被异常中断，可在仓库根目录执行 `.\scripts\stop-local.ps1` 清理脚本记录的进程。

## 知识体系管理

管理员登录后可从管理首页进入 `/admin/knowledge`，维护课程、章节、考点和前置关系。考点认知层次固定为“记忆、理解、应用、分析”四层，每个考点选择其中一至两层。

批量导入支持 JSON、YAML 和 CSV，文件不超过 1 MiB。页面会先验证并显示章节、考点、关系数量和逐项错误，只有验证通过后才允许确认导入。三种格式的可运行样例位于：

- `backend/tests/fixtures/knowledge/python-course.json`
- `backend/tests/fixtures/knowledge/python-course.yaml`
- `backend/tests/fixtures/knowledge/python-course.csv`

导入始终创建新课程，不覆盖现有课程。CSV 按 `record_type` 区分课程、章节、考点和前置关系，`bloom_levels` 与多值字段使用英文分号分隔。

## 当前接口

- `POST /api/v1/auth/login`
- `POST /api/v1/auth/refresh`
- `POST /api/v1/auth/logout`
- `GET /api/v1/me`
- `GET /api/v1/kp/tree`
- `GET /api/v1/kp/{考点ID}`
- `/api/v1/admin/knowledge/*` 知识体系管理、关系与导入接口
- `GET /healthz`
- `GET /readyz`

访问令牌有效 30 分钟，只保存在前端内存。刷新令牌有效 7 天，仅通过路径为 `/api/v1/auth` 的 HttpOnly Cookie 发送并在每次刷新时轮换。
