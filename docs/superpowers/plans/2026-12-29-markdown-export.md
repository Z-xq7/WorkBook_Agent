# Markdown 导出与错题导出实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为所有导出新增 Markdown 格式（练习册双卷 + 错题集单卷），新增用户勾选错题导出能力，并移除默认导出格式偏好、所有导出入口默认只勾选 PDF。

**Architecture:** 复用现有异步导出管线（`workbooks` / `workbook_files` / `generation_tasks(task_type='export')` / `app.worker` 导出循环 / `/workbooks` 记录与鉴权下载），新增 `markdown` 格式、`wrong` 卷别、`wrong_questions` 来源；迁移 0019 放宽约束并把 `workbooks.subject_id`、`source_id` 改为可空；Markdown 作为 `ExportView` 的第三个渲染器；用户偏好字段 10 → 9 移除 `default_export_formats`。

**Tech Stack:** Python 3.11 / FastAPI / SQLAlchemy 2.0 / Alembic / pytest / Ruff / mypy；Vue 3 / TypeScript / Vitest / Playwright；不新增依赖、不调用模型。

**Spec:** `docs/superpowers/specs/2026-12-29-markdown-export-design.md`

## Global Constraints

- 分支：从 `master` 的 `8b2c893` 拉 `codex/markdown-export`；任务逐个提交，完成定义见 spec §9.5。
- 不做 Anki TSV；只新增 Markdown。个人数据 JSON 导出（`GET /api/v1/me/export`）保持 JSON 不变。
- 所有文档导出格式为 `docx` / `pdf` / `markdown`（文件后缀 `docx` / `pdf` / `md`）；任一入口 `formats` 省略或 `normalize_formats(None)` 时默认 `(PDF,)`。
- 导出入口不再读取用户偏好；`default_export_formats` 从偏好（后端域、HTTP Schema、前端类型/状态/设置页）整体移除，偏好为 9 字段全量 PUT。
- 所有前端导出入口（预置卷详情、练习结果页、练习历史页、错题本、AI 助手）初始仅勾选 PDF、可勾选 Word/Markdown、至少一种。
- 错题导出只导出用户勾选的题目（`wrong_ids` 去重后 1—200，超 200 或为空 422），不存在或非本人 404 `WRONG_QUESTION_NOT_FOUND`；按 `last_wrong_at DESC, id DESC` 排序编号；创建时冻结 `exercise_items.snapshot`。
- 代码注释/文档/提交说明用汉字；提交前缀 `feat:`/`fix:`/`docs:`/`test:`；`git diff --check` 无告警。
- 测试纪律：先写失败测试并确认红灯原因；后端全量 pytest 与 E2E 串行（共用测试库 `workbook_agent_test`）；E2E 使用 `--trace off --output=<新目录>`；跑完恢复 `.local/run/processes.json`。
- 数据库红线：不碰 `workbook_agent_dev`、不改配置/密码、不读 `.local/` 值、测试清表只逐表 `DROP TABLE`（不删 `public` schema 与 `vector`）。
- 不提交 `docs/imports/`、`前端概念稿/`、`.local/`、密钥；沙箱内不执行 `git push`。

## Review Focus

- 复杂题干/选项/解析含 Markdown 元字符、HTML 标签、超长反引号串时，`.md` 内容不串格式、代码块围栏正确、校验不误报；导出的 `.md` 可被笔记系统直接打开。
- 历史异常或字段不全的 `exercise_items.snapshot` 被选入错题导出时返回 409 `WORKBOOK_SOURCE_INVALID`，不产生半成品、不 500。
- 跨课程错题的 `subject_name="多门课程"`、`subject_id/source_id` 为 `null` 时，列表/详情/下载/重试/清扫全链路不因空值报错。
- 已落库旧 `preferences` JSONB 仍含 `default_export_formats` 时读取、保存、其他偏好分区（通知/学习）保存均正常，且保存后旧键被清除。
- 错题本跨页选择、移除已选错题、404 失效 ID、200 题上限、筛选/重置/切 tab 清空选择的状态一致；`today` 页签无导出入口。

