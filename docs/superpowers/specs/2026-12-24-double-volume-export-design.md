# Word/PDF 双卷导出设计

日期：2026-12-24

依据：`docs/需求规格说明书.md`（FR-09-03、FR-09-04、FR-09-05、FR-26-02、FR-26-05、NFR-01/05/11/13/14/17）、`docs/概要设计说明书.md` 5.12 导出模块设计、`docs/概要设计说明书.md` 9.3 组卷与导出流程、`spike/导出排版Spike报告.md`、`spike/export_spike/`。

## 1. 目标

实现不调用模型的练习册 Word/PDF 双卷异步导出：同一份不可变快照生成题目卷与答案卷，两卷题号严格对应；题目卷不含答案、解析、考点标签，答案卷含答案、解析与考点；支持按请求生成 Word（docx）与 PDF；生成后执行内容校验、原子写入对象存储，提供导出记录页、失败重试与登录鉴权下载。

### 1.1 已确认取舍

| 主题 | 选择 | 说明 |
|---|---|---|
| 导出题源 | 预置卷 + 已提交练习 | 预置卷详情可随时导出，导出前先完成有效性修复并冻结快照；已提交练习可从结果页、历史页导出；进行中的练习不可导出，避免作答前答案外泄（例外：AI 学习助手的“组卷并导出”会在同一确认动作内创建 `source=workbook` 的进行中练习并立即导出，其题目快照已由组卷冻结，详见 4.2）。 |
| 导出格式 | 按请求选择格式 | 请求 `formats` 为 `docx`、`pdf` 的非空子集（可同时选）；每次按所选格式生成题目卷与答案卷各一份；未传 `formats` 时默认同时生成两种格式。 |
| 入口与历史 | 新增 `/workbooks` 导出记录页 | 新增导航入口与导出历史页；预置详情、练习结果页与历史页提供导出按钮；完成后在导出记录页下载。 |
| 下载鉴权 | 仅登录鉴权下载 | 下载必须登录并校验导出记录归属；不提供免登录公开地址与 HMAC 签名短链。 |

### 1.2 不在本期

- Anki TSV 与 Markdown 导出（FR-24），仅保留渲染器扩展点。
- 10 分钟 HMAC 签名短链、导出任务取消接口、导出文件过期自动清理（`workbook_files.expires_at` 预留为空）。
- 同参数 10 分钟复用已有文件（每次创建独立导出记录；创建幂等由 `Idempotency-Key` 保证）。
- 预置卷 AI 补齐缺口、缺口回写、自动组卷手动调整、简答题与其他主观题、预置卷内题目内容编辑。
- AI 学习助手（FR-25）与知识体系/个人数据导出。

## 2. 总体结构与分层

沿用四层单向依赖：

| 层 | 新增/修改 | 职责 |
|---|---|---|
| 领域层 | 新建 `backend/app/domain/export.py` | 导出枚举、快照视图模型、答案文本格式化、题号编排、文件命名与校验辅助；纯计算，不访问数据库、不调用模型、不依赖框架与渲染库。 |
| 应用层 | 新建 `export_ports.py`、`export_service.py`、`export_worker.py`；修改 `worker.py` | 导出用例（创建、列表、详情、重试、下载元数据）、快照冻结协调、幂等与活动任务检查、异步渲染校验流程、Worker 循环与超时恢复。 |
| 基础设施层 | 新建 `workbook_export_models.py`、`workbook_export_store.py`、`infrastructure/export/`；修改 `preset_paper_store.py`、`generation_store.py` | 三张新表 ORM 与仓储、快照读取、任务领取/心跳/完成、对象存储写入、HTML/Word/PDF 渲染器、产物校验；预置卷导出快照复用现有修复逻辑；生成任务查询过滤非生成任务。 |
| 接口层 | 新建 `workbook_export_schemas.py`、`workbooks_export.py`；修改 `preset_papers.py`、`dependencies.py`、`errors.py`、`app.py` | `/api/v1/workbooks` 系列接口、`/api/v1/preset-papers/{paper_id}/export`、鉴权、Schema 校验、下载响应头与错误映射。 |
| Worker 入口 | 修改 `backend/app/worker.py` | 在文档处理与生成循环之外启动独立的导出 Worker 循环。 |
| 前端 | 新建 `api/workbookExports.ts`、`views/WorkbookExportView.vue` 及单测；修改 `PresetPaperDetailView.vue`、`ExerciseResultView.vue`、`HistoryView.vue`、`router/index.ts`、`AppShell.vue`、`api/http.ts`、`styles/base.css` | 导出记录页、格式选择与导出入口、鉴权文件下载、状态轮询、失败重试、响应式样式。 |

依赖变化：后端新增 `jinja2>=3.1,<4`（HTML 中间模板）；PDF 校验使用已依赖的 `pymupdf`，Word 使用已依赖的 `python-docx`；不新增前端依赖，不调用大模型。

## 3. 数据模型与迁移

新增迁移 `backend/alembic/versions/0012_workbook_exports.py`，`down_revision = "0011_preset_papers"`。

### 3.1 `workbooks`

导出记录，一行对应一次导出请求（重试复用同一行与同一任务行）：

