# 个性化练习册系统

本仓库正在实现“基于大语言模型的个性化练习册系统”。当前可运行范围包括学生与管理员账号认证、课程知识体系维护、课程资料解析与 pgvector 检索、基于 DeepSeek Flash 的七种题型（五客观题 + 简答题/代码编写题 AI 参考评分）混合生成任务、练习作答与分层掌握度、七题型错题复习与变式、双阈值前序归因、薄弱点推荐与一键生成专项练习，不调用模型的自动组卷（含手动增删题目、调整题序与缺口一键补题回填）、预置练习册与 Word/PDF/Markdown 双卷导出、错题本勾选导出错题集（Word/PDF/Markdown，每次导出由用户选择格式并默认 PDF），学习助手（10 个白名单工具、SSE 事件流与确认卡）、按用户配置的模型设置、题内三级提示与追问、题目反馈与复核闭环、按课程查看题库结构分布与反馈治理热点的题库质量统计页、账号菜单、个人设置（含参考评分题计入掌握度开关、智能出题默认题型配比、错题到期提醒）、学习偏好、通知提醒、JSON 数据导出与 30 天注销冷静期等用户设置与个人数据能力，学情看板（练习天数、累计作答与正确率、近 7/30 天正确率趋势、错题消化率、难度标定偏差内部观测、今日已练与连续打卡、错题/推荐入口），以及按意图组织的首页（今日任务卡单主按钮按“进行中练习→今日到期复习→薄弱点推荐→智能出题”路由、单条通知横幅、近 7 天真实趋势卡、学生侧栏学习/记录/工具三组、模型设置入口并入个人设置）。

## 本地前置条件

- Python 3.11 或更高版本
- Node.js 20.19+ 或 22.12+
- PostgreSQL 与 `pgvector` 扩展（使用本机安装的二进制，不要求 Docker）

当前阶段只在本机进程和独立 PostgreSQL 数据库中运行，不使用 Docker 或 SQLite。知识库模块要求开发库与测试库均已安装并启用 `pgvector` 1.0。

## 前端视觉基线

所有前端页面以 `前端概念稿/` 下 19 张设计稿为信息结构与布局参考、`docs/UI视觉规范.md` 为唯一视觉约束（`prototype/` 仅作历史参考）。当前视觉为“纸感学习工作台”：暖灰纸色画布 `#f4f2ed`、纸白面板 `#fffdf8`、深墨文字 `#172033`、单一钴蓝主操作 `#2457d6` 与低饱和状态色；常规卡片仅用 1px 暖灰边框、不使用悬浮阴影与蓝紫粉渐变。样式令牌在 `frontend/src/styles/base.css` 与 `redesign/tokens.css`，覆盖层由 `frontend/src/styles/redesign.css` 按 `legacy / tokens / shell / components / pages / responsive` 六个文件顺序引入（晚于 `base.css`）。掌握度全站统一三档语义色（<40% 琥珀、40%–59% 钴蓝、≥60% 青绿），题干统一由 `QuestionStem` 渲染（列表预览单行截断，详情与作答显示代码块）。不得自行引入另一套视觉主题，概念稿中的演示数据不得写入真实页面。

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

脚本会启动并监控三个进程：FastAPI 后端、独立 Worker（资料处理、题目生成、导出三条循环）、Vite 前端。启动日志和进程记录位于 `.local/logs/` 与 `.local/run/`。脚本会拒绝重复启动，也不会结束占用目标端口的其他程序。停止：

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

## 题目生成与 DeepSeek Flash

当前生成阶段支持七种题型：单选、多选、判断、填空、代码填空（客观题）与简答题、代码编写题（AI 参考评分题）：单题型 0 到 20 题、总量 5 到 20 题（未配置题型或不在偏好中时前端默认单选 15 题，个人设置中的默认题型配比会预填各题型初始数量）。创建任务会在同一事务中创建 `preparing` 练习会话、生成任务和幂等记录，提交后由独立 Worker 执行。全部质量闸门通过后，题目以 `auto_passed + private` 写入私有题库；失败、取消、超时和重启均不会留下半道题或错误练习状态。

LLM 配置只允许以下两种适配器：

- `LLM_PROVIDER=deepseek_flash`：真实 DeepSeek Flash，本系统请求的模型固定为 `deepseek-flash`
- `LLM_PROVIDER=deterministic_fake`：仅用于自动化测试和离线流程验证；生产环境拒绝启动

`.local/env.local` 中的真实配置项如下，密钥不得写入仓库、文档、日志或提交：

```dotenv
LLM_PROVIDER=deepseek_flash
LLM_API_BASE=https://api.deepseek.com
LLM_API_KEY=在本机填写真实密钥
LLM_MODEL=deepseek-flash
```

可调整项位于 `.env.example`，包括单次请求、单题和整任务超时，心跳超时，单进程并发与全局任务并发，瞬时错误重试次数，检索 Top-K、去重与评分阈值，以及 `LLM_INPUT_PRICE_YUAN_PER_MILLION`、`LLM_OUTPUT_PRICE_YUAN_PER_MILLION` 费用估算单价。单价默认值为 `0`，只表示尚未配置价格，不代表模型免费；`model_usages` 始终保存真实 Token 与缓存 Token，配置正式单价后新调用会累计估算费用。

