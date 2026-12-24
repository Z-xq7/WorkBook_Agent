# Word/PDF 双卷导出实施计划

依据 `docs/superpowers/specs/2026-12-24-double-volume-export-design.md`，从 `master` 的 `f7f6d01` 拉出 `codex/double-volume-export`。不新增前端依赖，后端新增 `jinja2`，不调用模型。

## Task 1 数据模型、迁移与任务隔离

- 新增 `backend/app/infrastructure/workbook_export_models.py`：`WorkbookRecord`（`workbooks`）、`WorkbookFileRecord`（`workbook_files`），列、检查约束、唯一约束与索引按设计 3.1/3.2。
- 新增迁移 `backend/alembic/versions/0012_workbook_exports.py`，`down_revision = "0011_preset_papers"`；降级只移除两张新表及其索引。
- 修改 `SqlAlchemyGenerationTaskStore`：`get_task_for_user`、`cancel_task`、`claim_task`、`heartbeat`、`finalize_task`、`expire_stale_tasks`、`_task_for_worker` 与队列/并发统计限定 `task_type IN ('generate','variant')`；全局并发只统计生成组。
- 新增 `backend/tests/integration/test_workbook_export_migration.py`：升级、降级、再升级与约束/索引断言。

## Task 2 导出领域与渲染基础设施

- 新增 `backend/app/domain/export.py`：`ExportKind`、`ExportFormat`、`ExportSource`、`ExportItemSnapshot`、`ExportSnapshot`（JSON 序列化与结构校验）、`ExportView`/`ExportViewItem`、`build_export_view`、答案文本格式化、考点排序、控制字符清理、文件名清理与生成。
- 新增 `backend/app/infrastructure/export/`：
  - `templates/workbook.html.j2`（Jinja2 `autoescape=True`，A4/@page 页脚、题目卡片、答案块、作答虚线、代码等宽）；
  - `html_renderer.py`（`render_html(view)`）；
  - `docx_renderer.py`（`render_docx(view)`，微软雅黑/Consolas、`cantSplit` 题目表、PAGE/NUMPAGES 域页脚、答案/解析/考点仅答案卷）；
  - `pdf_renderer.py`（`WeasyPrintPdfRenderer`、`ChromiumPdfRenderer`、`create_pdf_renderer(settings)`，临时目录与超时清理）；
  - `validation.py`（`validate_rendered_export(kind, format, data, view)` 与 `ExportRenderFailed`）。
- 新增 `backend/tests/unit/test_export.py`、`test_export_render.py`：视图/格式化/转义/文件名、Word 与 HTML 内容、真实 Chromium PDF 校验、校验器坏样本。

## Task 3 快照冻结、存储与导出服务

- 新增 `backend/app/application/export_ports.py`：异常、`WorkbookExportCreated`、`WorkbookExportItemView`、`WorkbookExportFileView`、`WorkbookExportPage`、`WorkbookDownloadView`、`PdfRenderer`、`ObjectStorage` 协议。
- 扩展 `SqlAlchemyPresetPaperStore.freeze_export_snapshot(paper_id, now)`：行锁、`_repair_locked`、提交后、当范围失效或非 published 时由服务层抛 `PresetPaperUnavailable`；正常返回修复后快照与 `replaced_count`。
- 新增 `backend/app/infrastructure/workbook_export_store.py`：
  - `freeze_exercise(user_id, exercise_id)`：仅已提交；读取 `exercise_items.snapshot`，标题/难度配比/来源标签；
  - `find_idempotency`、`create_export`（咨询锁、幂等重放/冲突、活动导出检查、任务/记录/幂等写入、唯一冲突映射）；
  - `list_exports`、`get_export`（分页、排序、文件、嵌套 select 避免 N+1）；
  - `retry_export`（行锁状态机，重置同一任务）；
  - `get_download`（归属、状态、文件存在）。
- 新增 `backend/app/application/export_service.py`：格式与幂等哈希、创建（先查重放→冻结快照→落库）、列表/详情/重试/下载。
- 依赖注入：`get_export_service`；`Settings.export_browser_path` 可选配置。

## Task 4 导出 Worker

- 新增 `backend/app/application/export_worker.py`：`process_next_export_task` 与 `run_export_worker`。
  - 领取 `task_type='export'` pending 任务（`FOR UPDATE SKIP LOCKED`）；加载快照后关闭会话渲染；
  - 构建两卷视图，按格式渲染、校验；心跳更新；逐文件更新 `progress.done`；
  - 全部成功先写对象存储键 `exports/{user_id}/{workbook_id}/{kind}.{format}`，单事务写 `workbook_files` 与任务成功；
  - 失败/丢失所有权清理已写键并置失败、安全中文消息；`EXPORT_FAILED`；
  - 过期扫描：心跳超时或 `timeout_at` 过期置失败“导出超时，请重试”，清理潜在键。
- 修改 `backend/app/worker.py`：以第三个并发任务启动 `run_export_worker`。

## Task 5 HTTP 接口与错误

- 新增 `backend/app/interfaces/http/workbook_export_schemas.py`、`workbooks_export.py`：预置卷导出别名、统一创建、列表、详情、下载、重试；`Idempotency-Key`；`formats` 默认双格式并去重排序；下载响应头与中文文件名。
- 修改 `app.py` 注册路由；`errors.py` 映射 `WORKBOOK_NOT_FOUND`、`WORKBOOK_FILE_NOT_FOUND`、`WORKBOOK_SOURCE_INVALID`、`EXPORT_ACTIVE_EXISTS`、`WORKBOOK_STATE_INVALID`、`EXPORT_NOT_READY`、`EXPORT_FAILED`。
- 新增 `backend/tests/integration/test_workbook_export_api.py`：创建/幂等/冲突/活动限制、预置修复与 409、练习状态与快照隔离、Worker 成功（真实 Word+PDF）、失败重试、超时恢复、下载鉴权与响应头、列表分页隔离、不返回 snapshot、生成任务隔离。

## Task 6 前端与端到端

- `frontend/src/api/http.ts`：鉴权二进制下载辅助（401 刷新重试、解析 `Content-Disposition`、Blob/文件名校验、错误转 `ApiError`）。
- 新增 `api/workbookExports.ts`、`views/WorkbookExportView.vue`、路由 `/workbooks` 与顶栏“导出记录”入口；轮询、失败重试、下载中状态、分页、空态/错误态。
- 修改 `PresetPaperDetailView.vue`、`ExerciseResultView.vue`、`HistoryView.vue`：格式勾选（默认 Word+PDF、至少一种）、幂等键复用/换键、成功跳转导出记录、错误提示；历史页仅已提交行可导出。
- 单测：`workbookExports.test.ts`、`WorkbookExportView.test.ts`、更新三视图与 `http.test.ts`、路由/导航测试。
- 新增 `frontend/e2e/export.spec.ts`：预置卷与已提交练习导出、等待完成、下载题目卷/答案卷并校验文件名与非空、三档视口无横向溢出。

## Task 7 全量回归、独立审查与文档

- 后端 `pytest -q`、`ruff check app tests alembic`、`mypy app`；迁移升降级往返。
- 前端 `npm test -- --run`、`npm run type-check`、`npm run build`。
- `npx playwright test --trace off` 全量通过。
- 独立只读审查分支差异，修复发现并写 `docs/reviews/2026-12-24-double-volume-export-review.md`。
- 同步 `README.md`、`docs/开发交接文档.md`、`.workbuddy/memory/2026-12-24.md`；`git diff --check`、提交、快进合并 `master` 并推送。