| 列 | 类型 | 约束/说明 |
|---|---|---|
| `id` | uuid | 主键 |
| `user_id` | uuid | 非空，外键 `users.id`，所属学生 |
| `subject_id` | uuid | 非空，外键 `subjects.id` |
| `subject_name` | varchar(128) | 非空，导出时冻结的课程名 |
| `source` | varchar(16) | 非空，检查 `IN ('preset_paper','exercise')` |
| `source_id` | uuid | 非空，题源 ID（预置卷 ID 或练习 ID），不设外键以保留历史记录 |
| `title` | varchar(128) | 非空，导出文档标题 |
| `formats` | jsonb | 非空，请求格式数组（如 `["docx","pdf"]`） |
| `item_count` | integer | 非空，检查 `>= 1` |
| `replaced_count` | integer | 非空默认 0，检查 `>= 0`，预置卷导出修复替换数 |
| `snapshot` | jsonb | 非空，不可变导出快照（见 3.3），只写不改 |
| `task_id` | uuid | 非空唯一，外键 `generation_tasks.id` |
| `created_at` | timestamptz | 非空，默认 `now()` |

索引：`ix_workbooks_user_time (user_id, created_at desc, id desc)`、`ix_workbooks_source (source, source_id)`。

### 3.2 `workbook_files`

成功导出的文件索引，仅任务成功且全部文件原子写入后在同一事务插入：

| 列 | 类型 | 约束/说明 |
|---|---|---|
| `id` | uuid | 主键 |
| `workbook_id` | uuid | 非空，外键 `workbooks.id`，`ON DELETE CASCADE` |
| `kind` | varchar(16) | 非空，检查 `IN ('question','answer')` |
| `format` | varchar(16) | 非空，检查 `IN ('docx','pdf')` |
| `storage_key` | varchar(255) | 非空，对象存储键 |
| `size_bytes` | integer | 非空，检查 `>= 1` |
| `expires_at` | timestamptz | 可空，本期始终为空，为后续清理预留 |
| `created_at` | timestamptz | 非空，默认 `now()` |

约束与索引：唯一约束 `uq_workbook_files_kind_format (workbook_id, kind, format)`；索引 `ix_workbook_files_workbook (workbook_id)`。

### 3.3 快照结构

`workbooks.snapshot` 冻结渲染所需全部内容，渲染阶段不再读取题目或练习表：

```json
{
  "title": "循环结构专项",
  "subject_name": "Python 程序设计",
  "source": "preset_paper",
  "source_id": "uuid",
  "replaced_count": 0,
  "difficulty_mix": "基础 100% / 提高 0% / 综合 0%",
  "items": [
    {
      "seq": 1,
      "question_id": "uuid",
      "paper_source": null,
      "type": "single_choice",
      "stem": "题干文本",
      "options": [{"key": "A", "text": "选项文本"}],
      "answer": {"correct_keys": ["A"]},
      "analysis": "解析文本",
      "difficulty": "basic",
      "bloom_level": "remember",
      "knowledge_point_codes": ["loops.for"],
      "primary_knowledge_point_code": "loops.for"
    }
  ]
}
```

- 冻结时校验 `items` 非空、题型属于五种客观题、选项与答案结构完整；否则创建失败返回 409 `WORKBOOK_SOURCE_INVALID`（历史异常练习）或 422。
- 冻结时对文本执行与题目模块一致的控制字符清理；快照中保留原始文本（HTML 渲染时由模板强制转义，Word 直接写纯文本）。
- 渲染题号按快照中题目顺序连续编号 `1..N`（排序键为 `seq`，渲染视图重新编号）；题目卷与答案卷使用同一视图模型，题号天然对应。
- 接口响应不返回 `snapshot` 原文，只返回摘要字段与文件列表。

### 3.4 复用 `generation_tasks`

不改变 `generation_tasks` 表结构，复用其 `task_type='export'`、`task_group='export'` 与 `progress`/`result` JSONB：

- `params`: `{"workbook_id": "...", "formats": ["docx","pdf"]}`
- `progress`: `{"done": 0, "total": 2}`，`total` 为 `2 × len(formats)`（题目卷与答案卷）
- `result`: 成功时为 `{"workbook_id": "...", "files": [{"kind":"question","format":"docx"}, ...]}`
- `model` 为空，`tokens_*`、`cost_yuan` 为 0；失败时 `error_code='EXPORT_FAILED'`、`error_message` 为固定安全中文提示。
- 现有部分唯一索引 `uq_generation_tasks_active_user_group` 按 `task_group='export'` 天然限制同一用户同时最多一个进行中的导出任务。
- 修改 `SqlAlchemyGenerationTaskStore`：`claim_task`、`expire_stale_tasks`、`get_task_for_user`、`cancel_task` 等生成侧查询一律限定 `task_type IN ('generate','variant')`，确保生成 Worker 不会领取导出任务、生成接口不能查询或取消导出任务、生成全局并发计数不包含导出任务。

### 3.5 迁移测试

新增 `backend/tests/integration/test_workbook_export_migration.py`，按现有迁移测试写法覆盖：`upgrade head` 后两表、索引、外键、唯一约束与检查约束存在；`downgrade 0011_preset_papers` 仅移除两表相关对象、既有表仍存在；再次 `upgrade head` 恢复。

## 4. 题源与快照冻结

### 4.1 预置卷题源

复用 `SqlAlchemyPresetPaperStore` 的现有修复逻辑，新增方法 `freeze_export_snapshot(paper_id, now)`：