---

### Task 1 导出领域层：三格式、错题卷别与默认为 PDF

- [ ] **Step 1 写失败测试**：更新/新增 `backend/tests/unit/test_export.py`：
  - `normalize_formats(None) == (ExportFormat.PDF,)`；接受 `["markdown"]`、三格式并保持 docx→pdf→markdown 顺序；非法值报「导出格式仅支持 docx、pdf 与 markdown」。
  - `ExportKind.WRONG`、`ExportSource.WRONG_QUESTIONS`；`parse_export_snapshot` 接受 `source=wrong_questions, source_id=None`，非错题缺 `source_id` 仍报错；`to_dict` 写 `source_id: None`。
  - `build_export_view(snapshot, ExportKind.WRONG, date)`：`answer_text`/`analysis`/`kp_codes`/参考要点与参考代码齐全；`meta.kind_label=="错题集"`、`document_subtitle`、`foot_note` 正确；`question` 视图仍不含答案。
  - `kinds_for_source("wrong_questions")==(WRONG,)`、其他来源两卷；`expected_file_count("wrong_questions", 3)==3`、练习册 `==6`。
  - `build_export_filename(kind=WRONG, fmt=MARKDOWN, ...)` 以 `错题集_` 开头、`.md` 结尾；`export_storage_key` 用 `.md`。
- [ ] **Step 2 运行定向测试确认红灯**：`cd backend && ..\.venv\Scripts\python.exe -m pytest -q tests/unit/test_export.py`。
- [ ] **Step 3 实现 `backend/app/domain/export.py`**：
  - `ExportFormat` 加 `MARKDOWN = "markdown"`、`extension` 属性（`docx`/`pdf`/`md`）、`EXPORT_FORMAT_LABELS["markdown"]="Markdown"`、`DEFAULT_EXPORT_FORMATS=(ExportFormat.PDF,)`、`normalize_formats(None)` 返回默认；
  - `ExportKind` 加 `WRONG = "wrong"`、`EXPORT_KIND_LABELS["wrong"]="错题集"`；`ExportSource` 加 `WRONG_QUESTIONS = "wrong_questions"`，`normalize_source` 接受三项；
  - `ExportSnapshot.source_id: UUID | None`（`to_dict`、`parse_export_snapshot` 按来源校验）；新增 `kinds_for_source(source: str)`、`expected_file_count(source: str, format_count: int)`；
  - `ExportMetaView` 增 `kind_label`、`document_subtitle`、`foot_note`，`is_answer` 对 `answer`/`wrong` 为真；`build_export_view` 按 `kind is not ExportKind.QUESTION` 输出答案信息与 meta 文案；
  - `build_export_filename`/`export_storage_key` 使用 `fmt.extension`。
- [ ] **Step 4 运行定向测试变绿**；提交 `feat: 扩展导出领域支持 Markdown 与错题集`。

### Task 2 Markdown 渲染、产物校验与 Word/HTML 错题卷适配

- [ ] **Step 1 写失败测试**：`backend/tests/unit/test_export_render.py` 新增：
  - `render_markdown` 对七种题型 × `question`/`answer`/`wrong` 三卷别的结构（标题、元信息行、`## 第 N 题`、选项列表、答案/解析/考点、参考要点编号列表、`参考答案`/`参考代码` 围栏代码块、文末 `---` 与提示）；题目卷不含 `答案：`/`解析：`/`考点：`/`参考要点：`/`参考代码：`；答案卷/错题集标记齐全。
  - 转义：文本含 `#`、`*`、`` ` ``、`&`、`<script>` 被转义；代码内容含超长 ```` ``` ```` 时围栏自动加长且原样保留；超长题干/多行代码完整。
  - `validate_rendered_export`：坏 UTF-8、缺题号、缺 AI 提示、题目卷泄露答案、答案卷缺答案标记等样本抛 `ExportRenderFailed`；合法 Markdown 通过。
  - `render_html`/`render_docx` 对 `wrong` 视图：标题、副标题「错题集（含答案与解析）」、文末「错题集按错题最近答错时间排序」、有答案块、无作答虚线区（Word 仍 `cantSplit`/Consolas/页脚域），并通过校验。
