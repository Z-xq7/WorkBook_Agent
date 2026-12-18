# 个性化练习册系统

本仓库正在实现“基于大语言模型的个性化练习册系统”。当前可运行范围包括学生与管理员账号认证、课程知识体系维护，以及课程资料解析、后台向量化和 pgvector 证据检索。

## 本地前置条件

- Python 3.11 或更高版本
- Node.js 20.19+ 或 22.12+
- PostgreSQL 与 `pgvector` 扩展（使用本机安装的二进制，不要求 Docker）

当前阶段只在本机进程和独立 PostgreSQL 数据库中运行，不使用 Docker 或 SQLite。知识库模块要求开发库与测试库均已安装并启用 `pgvector` 1.0。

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

`pgvector` 扩展需要由拥有扩展安装权限的管理员在两个数据库中分别启用一次：

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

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

脚本会启动并监控三个进程：FastAPI 后端、独立知识库 Worker、Vite 前端。启动日志和进程记录位于 `.local/logs/` 与 `.local/run/`。脚本会拒绝重复启动，也不会结束占用目标端口的其他程序。停止：

```powershell
.\scripts\stop-local.ps1
```

需要测试数据库时可显式使用：

```powershell
.\scripts\start-local.ps1 -UseTestDatabase -Migrate
```

`-Migrate` 是显式迁移选项；启动脚本不会重置数据或创建账号。

浏览器端到端测试或本地离线演示可显式使用确定性假 Embedding，不消耗真实接口额度：

```powershell
.\scripts\start-local.ps1 -UseTestDatabase -UseFakeEmbedding -Migrate
```

Worker 也可以单独启动：

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m app.worker
```

## 课程知识库与 Embedding

管理员登录后可进入 `/admin/knowledge-base` 上传 PDF、DOCX、Markdown 或 TXT 课程资料，单个文件最大 20 MiB。记录上传后立即返回 `202`，独立 Worker 负责读取原件、校验 SHA-256、解析文本、按章节切分、隔离疑似提示词注入片段、调用 Embedding 并原子写入向量。管理员页面可按标题、课程、章节和状态筛选资料，查看片段与隔离原因，重新处理或停用资料，并在检索测试台验证 pgvector 证据召回。

Embedding 配置位于 `.env.example`，真实值只写入被 Git 忽略的 `.local/env.local`：

- `EMBEDDING_PROVIDER`：`volcengine_multimodal` 或 `deterministic_fake`
- `EMBEDDING_API_BASE`：`https://ark.cn-beijing.volces.com/api/v3`
- `EMBEDDING_API_KEY`：真实密钥，不得提交到版本库
- `EMBEDDING_MODEL`：`doubao-embedding-vision-251215`
- `EMBEDDING_DIMENSION`：固定为 `1024`
- `EMBEDDING_MAX_CONCURRENCY`：1 到 3，默认 3

使用真实密钥时，可以用单独脚本做一次最小连通检查。脚本只输出模型、维度、Token 用量与耗时，不输出密钥和向量：

```powershell
.\scripts\check-embedding.ps1
```

自动化测试和 Playwright E2E 始终使用确定性假 Embedding；只有显式运行真实开发环境或连通检查脚本时才访问火山方舟。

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

管理员登录后可从顶栏进入 `/admin/knowledge`，维护课程、章节、考点和前置关系。考点认知层次固定为“记忆、理解、应用、分析”四层，每个考点选择其中一至两层。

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
- `POST /api/v1/admin/knowledge-base/documents` 上传课程资料
- `GET /api/v1/admin/knowledge-base/documents` 分页查询资料
- `GET /api/v1/admin/knowledge-base/documents/{资料ID}` 查看资料与最近任务
- `POST /api/v1/admin/knowledge-base/documents/{资料ID}/reprocess` 重新处理
- `PATCH /api/v1/admin/knowledge-base/documents/{资料ID}` 修改归属、标题或停用状态
- `GET /api/v1/admin/knowledge-base/documents/{资料ID}/chunks` 分页查看片段
- `POST /api/v1/admin/knowledge-base/retrieve-test` 基于 pgvector 的检索测试
- `GET /healthz`
- `GET /readyz`

访问令牌有效 30 分钟，只保存在前端内存。刷新令牌有效 7 天，仅通过路径为 `/api/v1/auth` 的 HttpOnly Cookie 发送并在每次刷新时轮换。