1. 事务内 `FOR UPDATE` 锁定 `preset_papers` 行；不存在或 `status != 'published'` 抛 `PresetPaperNotFound`（404）。
2. 调用 `_repair_locked`：范围失效/无可用替换的失效题按既有规则处理，已上架卷转 `maintenance` 并递增版本、写 `auto_replace` 审计。
3. 若修复后范围失效或卷不再是 `published`：提交事务后由服务层抛 `PresetPaperUnavailable`（409），不创建导出记录。
4. 修复后从卷内条目按 `seq` 冻结题目当前内容（`type/stem/options/answer/analysis/difficulty/bloom_level/kp codes/primary kp`），`replaced_count` 为本次修复替换数；`title` 取预置卷标题，`difficulty_mix` 按卷配置配比格式化为 `基础 b% / 提高 i% / 综合 a%`；预置卷本身导出不追加个人薄弱题（混合追加仅存在于开练后的练习，练习导出按练习条目导出）。
5. 快照在修复事务提交后由导出创建事务写入 `workbooks.snapshot`；若后续创建因活动导出冲突失败，预置卷的修复结果保持已提交（与学生打开详情触发修复一致）。

学生端导出入口复用 `POST /api/v1/preset-papers/{paper_id}/export`；预置卷尚未上架/不存在统一 404，不暴露草稿。

### 4.2 已提交练习题源

`SqlAlchemyWorkbookExportStore.freeze_exercise(user_id, exercise_id)`：

1. 按 `(id, user_id)` 读取 `exercises`；不存在或不属于当前用户抛 `ExerciseNotFound`（404）。
2. 仅 `status == 'submitted'`，或 `source == 'workbook' and status == 'ongoing'`（AI 学习助手确认组卷后立即导出）可导出；其他 `preparing/ongoing/abandoned` 抛 `WorkbookSourceInvalid`（409，文案“仅已提交的练习可以导出”）。
3. 读取该练习按 `seq` 排序的 `exercise_items`，直接读取不可变 `snapshot` 中所需字段并冻结，不重新查询当前题目；题目后续编辑或停用不影响已提交练习的导出内容。
4. 标题：`params_snapshot` 含非空 `paper_title`（预置卷开练）时使用该标题，否则使用 `{subject.name}练习册`；`difficulty_mix` 按快照题目实际难度计数格式化为 `基础 b 题 / 提高 i 题 / 综合 a 题`；`replaced_count=0`。
5. 条目 `paper_source` 为 `preset`/`personal_weak` 时保留，渲染为“预置题”“个人薄弱题”标签；其他来源为空不显示。
6. 若快照含非五种客观题、缺少答案/选项结构等不可渲染数据，抛 `WorkbookSourceInvalid`（409，文案“当前练习内容不支持导出”），不创建记录。

### 4.3 创建导出与幂等

操作名 `workbook.export`，有效期 24 小时，请求哈希对规范化 JSON 计算 SHA-256：`{"source": source, "source_id": str(source_id), "formats": sorted(formats)}`。

1. 校验 `source`、`source_id`、`formats`（非空、去重、仅 `docx|pdf`）；`Idempotency-Key` 必须 16—64 位 `[A-Za-z0-9_-]`，缺失/非法 400。
2. 先只读查询该用户同操作同键的未过期 `idempotency_records`：哈希不同返回 `409 IDEMPOTENCY_KEY_CONFLICT`；哈希相同直接重放 `{workbook_id, task_id}`（202），不重复冻结快照或创建任务。
3. 冻结题源快照（可能触发预置卷修复）。
4. 创建事务：`pg_advisory_xact_lock`（由用户、操作、键派生）锁定后再次检查幂等记录（并发首请求只创建一个：哈希相同重放、不同 409、过期覆盖更新）；检查同一用户是否存在 `task_group='export'` 且 `status IN ('pending','running')` 的任务，存在则抛 `ExportActiveExists`（409，文案“已有进行中的导出任务，请完成后再试”）；预生成 `workbook_id`/`task_id`，先插入 `generation_tasks`（`task_type='export'`、`task_group='export'`、`status='pending'`、`params={workbook_id, formats}`），再插入 `workbooks` 与 `idempotency_records`（`resource_type='workbook'`、`resource_id=workbook_id`、快照 `{workbook_id, task_id}`）。唯一索引冲突兜底映射为 `ExportActiveExists`。
5. 响应 `202`：`{"workbook_id": "...", "task_id": "..."}`。

## 5. 渲染与排版

### 5.1 单一视图模型

`domain/export.py` 的 `build_export_view(snapshot, kind)` 生成不可变视图：

- `kind` 为 `question` 或 `answer`；两卷共用同一 `meta`（`title`、`subject_name`、`difficulty_mix`、`item_count`、`ai_notice="AI 生成，仅供练习参考"`、`export_date` 北京时间 `YYYY-MM-DD`）与同一题号编排；仅 `answer` 视图额外带每题的 `answer_text`、`analysis`、`kp_codes` 与答案块标记。
- 题号 `index` 按快照顺序 `1..N` 连续编号，不按题型重新分组；题目卡片标签展示题型中文、难度中文；`paper_source` 为 `preset`/`personal_weak` 时追加“预置题”/“个人薄弱题”标签。
- 答案文本格式化（仅答案卷）：
  - 单选/多选：正确选项键用中文顿号连接（如 `A、C`）；
  - 判断：`正确`/`错误`；
  - 填空/代码填空：按空分组 `第 1 空：答案一 / 等价答案；第 2 空：...`（同空等价答案用 ` / ` 连接）；
  - 其他未知结构在冻结阶段已被拒绝。