- [ ] **Step 2 确认红灯**。
- [ ] **Step 3 实现**：
  - 新增 `backend/app/infrastructure/export/markdown_renderer.py`：`render_markdown(view: ExportView) -> bytes`（UTF-8/LF）；普通文本 `&`/`<`/`>` 实体转义 + Markdown 元字符反斜杠转义 + 换行硬换行；代码用动态长度围栏；输出 5.2 节结构。
  - `docx_renderer.py` 与 `templates/workbook.html.j2` 的标题栏、副标题、文末提示改读 `meta.kind_label`/`meta.document_subtitle`/`meta.foot_note`，其余复用 `meta.is_answer`。
  - `validation.py`：新增 `_validate_markdown`（严格 UTF-8 解码 + `_validate_markers`）；`validate_rendered_export` 覆盖 `docx`/`pdf` 三卷别与 `markdown` 三卷别，不再限制 `kind in (QUESTION, ANSWER)`；`_validate_markers` 的「非题目卷」分支直接适配 `wrong`。
- [ ] **Step 4 定向测试变绿**；提交 `feat: 新增 Markdown 导出渲染并适配错题集卷别`。

### Task 3 迁移 0019 与 ORM 约束

- [ ] **Step 1 写迁移测试**：新增 `backend/tests/integration/test_markdown_wrong_export_migration.py`（写法同 `test_workbook_export_migration.py`）：升级后 `ck_workbooks_source` 含 `wrong_questions`、`ck_workbook_files_kind` 含 `wrong`、`ck_workbook_files_format` 含 `markdown`、`workbooks.subject_id/source_id` 可空；降级到 `0018_reference_grading` 恢复旧约束与非空、两表仍存在；再升级恢复。
- [ ] **Step 2 确认红灯**。
- [ ] **Step 3 实现**：新增 `backend/alembic/versions/0019_markdown_wrong_export.py`（`revision="0019_markdown_wrong_export"`，`down_revision="0018_reference_grading"`，drop/create check constraint 与 `alter_column` 可空/非空）；同步 `infrastructure/workbook_export_models.py` 的 `subject_id: Mapped[uuid.UUID | None]`、`source_id: Mapped[uuid.UUID | None]` 与约束文案。
- [ ] **Step 4 迁移测试变绿**；提交 `feat: 新增 Markdown 与错题导出迁移`。

### Task 4 错题快照冻结、错题导出用例与 HTTP 接口（创建/幂等/列表/详情）

- [ ] **Step 1 写失败测试**：在 `backend/tests/integration/test_workbook_export_api.py` 新增（可复用现有 fixture/辅助）：
  - `POST /api/v1/wrong-questions/export` 202 返回 `{workbook_id, task_id}`；列表/详情含 `source="wrong_questions"`、`source_id=None`、`formats`、`title="错题集"`、`item_count`、`progress.total == len(formats)`；不返回 snapshot。
  - 校验：空 `wrong_ids`、超过 200、非 UUID、非法格式、多余字段 422；重复 ID 静默去重；缺/非法 `Idempotency-Key` 400；不存在/他人错题 404 `WRONG_QUESTION_NOT_FOUND` 且未创建记录；`mastered`/`removed` 与已下架题可按快照导出；快照非法（构造缺字段快照）409 `WORKBOOK_SOURCE_INVALID`。
  - 跨课程选择 `subject_name="多门课程"`，单课程取课程名；选择集对应快照按 `last_wrong_at DESC, id DESC` 排序编号。
  - 幂等：同键同集合同格式重放；同键不同 `wrong_ids` 或不同 `formats` 409；过期键可新建；已有活动导出（练习册或错题）时新键 409 `EXPORT_ACTIVE_EXISTS`；导出任务在 `/api/v1/generation-tasks/{id}` 不可见/不可取消。
  - 既有默认行为：`POST /preset-papers/{id}/export`、`POST /workbooks` 省略 `formats` 时任务 `formats == ["pdf"]`、`progress.total == 2`。