真实联调时先在本地执行迁移，再通过启动脚本启动 API、Worker 和前端：

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m alembic upgrade head
Set-Location ..
.\scripts\start-local.ps1
```

登录后以 `POST /api/v1/generation-tasks` 创建任务，请求头必须提供 16 到 64 位的 `Idempotency-Key`。响应返回 `task_id` 和 `exercise_id`，随后用 `GET /api/v1/generation-tasks/{task_id}` 查询进度与结果。相同用户、幂等键和规范化请求在 24 小时内返回原资源；相同键携带不同请求返回 `409 IDEMPOTENCY_KEY_CONFLICT`；同一用户对同一排序考点集合已有 `preparing/ongoing` 练习时返回 `409 GENERATION_ACTIVE_SCOPE_EXISTS`。

`DELETE /api/v1/generation-tasks/{task_id}` 取消任务。待处理任务直接转 `cancelled`；运行中任务允许当前模型请求自然结束后记录真实用量，但不再落库候选题目。其他用户查询或取消任务统一返回 `404`。终态响应不包含 Prompt、完整模型原始响应、密钥或内部 Worker 详情。

`app.worker` 已并行运行资料处理、题目生成与练习册导出三个循环，可使用 `python -m app.worker` 单独启动。真实模型验证必须至少完成一次真实任务并核对题目、用量与日志；未配置真实密钥时不得把确定性假适配器的结果表述为真实模型联通。

## 实时生成体验

登录后从侧栏进入 `/generate`，选择课程、章节中的考点、七种题型的数量配比和难度即可创建练习（个人设置中的默认题型配比与默认难度会预填初始值，手动修改题量后不再被偏好覆盖）。页面创建成功后把 `task_id` 写入地址栏查询参数，刷新页面会自动恢复任务；学生与管理员都可以使用该入口。生成完成后可进入 `/exercises/{id}` 作答并提交（客观题规则判分、参考评分题异步 AI 参考评分，见后文章节），生成页本身只展示题干、选项/参考要点和必要元数据，不展示标准答案与解析，登录用户只能读取自己的练习。

`GET /api/v1/generation-tasks/{任务ID}/stream` 是所有者鉴权的数据库驱动 SSE 接口，不依赖进程内事件总线或新增事件表。接口每秒用独立短会话读取任务快照，推送以下四类事件：

- `stage_changed`：当前生成阶段、目标数、成功数和失败数；
- `first_question_ready`：第一题通过全部质量闸门并可供本人查看；
- `question_ready`：后续题目原子落库；
- `task_finished`：成功、部分成功、失败或取消终态。

事件是幂等快照，不承诺严格只投递一次。前端使用带内存访问令牌的 `fetch` 流读取而非原生 `EventSource`，按题目 ID 去重；连接失败后最多重连 5 次，间隔依次为 1、2、4、8、8 秒，仍失败则每 2 秒调用任务查询接口校准。服务端每 15 秒发送 SSE 注释心跳，终态后关闭连接；刷新或重新连接时从数据库快照恢复已有题目与最终状态。

`GET /api/v1/exercises/{练习ID}` 只返回当前用户的不可变练习快照，按题号升序提供题干、选项、难度、认知层次、主考点和 AI 生成说明。该接口明确不返回答案、解析、错因提示、质量分、来源模型、向量或 Prompt。任务取消后当前模型请求可以自然结束，但不会新增题目；零题任务保留 `abandoned` 状态且不显示伪题目。

Playwright 和离线演示可显式使用确定性假 LLM 与假 Embedding，禁止触发真实模型账单：

```powershell
.\scripts\start-local.ps1 -UseTestDatabase -UseFakeEmbedding -UseFakeLlm -Migrate
```

`-UseFakeLlm` 会在读取 `.local/env.local` 后把当前进程的 `LLM_PROVIDER` 设为 `deterministic_fake`；不传该开关时保持本地配置。真实生成仍只允许 `deepseek-flash`，不能用假适配器的页面通过结果代替真实联通验证。

## 题目公共化审核与复核

管理员登录后从侧栏进入 `/admin/review`，在严格分离的“待公共化”和“复核池”两个工作区中治理题目。待公共化队列只包含 `auto_passed + private` 题，默认按质量分降序；复核池包含全部 `suspended` 题以及存在待处理反馈的非 `discarded` 题（按题目去重），并显示恢复后的真实归属。

管理员可执行：

- 待公共化：直接公共化、修改后公共化、驳回；
- 公共或待公共化题：主动停用，保存原状态与原可见域后进入复核池；
- 复核池：恢复原态、修改后恢复原态、废弃；
- 待公共化批量处理：批量公共化或驳回，逐题返回成功、冲突与不可用回执；
- 键盘审核流：`J/K` 翻题、`A` 通过或恢复、`X` 驳回或废弃、`E` 编辑，输入框与弹窗聚焦时不会触发。

所有审核写操作使用 `questions.version` 乐观锁与数据库行锁。陈旧版本返回 `409 REVIEW_CONFLICT`；私有停用题只能恢复到 `auto_passed + private`，公共停用题只能恢复到 `active + public`，不合法前态返回 `409 QUESTION_STATE_INVALID`。每次成功状态变化都在同一事务写入 `audit_logs`，批量冲突和不可用不会写入伪造审计。

编辑采用明确内容白名单，只能修改题干、选项、答案、解析、错因提示、难度、认知层次和自评难度，并重新执行题目领域校验；不能借补丁修改归属、状态、版本、评分或来源。编辑更新规范化题干哈希并清除旧向量，精确去重立即生效，后续索引维护能力负责补算语义向量。审核修改不会改变 `exercise_items.snapshot`，历史练习继续展示原快照。

本阶段管理接口：

- `GET /api/v1/admin/review-queue` 查询待公共化或复核池；
- `POST /api/v1/admin/review/{题目ID}/resolve` 单题审核或复核；
- `POST /api/v1/admin/review/resolve` 批量公共化或驳回；
- `POST /api/v1/admin/questions/{题目ID}/suspend` 管理员主动停用。

本模块不提供学生公共题库浏览页面，也不包含手动重判与掌握度重算；学生反馈的自动停用与复核处理见后文“题目反馈与复核闭环”。共享/私有候选可见域由后端持久化测试验证。

## 练习作答与客观判分

迁移 `0006_exercise_attempts` 新增 `answer_drafts` 与 `answer_records`。学生从生成完成题目卡进入 `/exercises/{id}`，支持自动保存草稿、刷新恢复、疑难题标记、上下题、空答确认、整卷提交和放弃。`/history` 展示本人练习记录，已提交练习进入 `/exercises/{id}/result` 查看答案、解析与耗时。

练习默认使用**练习模式**：客观题可逐题“提交本题”立即判定（判定与整卷提交共用同一套落库：作答记录、错题本、掌握度与归因；单题判定幂等，判定后该题锁定并就地展示对错与可展开解析，存在判定记录后整卷不可放弃），作答页顶部可随时切换**考试模式**（仅整卷提交），模式持久化在 `exercises.mode`（迁移 `0020_exercise_mode`）。整卷提交会跳过已判定题并只补判剩余题，不重复计分；主观题不参与单题判定。提交未答确认与放弃练习均使用站内确认弹窗（未答弹窗列出题号），错题本移出与生成任务取消同步替换。主观题在作答页、结果页与错题复习结果统一说明“0—5 分、≥3 分达标、不执行代码、按折算权重计入掌握度”。

作答页提供**专注模式**：标题行右侧“进入专注”后，顶部压缩为 60px 任务栏（返回练习记录、练习名称、当前题号与进度、用时、模式切换、退出专注），桌面端全局侧栏折叠为 64px 图标栏（悬停显示导航名称），右侧“答题卡 / 提示 / 反馈”改为页签切换，上一题 / 下一题 / 提交本题 / 提交整卷固定在底部吸底操作区，桌面端整屏不产生整页纵向滚动。

服务端从五种客观题注册处理器判分：单选/判断精确匹配，多选默认全对，填空归一化全半角、大小写和空白，代码填空折叠无意义空白但不执行代码。简答题与代码编写题不走规则判分，提交后由独立的 AI 参考评分异步评分（见“简答题与代码编写题（AI 参考评分）”章节），空作答记未作答。判分分母始终来自实际 `exercise_items`，提交通过 `Idempotency-Key` 与行锁保证幂等和锁卷。判分模块本身不包含 AI 评分，后续学习数据分别由掌握度与错题复习模块写入。

## 分层掌握度

迁移 `0007_mastery` 建立 `masteries` 与 `mastery_history`。每道正式作答按题目在 `question_kp` 中关联的全部知识点和 Bloom 层次分别更新 BKT 掌握度，主考点标记只表达题目语义，不缩小更新范围。答案记录、全部关联知识点掌握度、历史与练习终态同事务提交，幂等重放不会重复写历史。

参数默认初值 0.30、学习增益 0.15、失误率 0.10、按题型猜测率、三档难度权重和最近五条 0.85 衰减滑窗；值限制在 0.05–0.95。80% 表示层次饱和、60% 以下进入推荐候选、40% 以下进入归因候选。学生可在 `/mastery` 查看课程各考点的四层掌握度与历史，结果页展示本次作答产生的所有知识点变化。掌握度接口与历史统一保留三位小数；前序归因与薄弱点推荐在此基础上计算并消费。

`/mastery` 顶部新增“学情看板”，由只读接口 `GET /api/v1/mastery/report?days=7|30&subject_id=...` 实时聚合本人作答与错题（不落库、不调用模型、无新迁移）：练习天数、累计作答与累计正确率；近 7 或 30 天窗口的作答量与正确率、逐日正确率趋势（原生 SVG 折线，只连接有作答日期、不补零）；错题消化率（`已掌握 ÷（待复习 + 已掌握）`，手动移除不计入分母、单独展示数量）；按作答时快照的自评难度分档对比目标正确率 0.85/0.65/0.45 的难度标定偏差（作答加权平均绝对偏差，内部观测，不参与对外验收）。课程下拉移至看板标题行并同时过滤下方考点卡片，看板和趋势切换互不阻塞，看板提供错题本与薄弱点推荐入口。累计类指标为全部历史，`days` 只影响窗口指标与趋势。`summary` 另含 `today_answered`（今天有效作答条数）与 `streak_days`（截止今天的连续打卡天数：今天未作答从昨天起算、每个北京自然日至少 1 条有效作答、断档即停、不封顶，与累计统计同一过滤与课程范围）；首页任务卡与近 7 天趋势复用这份报告（`days=7`）的真实数据，不再使用前端现算或硬编码柱高。

## 错题本与间隔复习

迁移 `0008_wrong_review` 建立错题与复习计划，迁移 `0009_review_attempts` 取消“同一错题每一间隔轮次只能有一条计划”的错误唯一约束，保留“每道错题最多一条待办”的部分唯一索引。重复正式答错、复习答错后重新进入第 1 天时都会保留历史尝试并生成新计划，不再触发唯一键冲突。

正式练习答错后，系统在提交事务内累加错误次数、保存最近作答与题目快照并安排第 1 天复习；普通练习答对不会自动移出错题本。复习作答是 `answer_records(is_review=true)` 的正式记录，会更新该题关联的全部知识点掌握度。默认间隔为 1、3、7、15 天，连续两次复习答对即标记为已掌握；复习答错回到第 1 天。手动移除只改变错题状态并取消待办，不修改掌握度，之后再次答错会重新激活。

错题列表支持状态、考点、错因、北京时间日期范围、题干搜索、收藏与分页筛选，并提供错因修改、收藏、移除和最近作答；列表项同时返回该错题最近一次作答所属练习 `exercise_id`，错题卡片可挂载题内提示与追问（沿用该练习额度），今日复习在提交本题后才挂载完整讲解与追问。题目停用或废弃时保留错题快照、取消待办并在错题本中置灰；恢复题目时为仍为待复习的错题重建一条待办。今日复习接口不返回标准答案，完成接口要求 `Idempotency-Key`，同一用户同一键并发请求只写入一次答案、掌握度与计划。`/wrong` 页面支持单选、多选、判断、填空与代码填空，提交后保留题卡并展示对错、标准答案、解析、全部知识点掌握度变化与下一轮日期。

错题复习模块不包含错因自动推断、变式题生成和 AI 讲解。

## 错因驱动变式重练

迁移 `0010_variant_parent` 为 `questions` 增加可空 `parent_question_id`，用于追溯变式题所来自的原题；普通生成题、人工题和导入题保持 NULL。迁移降级只删除该索引和外键字段，不修改题目正文、练习、作答或掌握度。

`POST /api/v1/wrong-questions/{错题ID}/variants` 用于从本人错题创建异步变式任务，要求提供 `Idempotency-Key`。请求可包含 `error_cause` 和 `count`：普通错因默认 3 道，“方法未掌握”默认 2 道，显式数量允许 1—3 道。没有已保存错因时必须由学生主动选择；任务、错因回写、练习和幂等记录在同一事务提交。任务类型为 `variant`，与普通生成共享 `generation` 任务组，因此同一用户任一时刻只能有一个进行中的生成或变式任务。

变式支持全部七种题型（单选、多选、判断、填空、代码填空、简答、代码编写；`variant.v2`），输出题型、主考点与 Bloom 层次必须与原题一致，难度不得高于原题。四类策略分别采用更换情境、增强限定与干扰、替换数据并重算、拆解引导子题；方法错因的子步骤先降低难度再回到原题难度。变式复用原生成 Worker、RAG、精确去重、语义去重、自检、评分卡和用量记录，同批题目逐题生成以便后题去重时看到前题。

通过校验的变式题状态为 `auto_passed`、可见域为 `private`，只供生成者本人作答并进入公共化审核队列。创建成功后前端跳转现有 `/generate?task={任务ID}` 进度页，历史来源显示“错题变式”。生成接口、进度流和取消继续复用现有生成任务接口。

错因表现标签回答“怎样错的”；前序归因回答“薄弱点在当前考点还是前驱考点”，详见下一节。

## 错因诊断与前序归因

诊断直接写入现有 `answer_records.attribution` JSONB，不新增表或迁移。正式练习提交和复习完成的掌握度更新后，在同一事务内按题目主考点与 Bloom 层计算并冻结证据链。

系统严格区分两个阈值：

- `0.60` 是干预阈值：掌握度达到 0.60 返回 `not_triggered`，低于 0.60 才需要干预。
- `0.40` 是归因阈值：掌握度在 `[0.40, 0.60)` 时直接判定当前考点薄弱，不比较前驱；低于 0.40 时才检查知识图谱中的直接前驱。
- 当前低于 0.40 且存在掌握度更低、也低于 0.40 的直接前驱时，判定 `prerequisite_weak` 并选择最低前驱；否则判定 `self_weak`。没有前驱时当前考点薄弱，不误判为证据不足。
- 当前缺少掌握度或无法构成关键证据时返回 `insufficient_data`。

前驱缺少同层掌握度时，按该考点全部允许 Bloom 层汇总，缺失层使用初值 0.30，并在证据中标记 `mastery_degraded=true`。证据包含当前/前驱考点、Bloom 层、掌握度、最近 5 次正式作答正确率、关系强度与两个阈值。诊断是确定性规则，不调用模型，不修改掌握度、错题状态、复习计划或变式目标。

错题列表直接返回最近错误作答的诊断，不产生逐题 N+1 查询；练习结果和复习完成响应也携带本次诊断。今日复习提交前不返回诊断。历史错题没有归因时可调用 `POST /api/v1/wrong-questions/{错题ID}/diagnose` 立即重算，只允许所有者访问。

`/wrong` 错题卡、练习结果页和今日复习结果区统一展示结论、中文原因、双阈值说明和可展开证据；Top 3 薄弱点推荐在 `/recommendations` 消费已保存的归因结果。

## 薄弱点推荐与一键生成

`/recommendations` 按当前学生的启用课程考点实时计算 Top 3 薄弱点，不落库、不调用模型，也不修改掌握度、归因、错题或复习计划。目标层次取 Bloom 顺序中第一个未饱和（掌握度低于 0.80）的允许层次；汇总掌握度为允许层次均值，缺失按初值 0.30 计。候选条件为汇总掌握度低于 0.60，或近 14 天正确率存在且低于 0.70；排序按 `0.6 × (1 - overall) + 0.3 × recent_error_rate + 0.1 × min(days_since_last_practice, 30) / 30` 降序，再按课程、章节、考点顺序与考点 ID 稳定排序。没有近 14 天作答时错误率按 0、未作答天数按 30 计。

每个推荐考点展示三条路径并标出一条推荐路径：`prerequisite`（补前驱）在目标层次最近一条归因结论为 `prerequisite_weak` 且前驱仍为同课程启用考点时适用，直接展示归因保存的中文理由；`current`（攻当前）在目标层次或汇总掌握度低于 0.60 时适用；`consolidate`（巩固）在目标层次不低于 0.60 但近 14 天正确率低于 70% 时适用。推荐优先级依次为补前驱、攻当前、巩固；不适用路径仍返回并说明原因，前驱不适用时生成范围为 `null`。`0.60` 只用于推荐干预判断，`0.40` 仅在已保存归因中由归因模块使用，推荐模块不重新用 `0.40` 判定。

- `GET /api/v1/recommendations`：登录即可读取，可选 `subject_id` 限定单门启用课程；返回 `generated_at` 与 `items`，无候选时为空数组。
- `POST /api/v1/recommendations/{考点ID}/start`：请求体仅允许 `{"path": "prerequisite" | "current" | "consolidate"}`，必须提供 16 到 64 位的 `Idempotency-Key`，成功返回 `202` 并沿用 `GenerationTaskCreatedResponse`。按统一生成口径创建 10 题专项练习，默认配比为单选 4、多选 2、判断 2、填空 1、代码填空 1；练习来源为 `recommendation`、总题量 10，生成任务 `task_type=generate`、`task_group=generation`，参数追加 `recommendation_context`（目标考点、路径与生成考点）。补前驱生成归因指向的前驱考点（目标层次不在其允许层次时取最早允许层次），其余路径生成当前考点目标层次；难度交给自动口径。
- 幂等操作名为 `recommendation.create`，有效期 24 小时；请求哈希覆盖考点、路径、题量 10、模型与来源，不包含服务端解析出的生成范围。幂等重放直接返回首次任务，不重新校验路径当前是否适用；相同键不同请求返回 `409 IDEMPOTENCY_KEY_CONFLICT`。创建事务先取用户级咨询锁，再在任务组与同范围未完成练习限制下写入练习、任务、幂等记录与审计日志；与普通生成、变式共享 `generation` 任务组和冲突校验。
- 错误返回：考点不存在、已停用或所属课程停用统一 `404 KNOWLEDGE_POINT_NOT_FOUND`；路径在当前数据下不适用返回 `409 RECOMMENDATION_PATH_UNAVAILABLE`；任务组或同范围练习冲突返回 `409 GENERATION_ACTIVE_SCOPE_EXISTS`。缺省或非法幂等键返回 `400 IDEMPOTENCY_KEY_REQUIRED` / `IDEMPOTENCY_KEY_INVALID`。
- 页面：加载中、失败（可重试）与空列表均有明确状态；Top 3 卡片展示目标层次、层次与汇总掌握度、近 14 天正确率及样本数、推荐路径与理由；三条路径纵向展示并禁用不适用路径。点击“生成 10 道专项练习”时按“考点 + 路径”保存并复用幂等键（同组合失败重试沿用原键，切换路径生成新键），成功后跳转 `/generate?task={任务ID}` 复用现有进度流；`/history` 来源显示“薄弱点推荐”。

本模块不新增数据库迁移；`exercises.source` 已支持 `recommendation`，任务默认整任务超时由 90 秒调整为 180 秒以覆盖 10 题混合生成的真实模型耗时。

## 自动组卷

学生从侧栏“自动组卷”或首页“设置组卷条件”进入 `/workbook/new`，在启用的课程、章节与考点范围内选择组卷策略和总题量（5–30 题，默认 15），先预览再确认创建；确认后直接进入现有作答页。整个模块只读取题库与学习数据，不调用模型，恒为离线模式。

- 范围：`全课程` 使用该课程全部启用考点；`按章节` 使用所选启用章节下的全部启用考点；`按考点` 使用所选启用考点。范围 ID 会去重并按课程、章节、考点规范顺序回显；章节与考点范围列表各自最多 200 项。
- 策略：`mastery_driven` 按 `(1 - 汇总掌握度)^1.5 × (1 + 0.5 × 近 30 天错误率)` 分配配额，弱考点（汇总掌握度低于 0.60）基础难度配比提高 10 个百分点，并结合目标层次（第一个低于 0.80 的允许层次）与前驱补强；`difficulty_gradient` 等权分配并固定基础 50%、提高 35%、综合 15%；`random` 等权分配并使用写入 `params_snapshot.selection_seed` 的显式种子确定性洗牌，不约束难度与层次；种子由用户与请求条件派生，同一用户同条件重复预览结果一致。
- 考点配额使用带上限的最大余数法，单考点上限为 `max(floor(总题量 × 0.40), ceil(总题量 ÷ 考点数))`；难度与层次不足时在考点内补齐，全部考点填完后按考点顺序从剩余候选溢出补题。
- 候选池：共享题 `active + public` 与本人私有题 `auto_passed + private`，支持七种题型、唯一主考点且主考点/章节/课程均启用；本人已公共化题只按共享题计。预览排除本人近 30 天已答题并计入 `pool.excluded_recent`；确认接口不因近 30 天已答而拒绝已预览题目。
- 前驱补强仅在 `mastery_driven` 生效：若考点最近一条带归因作答结论为 `prerequisite_weak` 且 `suspect_kp_id` 指向同课程启用考点，该前驱考点权重乘 1.5，不在所选范围时也并入分配集合并标记 `in_scope=false`，题目按考点拓扑序排在后续考点之前。
- 卷内去重跳过同题 ID、同规范化题干哈希以及双向向量存在且余弦相似度 `>= 0.85` 的候选，并报告 `dedup_skipped`；题序按考点拓扑序、章节/考点顺序、难度、Bloom 层次与题目 ID 稳定排序。
- 候选不足时返回部分成卷与完整缺口报告（`shortfall`、`uncovered_kps`、难度目标与实际、`warnings`），页面提示“当前条件下暂无可组题目”或显示缺口警告并提供“前往智能出题”入口。
- 预览返回题目题干、选项、难度、层次、主考点与来源标签，不返回答案、解析与提示；确认时按当前数据重算同一报告结构，并将题目快照复制到 `exercise_items`，后续题目修改或停用不影响已创建练习。
- 手动调整（FR-09-01）：预览题目支持上移、下移、移除，以及从“添加题目”候选面板追加；每次操作以完整 `question_ids` 顺序调用只读选择预览重算报告与题序，失败保留原预览；仅可从当前分配考点（含前驱补强考点）加题，卷内至少保留 1 题、达到目标题量后禁用添加，条件变化回到自动预览，另提供“恢复自动组卷”。
- 缺口一键补题（FR-09-02）：进行中 `source=workbook` 练习且 `shortfall > 0` 时，可在作答页“题量缺口与补题”区一键补满当前剩余缺口（1—29 题）；补题复用 `generation_tasks`（`task_group='generation'`、`params.supplement_exercise_id` 标记）、统一 Worker 与质量闸门，按首次报告配额缺口降序轮转考点槽位、七种题型按固定顺序轮流、难度取报告最大缺口，逐题按 `seq=max+1` 追加并保持练习 `ongoing`；生成题仍为 `auto_passed + private` 且进入审核队列；作答页轮询进度、可取消补题；补题进行中提交/放弃返回 `409 EXERCISE_STATE_INVALID`、草稿仍可保存；不新增迁移。

接口：

- `POST /api/v1/exercises/preview`：登录后只读预览，不需要幂等键；不传 `question_ids` 为自动选题，传入 `question_ids`（1—30 项）为按所选顺序的手动选择校验预览并重算报告；成功 `200`，课程不存在或停用 `404 SUBJECT_NOT_FOUND`，范围非法 `422 PAPER_SCOPE_INVALID`，请求结构/策略/题量/空选择非法 `422 VALIDATION_ERROR`。
- `POST /api/v1/exercises/candidates`：手动加题候选列表，按分配考点、当前可见域过滤，排除已选、近 30 天已答与卷内重复（哈希/余弦 0.85）；支持 `knowledge_point_id`、`difficulty`、`type`、`keyword` 筛选与 `page`/`size` 分页，确定性排序且不返回答案解析。
- `POST /api/v1/exercises`：登录并携带 `Idempotency-Key`（16–64 位 `[A-Za-z0-9_-]`）确认创建，成功 `201`；操作名 `workbook.create`，有效期 24 小时，同键同请求重放首次响应，同键不同请求 `409 IDEMPOTENCY_KEY_CONFLICT`；所选题目不可用、超出当前范围或不在候选池 `409 PAPER_QUESTION_UNAVAILABLE`（`details.question_ids`）；所选题目重复、相似或超过目标题量 `422 PAPER_SELECTION_INVALID`；成功创建 `source=workbook`、`status=ongoing`、`offline_mode=true`、`kp_scope_hash=NULL` 的练习与逐题条目，不改掌握度、归因、错题与复习。
- `POST /api/v1/exercises/{练习ID}/supplement`：一键补题，携带 `Idempotency-Key`（操作 `exercise.supplement`、有效期 24 小时），成功 `202` 返回任务 ID、补题数、考点与题型计划；非本人练习 `404 EXERCISE_NOT_FOUND`；非 `workbook`/非 `ongoing`/快照缺有效报告或考点/目标考点停用 `409 SUPPLEMENT_UNAVAILABLE`；无缺口 `409 SUPPLEMENT_NOT_NEEDED`；同练习已有活动补题 `409 SUPPLEMENT_IN_PROGRESS`；已有其他活动生成任务 `409 GENERATION_ACTIVE_SCOPE_EXISTS`；进度复用 `GET /api/v1/generation-tasks/{任务ID}` 与取消接口，取消补题不放弃练习。
- `GET /api/v1/exercises/{练习ID}`：`source=workbook` 时返回 `workbook` 块（`target_count`、实时 `shortfall`、`active_supplement`、`last_supplement`），并将其用于作答页缺口展示与补题恢复。

本模块不新增迁移；不包含预览页“创建并补题”双入口、跨分配考点加题、补题针对考点覆盖缺口或难度偏差、预置卷补题与配置中心可调补题策略；预置练习册（FR-26）与题目卷/答案卷导出见后续章节。

## 预置练习册

迁移 `0011_preset_papers` 新增 `preset_papers`、`preset_paper_items`、`preset_paper_attempts` 三张表。管理员在 `/admin/preset-papers` 管理四类预置卷（考点专项、章节综合、题型专练、期末模拟），在 `/admin/preset-papers/new` 与 `/admin/preset-papers/:id` 编排配置与题目；学生从导航“预置练习册”或首页“进入预置书架”进入 `/preset-papers` 书架，在 `/preset-papers/:id` 查看范围、题目预览与开练。整个模块不调用模型，恒为离线模式。

- 卷种与范围：考点专项选 1 个启用考点；章节综合选 1 个启用章节，范围取章节下全部启用考点；题型专练选 1 个受支持题型（七种题型均可），范围为课程全部启用考点；期末模拟不指定范围且难度配比固定为基础 50%、提高 35%、综合 15%。题量 5—30（默认 15/20/15/30），预估时长 1—600 分钟（默认题量×2），排序 0—9999；难度配比三项 0—100 整数且合计 100，可配置。
- 校验与上架：保存草稿后系统校验题量、考点覆盖（考点专项 ≥80% 命中所选考点、章节综合覆盖章节全部启用考点、题型专练全部为所选题型、模拟卷无额外覆盖约束）、难度配比偏差（每项 ≤0.10）、卷内去重（相同题目、相同规范化题干哈希、向量余弦 ≥0.85）、题目可用性（存在、未删除、同课程、七种题型、启用共享、版本一致、题型一致、存在主考点）与范围有效性。发布、下架、复制改卷均带 `expected_version` 校验并写审计；发布前必须通过校验且修复后仍通过，否则 `422 PRESET_PAPER_INVALID`（`details.issues`），通过后版本递增。已上架卷不可编辑；删除已上架或已有 attempt 的卷返回 `409 PRESET_PAPER_IN_USE`。复制支持在草稿、下架、待维护、已上架卷上发起，默认标题追加“（副本）”且截断至 128 字，生成新的草稿卷（版本 1、排序 0）。
- 有效性修复与待维护：学生打开详情、开练、管理员校验或发布时，对不可用题目按原题主考点与难度从同课程启用共享题目（七种题型）中选取替换题，排除当前卷全部题目与重复/相似题；有替换时更新条目版本与 `add_way='replaced'`，无可用替换或范围失效时已上架卷自动转 `maintenance`（待维护）并下架。修复、下架与审计在事务内提交，提交后再向学生返回 `409 PRESET_PAPER_UNAVAILABLE` 或向管理员返回校验报告；修复后的详情/开练响应携带 `replaced_count`，详情页提示“本卷已更新 N 道题。”。
- 混合追加薄弱题：开练请求体 `append_weak_count` 为 0—10 整数（默认 5）。追加数大于 0 时复用掌握度组卷引擎，从课程/章节/考点范围内按掌握度权重选个人薄弱题，排除预置题、近 30 天已答题与重复/相似题，题型专练仅追加同题型；预置题在前、追加题在后，追加题快照标 `paper_source='personal_weak'`，`mode='hybrid'`；追加数为 0 时 `mode='preset'`。候选不足时按实际追加数落库并返回 `appended_count`，开练成功不调用模型。
- 幂等与快照：`POST /api/v1/preset-papers/{ID}/start` 必须携带 16—64 位 `Idempotency-Key`，操作名 `preset_paper.start`，有效期 24 小时；请求哈希覆盖卷 ID 与追加数；同键同请求重放首次响应，同键不同请求 `409 IDEMPOTENCY_KEY_CONFLICT`，过期同键覆盖。开练创建 `source='preset_paper'`、`offline_mode=true`、`kp_scope_hash=NULL` 的练习与逐题不可变快照；前置题与追加题在作答页显示“预置题”“个人薄弱题”来源标签。
- 提交回写与书架进度：提交练习时同事务回写对应 attempt 的 `correct_count`、`correct_rate`（`ROUND_HALF_UP` 四舍五入到三位小数）、`duration_ms` 与 `finished_at`；放弃不回写。书架与详情按当前学生聚合 `attempt_count`、`completed`、`latest_attempt`、`latest_score`、`active_exercise_id`；进度文案依次显示“进行中”“已完成 · 最近成绩 c/n（rate%）”“已放弃”“尚未练习”。历史页来源显示“预置练习册”。

接口：

- `GET /api/v1/preset-papers`：学生书架分页，可按课程、卷种、难度、标题/简介搜索筛选，仅返回启用课程且已上架的卷。
- `GET /api/v1/preset-papers/{预置卷ID}`：学生详情与题目预览（不含答案与解析），可能触发有效性修复并返回 `replaced_count`。
- `POST /api/v1/preset-papers/{预置卷ID}/start`：幂等开练，成功 `201` 返回 `exercise_id`、`source`、`mode`、`item_count`、`append_requested`、`appended_count`、`replaced_count`、`offline_mode`。
- `GET /api/v1/admin/preset-papers`、`POST /api/v1/admin/preset-papers`、`GET/PUT/DELETE /api/v1/admin/preset-papers/{预置卷ID}`：管理端列表、创建草稿、详情、更新与删除。
- `POST /api/v1/admin/preset-papers/{预置卷ID}/copy`、`/publish`、`/offline`、`/validate`：复制改卷、上架、下架与校验并修复。
- `GET /api/v1/admin/questions`：编排页候选题查询，支持课程、考点、题型、难度、题干搜索与分页，仅返回启用共享题目（七种题型）。

本模块不包含 AI 补齐缺口与缺口回写、手动调整自动组卷、配置中心接入及预置卷内直接编辑题目内容；不调用模型。练习册与错题导出见下一节。

## 练习册与错题集导出（Word / PDF / Markdown）

迁移 `0012_workbook_exports` 新增 `workbooks` 与 `workbook_files` 两表，复用 `generation_tasks` 的 `task_type='export'`、`task_group='export'`；迁移 `0019_markdown_wrong_export` 放宽导出约束（新增来源 `wrong_questions`、卷别 `wrong`、格式 `markdown`，`workbooks.subject_id`/`source_id` 允许为空以容纳跨课程错题集）。练习册导出由同一份不可变快照生成题目卷、答案卷，题号严格对应；题目卷不出现答案、解析、考点，答案卷逐题包含答案、解析、全部关联考点（主考点在前）。错题导出按用户勾选的错题生成单卷「错题集」，按最近答错时间倒序编号，每题包含题干、选项、答案与解析、考点。导出链路不调用模型，后端新增 `jinja2` 依赖，无新增前端依赖。

- 题源：预置卷导出在行锁下执行既有有效性修复，修复后范围失效或已转待维护时提交修复再返回 `409 PRESET_PAPER_UNAVAILABLE`，不创建导出记录；已提交练习导出直接冻结 `exercise_items.snapshot`，不重新查询题库。准备中、作答中、已放弃练习返回 `409 WORKBOOK_SOURCE_INVALID`；非本人预置卷、练习、导出记录统一 404。错题导出冻结所选错题最近一次作答的 `exercise_items.snapshot`，所选错题不存在或不属于本人统一返回 `404 WRONG_QUESTION_NOT_FOUND`；单课程取课程名，跨课程 `subject_name` 为「多门课程」且 `subject_id` 为空；快照内容不合法返回 `409 WORKBOOK_SOURCE_INVALID`。
- 格式：请求 `formats` 为 `docx`、`pdf`、`markdown` 非空子集，默认仅 `pdf`；重复项去重并按 docx → pdf → markdown 顺序处理。练习册每次按所选格式各生成题目卷、答案卷（`docx`/`pdf`/`markdown`）；错题集每个所选格式生成一份 `kind=wrong` 文件，下载文件名格式为 `{题目卷|答案卷|错题集}_{课程名或"多门课程"}_{北京日期}_{导出ID前8位}.{docx|pdf|md}`。
- 异步：`POST /api/v1/preset-papers/{ID}/export`、`POST /api/v1/workbooks` 与 `POST /api/v1/wrong-questions/export`（请求体 `{"wrong_ids": [...], "formats": [...]}`，`wrong_ids` 去重后 1—200 个，可用 `removed`/`mastered` 状态与已下架题）需登录并携带 16—64 位 `Idempotency-Key`（操作 `workbook.export`，有效期 24 小时），返回 `202 {workbook_id, task_id}`。同键同请求重放原记录，同键不同请求 `409 IDEMPOTENCY_KEY_CONFLICT`，过期同键覆盖；同一用户同时最多一个活动导出任务，冲突 `409 EXPORT_ACTIVE_EXISTS`。导出 Worker 作为 `app.worker` 第三条并发循环运行，领取 `task_type='export'` 待处理任务，心跳、超时扫描仅作用于导出任务；生成任务查询、领取、取消、并发计数与队列位置均排除导出任务。
- 渲染校验：HTML 中间模板强制 `autoescape=True`；Markdown 由 `render_markdown(view)` 生成（HTML 实体与 Markdown 元字符转义、硬换行、动态长度围栏代码块，UTF-8）；Word 由 `python-docx` 生成，使用微软雅黑、代码填空题干 Consolas 灰底、题目块表格行 `cantSplit`、页脚 PAGE/NUMPAGES 域与 AI 提示；PDF 优先 WeasyPrint，Windows 本地回退无头 Edge/Chrome，可用 `EXPORT_BROWSER_PATH` 指定浏览器路径；每次渲染使用独立临时 profile，浏览器进程提前返回时在剩余超时预算内等待 PDF 落盘且大小稳定，单个浏览器失败自动尝试下一候选，临时目录清理容忍占用错误。产物先在内存中校验（Word/PDF 可打开、Markdown 为有效 UTF-8、标题/题号/AI 提示完整、题目卷无答案关键词、答案卷与错题集逐题含答案/解析/考点或参考要点/参考答案/参考代码、Word 等宽字体与防截断），全部通过后按 `exports/{user_id}/{workbook_id}/{kind}.{format}` 原子写入，单事务写 `workbook_files` 并置任务成功；失败清理已写键、任务置 `failed`、`error_code='EXPORT_FAILED'` 与固定中文提示，不产生可下载文件。
- 重试恢复：`POST /api/v1/workbooks/{ID}/retry` 仅允许本人失败任务，复用同一导出记录与任务并重置进度；重复或并发重试返回 `409 WORKBOOK_STATE_INVALID`，受用户级咨询锁与活动任务限制保护。心跳超时或 `timeout_at` 过期由导出 Worker 置失败“导出超时，请重试”，重试覆盖同键。
- 下载：`GET /api/v1/workbooks/{ID}/download?kind=question|answer|wrong&format=docx|pdf|markdown` 仅登录本人可访问，响应包含中文文件名 `Content-Disposition`（`filename*`）、`Cache-Control: private, no-store`、`X-Content-Type-Options: nosniff`（Markdown 为 `text/markdown; charset=utf-8`）；任务未完成 `409 EXPORT_NOT_READY`，失败 `409 EXPORT_FAILED`，文件不存在 `404 WORKBOOK_FILE_NOT_FOUND`。
- 页面：`/workbooks` 展示导出来源（预置卷/练习/错题）、标题、课程、题量、格式、状态、进度、替换提示、失败原因与文件下载，进行中每 1.5 秒轮询并在终态或卸载后停止，失败可重试；预置卷详情、练习结果页、练习历史页、错题本均提供 Word（.docx）/ PDF / Markdown（.md）格式勾选，**默认仅勾选 PDF**，不读取用户偏好，至少选一种；错题本卡片可逐题勾选、全选本页/取消全选本页、清空选择（跨分页保留，筛选/重置/切换标签页/移除错题/导出成功/404 失效时清空，单次上限 200 题），并显示“导出所选错题（N）”；AI 学习助手「组卷并导出」支持三种格式，未指定时默认 PDF。1366、375、320 三档视口无横向溢出。
- 接口：
  - `POST /api/v1/preset-papers/{预置卷ID}/export`：预置卷双卷导出别名；
  - `POST /api/v1/workbooks`：统一创建练习册导出（`source=preset_paper|exercise`、`source_id`、`formats`）；
  - `POST /api/v1/wrong-questions/export`：创建错题集导出（`wrong_ids`、`formats`，需 `Idempotency-Key`）；
  - `GET /api/v1/workbooks`、`GET /api/v1/workbooks/{导出ID}`：本人导出记录分页、详情，不返回 `snapshot`；
  - `GET /api/v1/workbooks/{导出ID}/download`：鉴权下载；
  - `POST /api/v1/workbooks/{导出ID}/retry`：失败重试。

本模块不包含 Anki TSV、HMAC 免登录短链、导出取消、文件自动过期清理、同参数 10 分钟复用、AI 补齐缺口与手动调整自动组卷。

## 学习助手与用户自定义模型

学习助手（FR-25，导航与页面统一名称）位于 `/assistant`，会话、消息与工具调用分别落库 `assistant_conversations`、`assistant_messages`、`tool_calls`，讲解缓存落库 `ai_response_cache`（迁移 `0014_assistant`）。助手只允许 10 个白名单工具：只读的 `search_questions`、`explain_question`、`query_learning_state`（`sections` 可选 `mastery/wrong/today/statistics/report`，新增近 7 天学习报告段）、`plan_learning`（薄弱点推荐 + 今日到期复习 + 掌握度 + 每日目标生成 3—7 天学习计划，纯函数不调模型）、`explain_knowledge_point`（按课程与考点结合知识库证据做知识点梳理，记录 explain 用量）、`list_preset_papers`（已上架预置练习册与练习进度）、`search_wrong_questions`（按课程、考点、错因、状态或关键词筛选本人错题摘要，不含标准答案），以及必须经过确认卡片的 `generate_exercise`、`build_workbook`、`generate_variants`。工具描述与参数使用严格 Schema（`extra=forbid`），参数校验失败最多回灌重试一次。助手页文案如实对应工具能力（“可以查学情、讲题目、梳理考点、制定学习计划、生成练习和组卷”），快捷提问含“制定一周学习计划”。

学习助手页面视觉：≥1025px 无外框整屏布局，历史栏与聊天区仅以一条竖线分隔；历史会话为轻量列表（标题 + 最近时间、状态圆点、悬停显示删除，超过 8 条出现搜索）；消息正文与输入区共用 760px 阅读列，输入区贴底且无附件时约 95px。

- 直接文本回复：模型在课程学习范围内可直接用文本回答（功能介绍、概念解释、学习建议等），不调用工具时不创建拒答卡；模型不可用、文本为空、未知工具、参数非法或绕过确认仍走确定性兜底与替代入口。
- Markdown 渲染：助手历史消息与流式回显由前端安全 Markdown 渲染（标题、列表、粗斜体、行内代码、代码块、引用、表格、白名单协议链接；不保留原始 HTML 与脚本），用户消息保持纯文本。
- 发送消息：`POST /api/v1/assistant/conversations/{ID}/messages` 返回 `text/event-stream`，事件顺序为 `stage`（阶段提示「理解问题 → 查询学情 / 生成练习 → 整理回答」）→ `tool_call`/`confirm_card` → `message_delta`（逐片增量）→ `done`；先落库后推送。完成事件携带 `turn`、`max_turns`、`status`、`model_source`、`model`、`degraded`、`fallback`，不向学生展示成本金额。
- 真流式与停止：模型最终文本回答由 Provider 的 `chat_stream` 逐片产出（OpenAI 兼容接口使用官方 `stream: true` + `stream_options.include_usage`；确定性假模型按 6 字分片并让出事件循环），工具轮仍为非流式事件。学生点「停止生成」时中断上游流并保留已生成内容，落库 `status=stopped` 并展示「已停止生成，内容已保留」；模型流中途失败时保留已生成片段并标记 `status=interrupted`（「回答中断，以上为已生成内容」）；`assistant_messages.status` 见迁移 `0022_assistant_message_status`。
- 复制与重新生成：每条回答下方常显 28px 图标按钮——复制（复制成功切为 ✓ 并短暂变绿，代码块右上角另有独立复制按钮）与重新生成（仅最后一条助手回答可点，调用 `POST /api/v1/assistant/conversations/{会话ID}/messages/{消息ID}/regenerate`，复用同一条消息与序号、不新增用户消息、不增加轮次，旧工具调用记录一并替换，非最后一条或非本人消息返回 `409 ASSISTANT_REGENERATE_UNSUPPORTED`）；操作条右侧显示「模型名 · 回复时间」（当天 `HH:mm`、跨天 `MM-DD HH:mm`，按北京时间；`assistant_messages.model` 见迁移 `0023_assistant_message_model`，历史回复无模型时只显示时间）；点击发送后输入框立即清空，首包前发送失败自动恢复草稿；生成中按钮变为 36px 圆形纯图标「停止生成」。
- 确认与幂等：写工具在发送阶段只创建 `awaiting_confirm` 工具调用与确认卡；`POST /api/v1/assistant/tool-calls/{ID}/confirm` 携带 `{"confirm": true|false}`，确认后才调用既有生成、组卷与变式服务，幂等键由工具调用 ID 派生（`assistant-g-*` / `assistant-w-*` / `assistant-e-*` / `assistant-v-*`）；重复确认返回当前结果，取消后反向确认返回 409。会话级与工具调用级使用 `pg_try_advisory_lock` 防并发。
- 答案伦理：`explain_question` 对未作答题目只进入 `hint` 模式，提示词、缓存卡片与回灌摘要均不包含答案与解析；已作答题目进入 `explain` 模式。检索题目卡片仅返回题干预览、题型、难度与考点，不返回答案。提示词版本、模式、focus、证据摘要与降级标记参与缓存键 `context_hash`。
- 安全守卫：正文文本可识别“绕过确认”“查看他人数据”等请求并直接拒答；工具执行时按 `user_id` 复核题目、错题、课程、考点与组卷范围；自定义 Provider 失败、参数非法或不在白名单时输出固定中文兜底与跳转入口。
- 限额与保护：默认单会话 50 轮（可配 1—200，迁移 `0025_assistant_context_summary`）、每日新建会话 10 个、单轮输出 800 token；上下文为最近 16 条消息 + 会话早期摘要（≤800 字，首次超出窗口生成、其后每累计 4 条移出窗口的消息增量更新，失败沿用旧摘要），总预算约 24000 字符；平台默认模型月度内部成本达到 `ASSISTANT_MONTHLY_PROTECTION_YUAN`（默认 50，0 表示关闭）后，未启用自定义模型的助手请求不再调用平台模型，返回固定提示与“前往模型设置”入口；启用自定义模型的用户不受该阈值限制。
- 页面：`/assistant`（≥1025px 整屏工作区，页面无整页纵向滚动，消息区内部滚动、输入区贴底）左侧栏为“学习助手”标题、浅色“＋ 新建任务”按钮与历史会话（inline 删除确认），右侧为流式气泡、工具卡片与确认卡片；欢迎卡与轮次提示同步使用“新建任务”文案；轮次标签按接口 `max_turns` 显示「第 N / M 轮」，剩余 ≤3 轮时出现接近上限提示（`.assistant-turn-limit`），会话结束提示「本轮会话已达 M 轮上限，请新建任务继续。」。模型配置统一在 `/settings/model` 完成；智能出题页与助手页不再显示模型来源提示，助手与题目生成使用用户在个人设置中配置的自定义模型或平台默认模型。
- 消息附件（迁移 `0021_assistant_attachments`，表 `assistant_attachments`）：`POST /api/v1/assistant/attachments` 上传 PDF / DOCX / Markdown / TXT（单个 ≤ 5 MiB、每条消息 ≤ 3 个），服务端解析文本（保留前 20000 字）并返回 `id/filename/media_type/file_size/char_count/preview`；`DELETE /api/v1/assistant/attachments/{id}` 清理尚未发送的附件。发送消息可带 `attachment_ids`，附件绑定到用户消息并随会话详情返回；提示词按单文件 ≤ 4000 字、总量 ≤ 8000 字拼入附件摘录并标注为不可信数据（历史回合同样生效），附件仅本人可用且不可重复绑定。
- 模型选择：发送消息可选 `model_source`（`official` 强制平台默认 `deepseek-flash`，`custom` 使用学习助手用途分配的自定义模型，未分配或模型已删除时走既有模型不可用兜底）；前端在输入区读取 `/api/v1/me/models` 的用途分配提供平台默认/自定义模型菜单，默认跟随分配结果并本地记忆，未分配自定义模型时提供“配置自定义模型”入口。
- 迁移 `0013_user_model_settings` 新增 `user_model_settings` 并给 `model_usages` 增加 `model_source`（`official`/`custom`）与 `(feature, model_source, created_at)` 索引；迁移 `0024_user_model_configs` 将每作用域单条配置改为 `user_models`（每用户最多 10 条模型配置）与 `user_model_assignments`（题目生成 / 学习助手各自指向一条配置或 NULL 表示平台默认），旧配置自动迁移为模型条目并保留原启用作用域的分配。

## 用户自定义模型设置

页面 `/settings/model` 由「模型用途分配」与「我的模型」两块组成：用户可接入自己的 API Key（每个用户最多保存 10 个模型配置，名称 + HTTPS 接口地址 + 模型名 + API Key），再分别为**题目生成模型**与**学习助手模型**选择使用平台默认模型或任一已保存配置；不选择时使用平台默认模型。个人设置页左侧导航末尾提供“模型设置 →”（学习偏好底部另有“前往模型设置”），管理员与普通用户均从个人设置进入（管理端侧栏不再提供“模型设置”入口），页面头部提供“← 返回个人设置”，题目生成/助手/题内提示的上下文链接保持不变。

- 接口：`GET /api/v1/me/models`（返回 `models`、`limit=10`、`defaults` 平台默认模型名与 `assignments.generation/assistant`）、`POST /api/v1/me/models` 添加配置、`PUT /api/v1/me/models/{配置ID}` 修改配置（`name/api_base/model/api_key` 均可选，留空保持原值，密钥留空保持原密钥）、`DELETE /api/v1/me/models/{配置ID}` 删除配置、`POST /api/v1/me/models/{配置ID}/test` 测试连接、`PUT /api/v1/me/model-assignments/{scope}` 保存用途分配（`{"model_id": "..."}` 或 `{"model_id": null}` 恢复平台默认）。
- 校验：配置名称 1—40 字符、同一用户内不区分大小写唯一；接口地址必须为 HTTPS 公网域名（拒绝 userinfo、query、fragment、IP 字面量、`localhost`、内网/本地后缀与解析到回环/私网/保留地址的主机）；模型名与 API Key 有独立长度与字符校验（中文错误统一 `422 MODEL_SETTINGS_INVALID`）；超过 10 个配置返回 `422 MODEL_SETTINGS_INVALID` 并提示先删除不用的配置；不存在或不属于当前用户的配置返回 `404 MODEL_CONFIG_NOT_FOUND`。
- API Key 使用 Fernet 加密落库，密钥来自 `MODEL_SETTINGS_ENCRYPTION_KEY`（至少 32 字节；开发/测试环境留空时回退由 `JWT_SECRET` 派生，生产环境 `APP_ENV=production` 必须显式配置，否则启动校验失败，避免轮换 `JWT_SECRET` 后已保存的 API Key 无法解密）；模型列表仅返回 `api_key_configured` 布尔值（始终为 true），不回显明文或密文；页面文案与接口响应不出现金额、余额、免费或付费字样。
- 生成任务 Worker、AI 助手与题内追问每轮按任务所属用户的**用途分配**选择 Provider：对应作用域未分配模型时使用平台默认 `deepseek-flash`（助手/题内追问使用独立 `ASSISTANT_LLM_*`，题目生成使用 `LLM_*`）；分配了自定义模型时使用该配置的 OpenAI 兼容 HTTPS 接口（不发送 DeepSeek 专有 `thinking`，禁用重定向与代理、响应体上限 1 MiB）；自定义模型用量 `model_source='custom'` 且 `cost_yuan=0`，题目来源模型、任务记录与用量记录写入实际模型名。删除正被分配的配置时，相关用途自动恢复平台默认。
- 测试连接只对已保存的配置调用最小 `ping` 请求：成功返回 `200 {ok:true, model, latency_ms}` 并更新 `last_tested_at`；上游失败返回 `ok:false` 中文原因（不暴露上游正文或密钥）；修改接口地址、模型名或 API Key 会重置最近测试时间；使用 `model_usages`（`feature='model_test'`）按最近 60 秒限制每分钟次数（默认 5，超限 `429 MODEL_TEST_RATE_LIMITED`）。测试模式（`deterministic_fake`）不访问外网。
- Embedding 始终使用平台固定豆包 `doubao-embedding-vision-251215` 1024 维配置，不受用户自定义模型影响。

## 题内三级提示与追问

作答页当前题卡、结果页每题卡、错题本卡片（随时）与今日复习结果（提交本题后）提供可折叠的“题内提示与追问”面板（FR-17 / FR-06-06），与 AI 助手会话上下文完全隔离；错题卡片沿用该错题所属练习的额度。模式由练习状态与该题是否已有作答记录决定：`ongoing` 且该题无作答记录只提供 L1 方向引导、L2 关键步骤、L3 具体线索三级渐进提示与追问，不返回也不落库答案与解析；`submitted` 或该题已有作答记录（如练习模式刚单题判定）提供完整讲解与追问；`preparing`、`abandoned` 返回 `409 TUTOR_NOT_AVAILABLE`。

- 次数口径：每卷提示与追问合计默认 `TUTOR_EXERCISE_LIMIT=10` 次（新增一条提示、首次完整讲解、每次追问各计 1 次，重复查看已解锁内容不扣次、不调用模型），每题追问默认 `TUTOR_FOLLOWUP_LIMIT=5` 轮；达到上限分别返回 `429 TUTOR_LIMIT_REACHED`、`409 TUTOR_FOLLOWUP_LIMIT_REACHED`。同一用户同一练习请求使用 `pg_try_advisory_lock` 串行化，并发返回 `409 TUTOR_BUSY`。
- 接口：
  - `GET /api/v1/exercises/{练习ID}/tutor?question_id={题目ID}`：只读查询模式、已解锁提示、完整讲解、追问历史、次数与可操作状态；
  - `POST /api/v1/questions/{题目ID}/hint`：请求下一级提示或已提交练习的首次完整讲解，请求体 `{"exercise_id": "...", "level": 1|2|3}`（`level` 可省略；进行中跳级返回 `409 TUTOR_HINT_LOCKED`，三级用尽返回 `409 TUTOR_HINT_LEVEL_EXHAUSTED`）；
  - `POST /api/v1/questions/{题目ID}/ask`：提交 1—200 字追问，须先有提示或完整讲解，否则 `409 TUTOR_ASK_LOCKED`。
- 答案伦理与证据：提示词只传题干、选项、考点、参考片段与前序提示，不传答案/解析；`hint` 模式追问同样不传答案。证据按快照主考点从课程知识库检索（考点停用不限制），无主考点或 Embedding 失败时降级为空证据但仍可生成。
- 缓存与版本：复用 `ai_response_cache`（`kind='hint'|'explain'`），缓存键包含提示词版本、题目 ID、题目版本、快照内容摘要、模式、`kind`、`level`、追问文本与历史摘要、前序内容摘要、证据摘要及降级标记；题目修订或不同快照练习之间不串用缓存。迁移 `0015_question_tutor` 新增 `question_tutor_turns` 记录每卷每题的提示、讲解与追问回合，并以部分唯一索引约束同层提示、同题完整讲解与追问轮次唯一。
- 模型与保护：复用 AI 助手作用域的自定义模型与平台默认模型；平台保护月度成本汇总同时统计 `assistant` 与 `tutor`，官方模型触发时返回 `429 TUTOR_PROTECTION_LIMIT` 并附“前往模型设置”，自定义模型不可用或失败返回 `503 TUTOR_MODEL_UNAVAILABLE` 且不静默回退、不扣次数。
- 前端：新增加载/重试/折叠面板，展示 AI 生成说明、剩余次数、证据折叠、追问历史与输入框（回车发送并排除输入法组合输入），错误时保留已解锁内容与输入并按错误码给出“前往模型设置”链接；渐进提示、完整讲解与追问回答经 `AssistantMarkdown` 按 Markdown 渲染（标题、列表、表格、代码块与行内代码均按纸感配色排版，不展示原始标记）；1366/375/320 无横向溢出，不展示金额、余额或免费/付费文案。练习结果接口条目新增向后兼容的 `question_id`。
- 不包含：今日复习提交前的题内提示（避免泄露答案）、提示内容人工审核或缓存管理页面、提示词在线配置、流式 SSE、跨课程检索与多模态。

## 题目反馈与复核闭环

作答页当前题卡与结果页每题卡提供可折叠的“题目反馈”面板（FR-16），学生可按七类（答案错误、题干歧义、超出课程范围、与已做题重复、难度不符、知识点标记有误、其他）提交反馈，选择“其他”时必须填写 1—500 字补充说明，其余类型可附说明。

- 接口：
  - `POST /api/v1/questions/{题目ID}/feedback`：请求体 `{"exercise_id":"...","feedback_type":"...","description":"..."}`，校验练习归属与题目属于该练习；首次成功 `201`，同一学生同一题目同一类型重复提交（跨练习去重）返回原记录 `200` 且 `already_submitted=true`，不重复计数；`generating`/`discarded` 题返回 `409 FEEDBACK_NOT_AVAILABLE`。
  - `GET /api/v1/me/feedbacks?page=&size=&unread_only=&question_id=&exercise_id=`：仅返回本人反馈分页，顶层 `unread_count` 为全部已处理未读结果数；`POST /api/v1/me/feedbacks/{反馈ID}/read` 与 `POST /api/v1/me/feedbacks/read-all` 标记已读（待处理反馈不可标读，`409 FEEDBACK_NOT_RESOLVED`）。
  - 管理端：`GET /api/v1/admin/questions/{题目ID}/feedbacks` 返回该题全部反馈、学生账号与类型/状态汇总；`POST /api/v1/admin/feedbacks/{反馈ID}/resolve` 逐条处理，支持 `adopt_edit`（携带 `version` 与完整题目补丁）、`adopt_knowledge`（携带 `version` 与 `knowledge_patch`）与 `reject`（不接受版本/补丁），可携带 `note` 处理说明。
- 自动停用：同题同类计数口径为 `status != 'rejected'` 的不同学生反馈数；达到 `QUESTION_FEEDBACK_SUSPEND_THRESHOLD`（默认 3，1—20）时在同一事务内自动停用题目，保存 `previous_status`/`previous_visibility`、状态转 `suspended`、可见域转 `private`、版本 +1、取消错题待复习计划并写入 `question.feedback_suspend` 审计；题目行锁保证并发阈值只触发一次。
- 复核池：`queue=revision` 包含全部 `suspended` 题与存在待处理反馈的非 `discarded` 题，`counts.revision` 按题目去重；队列条目新增 `feedback_count`（待处理反馈数），待公共化队列口径不变。
- 管理员处理：逐条“采纳并改题”复用题目补丁领域校验，更新题干/选项/答案/解析/难度/层次、归一化题干哈希、清空旧 Embedding、版本 +1，题目状态不变；“采纳并改知识体系”校验考点不重复、数量 1—5、存在、启用、同课程且主考点支持当前 Bloom 层次，替换题目主/关联考点并版本 +1；“不采纳”仅更新反馈状态与说明。版本冲突返回 `409 REVIEW_CONFLICT`，重复处理返回 `409 FEEDBACK_ALREADY_RESOLVED`。审计动作包括 `feedback.adopt_question`、`feedback.adopt_knowledge`、`feedback.reject`、`question.feedback_edit`、`question.knowledge_edit`；审核 `restore`/`edit_restore` 将待处理反馈记为 `rejected`（`feedback.rejected_by_restore`，备注“管理员恢复题目”），`discard`/批量驳回记为 `adopted + question_discarded`（备注“管理员废弃题目”），同时通知学生。
- 学生通知：`/feedback`（顶部导航“我的反馈”）展示本人全部反馈、处理结果与说明，支持单条/全部标为已读与分页；学生首页对未读处理结果展示通知卡，可一键全部标为已读。
- 数据模型：迁移 `0016_question_feedback` 新增 `question_feedbacks` 表，含七类/状态/处理方式检查约束、`other` 必填约束、`(user_id, question_id, feedback_type)` 唯一约束、待处理查询索引与已处理未读部分索引。
- 不包含：错题本/复习页反馈入口、反馈内容人工编辑、通知模板管理、自动调整知识图谱前驱关系；改考点仅替换题目主/关联考点，历史练习快照、作答记录与掌握度不回滚。

## 题库质量统计

管理端 `/admin/question-stats`（侧栏“管理”分组的“题库统计”与管理首页“查看题库统计”入口）提供按课程查看的只读质量统计（FR-14-04），不调用模型、不写审计、不新增数据库迁移，每次请求实时聚合。

- 接口：`GET /api/v1/admin/question-stats?subject_id={课程ID}&days=7|30`（`days` 默认 7，非法值 422），仅管理员可访问（未登录 401、学生 403、缺少或非法课程 ID 422、课程不存在 404 `SUBJECT_NOT_FOUND`）；停用课程仍可查看。
- 趋势与生成拦截：`trend` 按北京时间自然日返回定长 `points`（循环补零）——新增题目（未删除题目 `created_at`）、审核通过 / 审核驳回（`audit_logs` 审核动作 join 题目限定课程）、新增反馈、已处理反馈（`created_at` / `resolved_at`，仅未删除题目）；`generation_gates` 统计窗口内 `task_steps.status='rejected'`（`task_group='generation'` 且任务 `params.subject_id` 为本课程）按拦截关卡 `schema/dedup/selfcheck/scorecard/llm/timeout` 分组，固定关卡含 0 返回、未知关卡追加在后。
- 审核单题直达：`GET /api/v1/admin/review-queue?question_id={题目ID}` 直接返回指定题目（不限队列状态，含已公共化题目；`counts` 仍为全量；未命中空列表）。
- 统计口径：有效题库 = 未删除且状态为 `auto_passed` / `active` / `suspended` 的题目；概览返回有效题目总数、待公共化（`auto_passed + private`）、复核池积压（`suspended` 或非 `discarded` 且存在待处理反馈，与审核复核池同口径）、本课程有效题目上的待处理反馈数；状态分布统计全部未删除题目的五态数量（含 `generating` 与 `discarded`）；难度分布（基础/提高/进阶）与来源分布（AI 生成/人工录入/导入）按有效题库统计，缺失补 0。
- 考点题目数：返回课程全部考点（含停用考点与 0 题考点），按章节与考点排序字段升序；题目数按 `question_kp` 全部关联计算，同一题关联多个考点时在各考点各计 1 次，因此考点题目数之和可能大于有效题库总数。
- 反馈集中题目 Top 10：有效题库中累计反馈数不区分状态降序取前 10 题（同数按最近反馈时间降序、题目 ID 升序），返回反馈总数、待处理数、主要反馈类型（并列按固定类型顺序）、最近反馈时间与 80 字题干预览。
- 前端：课程下拉默认选中第一门启用课程；概览卡片、难度/来源/状态分布百分比条、“近 7 / 30 天趋势”面板（结论行 + 题目与审核、题目反馈两张原生 SVG 柱图 + 生成拦截分布条形）、考点题目数列（支持按题数升序/降序排序）、反馈 Top 10（“查看审核详情 →”跳转 `/admin/review?question_id=…`）；支持刷新、切换课程与窗口过期响应隔离、错误重试与无课程/空数据状态；1366/375/320 三档视口无横向溢出，不展示金额类文案。管理首页顶部三张可点击待办卡（待审核题目、待处理反馈、维护中预置卷），审核页支持 `question_id` 单题定位条与 `queue=revision`，预置卷管理支持 `status=` 初始筛选。
- 不包含：统计报表导出、按章节/题型/难度二次钻取、统计缓存与汇总表、教师/班级角色。

## 用户设置与个人数据

登录后不再有右上角顶栏；左下角用户卡提供头像（点击打开账号菜单）与“消息提示”铃铛（`/feedback`）。账号菜单快捷入口按角色区分：学生为“我的组卷 / 错题本 / 学情报告”，管理员为“题目审核 / 题库统计 / 预置卷管理”；列表项为“个人设置”（`/settings`）与“退出登录”，不再有“管理端”项（管理员登录后默认进入 `/admin`），不提供无后端支持的深色模式或演示数据。页面迁移 `0017_user_settings` 新增 `user_settings` 表（资料、学习偏好 JSONB、注销申请时间与 `lower(email)` 唯一索引）；接口与能力：

- `GET /api/v1/me/settings`：返回账号、资料、偏好与注销状态；无记录时返回默认值（显示名为登录名 @ 前缀）。
- `PUT /api/v1/me/profile`：昵称（1–20 字符，空值回落默认显示名）、性别（不透露/男/女/其他）、年龄（10–100，可空）、学号（字母数字下划线连字符，≤32）、联系邮箱（格式校验、统一小写、全站不区分大小写唯一；仅作联系邮箱，不发验证码、不作为登录凭据）。非法 `422 USER_PROFILE_INVALID`（`details.field`），邮箱冲突 `409 EMAIL_ALREADY_IN_USE`。
- `PUT /api/v1/me/preferences`：9 个字段全量必填——`daily_goal`（5–50，默认 15）、`default_question_count`（5–20，默认 15）、`default_difficulty`（auto/basic/intermediate/advanced，默认 auto）、`reference_mastery_enabled`（参考评分题是否计入掌握度，默认 true）、`default_question_type_counts`（智能出题默认题型配比，`null` 表示未设置；非空时必须包含七种题型 `single_choice/multiple_choice/judge/fill_blank/code_fill/short_answer/coding` 整数键，单项 0–20、合计 5–20）、`feedback_notice_enabled`（默认 true）、`review_due_notice_enabled`（错题到期提醒，默认 true）、`daily_reminder_enabled`（默认 false）、`daily_reminder_time`（HH:MM，开启提醒时必填）；未知字段、缺失字段或非法值均 `422 USER_PREFERENCES_INVALID`。`default_export_formats` 已移除，导出入口不再读取偏好；旧落库 JSONB 残留该键时读取路径忽略、下一次保存后清除，无需数据库迁移。旧落库偏好缺少新字段时由 `resolve_preferences` 自动合并默认值（其中 `reference_mastery_enabled` 的默认值来自平台配置 `MASTERY_INCLUDE_SHORT_ANSWER`，默认 `true`）；复用 `user_settings.preferences` JSONB 保存。
- `POST /api/v1/me/password`：校验当前密码后更新为 12–256 位新密码并撤销全部 refresh session，返回 `204`；当前密码错误 `400 CURRENT_PASSWORD_INVALID`，新旧相同 `422 PASSWORD_UNCHANGED`，长度非法 `422 INVALID_PASSWORD`。
- `GET /api/v1/me/export`：下载本人学习数据 JSON 附件（`workbook-data-YYYYMMDD.json`）：账号资料与偏好、练习与题项快照、草稿、作答记录与归因、错题与复习计划、掌握度与历史、题目反馈、AI 助手会话/消息/工具调用、题内提示回合、导出记录元数据（不含文件二进制）、模型设置（不含密钥）与预置卷开练记录；不包含密码哈希、API Key、会话令牌或他人数据。
- `POST /api/v1/me/deletion`（请求体当前密码，管理员 `403 ADMIN_DELETION_FORBIDDEN`）与 `POST /api/v1/me/deletion/cancel`：申请后立即撤销全部会话，30 天保留期内重新登录可撤销；`app.worker` 新增清理循环（默认每 60 秒最多 20 个，行锁跳过并发）在到期后删除个人学习数据、无引用的私有题目与本地导出文件，保留公开题目并把账号墓碑化停用（原登录名不可登录），同时清空相关安全事件中的登录名。
- 前端：`api/userSettings.ts` 严格响应解析、`stores/userSettings.ts` 状态与在途请求代际保护；偏好接入智能出题默认难度与初始题型数量、自动组卷默认总题量、首页任务卡每日目标进度、单条通知横幅（每 30 秒按北京时间刷新）与反馈通知开关；导出入口的格式选择不再由偏好驱动，每次默认仅勾选 PDF；个人设置页含五个分区、模型设置入口（`/settings/model`）、保存状态与错误提示、修改密码后重新登录、注销二次确认与管理员限制说明；1366/375/320 三档视口无横向溢出。
- 三项扩展偏好（复用 JSONB，无新迁移；审查记录 `docs/reviews/2026-12-28-user-preferences-extensions-review.md`）：
  - 参考评分题计入掌握度（学习偏好分区 `reference_mastery_enabled`，默认开启）：开启时简答题与代码编写题的参考评分按 `MASTERY_SHORT_ANSWER_WEIGHT`（默认 0.5）折算写入掌握度，贯穿提交空作答、Worker 异步完成与错题复习同步评分三条路径；关闭时仍写入错题本、复习计划与学情报告，仅不更新掌握度。切换只影响之后的评分，不回溯重算历史掌握度。平台环境变量 `MASTERY_INCLUDE_SHORT_ANSWER`（默认 `true`）仅作为用户未保存该项偏好（或落库数据异常）时的平台默认回退。
  - 智能出题默认题型配比（学习偏好分区 `default_question_type_counts`）：设置页勾选“启用默认题型配比”后可配置七种题型各自初始题量（单项 0–20，合计 5–20），仅预填智能出题表单（`GenerationForm.vue`）的初始题型数量，用户手动修改题量后不再被偏好覆盖；不启用（`null`）时沿用“默认出题题量”全部预填单选题的旧逻辑。自动组卷（`WorkbookView.vue`）的默认总题量仍由 `default_question_count` 决定，不受题型配比影响。
  - 错题到期提醒（通知提醒分区 `review_due_notice_enabled`，默认开启）：今日有到期待复习错题（读取首页已有的 `todayReviews` 数量，不新增后端接口）且开关开启时，首页顶部单条通知横幅在无未读反馈、未到每日提醒时间时显示到期错题提示（`.home-review-notice`，链接 `/wrong?tab=today`）；到达每日提醒时间时提醒横幅优先引导复习错题；关闭该开关只影响提醒类横幅，不影响任务卡待复习数与主按钮路由；偏好加载完成前不展示，避免开关关闭用户看到短暂闪现。每日提醒明确为“到达设定时间后打开首页时显示的站内提醒”，不发送浏览器推送、短信或邮件。

## 简答题与代码编写题（AI 参考评分）

在原有五种客观题之外新增两种参考评分题：**简答题 `short_answer`**（题干 + 3–5 条参考要点 + 完整参考答案）与**代码编写题 `coding`**（题干可含代码块 + 3–5 条评分要点 + 完整参考代码）。代码编写题**只做 AI 参考评分，不执行学生代码**，也不提供教师评分或人工改分。

- 数据与迁移：`0018_reference_grading` 扩展 `questions` 与 `preset_papers` 的题型约束（加入 `short_answer`、`coding`），新增 `reference_grades` 表（每条作答记录最多一条评分：`pending/running/completed/failed`、`attempts`、0–5 分、要点命中明细、理由、模型与提示词版本、错误信息与时间戳），并建立 `(status, created_at)`、`exercise_id`、`user_id` 索引。
- 参考评分规则：要点命中用学生作答与每条参考要点的 Embedding 余弦相似度（阈值 `REFERENCE_POINT_HIT_THRESHOLD`，默认 0.60，对外保留 3 位小数）；LLM 以 `reference_grade.v1` 提示词输出严格 JSON `{"score": 0–5 整数, "reason": 1–500 字}`，0 分与 5 分均合法，非法输出重试一次；`score >= 3` 视为达标，写入 `answer_records.is_correct` 与 `score = score / 5`（3 位小数）。对用户统一标注“AI 参考评分，非教师评分”。
- 提交与异步评分：提交整卷时客观题仍走规则判分；非空作答的参考评分题先写入 `is_correct=false, score=0` 占位与一条 `pending` 评分记录，接口立即返回（`reference_pending` 统计待评分数）；空作答记 `unanswered`（不调用模型、不建评分行），按错题处理。`app.worker` 新增参考评分循环（默认每批 3 条、1 秒轮询、180 秒判超时；领取与完成均使用行锁；僵尸记录 `attempts < 2` 退回 `pending`，否则标为失败）。完成事务内回写作答结果与归因，达标时增加 `exercises.correct_count` 并同步预置卷开练的正确数与正确率；未达标进入错题本并按间隔规则生成复习计划；失败只落 `failed` 状态与通用错误文案，不写错题、掌握度与正确数副作用。
- 结果与重试：`GET /api/v1/exercises/{练习ID}/result` 新增 `reference_pending`、`reference_failed` 与逐题 `reference_grade`（状态、分数、满分 5、达标分 3、要点命中/相似度、理由、错误与 AI 标注）；`POST /api/v1/exercises/{练习ID}/reference-grades/retry` 将本人已提交练习中的 `failed` 记录重置为 `pending`（不改变 `completed` 与未作答项）。结果页在存在待评分时每 1.5 秒轮询（最多 40 次）并在卸载时清理定时器，旧响应不会覆盖新结果；失败时展示通用错误与“重试 AI 参考评分”按钮。统计口径：待评分与失败的主观题不计入正确数、总分母与学习报告，完成后计入。
- 错题复习：错题复习提交参考评分题时在事务外同步调用同一评分服务，成功后再在一个短事务内写复习结果、评分记录、错题推进与幂等快照；空作答记未作答（不调用模型）；评分服务不可用时返回 `503 REFERENCE_GRADE_UNAVAILABLE` 且不消费幂等键、不留半状态。结果区展示 AI 参考评分、要点命中与评分理由，掌握度区域无变化时隐藏。
- 掌握度与学情：是否计入掌握度由用户在个人设置中的 `reference_mastery_enabled` 决定（默认开启，覆盖提交空作答、Worker 异步完成与错题复习同步评分三处）；用户未保存该偏好时回退平台配置 `MASTERY_INCLUDE_SHORT_ANSWER`（默认 `true`）。开启且权重 `MASTERY_SHORT_ANSWER_WEIGHT`（默认 0.5，范围 0–1，为 0 时三处均不写掌握度）大于 0 时对 BKT 增量折算并写入参数快照；切换偏好不回溯历史。学情报告统计非参考评分题、`completed` 的参考评分题与空作答记录（不受掌握度开关影响）。
- 全模块接入：智能出题（七种题型计数，生成提示词 `generation.v4` / 自检 `selfcheck.v3`，固定顺序 `single_choice → multiple_choice → judge → fill_blank → code_fill → short_answer → coding`）、自动组卷/手动增改/一键补题（补题周期七种题型）、预置卷题型专练与候选题池、薄弱点推荐 10 题配比（单选 3、多选 2、判断 1、填空 1、代码填空 1、简答 1、代码编写 1）、错因驱动变式（`variant.v2`，原题与变式保持同题型）及 AI 助手工具参数与检索均支持两种新题型；审核队列、详情、编辑面板支持参考评分题的参考要点与参考答案/参考代码编辑（无选项字段）。
- 双卷与错题集导出：题目卷为主观题保留作答区（简答文本区 / 代码编写题代码区）；答案卷与错题集在 DOCX/PDF/Markdown 中输出“参考要点”逐条列表、“参考答案”文本或“参考代码”等宽代码块（Markdown 为围栏代码块），以及解析与考点；导出校验器按题项类型统计答案标记，确保题目卷不泄露答案信息。
- 配置项（`.env.example` 已补注释）：`REFERENCE_POINT_HIT_THRESHOLD`、`REFERENCE_GRADE_TIMEOUT_SECONDS`（默认 45 秒）、`MASTERY_INCLUDE_SHORT_ANSWER`（默认 `true`，仅作参考评分题计入掌握度的平台默认回退，用户已保存偏好时以个人设置为准）、`MASTERY_SHORT_ANSWER_WEIGHT`（默认 0.5，权重固定不开放用户单独调节）。
- 前端：生成表单七种题型与参考评分提示；作答页主观题多行文本/等宽代码输入（代码不执行）与草稿保存；结果页参考评分进度卡、逐题徽标、要点命中/相似度、理由、失败重试与轮询；错题复习主观题作答与结果；审核详情/编辑与题型筛选；组卷与预置卷候选题的“AI 参考评分”提示标签；1366/375/320 三档视口无横向溢出。
- 范围边界：不执行学生代码、不做沙箱/判题机/测试用例、不做教师评分/人工复核/改分、不做参考评分历史重评（仅失败重试）。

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

浏览器端到端测试使用 `frontend/playwright.config.ts` 启动项目专用的测试后端、Worker 和 Vite（`-UseTestDatabase -UseFakeEmbedding -UseFakeLlm -Migrate -Wait`，端口 `5173/8000`），`e2e/global-setup.ts` 会读取 `.local/env.local` 的 `TEST_DATABASE_URL` 执行迁移并准备仅供 E2E 使用的账号。当前共 35 项 Chromium E2E（约 6 分钟），覆盖登录与角色隔离、生成、作答（含进度轴：练习模式无计时、考试模式计时位于题目进度与模式切换之间、模式胶囊不拉伸、顶栏上下间距 ≤12px）、练习模式（逐题判定、解析、刷新恢复、考试模式切换与自定义确认弹窗）、组卷、预置卷、练习册与错题集导出（Word/PDF/Markdown）、错题复习与变式、学情看板（含图形化周报对比卡、始终绘制的正确率折线图、热力卡位于学习总览头部上方、填满卡片且悬停 tooltip / 方向键 / 点击下钻练习记录日期筛选）、首页信息架构（侧栏三组、任务卡路由、模型设置入口与错题页深链、单行紧凑新手三步引导与今日计划口径、三段学习热力：固定 16 周热力 + 近 7 天作答与正确率 + 本周打卡）、练习记录按日期筛选与清除、AI 助手（含一周学习计划卡片、纯文本直出与 Markdown 渲染、常显图标操作与模型/时间、发送即清空输入、复制与重新生成、学情摘要图形卡与卡片位于操作条之上）、管理端洞察（待办卡深链、统计趋势与 Top 题直达审核详情、只读「用量与运行参数」页）、题内提示、题目反馈、审核（挂起确认弹窗）、题库统计、参考评分、用户设置与桌宠体验：

```powershell
Set-Location frontend
npm run e2e -- --project=chromium
```

测试结束前先停止手动启动的本地服务，因为 E2E 使用相同的本地端口。若测试被异常中断，可在仓库根目录执行 `.\scripts\stop-local.ps1` 清理脚本记录的进程。注意：后端 `pytest` 与 E2E 共用测试库，**不要同时运行**；在 WorkBuddy 沙箱里跑 E2E 时使用 `npx playwright test --trace off --output=test-results-e2e`（默认 trace 清理会触发沙箱单轮 50 文件删除保护）；跑完后用 `.local/run/processes.user.json` 恢复被脚本覆盖的 `.local/run/processes.json`。

## 知识体系管理

管理员登录后可从侧栏进入 `/admin/knowledge`，维护课程、章节、考点和前置关系。考点认知层次固定为“记忆、理解、应用、分析”四层，每个考点选择其中一至两层。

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
- `GET /api/v1/me/settings` 查看个人设置与注销状态
- `PUT /api/v1/me/profile` 保存昵称、性别、年龄、学号与联系邮箱
- `PUT /api/v1/me/preferences` 保存学习偏好与通知提醒
- `POST /api/v1/me/password` 修改密码并撤销全部会话
- `GET /api/v1/me/export` 下载本人学习数据 JSON
- `POST /api/v1/me/deletion` 申请注销账号
- `POST /api/v1/me/deletion/cancel` 撤销注销申请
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
- `POST /api/v1/generation-tasks` 创建生成任务
- `POST /api/v1/wrong-questions/{错题ID}/variants` 创建错因驱动变式任务
- `GET /api/v1/recommendations` 查询 Top 3 薄弱点推荐与三条路径
- `POST /api/v1/recommendations/{考点ID}/start` 一键生成 10 题推荐专项练习
- `GET /api/v1/mastery/report` 学情看板指标与近 7/30 天趋势
- `GET /api/v1/generation-tasks/{任务ID}` 查询生成任务
- `DELETE /api/v1/generation-tasks/{任务ID}` 取消生成任务
- `GET /api/v1/generation-tasks/{任务ID}/stream` 订阅实时生成进度
- `POST /api/v1/exercises/preview` 自动组卷只读预览（可携带 `question_ids` 手动选择预览）
- `POST /api/v1/exercises/candidates` 手动加题候选题目列表
- `POST /api/v1/exercises` 确认创建自动组卷练习
- `POST /api/v1/exercises/{练习ID}/supplement` 一键补题（写入既有生成任务并回填当前练习）
- `PUT /api/v1/exercises/{练习ID}/mode` 切换练习 / 考试模式（仅进行中，幂等）
- `POST /api/v1/exercises/{练习ID}/items/{条目ID}/check` 练习模式单题判定（幂等，主观题 `422 EXERCISE_CHECK_UNSUPPORTED`）
- `POST /api/v1/exercises/{练习ID}/reference-grades/retry` 重试本练习失败的 AI 参考评分
- `GET /api/v1/preset-papers` 学生预置练习册书架
- `GET /api/v1/preset-papers/{预置卷ID}` 学生预置卷详情与题目预览
- `POST /api/v1/preset-papers/{预置卷ID}/start` 预置卷幂等开练
- `GET /api/v1/admin/preset-papers` 管理员预置卷分页查询
- `POST /api/v1/admin/preset-papers` 管理员创建预置卷草稿
- `GET /api/v1/admin/preset-papers/{预置卷ID}` 管理员查看预置卷详情
- `PUT /api/v1/admin/preset-papers/{预置卷ID}` 管理员更新预置卷
- `DELETE /api/v1/admin/preset-papers/{预置卷ID}` 管理员删除预置卷
- `POST /api/v1/admin/preset-papers/{预置卷ID}/copy` 管理员复制改卷
- `POST /api/v1/admin/preset-papers/{预置卷ID}/publish` 管理员上架预置卷
- `POST /api/v1/admin/preset-papers/{预置卷ID}/offline` 管理员下架预置卷
- `POST /api/v1/admin/preset-papers/{预置卷ID}/validate` 管理员校验并修复预置卷
- `GET /api/v1/admin/questions` 管理员编排候选题查询
- `POST /api/v1/preset-papers/{预置卷ID}/export` 预置卷双卷导出
- `POST /api/v1/workbooks` 创建练习册双卷导出任务
- `POST /api/v1/wrong-questions/export` 创建错题集导出任务
- `GET /api/v1/workbooks` 分页查询本人导出记录
- `GET /api/v1/workbooks/{导出ID}` 查看导出记录详情
- `GET /api/v1/workbooks/{导出ID}/download` 鉴权下载导出文件
- `POST /api/v1/workbooks/{导出ID}/retry` 重试失败的导出任务
- `GET /api/v1/assistant/conversations` 分页查询本人助手会话
- `POST /api/v1/assistant/conversations` 新建助手会话
- `GET /api/v1/assistant/conversations/{会话ID}` 查看会话详情与历史消息
- `DELETE /api/v1/assistant/conversations/{会话ID}` 删除本人会话
- `POST /api/v1/assistant/conversations/{会话ID}/messages` 发送消息并订阅 SSE 事件流
- `POST /api/v1/assistant/tool-calls/{工具调用ID}/confirm` 确认或取消写工具调用
- `POST /api/v1/assistant/conversations/{会话ID}/messages/{消息ID}/regenerate` 重新生成最后一条助手回答
- `GET /api/v1/me/today-plan` 查询今日学习计划（主导行动、今日已答、目标、打卡、到期复习、新手引导）
- `GET /api/v1/mastery/activity` 查询过去一年每日作答热力（365 天补零，每日 `answered` 与 `correct_rate`（无作答为 `null`），作答总量、作答天数、连续打卡；可带 `subject_id`）
- `GET /api/v1/admin/usage?days=30|90` 管理员查看月度用量与只读运行参数
- `GET /api/v1/me/models` 查看模型配置列表、数量上限、平台默认模型与题目生成 / 学习助手用途分配
- `POST /api/v1/me/models` 添加模型配置（名称、接口地址、模型名、API Key；每用户最多 10 个）
- `PUT /api/v1/me/models/{配置ID}` 修改模型配置（字段可选，密钥留空保持）
- `DELETE /api/v1/me/models/{配置ID}` 删除模型配置（相关用途自动恢复平台默认）
- `POST /api/v1/me/models/{配置ID}/test` 测试已保存的模型连接
- `PUT /api/v1/me/model-assignments/{scope}` 为题目生成 / 学习助手分配模型或恢复平台默认
- `POST /api/v1/questions/{题目ID}/feedback` 提交题目反馈
- `GET /api/v1/me/feedbacks` 分页查询本人反馈与未读数
- `POST /api/v1/me/feedbacks/{反馈ID}/read` 将本人已处理反馈标为已读
- `POST /api/v1/me/feedbacks/read-all` 将本人全部已处理反馈标为已读
- `GET /api/v1/admin/questions/{题目ID}/feedbacks` 管理员查看题目反馈与汇总
- `POST /api/v1/admin/feedbacks/{反馈ID}/resolve` 管理员逐条处理题目反馈
- `GET /api/v1/admin/question-stats` 管理员按课程查看题库质量统计
- `GET /api/v1/exercises/{练习ID}/tutor?question_id={题目ID}` 查询本次练习题内提示与追问状态
- `POST /api/v1/questions/{题目ID}/hint` 请求渐进提示或已提交练习的完整讲解
- `POST /api/v1/questions/{题目ID}/ask` 提交题内追问
- `GET /api/v1/exercises/{练习ID}` 查看本人的只读练习预览
- `GET /api/v1/exercises?status=&date=YYYY-MM-DD&page=&size=` 查看本人练习记录；`date` 按北京时间自然日筛选当日有作答记录的练习（热力图点击下钻使用）
- `GET /api/v1/admin/review-queue` 查询题目待公共化与复核池
- `POST /api/v1/admin/review/{题目ID}/resolve` 单题审核与复核
- `POST /api/v1/admin/review/resolve` 批量公共化与驳回
- `POST /api/v1/admin/questions/{题目ID}/suspend` 主动停用题目
- `GET /healthz`
- `GET /readyz`

访问令牌有效 30 分钟，只保存在前端内存。刷新令牌有效 7 天，仅通过路径为 `/api/v1/auth` 的 HttpOnly Cookie 发送并在每次刷新时轮换。


## 2026-12-31 前端审查整改（第六轮）

按用户提供的两份前端审查清单完成，纯前端改动、无新迁移：

- 全局：`.app-main` 最大宽度 1360px 居中（学习助手单独放开）；页面 `h1` 改为 `clamp(24px, 1.6vw, 28px)`、字重 650；统一 18px 圆角复选框（钴蓝底 + 白色对勾，考点/全选本章/导出格式/设置开关共用）；行内按钮统一为描边/文字；搜索输入即搜（300ms 防抖、回车立即生效）；清理练习记录、练习报告、学情概览、管理首页与预置练习册的旧紫色残留。
- 智能出题 / 自动组卷：蓝图贴内容高度、分隔线 1px、题型刻度只保留 0 与 20；组卷删除总题量滑杆、策略三列卡片（说明只在选中项下方显示一次）、未预览时右栏显示居中说明块与“计划题量 N 题”。
- 练习记录：移除常驻导出卡与表头，行内“导出”打开轻量格式面板（默认仅 PDF、“确认导出”才创建任务）；已提交行显示“正确率 X%”+ 迷你进度条 + “N / M 正确”。
- 练习结果：圆环只显示百分比、答对题数移至环下；掌握度变化按考点聚合（层次明细折叠）；逐题解析默认紧凑收起，支持“只看错题”与“展开全部/收起全部”；错因分布仅画前 3 类横条、其余折叠。
- 错题复习：页签 / 计数 / 筛选合并一行工具栏；卡片操作行沉到底部且折叠区相邻；题干 15px 常规字重；变式按钮改描边。（错题本左右分栏与默认一次展开一张卡保留为后续可选优化。）
- 学情 / 推荐：有效作答 ≤2 天或 30 天窗口 ≤3 个有效日期的趋势图改为紧凑摘要；难度校准并入趋势卡、学习入口移到趋势卡下方、概览三数字去底色；筛选条单行并提供“展开全部/收起全部”；推荐理由按路径生成、仅首卡标“优先推荐”、紧凑卡恢复“标题在上、进度条在下”、主按钮文案“生成专项练习”。
- 管理端 / 设置 / 助手：审核筛选单行 + 考点可搜索按章节分组下拉 + 质量分默认中性 + 行尾查看箭头；统计反馈全零时以摘要替代空图、分布区去掉重复内层底色；知识体系章节编辑悬停显现、操作记录事件码转为中文动作；模型设置默认态仅开关 + 当前模型一行、自定义态提供“恢复平台默认”；学习助手保持最新消息跟随并提供“回到最新 ↓”。
- 验证：Vitest 80 文件 / 630 项、`type-check`、`build` 通过；Chromium E2E 31 项通过；1366×900 与 1920×1080 下学生 / 管理端主要页面无横向溢出（`app-main` 实测 1360px）。


## 2026-12-31 第二轮前端审查优化（第七轮）

按第二份《前端优化清单》（含两份报告）完成，纯前端改动、无新迁移：

- 薄弱点推荐：明确区分“本层次”与“全层次汇总”；推荐理由改为优先级依据，无依据时不渲染；页面改为左主攻卡 + 右备选卡纵向堆叠（16px 间距）。
- 错题复习：桌面端改为左 344px 紧凑错题列表（内部滚动、吸顶）+ 右侧选中错题详情与操作；窄屏先详情后列表；两个折叠区统一为文字 + 小三角 + 1px 顶边线。
- 练习报告 / 记录：掌握度增量 0 显示灰色“持平”；结果摘要去重为“答对 N / T 题”；逐题工具条吸顶；错因计数列不换行；记录页“可导出 N 份”，行内导出面板改顶部分隔线轻量样式。
- 题库统计 / 审核：趋势图按原始像素宽度渲染（日期不再被放大），无反馈只留一句摘要；质量分默认中性、仅低分标红并补“质量分”悬浮说明。
- 其余：预置练习册空态居中收窄（描边按钮）；设置表单列限宽 760px；学情入口纸白底 + 边框；首页最近练习圆点按状态着色；智能出题禁用步进按钮 40% 透明；自动组卷总题量 160px 且与“预览组卷”同行；学习助手离开底部即显示“回到最新”并带新消息角标；学生侧栏间距调大并拉开与 Logo 距离。
- 验证：Vitest 80 文件 / 635 项、`type-check`、`build` 通过；Chromium E2E 31 项通过；1366 / 375 截图核对无横向溢出。


## 2027-01-01 首页三处细节修正（第八轮）

- 学生侧栏标准间距调大（行高 36px、模块间距 12px、Logo 下边距 16px 等），并把矮视口紧凑断点下移到 640 / 580，修复笔记本视口下间距被压回去的问题。
- 问候语凌晨 0–4 点显示“晚上好”，5 点后才显示“上午好”。
- 首页新增可关闭的“学习小纸条”组件：凌晨 0–5 点显示“夜猫子，这么晚还不睡是有什么心事吗？”，每 14 秒轮换时段关怀 / 学习建议 / 冷知识，支持“换一句”和收起为小按钮；文案全部本地固定，不伪造新闻。
- 验证：Vitest 82 文件 / 639 项、`type-check`、`build` 通过；`e2e/home.spec.ts`（含侧栏间距与小纸条断言）通过。


## 2027-01-01 页页学习小助手接入与学习小纸条合并（第九轮）

- 首页「学习小纸条」与 Q 版学习助手「页页｜折页书狐·轻装原版」合并为同一浮层：左侧页页立绘 + 右侧纸感对话气泡；保留时段问候、14 秒轮换、“换一句”、收起 / 展开与本地固定文案池，凌晨 0–5 点首条仍为“夜猫子，这么晚还不睡是有什么心事吗？”，不接新闻源、不伪造新闻。
- 气泡按纸条类型展示“时段关怀 / 学习小技巧 / 冷知识”标签并切换页页动作与特效：时段关怀挥手（深夜用捧星鼓励）、小技巧思考（星屑）、冷知识庆祝（彩屑）；收起态为带页页头像的胶囊按钮，支持 `prefers-reduced-motion`。
- 13 张透明 WebP 素材位于 `frontend/public/assistant/`（约 0.8 MB）；桌面右下角 392px 组合浮层，≤760px 回到正文流内。
- 验证：Vitest 82 文件 / 642 项、`type-check`、`build` 通过；`e2e/home.spec.ts`（含立绘加载 / 换一句 / 收起展开断言）通过；1366 / 375 / 320 截图核对无横向溢出。


## 2027-01-01 页页升级为全局桌面宠物（第十轮）

- 首页「学习小纸条」下线，页页升级为类 Codex 的全站桌面宠物（仅学生端、非专注模式、>760px 显示）：152×190 悬浮精灵、可点击互动、按住拖动并记住位置、可彻底关掉并唤回；气泡随机且按北京时间段弹出本地固定关怀 / 学习小技巧 / 真实冷知识 / 页页日常，凌晨 0–5 点首条仍为“夜猫子，这么晚还不睡是有什么心事吗？”，不接新闻源、不伪造数据；移除“换一句”与 14 秒轮换。
- 11 组动作共 133 帧高帧率精灵表（`frontend/public/assistant/pet/*.webp`，340×425，约 3.0 MB）：待机、挥手问候、思考、庆祝、捧星鼓励、自己玩纸团、无聊、想让人陪、被忽略生气、打盹睡觉、被拎起拖动；保留 `avatar.webp` 与 `fx_sparkles.webp` / `fx_confetti.webp`，特效按动作叠加并支持 `prefers-reduced-motion` 静态首帧。
- 行为：首次 1.5s 按时段问候，气泡 9s 后收起，16–28s 随机再弹并避开上一条；环境动作 7–13s 随机（深夜可打盹）；连续两次被忽略后生气；点击 / 拖动有对应回应；关掉写入本地存储并显示“页页”唤回胶囊。
- 避让：学习助手页默认落右侧历史会话栏右下留白，作答页落右侧辅助栏底部、吸底操作栏上方 8px，1366×900 与 1280×720 下不遮挡输入、模型选择、发送、提交本题 / 提交整卷；手动拖动后尊重用户位置。
- 验证：Vitest 82 文件 / 647 项、`type-check`、`build` 通过；Chromium E2E 31 项全量通过（含 `home.spec.ts` 全局桌宠、`assistant.spec.ts` 与 `exercise.spec.ts` 遮挡回归）；1366×900 / 1280×720 真实页面截图核对通过。


## 2027-01-01 页页桌面宠物加固（第十一轮）

- 窄屏与关闭态真正不渲染/不预加载：≤760px 以及 `/assistant` 在 ≤1024px 不渲染桌宠与唤回胶囊；关闭状态不加载素材；精灵表改为按当前动作懒加载，资源路径基于 `BASE_URL`，加载失败退回头像。
- 学习助手桌面双栏在侧栏底部为桌宠预留停靠区（历史会话列表在上方独立滚动），单栏宽度下隐藏桌宠避免遮挡输入区。
- 气泡按文本与视口剩余空间动态翻转；悬停/聚焦暂停自动隐藏；关闭后焦点移到唤回按钮、唤回后回到桌宠；自动随机话语不再触发读屏播报；`prefers-reduced-motion` 下只保留首次问候。
- 拖动增加 pointer capture 与 `pointerId` 校验，`pointercancel` 后恢复自动话语循环，拖动后 400ms 内忽略误触；右键菜单提供“回到默认位置 / 暂停搭话 / 关闭桌宠”；页面不可见时暂停全部计时器。
- 验证：Vitest 82 文件 / 659 项、`type-check`、`build` 通过；全量 Chromium E2E 30 项通过，仅 `user-settings` 管理员用例因独立测试后端连接池耗尽失败、重启后端后单独复跑通过；375px 首页桌宠素材请求 0。帧率/补帧按用户安排由另一开发处理。


## 2027-01-01 页页学习联动（第十二轮）

按三步规划完成桌宠 v2 素材接入与学习联动，纯前端、无后端改动与迁移：

- 素材：22 个动作（715 帧、20–30.3fps）+ 7 件道具全部接入；`requestAnimationFrame` 按 `frameMs` 切帧，末帧不回 idle 的动作淡出；交付文件夹移出 `public/`，不进入构建产物。
- 第一步：单题判定（答对 nod / 连对 3 的倍数 combo / 答错 comfort）、交卷（掌握度跨 40%/60% 阈值 gift、全对 celebrate、≥60% nod、否则 comfort）、错题复习（出师 celebrate 等）实时反馈；考试进行中自动安静并显示专注动作，交卷前解除。
- 第二步：右键菜单“开始 25 分钟专注”（read 待机 + 计时胶囊、完成伸懒腰并进入 5 分钟休息）、“查看今日任务”；今日挂牌显示真实“今日 x/goal”“待复习 n”（由首页发布、交卷后刷新、无数据隐藏、点击跳转）；到期复习时每日一次的 point 提醒 + “去复习 →”。
- 第三步：自娱自乐抛纸团可点击接住并解锁书签；书签收集册 9 枚（真实学习/互动/日期事件解锁，Esc 可关）；季节挂件（元旦灯笼、冬雪、春樱、秋枫，夏季留空，可关并记忆）；连续摸头害羞、大幅甩动眩晕。
- 验证：Vitest 83 文件 / 688 项、`type-check`、`build` 通过；全量 Chromium E2E 31 项通过。

## 2027-01-01 体验与性能收口（第十三轮）

按第三轮产品意见完成六块体验与性能改造，新迁移 `0022_assistant_message_status`（`assistant_messages.status`：`complete` / `stopped` / `interrupted`），设计 `docs/superpowers/specs/2027-01-01-ux-streaming-onboarding-design.md`、计划 `docs/superpowers/plans/2027-01-01-ux-streaming-onboarding.md`、审查 `docs/reviews/2027-01-01-ux-streaming-onboarding-review.md`：

- 助手真流式：`LlmStreamProvider.chat_stream` 端口 + OpenAI 兼容 / 确定性假模型两个实现；服务端每轮按「阶段 → 工具卡 / 确认卡 → 增量文本 → done」推送，停止生成落库 `stopped`，中途失败保留片段并标记 `interrupted`；支持复制回答、复制代码块、重新生成最后一条回答（不新增用户消息与轮次）；取消流时释放会话锁并后台补写落库。
- 今日计划统一口径：`GET /api/v1/me/today-plan` 由真实作答记录与进行中练习实时推导（不建计划表），主导行动按「进行中练习 → 今日到期复习 → 薄弱点推荐 → 智能出题」取先到者；首页任务卡、桌宠挂牌、助手 `plan_learning` 共用；前端 `stores/todayPlan` 在 `AppShell` 挂载时加载并同步桌宠，失败时首页回退本地口径。
- 新手引导与概念说明：首页 `.home-onboarding` 三步清单（生成第一套练习 → 练习模式逐题作答并看错题解析 → 今日错题复习），随真实行为自动勾选、可关闭并本地记忆；`ConceptHint` 在练习模式、归因、变式、参考评分、题内提示五处首次出现时给一句说明；智能出题 / 自动组卷 / 预置练习册页头各一句定位，空态补下一步按钮。
- 学情周报：`GET /api/v1/mastery/report` 增加 `comparison`（本期与上期作答 / 正确率 / 练习天数、掌握度净变化、薄弱点新迁入与已脱离，阈值 0.6 取前 5，按 `scored_answer_filter` 口径）；学生端移除难度标定偏差块，标定观测移至管理端。按决策**不做周报导出**。
- 管理端：6 处原生 `window.confirm`（审核 4、预置卷管理 1、编排 1）改为站内 `ConfirmDialog`；新增只读「用量与运行参数」页 `GET /api/v1/admin/usage?days=30|90`（本月平台成本与 token、按功能 / 按模型用量、生成成功率、难度标定观测、13 项运行参数只读展示）。
- 桌面端体验：出题结果摘要可折叠、「开始作答」吸底常显；错题日期筛选改用统一 `AppDateInput`；练习模式隐藏计时、考试保留；辅助文字统一 ≥12px 并提高浅灰对比度；桌宠默认落位新增 `/generate` 避让吸底操作条。
- 性能：除 `AppShell` 外 24 个以上视图路由改为 `() => import(...)` 按需分包，入口 JS 809.73kB → 199.02kB（gzip 74.78kB）；脚本清理无引用的历史 CSS 规则约 29KB。
- 验证：见《开发交接文档》§17 本轮基线（后端全量 pytest、Vitest、Chromium E2E 34 项、`ruff`/`mypy`/`type-check`/`build`）。


## 2027-01-01 页页桌宠体验优化（第十四轮）

按第四份《桌宠优化清单》完成整改，纯前端、无后端改动与迁移：

- 遮挡与学习伙伴：个人设置新增「学习伙伴」分区（总开关 / 仅首页显示 / 安静、标准、活泼）；普通内容页默认把桌宠吸附到左侧导航空白区，吸附时气泡收窄留在侧栏内并隐藏挂牌；页面滚动自动收起气泡；`ResizeObserver` 在作答页内容变化后重算落点，避免压住「提交本题」等操作。
- 入口与气泡：角色旁新增悬停/聚焦可见的「⋯」按钮，打开「今日任务 / 开始专注 / 问页页」+「更多」；右键打开同一面板；气泡上的 × 只关闭当前提示，关闭桌宠只在菜单中。
- 节律：标准档自动搭话 30–40 秒、气泡 5 秒、环境 15–20 秒，另提供安静/活泼档；练习作答页不再随机弹文字；连续被忽略改为安静休息与睡觉；普通答对只播短动作，里程碑与真实事件才弹气泡。
- 今日挂牌只保留一条核心信息（优先「待复习 N」，否则「今日 x/goal」），字号 11px，挂在角色左侧与头平齐（吸附时挂头顶）；点击进入首页今日任务卡。
- 书签收集册：九枚书签各有不同轮廓与主色，解锁后可选择一枚佩戴在页页尾巴上；文案改为「收藏保存在本机，只对当前账号生效」。
- 问页页：作答页「让页页提示这道题」、错题页「分析这道题为什么错」、结果页「根据这次结果推荐下一步」、其他页面「问页页」；点击后进入学习助手自动新建会话并发送携带上下文的提问。
- 番茄钟：点击计时胶囊或菜单打开控制面板，支持 15/25/45 分钟预设、暂停/继续、结束；关闭桌宠形象后计时继续由唤回胶囊显示剩余；已授权且页面在后台时发送完成通知；结束时展示真实完成题量（无记录不显示）。
- 本地数据按用户 ID 隔离并迁移旧全局键，旧访问记录不继承；书签新增今日达标、复习打卡、三日坚持、先思后解，移除深夜陪伴、连续打开三天与初次答对，保留接球彩蛋。
- 验证：Vitest 90 文件 / 782 项、`type-check`、`build` 通过；Chromium E2E 35 项全部验证通过（`--trace off` 分段执行；含新增 `e2e/pet-experience.spec.ts`）。

## 2027-01-01 作答页进度轴与助手回复条修正（第十五轮）

- 作答页进度轴：非专注态 `.exercise-progress-strip` 改为单行紧凑纸卡（padding 8/14、高 ≤56px、`#dedbd2` 描边、`#fffdf8` 底），元素顺序为 来源 → 题目进度 → 考试计时 → 模式切换；计时仅在考试模式渲染（练习模式不再残留时钟图标）；模式切换胶囊收缩为内容宽度（右半段空白不再存在）；窄屏 ≤760px 进度条折到第二行。
- 助手回复条：每条助手回复下方常显图标式「复制 / 重新生成」（`aria-label` 为「复制回答 / 已复制回答」「重新生成回答」），右侧显示模型与回复时间（`formatBeijingReplyTime`）；助手消息载荷新增 `model` 字段（迁移 `0023_assistant_message_model`，可空 `VARCHAR(64)`，保存 `state.model`，重新生成时更新为新模型）。
- 助手输入与停止：发送即清空输入框（失败自动恢复草稿），附件在回复完成后清理；停止生成按钮改为 36px 圆形纯图标（`aria-label="停止生成"`），与发送按钮同尺寸。
- 桌宠兼容：全量 E2E 在 1280×720 下暴露 `/wrong` 页右侧回退会压住「提交复习」，`PagePagePet.defaultSpot()` 改为在侧栏放不下且路径为 `/wrong` 时落正文左下角。
- 验证：Vitest 90 文件 / 786 项、`type-check`、`build` 通过；后端全量 pytest 914 passed（15 分 01 秒）、`ruff`/`mypy`（207 源文件）通过；Chromium E2E 35 项分三段全部通过（12 + 11 + 12，独立端口 5273/8100）；1366 截图核对 `exercise-strip-exam-1366.png`、`assistant-actions-1366.png`。

## 2027-01-01 作答页顶栏、学情热力与助手回复条优化（第十六轮）

- 作答页顶栏：非专注态 `.exercise-workspace` 网格间距 10px，标题行与进度轴的 `margin-bottom` 归零，标题→进度轴→题目卡各留 10px（原 36px / 28px），进度轴结构与考试计时位置不变。
- 学情报告图形化：顶部指标卡去掉描述性小字；正确率趋势在有任何有效作答时统一绘制折线图（取消稀疏天数的文字摘要）；本期 / 上期对比改为双条对比柱 + 差值胶囊 + 掌握度中轴双向条 + 薄弱点迁移区间条；错题本与薄弱点推荐移到趋势卡右侧；移除掌握度概览下方重复说明。
- 每日作答热力：新增 `GET /api/v1/mastery/activity`（过去 365 天按北京时间补零，返回每日作答数、总量、作答天数、连续打卡，支持 `subject_id`）；新建共享组件 `ActivityHeatmap.vue`（周一为首行、5 档蓝色色阶、月份标签、图例、内部横向滚动）；学情报告新增「每日作答」卡（过去一年 365 天），学习首页「学习热力」卡改为近 20 周热力图（原近 7 天柱状图移除）。
- 助手回复条：模型名与回复时间移到「重新生成」按钮右侧并收进同一按钮组，去掉 `·` 分隔符，统一 8px 间距；按钮 34px、图标 18px、元信息 13px；工具结果卡片移到 AI 回复之后、回复操作条之前；学情摘要卡改为 KPI 数字块（今日待复习、今日已练、连续打卡、正确率等带进度条）+ 薄弱考点掌握度条 + 紧凑错题 / 今日复习条目，不再堆叠整段文字。
- 验证：见《开发交接文档》§16 / §17 第十六轮基线（后端全量 pytest、Vitest 91 文件 793 项、Chromium E2E 35 项、`ruff`/`mypy`/`type-check`/`build`）；独立审查 `docs/reviews/2027-01-01-heatmap-layout-review.md`。

## 2027-01-02 热力图交互、学情与首页布局优化（第十七轮）

- 学习首页学习热力卡：两栏布局（左列 220px 竖排三格近 7 天指标，右列热力图）；右列宽度经 `ResizeObserver` 测量后按 `clamp(20, floor((宽度 − 24) / 15), 52)` 自适应周数并按整周列裁剪（最多 52 列），不再固定 20 周留出大片空白。
- 学情报告：页头「学习总览」改为不加粗、字号略大的「过去一年作答 N 题」；「每日作答」卡移到学习总览指标卡上方，格子随容器放大到 13/15/16/18px 填满卡片（1536 宽占卡片宽度 95% 以上）；正确率趋势卡收窄至 700px 贴合折线图，右侧错题本与薄弱点推荐占满剩余宽度（宽屏并排、≤1400px 竖排、≤1220px 单栏）。
- 热力图交互：`GET /api/v1/mastery/activity` 每日项新增 `correct_rate`；格子改为可聚焦按钮，悬停/聚焦显示纸感 tooltip「M 月 D 日 · 作答 N 题 · 正确率 X%」（无作答显示「未作答」），方向键左右按周（±7 天）/ 上下按日（±1 天）移动焦点，点击跳转 `/history?date=YYYY-MM-DD`。
- 练习记录日期筛选：`GET /api/v1/exercises?date=YYYY-MM-DD` 按北京时间匹配当日有作答记录的练习；`/history?date=` 展示可清除的日期胶囊，无记录时提示当日无练习记录并可一键清除筛选；非法日期参数忽略。
- 新手三步卡：改为紧凑单行步骤条，每步「序号/✓ + 标题 + 状态小标签」，状态标签紧跟标题，三步不再撑满整行，整卡高度约 90px（1366/1536 实测 ≤96px），三步完成自动消失与关闭记忆保持不变。
- 验证：见《开发交接文档》§16 / §17 第十七轮基线；独立审查 `docs/reviews/2027-01-02-heatmap-interaction-layout-review.md`。

## 2027-01-02 学情报告头部回调与首页学习热力三段（第十八轮）

- 学情报告：看板页头恢复「学习总览」标题（右侧仍为课程下拉与近 7 天 / 近 30 天切换）；热力卡标题改为「过去一年作答 N 题」（不加粗、字号略大），整卡移到看板头部上方（近 7 天 / 近 30 天选项之上）与指标条上方，365 天放大格子、tooltip、键盘导航与日期下钻保持不变。
- 学习首页学习热力卡改为固定三段并排：① 近 16 周热力图（固定 16 周按整周列裁剪，格子 14px / 间距 3px，约 300px，取消容器宽度自适应周数与 `ResizeObserver`）；② 近 7 天作答柱 + 正确率折线（新组件 `HomeWeekTrend.vue`，7 个可聚焦命中区，悬停 / 聚焦显示「周X · N 题 · X%」或「周X · 未作答」，约 420px 起并填满剩余宽度）；③ 本周打卡（7 个圆点标记周一至周日作答与今日高亮、连续打卡天数、今日目标环「已答/目标」）。
- 首页顶部间距：日期标签到首条通知横幅与横幅到今日任务卡统一为 18px（1366 实测 18/18）。
- 本轮无后端与数据库迁移（最新仍 `0023_assistant_message_model`）；验证见《开发交接文档》§16 / §17 第十八轮基线；独立审查 `docs/reviews/2027-01-02-home-mastery-layout-review.md`。

## 2027-01-02 多模型配置与用途分配、代码编辑器与设置页间距（第十九轮）

- 模型设置：由「每作用域一条配置」改为「我的模型（最多 10 个 API 配置）+ 用途分配」；新增 `POST/PUT/DELETE /api/v1/me/models` 与 `POST .../test`、`PUT /api/v1/me/model-assignments/{scope}`，迁移 `0024_user_model_configs`（`user_models` + `user_model_assignments`，旧配置自动迁移并保留启用作用域的分配）；题目生成、AI 助手与题内追问按用途分配解析模型，删除配置自动回退平台默认；助手输入区模型菜单随学习助手分配更新。
- 代码题输入：新增 `CodeEditor.vue`（左侧行号、Python 关键字 / 字符串 / 注释 / 数字 / 内置函数高亮、Tab 插入 4 空格与 Shift+Tab 按行反缩进、多行选择逐行缩进、深色主题与细圆角滚动条），作答页代码编写题（高 360px）与代码填空题（高 138px，紧凑 4 空格/行）均接入；保留 `textarea.exercise-code-editor` 与 `textarea.exercise-code-input` 类名与无障碍标签。
- 个人设置「数据与隐私」：注销确认密码框下方与「申请注销账号」按钮之间留 12px 间距，不再贴边重叠。
- 本轮无前端视觉大改；E2E 第一段（助手模型设置）改为多模型添加、分配、测试与行内确认删除，参考题 E2E 增加代码编辑器行号 / 高亮 / Tab 断言，个人设置 E2E 增加注销按钮间距断言。
- 验证：见《开发交接文档》§16 / §17 第十九轮基线；独立审查 `docs/reviews/2027-01-02-model-configs-code-editor-review.md`。

## 2027-01-02 学习助手长会话轮次与上下文摘要（第二十轮）

- 默认单会话轮次上限由 5 提高到 50（可配 1—200）；上下文窗口由 10 条扩为 16 条消息，窗口外较早消息增量压缩为不超过 800 字的「会话早期摘要」，随系统提示注入（每次摘要调用超时 10 秒，失败沿用旧摘要、不阻塞回答，用量计入 `model_usages` 的 `assistant`）；总上下文预算约 24000 字符，超预算从最旧消息丢弃并保留最近 4 条历史消息与最新用户消息；不做跨会话长期记忆。
- 迁移 `0025_assistant_context_summary`：`assistant_conversations` 新增 `context_summary TEXT NULL` 与 `context_summary_through_seq INTEGER NOT NULL DEFAULT 0`（含非负与 ≤800 字检查约束）。
- 前端：轮次标签取接口 `max_turns`（默认显示「第 N / 50 轮」），剩余 ≤3 轮时在输入区上方提示「接近本轮会话上限（还可提问 N 轮），需要更多内容可新建任务。」，结束态提示显示最大轮数；`done` 事件同步更新 `max_turns`。
- 本轮无其他业务模块改动；独立审查 `docs/reviews/2027-01-02-assistant-turns-memory-review.md`。

## 2027-01-02 QA 安全加固（第二十一轮）

- 助手附件解析线程化：`AssistantService.upload_attachment` 的 `validate_upload` 与 `parse_document` 经 `asyncio.to_thread` 在工作线程执行，不再占用 API 事件循环；解析阶段新增页数上限 100 页与字符上限 200000 字（命中即停止继续提取，`parse_document` 新增可选 `max_pages` / `max_chars` 参数，知识库资料解析不传上限保持全量）；入库仍保留前 20000 字。
- 登录限流来源维度：由「按来源 IP 全局计数」改为「同一来源 IP 对同一账号」5 次/分钟组合键（常量 `SOURCE_ACCOUNT_RULE`；`is_locked`、`failure_times` 与事务咨询锁 `source-account:{ip}:{login}` 同步调整），跨 IP 的同账号 10 次/小时与 15 分钟锁定保持不变；共享出口（校园网 NAT / 反向代理）下单个攻击者不会再锁死整站其他账号。
- 上传请求体预检：中间件在 multipart 解析之前按 `Content-Length` 拦截 `POST /api/v1/assistant/attachments`（上限 `MAX_ATTACHMENT_BYTES + 1 MiB`，超限 `413 ASSISTANT_ATTACHMENT_TOO_LARGE`）与 `POST /api/v1/admin/knowledge-base/documents`（上限 `MAX_DOCUMENT_BYTES + 1 MiB`，超限 `413 DOCUMENT_TOO_LARGE`）；上传路径缺少 `Content-Length` 返回 `411 LENGTH_REQUIRED`，仅对 POST 生效，GET 列表等接口不受影响；原有登录 16 KiB 请求体限制保留。
- 模型加密密钥：`APP_ENV=production` 时必须显式配置至少 32 字节的 `MODEL_SETTINGS_ENCRYPTION_KEY`，与 `COOKIE_SECURE`、非假 LLM 一并由 `Settings` 启动校验；开发/测试环境留空仍回退由 `JWT_SECRET` 派生。`.env.example` 同步注释并将 `ASSISTANT_MAX_TURNS` 示例值改为 50。
- 部署清单（Docker Compose 落地时执行）：Nginx 反向代理设置 `proxy_set_header X-Forwarded-For $remote_addr`；API 启动参数加 `--proxy-headers --forwarded-allow-ips=<nginx 固定地址或网段>`（uvicorn 默认只信任 `127.0.0.1`，容器网络下若不配置所有请求会被视为来自同一 IP）；Nginx 设置 `client_max_body_size 6m`（`/api/v1/assistant/attachments`）与 `21m`（`/api/v1/admin/knowledge-base/documents`）作为应用层预检之外的第二道防线。
- 验证：见《开发交接文档》§16 / §17 第二十一轮基线；独立审查 `docs/reviews/2027-01-02-qa-security-hardening-review.md`。

## 2027-01-02 知识地图与出题页考点预填（第二十二轮）

- 统一命名「知识地图」，纯前端实现，**无后端接口改动、无数据库迁移**（最新迁移仍 `0025_assistant_context_summary`），复用 `GET /api/v1/kp/tree`、`GET /api/v1/mastery`、`GET /api/v1/recommendations?subject_id=`。
- 学情报告 `/mastery`：在「正确率趋势」之后、「平均掌握度」之前新增 `h2`「知识点掌握度」（与「学习总览」同级）与完整版知识地图（`#knowledge-map`）。节点 = 启用考点，连线 = 前驱关系（箭头由前驱指向后继），三态着色为已掌握（已作答且总掌握度 ≥ 0.6）/ 待加强（已作答且 < 0.6）/ 未学习（未作答），节点同时显示中文状态与百分比，并配图例；推荐 Top 3 派生 2—4 步「建议路线」（补前驱项展开为前置 → 当前），仅相邻两步存在真实前驱边时高亮该连线，不伪造关系。点击节点打开右侧详情抽屉（编码、章节、难度、认知层次、描述、总掌握度与各层次条、已作答数、前置 / 后继考点、所属路线步骤与理由），主按钮「练这个考点」跳转 `/generate?subject=<课程ID>&kp=<考点ID>`；Esc、遮罩、关闭按钮可关闭，关闭后焦点回到节点；支持悬停 / 聚焦提示与键盘操作。窄屏（≤640px）画布在卡片内横向滑动并提示「左右滑动查看完整地图」，不缩小到不可读。
- 学习首页 `/`：在「学习热力」卡之后、「薄弱点推荐 / 最近练习」双栏之前新增整宽精简版知识地图（只画建议路线节点及其 1 跳邻接点、最多 6 个节点；左侧路线步骤、右侧小图；≤960px 上下排列），带「查看完整地图 ›」跳转 `/mastery#knowledge-map`（学情页在数据稳定后滚动到该区块）；无推荐时显示空态与去智能出题入口。
- 智能出题页预填：`/generate?subject=&kp=` 自动选中所属课程与考点并展开所属章节，用户确认题型配比后再点击生成；`GenerationForm` 切换课程清空已选考点时不会覆盖同一轮传入的预填考点。
- 独立审查 `docs/reviews/2027-01-02-knowledge-map-review.md`；验证见《开发交接文档》§16 / §17 第二十二轮基线（Vitest 96 文件 / 841 项、E2E 相关 2 项通过、类型检查与构建通过）。