- 考点展示用全部关联考点编号（主考点在前，去重）以 ` / ` 连接。
- `sanitize_export_text` 清除控制字符（保留换行与制表符）并规范化换行；`export_filename` 清理文件名中 `\ / : * ? " < > |` 与控制字符。

### 5.2 HTML 中间格式

- 模板迁入 `backend/app/infrastructure/export/templates/workbook.html.j2`，Jinja2 `Environment(autoescape=True)` 强制开启；所有文本经转义，覆盖含 `<class 'int'>`、`&`、引号、尖括号的题干与选项。
- 版式沿用 Spike 并通过新增测试：A4、`@page` 边距与 `@bottom-center` 页脚（`第 X 页 / 共 Y 页 · AI 生成，仅供练习参考`）；标题、副标题（题目卷/答案卷与总题数）、卷头信息表（课程、姓名/日期填写位、难度配比与 AI 标识）、逐题卡片、题目卷作答留白虚线区、答案卷答案/解析/考点块、文末提示。
- `code_fill` 题干以等宽 `<pre class="code">` 渲染（Consolas/Courier New、灰底、`white-space: pre-wrap`、`word-break: break-all`），保留换行与缩进；其他题型题干普通段落。
- 防截断：`.sec-title { break-after: avoid }`、`.q { break-inside: avoid }` 与作答区/答案块不拆分；超长单题（长题干或长代码）允许自然跨页且不得丢字，测试用长文本校验完整性。

### 5.3 Word 渲染器

`backend/app/infrastructure/export/docx_renderer.py` 按同一视图模型用 `python-docx` 逐块构建（与 Spike 实现一致并修正重复 AI 标识）：

- 微软雅黑正文与中文 `eastAsia` 字体，A4 边距；标题居中 16pt、副标题 9.5pt；卷头两行表格（课程/姓名/日期，难度配比与 AI 标识）；文末居中 AI 提示与题号对应说明。
- 每题使用 1×1 表格单元格封装并设置行 `cantSplit`，防止题目跨页截断；题头“第 n 题”加粗，题型/难度与来源标签小号浅灰；选项逐行缩进；题目卷附两条下边框空白作答行；答案卷在答案块中展示 `答案：`、`解析：`、`考点：`，均不写入题目卷。
- `code_fill` 题干逐行写入 Consolas 9.5pt 灰色底纹段落；页脚用 OOXML `PAGE`/`NUMPAGES` 域代码输出“AI 生成，仅供练习参考 · 第 X 页 / 共 Y 页”。
- 不执行任何外部转换或 HTML 解析；产物为可二次编辑的 `.docx`。

### 5.4 PDF 渲染器端口

- 应用层定义 `PdfRenderer` 协议：`name`、`available() -> bool`、`render(html: str) -> bytes`。
- `WeasyPrintRenderer`：能导入 `weasyprint` 时优先使用（Linux/Docker 生产路径，支持 `@page` 边距盒）。
- `ChromiumPdfRenderer`：按顺序探测 `settings.export_browser_path`（可选配置，环境变量 `EXPORT_BROWSER_PATH`）、常见 Edge/Chrome 安装路径及可执行名候选；将 HTML 写入系统临时目录，并为每次渲染创建独立 `--user-data-dir` 临时 profile，以无头参数 `--headless=new --disable-gpu --no-pdf-header-footer --no-first-run --no-default-browser-check --user-data-dir=<临时 profile> --run-all-compositor-stages-before-draw --virtual-time-budget=5000 --print-to-pdf=<临时 PDF>` 执行。子进程 60 秒超时、捕获输出；进程返回后在剩余超时预算内每 50 毫秒轮询临时 PDF，文件存在、大小大于 0 且连续两次大小稳定后才读取，避免 Windows 浏览器启动器提前返回、后台进程延迟落盘导致误判。单个浏览器失败（启动失败、超时、未生成文件或空文件）自动按候选顺序尝试下一个浏览器；临时目录清理容忍子进程占用导致的 `PermissionError`；本机 Chrome/Edge 实测支持 `@page` 页脚与页码。
- 工厂 `create_pdf_renderer()` 按 WeasyPrint → Chromium 选择；都不可用返回 `None`，请求了 `pdf` 时任务失败并给出固定中文提示“PDF 渲染器不可用，请检查运行环境”。
- 不依赖网络资源，模板内联 CSS；渲染进程不接触数据库会话。

### 5.5 渲染后校验与写盘

每个文件先在内存生成 bytes 并校验，全部通过后才写对象存储：

- `validate_rendered_export(kind, format, data, view)`（基础设施层校验，纯函数便于单测）：
  - 非空字节；Word 可被 `python-docx` 打开，PDF 可被 `pymupdf` 打开且页数 ≥ 1；
  - 两卷均包含文档标题、`第 1 题` 至 `第 N 题` 与 AI 提示文本；
  - 题目卷文本不得出现 `答案：`、`解析：`、`考点：`；答案卷包含 N 组 `答案：`/`解析：`/`考点：`；
  - Word 中 `code_fill` 题干的代码段落使用 Consolas 等宽字体；题目表格行设置 `cantSplit`；
  - 失败时抛 `ExportRenderFailed`（任务失败，不产出文件）。