- [ ] **Step 2 确认红灯**。
- [ ] **Step 3 实现**：
  - `application/export_ports.py`：`WrongQuestionNotFound`（`code="WRONG_QUESTION_NOT_FOUND"`、`message="错题不存在"`）；`WorkbookExportItemView.source_id: UUID | None`；`WorkbookExportStorePort` 增 `freeze_wrong_questions(user_id, wrong_ids)`、`create_export(subject_id: UUID | None)`。
  - `infrastructure/workbook_export_store.py`：实现 `freeze_wrong_questions`（spec 4.1 全部规则）；`create_export` 接受 `subject_id: UUID | None`、进度总量用 `expected_file_count(source, len(formats))`；`_map_export_item`/`_progress_map` 按来源与可空 `source_id` 适配；`retry_export` 的 `progress.total` 同步用 `expected_file_count(workbook.source, len(formats))`。
  - `application/export_service.py`：`create_wrong_export(user_id, wrong_ids, formats, idempotency_key)`：规范化格式（`None`/空走 `normalize_formats`）、请求哈希 `{"source":"wrong_questions","wrong_ids":sorted,"formats":sorted}`、查幂等、冻结、`create_export`。
  - `interfaces/http/workbook_export_schemas.py`：`ExportFormatLiteral = Literal["docx","pdf","markdown"]`；既有两个请求 `formats` 默认 `["pdf"]`、`max_length=3`；新增 `WrongExportCreateRequest`（`wrong_ids: list[UUID]` 1—200 + 去重校验，`formats` 默认 `["pdf"]`）；item 响应 `source_id: UUID | None`。
  - `interfaces/http/workbook_exports.py`：新增 `wrong_export_router = APIRouter(prefix="/wrong-questions", tags=["练习册导出"])` 的 `POST /export`；`_MEDIA_TYPES` 加 `MARKDOWN: "text/markdown"`；`app.py` 注册 `wrong_export_router`；`errors.py` 注册 `WrongQuestionNotFound` 处理。
  - 同步更新既有导出集成测试中依赖旧默认格式（docx+pdf）的断言/请求体为显式格式或新默认。
- [ ] **Step 4 定向测试变绿**；提交 `feat: 支持错题勾选导出与三格式请求`。

### Task 5 Worker 三格式渲染、错题单卷与清扫/重试进度

- [ ] **Step 1 写失败测试**：`test_workbook_export_api.py` 新增：
  - 预置卷/练习导出 `formats=["docx","pdf","markdown"]`（用可控假 PDF 渲染器或真实渲染器）→ 6 个文件；`["markdown"]` → 2 个 `.md` 文件；下载 Markdown 校验 `Content-Type: text/markdown; charset=utf-8`、中文文件名含 `.md`、题目卷/答案卷内容差异与校验通过；Word/PDF 既有行为不回归。
  - 错题导出（覆盖客观题与参考评分题、所选子集、跨课程）→ Worker 生成每个格式一份 `kind="wrong"` 文件；下载内容含「错题集」、仅所选题目且顺序正确、含答案/解析/考点与参考要点/参考代码；`kind=question`/`answer` 下载 404 `WORKBOOK_FILE_NOT_FOUND`。
  - 错题导出失败 → 任务 `failed`、无 `workbook_files`、残留键清理；重试成功后同一 workbook 产出文件且 `progress.total == len(formats)`；心跳超时清扫按 `wrong` 键清理（断言清理了 `exports/.../wrong.*` 而不是 `question/answer`）。
- [ ] **Step 2 确认红灯**。
- [ ] **Step 3 实现**：
  - `application/export_worker.py`：`_render_file` 增加 `fmt is ExportFormat.MARKDOWN -> render_markdown(view)`；`process_next_export_task` 用 `kinds = kinds_for_source(snapshot.source)`，`total = len(kinds) * len(formats)`；`_expire_and_cleanup` 按 `kinds_for_source(source)` 生成清理键。
  - `infrastructure/workbook_export_store.py`：`expire_stale_exports` 返回项增加 `source`（`(user_id, workbook_id, source, formats)`），查询取 `workbook.source`。
- [ ] **Step 4 定向测试变绿**；提交 `feat: Worker 支持 Markdown 与错题集单卷导出`。

### Task 6 移除用户偏好 `default_export_formats`

- [ ] **Step 1 写失败测试**：
  - `backend/tests/unit/test_user_settings.py`：`PREFERENCE_FIELDS` 为 9 项且不含 `default_export_formats`；`to_dict` 无该键；严格校验传含该键的映射报「不支持的偏好项」；`resolve_preferences` 对含旧键的已落库 JSON 正常返回 9 字段偏好（忽略旧键）。
  - `backend/tests/integration/test_user_settings_api.py`：`PUT /api/v1/me/preferences` 9 字段 200/保存成功；带 `default_export_formats` 422；`GET /api/v1/me/settings` 偏好不含该键；预置旧 JSONB 含 `default_export_formats` 时读取正常、保存学习偏好后库内旧键消失且通知偏好保存不受影响。
- [ ] **Step 2 确认红灯**。
- [ ] **Step 3 实现**：
  - `domain/user_settings.py`：删除 `ExportFormat`、`_preference_formats`、`UserPreferences.default_export_formats` 及 `to_dict` 对应项；`validate_preferences` 不再解析；`resolve_preferences` 合并时只取 `PREFERENCE_FIELDS` 内的键（忽略未知旧键，严格 PUT 仍由 `validate_preferences` 拒绝未知字段）。
  - `interfaces/http/user_settings_schemas.py`：`PreferencesUpdateRequest` 删除 `default_export_formats`。
  - 更新既有测试 fixture 中 10 字段的偏好请求体（如 `tests/integration/test_reference_grading_api.py` 等）；同步检查 `user_settings` 相关服务/存储无残留引用。
- [ ] **Step 4 定向测试变绿**；提交 `feat: 移除默认导出格式偏好字段`。

### Task 7 AI 助手导出格式扩展与默认 PDF

- [ ] **Step 1 写失败测试**：`backend/tests/unit/test_assistant.py`、`backend/tests/integration/test_assistant_api.py`：
  - `BuildWorkbookArgs` 接受 `["markdown"]` 与三格式组合、去重、按 docx→pdf→markdown 规范化；工具 JSON Schema `enum` 含三项、`maxItems=3`；`_FORMAT_LABELS["markdown"]=="Markdown（.md）"`。
  - `build_workbook` 省略 `formats` 时确认卡与执行结果格式为 PDF（`formats=["pdf"]`，导出任务 `formats==["pdf"]`）；传 `["markdown"]` 时走导出任务且 `formats==["markdown"]`。
  - 既有助手测试中默认双格式断言更新为 PDF。