- 全部文件校验通过后调用对象存储 `ObjectStorage.put` 原子写入键 `exports/{user_id}/{workbook_id}/{kind}.{format}`（后缀 `docx`/`pdf`，按 `LocalDocumentStorage` 路径校验）；写入成功后在单事务内插入 `workbook_files` 行并将任务置 `succeeded`、写 `result`。
- 任一步失败：尽力 `ObjectStorage.delete` 已写键，不在 `workbook_files` 留行，任务置 `failed`、`error_code='EXPORT_FAILED'`、固定安全中文消息（如“导出失败，请重试”），清空 `result`。未引用文件永不可下载；重试写入相同键覆盖，不会产生多份文件。

### 5.6 文件名与下载响应

- 显示文件名：`{题目卷|答案卷}_{课程名}_{YYYY-MM-DD}_{workbook_id 前 8 位}.{docx|pdf}`（如 `题目卷_Python 程序设计_2026-12-24_1a2b3c4d.pdf`）；去除文件名非法字符并限制长度（课程名截断至 40 字）。
- 下载响应：`Content-Type` 为 `application/vnd.openxmlformats-officedocument.wordprocessingml.document` 或 `application/pdf`；`Content-Disposition: attachment; filename="workbook-{id8}-{kind}.{ext}"; filename*=UTF-8''{百分号编码的中文文件名}`；`Content-Length`、`Cache-Control: private, no-store`、`X-Content-Type-Options: nosniff`；流式返回存储字节。

## 6. 异步任务与 Worker

### 6.1 导出 Worker 循环

新建 `backend/app/application/export_worker.py`，并在 `backend/app/worker.py` 的 `run_worker` 中以第三个并发任务启动；测试接口注入渲染器、存储与时钟/间隔：

- `run_export_worker(settings, stop_event, worker_id, poll_interval=1.0, scan_interval=15.0, heartbeat_interval=5.0, heartbeat_timeout=30.0, task_timeout_seconds=120.0, renderers=..., storage=..., processor=...)`。
- 每轮：若到扫描时间，调用导出存储的过期扫描（仅 `task_type='export'` 且 `status='running'` 的任务，`heartbeat_at < now - heartbeat_timeout` 或 `timeout_at < now`）→ 置 `failed`、`EXPORT_FAILED`、提示“导出超时，请重试”，清理该记录对应对象键（若存在）。
- 领取：查询 `task_type='export'`、`status='pending'` 按 `(created_at, id)` 取一条 `FOR UPDATE SKIP LOCKED`，置 `running`、`worker_id`、`attempts += 1`、`started_at`、`heartbeat_at`、`timeout_at = now + task_timeout_seconds`；无任务时等待 `poll_interval`。
- 处理：加载 `workbooks.snapshot`；为题目卷/答案卷分别构建视图；对每种请求格式渲染并校验；后台心跳任务每 5 秒更新 `heartbeat_at`（并携带当前 `done`）直至任务完成；每完成并校验一个文件更新 `progress.done`；丢失任务所有权（`GenerationJobLost`）时停止并记录日志。
- 定时/心跳/超时数据均在 `generation_tasks` 上，不新增任务表；不调用 LLM、不写 `model_usages`。

### 6.2 失败与重试

- 失败原因不同但对外统一 `error_code='EXPORT_FAILED'`，`error_message` 为安全固定中文（渲染器不可用：“PDF 渲染器不可用，请检查运行环境”；通用：“导出失败，请重试”；超时：“导出超时，请重试”）；不暴露内部堆栈、路径与 HTML。
- `POST /api/v1/workbooks/{workbook_id}/retry`（登录、本人）：行锁读取 workbook 与 task；仅 `task.status == 'failed'` 允许；将同一任务重置为 `pending`，清空 `worker_id/heartbeat_at/timeout_at/started_at/finished_at/result/error_code/error_message`，`progress` 重置 `{"done":0,"total":2*len(formats)}`，保留快照与已选格式；不新建 `workbooks` 与 `workbook_files`；并发或重复重试时，首个成功后状态为 `pending`，其余看到非 `failed` 返回 `409 WORKBOOK_STATE_INVALID`。审计日志不新增（导出非审核类操作）。
- 创建新导出与重试失败记录均遵守同一用户同时仅一个活动导出任务限制。

## 7. HTTP 接口与错误

### 7.1 接口

所有接口需登录（`Authorization: Bearer`），仅能访问本人导出记录与本人练习；不属于本人的资源按不存在返回 404。

| 方法/路径 | 请求 | 成功响应 | 说明 |
|---|---|---|---|
| `POST /api/v1/preset-papers/{paper_id}/export` | 头：`Idempotency-Key`（必填）；体：`{"formats": ["docx","pdf"]}`（`formats` 可省略，默认两者；非空、去重、仅 `docx/pdf`） | `202 {"workbook_id","task_id"}` | 预置卷导出别名；内部复用同一创建用例，题源固定为 `preset_paper`。 |
| `POST /api/v1/workbooks` | 头：`Idempotency-Key`（必填）；体：`{"source":"preset_paper"|"exercise","source_id":uuid,"formats":[...]}` | `202 {"workbook_id","task_id"}` | 统一导出创建；练习导出使用 `source=exercise`。 |
| `GET /api/v1/workbooks` | Query：`page`（默认 1，≥1）、`size`（默认 20，1—50） | `200 {"items":[...],"total","page","size"}` | 仅本人记录，按 `created_at desc, id desc` 排序；item 含 `id`、`task_id`、`source`、`source_id`、`title`、`subject_name`、`item_count`、`replaced_count`、`formats`、`status`、`progress`、`error_code`、`error_message`、`files[]`、`created_at`、`finished_at`。 |
| `GET /api/v1/workbooks/{workbook_id}` | — | `200` 同单个 item | 详情；不返回 `snapshot`。 |
| `GET /api/v1/workbooks/{workbook_id}/download` | Query：`kind=question|answer`、`format=docx|pdf` | `200` 文件字节流与下载响应头 | 仅本人；必须任务成功且对应文件存在。 |
| `POST /api/v1/workbooks/{workbook_id}/retry` | 无体；无幂等键 | `202 {"workbook_id","task_id"}` | 仅本人且任务 `failed`。 |