- [ ] **Step 2 确认红灯**。
- [ ] **Step 3 实现**：
  - `domain/assistant.py`：`BuildWorkbookArgs.formats: list[Literal["docx","pdf","markdown"]]`（`max_length=3`），validator 去重并按 docx→pdf→markdown 规范化；工具描述与 schema 更新（三项 enum、maxItems 3）。
  - `application/assistant_service.py`：`_FORMAT_LABELS` 加 `markdown`；`_workbook_plan` 继续用 `normalize_formats(list(parsed.formats) or None)`（默认已为 PDF）；确认卡/执行流沿用 formats。
  - `application/assistant_prompts.py`：`build_workbook` 说明改为 Word/PDF/Markdown 导出、未指定默认 PDF。
  - `infrastructure/deterministic_llm.py`：识别「只要 markdown/仅 markdown/只要 md」→ `formats=["markdown"]`（供单测/E2E 使用）。
- [ ] **Step 4 定向测试变绿**；提交 `feat: 助手组卷导出支持 Markdown 并默认 PDF`。

### Task 8 前端导出 API 类型与导出记录页

- [ ] **Step 1 写失败测试**：`frontend/src/api/workbookExports.test.ts`、`frontend/src/views/WorkbookExportView.test.ts`：
  - 类型三格式/来源/卷别；`createWrongQuestionsExport(ids, formats, key)` 调用 `POST /wrong-questions/export` 带 `Idempotency-Key` 与 `{wrong_ids, formats}`；`source_id` 允许 `null`。
  - 导出记录页展示「错题 · 多门课程」、格式「Markdown」、错题集只显示已生成格式的下载按钮；原有加载/轮询/分页/重试用例通过。
- [ ] **Step 2 确认红灯**。
- [ ] **Step 3 实现**：`api/workbookExports.ts` 类型与函数；`WorkbookExportView.vue` 字典与文案（说明、空态）；同步既有单测断言。
- [ ] **Step 4 定向测试变绿**；提交 `feat: 前端导出接口与记录页支持 Markdown 错题集`。

### Task 9 前端练习册导出入口改三格式自选默认 PDF

- [ ] **Step 1 写失败测试**：`PresetPaperDetailView.test.ts`、`ExerciseResultView.test.ts`、`HistoryView.test.ts`：
  - 三处默认仅勾选 PDF（不受任何偏好影响）；可勾选 Word/Markdown；全部取消时禁用并提示；提交体按 docx→pdf→markdown 顺序；格式变化换幂等键、失败复用、成功跳转 `/workbooks`。
  - 历史页导出格式复选框组默认 PDF、改格式清空幂等键缓存、行内导出体随所选格式、未提交行无导出按钮。
- [ ] **Step 2 确认红灯**。
- [ ] **Step 3 实现**：
  - `PresetPaperDetailView.vue`、`ExerciseResultView.vue`：删除 `userSettings` 中导出默认格式相关引用/`exportTouched`/watch（视图中若不再使用 `userSettings` 则删除对应导入）；`exportWord=false`、`exportPdf=true`、`exportMd=false`；增加 Markdown 复选框与收集/提示文案。
  - `HistoryView.vue`：筛选栏增加 Word/PDF/Markdown 复选框组（默认仅 PDF、至少一种）、所选格式计算、改格式时 `exportKeys.clear()`、行内导出提交所选格式。
  - 同步受影响测试 fixture（删除 `default_export_formats` 注入）。
- [ ] **Step 4 定向测试变绿**；提交 `feat: 练习册导出入口支持三格式自选并默认 PDF`。

### Task 10 前端设置页与偏好字段移除

- [ ] **Step 1 写失败测试**：`frontend/src/api/userSettings.test.ts`、`stores/userSettings.test.ts`、`views/UserSettingsView.test.ts`：
  - 偏好对象/默认对象不含 `default_export_formats`；响应含旧键时忽略且解析成功；`GET`/`PUT` 请求体 9 字段；设置页不再渲染「默认导出格式」标题与复选框，学习偏好保存请求体不含该字段。
  - 其他引用该字段的测试 fixture（`StudentHomeView.test.ts` 等）同步清理。
- [ ] **Step 2 确认红灯**。
- [ ] **Step 3 实现**：`api/userSettings.ts` 删除类型/常量/字段/解析/默认；`stores/userSettings.ts` 默认偏好删字段；`UserSettingsView.vue` 删除 `formats` 表单状态、`toggleFormat`、模板 fieldset、保存与重置合并逻辑中的相关项。
- [ ] **Step 4 定向测试变绿**；提交 `feat: 个人设置移除默认导出格式偏好`。

### Task 11 错题本勾选、导出区与样式

- [ ] **Step 1 写失败测试**：`frontend/src/views/WrongReviewView.test.ts` 新增（spec §9.3）：
  - 每张卡片渲染复选框并可切换；全选本页/取消全选本页、清空选择；跨分页保留；应用筛选/重置/切今日复习清空；移除错题成功后取消勾选；200 题上限（未选禁用、全选超限禁用并提示）；`today` 页签无导出区。
  - 格式复选框 Word/PDF/Markdown 初始仅 PDF；全部取消禁用导出并提示；`导出所选错题（N）` 在 N=0/无格式/提交中禁用；提交中显示「正在创建导出任务…」；携带正确 `wrong_ids`/`formats`/幂等键，选择或格式变化换键、失败复用同键；成功 `router.push("/workbooks")`；错误 `role="alert"`；`WRONG_QUESTION_NOT_FOUND` 清空选择并重载当前页。
- [ ] **Step 2 确认红灯**。
- [ ] **Step 3 实现**：`WrongReviewView.vue` 增加选择状态与工具栏/导出区、`createWrongQuestionsExport` 调用与错误处理；样式补在现有错题页样式所在文件（检查 `redesign.css` / `base.css` 既有 `.wrong-*` 与 `.export-*` 位置），保证 1366/375/320 不横向溢出；`api/workbookExports.ts` 复用。
- [ ] **Step 4 定向测试变绿**；提交 `feat: 错题本支持勾选题目并导出错题集`。

### Task 12 E2E、全量回归、独立审查与文档同步

- [ ] **Step 1 E2E**：更新 `frontend/e2e/export.spec.ts` 覆盖 6 格式组合与 `.md` 下载；新增 `frontend/e2e/wrong-export.spec.ts`（错题本勾选部分错题、留至少 1 道不选、选 Markdown+另一格式、导出、在 `/workbooks` 下载并断言文件名/大小、返回错题本选择已清空、历史页格式选择导出、三档视口无横向溢出、全程假 LLM）。更新 `frontend/e2e/user-settings.spec.ts` 中旧偏好字段。
- [ ] **Step 2 静态与单测**：后端 `..\.venv\Scripts\python.exe -m pytest -q`、`ruff check app tests alembic`、`mypy app`；前端 `npm test -- --run`、`npm run type-check`、`npm run build`。
- [ ] **Step 3 E2E 全量**：`cd frontend && npx playwright test --trace off --output=test-results-e2e-20261229`（串行，跑前确认无 pytest 在跑；跑完恢复 `.local/run/processes.json`）。
- [ ] **Step 4 独立审查**：新开只读审查分支差异与 spec 对照，修复发现并重跑定向 + 全量受影响测试；写入 `docs/reviews/2026-12-29-markdown-export-review.md`（高/中/低与处置）。
- [ ] **Step 5 文档同步**：`docs/需求规格说明书.md`（FR-24 去 Anki 改 Markdown+勾选、FR-09-03 三格式、NFR-13 三渲染器、偏好 9 字段相关描述）、`README.md`、`docs/开发交接文档.md`、`.workbuddy/memory/2026-12-29.md`（追加本次日志）；核对旧描述无残留 Anki/默认导出格式偏好。
- [ ] **Step 6 提交与合并**：`git diff --check`、分主题提交（或合为提交）、`git switch master`、`git merge --ff-only codex/markdown-export`、`git push origin master`（沙箱外执行）；确认工作区只余用户原有的 `docs/imports/`、`前端概念稿/`。