响应状态映射：`status` 直接使用任务状态（`pending`/`running`/`succeeded`/`failed`）；`progress` 为 `{done,total}`；`files` 仅 `succeeded` 时有记录，每项 `{"kind","format","size_bytes","created_at"}`。

### 7.2 错误码

| 状态 | 错误码 | 触发条件 |
|---|---|---|
| 400 | `IDEMPOTENCY_KEY_REQUIRED` / `IDEMPOTENCY_KEY_INVALID` | 创建导出缺少或格式非法 `Idempotency-Key` |
| 401 | 既有认证错误码 | 未登录/令牌失效 |
| 404 | `PRESET_PAPER_NOT_FOUND` | 预置卷不存在、未上架或非 published（复用既有） |
| 404 | `EXERCISE_NOT_FOUND` | 练习不存在或不属于当前用户（复用既有） |
| 404 | `WORKBOOK_NOT_FOUND` | 导出记录不存在或不属于当前用户 |
| 404 | `WORKBOOK_FILE_NOT_FOUND` | 导出成功但请求的文件不存在/未请求该格式 |
| 409 | `IDEMPOTENCY_KEY_CONFLICT` | 同键不同请求（复用既有） |
| 409 | `PRESET_PAPER_UNAVAILABLE` | 预置卷导出前修复后已转待维护或范围失效（复用既有，提交后抛出） |
| 409 | `WORKBOOK_SOURCE_INVALID` | 练习题源未提交、已放弃、准备中或包含不可导出的快照内容 |
| 409 | `EXPORT_ACTIVE_EXISTS` | 当前用户已有排队/进行中的导出任务 |
| 409 | `WORKBOOK_STATE_INVALID` | 重试非失败任务 |
| 409 | `EXPORT_NOT_READY` | 下载时任务仍为 `pending/running` |
| 409 | `EXPORT_FAILED` | 下载时任务为 `failed`，提示重试 |
| 422 | `VALIDATION_ERROR` | `source`/`formats`/分页/`kind`/`format`/多余字段等 Schema 校验失败 |

错误响应统一 `{code, message, trace_id, details?}`；`errors.py` 注册新异常映射。任务内部失败错误码与下载失败错误码同名 `EXPORT_FAILED`，但前者存于任务记录并可在列表中展示，后者用于下载接口响应。

## 8. 前端设计

### 8.1 API 与鉴权下载

- 新建 `frontend/src/api/workbookExports.ts`:
  - 类型：`ExportFormat`、`ExportKind`、`ExportSource`、`ExportStatus`、`WorkbookExportFile`、`WorkbookExportItem`、`WorkbookExportPage`、`WorkbookExportCreated`。
  - 函数：`createWorkbookExport(source, sourceId, formats, idempotencyKey)`、`exportPresetPaper(id, formats, idempotencyKey)`、`listWorkbookExports(params)`、`getWorkbookExport(id)`、`retryWorkbookExport(id)`、`downloadWorkbookExportFile(id, kind, format)`。
- `http.ts` 增加鉴权二进制下载辅助（沿用现有 401 刷新重试逻辑）：返回 `{blob, filename}`，解析 `Content-Disposition` 的 `filename*`/`filename`；错误时按 JSON `ApiError` 抛出。前端不直接拼接公开下载地址；下载通过 Blob + 临时 `<a download>` 触发，点击后延迟 1 秒回收 object URL，避免跨浏览器取消下载或文件为空。

### 8.2 导出记录页 `/workbooks`

- 路由：`/workbooks`（名称 `workbooks`，需登录）；`AppShell.vue` 顶栏增加“导出记录”入口。
- 标题区：`section-label`“练习册导出”、`h1`“导出记录”、说明“双卷导出异步生成，完成后在此下载题目卷与答案卷。”。
- 状态：加载中 `role="status"`“正在加载导出记录…”；失败 `role="alert"` 显示 `ApiError.message` 与“重新加载”按钮；无记录空态“还没有导出记录。”并提供“去预置练习册”“去练习记录”链接。
- 列表：卡片或表格展示记录；每条显示来源中文（`预置卷`/`练习`）、标题、课程名、题量、`replaced_count > 0` 时“本卷已更新 N 道题。”、请求格式中文（`Word`/`PDF`）、状态中文（排队中/导出中/已完成/失败）、创建时间、进度 `{done}/{total}`。
  - `succeeded`：按已生成文件显示下载按钮“题目卷 Word”“题目卷 PDF”“答案卷 Word”“答案卷 PDF”（按 `files` 实际项显示，点击触发鉴权下载；下载中禁用并显示“下载中…”；失败 `role="alert"` 展示错误）。
  - `failed`：展示 `error_message` 与“重试”按钮，点击调用 `retryWorkbookExport(id)`，成功后重新加载；进行中禁用。
  - `pending/running`：显示进度并在页面挂载期间每 1.5 秒轮询 `GET /workbooks`（列表请求不重叠；终态或无进行中任务时停止；卸载时清理定时器）。
- 分页与既有历史页一致（`total > size` 时上一页/下一页）。
- 响应式：1366 / 375 / 320 三档视口无横向溢出，按钮组窄屏换行。

### 8.3 导出入口

- **预置卷详情 `/preset-papers/:id`**：在“练习条件”卡片（或独立导出区）增加格式复选框“Word（.docx）”“PDF”默认均勾选（至少选一种，否则禁用按钮并提示“请至少选择一种导出格式。”）与按钮“导出练习册”；点击调用 `exportPresetPaper(id, formats, key)`。幂等键规则：按当前 `formats` 组合生成/复用键，格式变化换新键；网络/未知失败保留同键重试；`PRESET_PAPER_UNAVAILABLE` 清空键并重新加载详情，若重新加载失败则保留原始不可用提示并补充“请返回预置书架刷新。”，不被通用加载错误覆盖（开练入口同样处理）；其他错误 `role="alert"` 展示 `ApiError.message`；成功 `router.push("/workbooks")`。提交中显示“正在创建导出任务…”并禁用按钮；导出与开练互不阻塞。
- **练习结果页 `/exercises/:id/result`**：在结果概要卡增加同样的格式复选框与“导出练习册”按钮，调用 `createWorkbookExport("exercise", id, formats, key)`；交互与错误处理同上（不触发预置重载）；成功跳转 `/workbooks`。
- **练习历史 `/history`**：仅 `status === "submitted"` 的行显示“导出”按钮（默认请求 Word+PDF，失败重试复用键），提交中显示“正在创建…”并禁用该行按钮；成功跳转 `/workbooks`；失败在页面 `role="alert"` 展示原因。按钮与“查看结果”并列，窄屏换行。
- 学生端与管理员端均可使用上述学生能力（与既有练习、预置卷一致）。

## 9. 测试与验收

### 9.1 后端单元测试（`backend/tests/unit/test_export.py`、`test_export_render.py`）

- 领域视图：`formats` 校验；五类题型答案文本格式化、等价答案、判断题；题号连续且两卷对应；来源标签；`paper_source` 标签；未作答/未知题型拒绝；控制字符清理；文件名清理与截断；特殊字符 `<class 'int'>`、`&`、引号、尖括号在 HTML 中被转义、Word 中保留原文；题目卷视图不含答案解析标签。
- HTML 模板：`autoescape=True` 转义验证；题目卷不含 `答案：`/`解析：`/`考点：`，答案卷含答案/解析/考点；`@page` 页脚与 AI 提示；`break-inside: avoid`、`break-after: avoid`、代码块等宽样式。
- Word 渲染：可被 python-docx 打开；标题、副标题、题号、选项、作答区结构；答案卷答案/解析/考点；页脚含 PAGE/NUMPAGES 域代码与 AI 提示；`code_fill` 代码段落 Consolas、灰底；题目表格行 `cantSplit`；超长题干与 40 行代码完整性。
- 产物校验：构造缺题号/泄露答案/坏 zip/空 PDF 等失败样本抛出校验异常；正常样本通过。
- 渲染器选择：伪造 `available()` 验证 WeasyPrint 优先、Chromium 回退、均不可用返回失败；Chromium 参数与临时目录清理（使用替身或真实本机浏览器的集成校验）；模拟浏览器启动器提前返回、后台线程延迟写 PDF 仍成功；文件始终不出现时在超时预算内失败；首选浏览器失败自动回退次选；临时目录清理 `PermissionError` 被容忍。

### 9.2 后端集成测试（`backend/tests/integration/test_workbook_export_api.py`）

- 创建预置卷导出：发布预置卷 → 导出 `202` → 任务与 workbook 记录写入、快照冻结；未上架/不存在 404；范围失效/无替换修复后 `maintenance` 返回 409 `PRESET_PAPER_UNAVAILABLE` 且不创建 workbook；修复替换后快照为替换后题目并记录 `replaced_count`。
- 创建练习导出：仅已提交或 `source=workbook` 的进行中练习可导出（其他进行中/已放弃 409，非本人/不存在 404）；快照冻结后修改/删除题目不影响导出内容；来源标签与标题规则。
- 幂等与并发：缺键/非法键 400；同键同请求重放返回相同 ID 且只一条 workbook/task；同键不同格式/题源 409；过期键可新建；同用户已有活动导出时新键 409 `EXPORT_ACTIVE_EXISTS`；并发生成只创建一次（`asyncio.gather` 或串行事务验证）。
- Worker 成功：请求 `["docx","pdf"]` 生成 4 个文件（真实 Word 渲染 + 真实 PDF 渲染器或可控替身；至少一个用例用真实 PDF 并用 pymupdf 验证页数与文本）；验证题号一致、题目卷无答案/解析/考点、答案卷有答案/解析/考点、AI 提示、Word 等宽字体与 `cantSplit`；`workbook_files` 与存储对象一致；任务 `succeeded`、`result`、`progress`。
- 失败与重试：注入失败渲染器/校验失败 → 任务 `failed`、无 `workbook_files`、残留键被清理；列表展示失败信息；`POST /retry` 仅 failed 允许，重试成功后同一 workbook 产出文件；非本人/非 failed 409/404。
- 超时恢复：模拟运行中心跳过期 → 过期扫描置 failed “导出超时，请重试”；重试可继续。
- 下载鉴权：本人成功下载 `200`，校验 `Content-Type`、`Content-Disposition` 中文文件名与字节内容；其他用户 404；未登录 401；任务未完成 409 `EXPORT_NOT_READY`；失败 409 `EXPORT_FAILED`；未请求格式/不存在文件 404 `WORKBOOK_FILE_NOT_FOUND`。
- 生成任务隔离：导出任务不在 `/api/v1/generation-tasks/{id}` 可见/可取消；不占用生成任务组与并发计数；既有生成任务测试保持通过。
- 列表分页、排序与归属隔离；`snapshot` 不在响应中返回。
- 迁移测试 `test_workbook_export_migration.py`。

### 9.3 前端单元测试

- `api/workbookExports.test.ts`：创建/预置导出/列表/详情/重试请求路径、头与体；下载请求头、Blob 与文件名解析；错误抛出 `ApiError`。
- `WorkbookExportView.test.ts`：加载/失败重试/空态；状态与进度、替换提示、来源/格式中文；成功记录仅展示已请求文件并调用下载；失败记录展示重试并调用重试接口后刷新；轮询启动、终态停止与卸载清理；分页；三档视口不溢出的样式类与断言（组件结构）。
- `PresetPaperDetailView.test.ts`：默认双格式勾选、取消全部禁用与提示；提交体 `formats` 与幂等键格式变化换键/失败复用/成功跳转 `/workbooks`；`PRESET_PAPER_UNAVAILABLE` 清键重载，以及重载失败时保留导出/开练原始提示。
- `utils/download.test.ts`：点击下载后不立即回收 object URL，延迟 1 秒再回收。
- `ExerciseResultView.test.ts`：导出格式选择、请求、成功跳转、错误提示。
- `HistoryView.test.ts`：仅已提交行显示导出按钮、点击默认双格式、提交中禁用、成功跳转与错误提示。
- `router/index.test.ts` / `AppShell` 相关测试：`/workbooks` 路由需登录、导航“导出记录”可见。

### 9.4 浏览器端到端（`frontend/e2e/export.spec.ts`）

1. 管理员准备 5 题已发布预置卷（复用既有管理 API 准备方式）；学生登录进入预置详情，选择 Word（或 Word+PDF，按运行耗时选择，至少覆盖 PDF 请求）→ 点击导出 → 跳转 `/workbooks` → 等待“已完成” → 下载题目卷与答案卷。
2. 学生完成一次练习并提交，结果页导出练习册（选择 Word）→ `/workbooks` 完成并下载；历史页仅已提交行有“导出”按钮并可创建导出记录。
3. 断言下载事件文件名包含 `题目卷`/`答案卷`、格式后缀（`.docx`/`.pdf`），文件非空；题目卷与答案卷大小/内容不同（后端详细内容由集成测试核验）。
4. 导出记录页在 1366 / 375 / 320 三档视口无横向溢出；刷新后记录保留；失败重试和轮询由前端单测 + 后端测试覆盖。
5. E2E 使用 `npx playwright test --trace off` 全量运行；不触发真实模型账单（沿用 `-UseFakeLlm`）。

### 9.5 完成定义

- 后端：`pytest -q` 全量通过、`ruff check app tests alembic` 通过、`mypy app` 通过（strict）。
- 前端：`npm test -- --run`、`npm run type-check`、`npm run build` 通过。
- E2E：`npx playwright test --trace off` 全量通过。
- 迁移：`0012_workbook_exports` 升级、降级到 `0011_preset_papers`、再升级测试通过。
- 独立只读审查分支差异并处理发现，审查记录写入 `docs/reviews/2026-12-24-double-volume-export-review.md`；同步 `README.md`、`docs/开发交接文档.md`、`.workbuddy/memory/2026-12-24.md`。

## 10. 风险与应对

- **PDF 环境差异**：Windows 本地 Chrome/Edge 无头渲染支持 `@page` 页脚；Linux/Docker 生产待 WeasyPrint 依赖安装与容器复测（沿用 Spike 遗留项）。渲染器端口可替换，测试同时覆盖工厂回退；本机无浏览器时请求 PDF 明确失败可重试。
- **答案泄漏**：题目卷仅从 `build_export_view(kind="question")` 构建，视图本身不携带答案解析字段；渲染后校验题目卷不得出现答案/解析/考点标签；集成与单测双重覆盖。
- **题目内容与 HTML 转义**：快照文本不可信，HTML 模板强制 `autoescape=True`；Word/PDF 以纯文本视图构建，避免 HTML 注入与内容丢失。
- **长题分页**：题目卡片 `break-inside: avoid`，但超长单题允许跨页而不丢字；自动测试包含长题干与长代码完整性断言。
- **Worker 崩溃与孤儿文件**：对象键按 workbook 固定命名，文件仅在全部校验通过后写入且数据库文件行与任务成功同事务提交；孤儿文件不可下载，重试覆盖同键。心跳超时由导出 Worker 定时扫描回收。
- **并发与幂等**：创建走 `Idempotency-Key` 与咨询锁/行锁；同用户活动导出由部分唯一索引兜底；重试行锁状态机避免重复任务。
- **既有生成链路回归**：修改 `generation_store` 的任务过滤后需跑全量生成、变式、推荐与 E2E，确保导出任务不进入生成队列、不改变原有任务状态与并发。
