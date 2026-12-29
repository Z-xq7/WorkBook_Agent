# 多格式导出与错题集导出（FR-24）独立审查与验证记录

日期：2026-12-29

范围：分支 `codex/markdown-export`（基线 `8b2c893`，计划提交 `628f28f`，实现提交 `744d59a`—`bcdf6aa` 及本轮回归修复与文档提交），覆盖：

- 用户决策（过程内两次调整，已同步设计与计划）：**取消 Anki TSV，仅新增 Markdown**；组卷/练习册/错题等**所有导出统一支持 Word、PDF、Markdown**；**错题导出由用户自主勾选题目**；导出格式**不由用户偏好驱动**，每次导出由前端自选（三个复选框/下拉），**默认仅勾选 PDF**，个人设置页不再提供默认导出格式。
- 迁移 `0019_markdown_wrong_export`：放宽 `ck_workbooks_source`、`ck_workbook_files_kind`、`ck_workbook_files_format`，并使 `workbooks.subject_id`/`source_id` 可空（跨课程错题集）。
- 后端：`ExportKind.WRONG`、`ExportFormat.MARKDOWN`（扩展名 `md`）、`ExportSource.WRONG_QUESTIONS`、`DEFAULT_EXPORT_FORMATS=(PDF,)`、`kinds_for_source`、`expected_file_count`、`ExportSnapshot.source_id: UUID | None`、`ExportMetaView.{kind_label,document_subtitle,foot_note}`、`render_markdown(view)`、`_validate_markdown`、`WrongQuestionNotFound`、`freeze_wrong_questions`、`create_wrong_export`、Worker 按来源卷别渲染与过期清理、`POST /api/v1/wrong-questions/export`、下载三格式媒体类型。
- 偏好：整体移除 `default_export_formats`（偏好 10 → 9 字段，PUT 严格校验拒绝该字段，旧 JSONB 残留键读取忽略、下次保存清除）。
- AI 助手：`build_workbook.formats` 枚举扩为 `docx/pdf/markdown`（`max_length=3`，按 docx→pdf→markdown 排序，未指定默认 PDF），提示词与 `deterministic_llm` 支持“只要/仅 markdown/md”。
- 前端：`workbookExports.ts` 三格式类型与 `createWrongQuestionsExport`；预置卷详情/练习结果页/练习历史页/错题本导出区（默认仅 PDF、不读偏好）；错题本逐题勾选与工具栏（已选 N 题、全选本页/取消全选本页、清空选择、200 题上限、跨分页保留、各类清空时机）；`WorkbookExportView` 新增来源「错题」/卷别「错题集」；`UserSettingsView` 移除默认导出格式区块。
- 测试：后端单测/集成/迁移测试、前端单元测试、`e2e/export.spec.ts` 改写与新增 `e2e/wrong-export.spec.ts`。

## 1. 审查方式

- 逐文件只读审阅分支差异：后端 `domain/export.py`、`application/{export_service,export_ports,export_worker,assistant_prompts,assistant_service}.py`、`domain/user_settings.py`、`domain/assistant.py`、`infrastructure/{workbook_export_store,workbook_export_models,deterministic_llm}.py`、`infrastructure/export/{markdown_renderer,validation,docx_renderer,templates/workbook.html.j2}`、`alembic/versions/0019_markdown_wrong_export.py`、`interfaces/http/{workbook_exports,workbook_export_schemas,app,errors}.py`；前端 `api/workbookExports.ts`、`views/{WrongReviewView,HistoryView,WorkbookExportView,PresetPaperDetailView,ExerciseResultView,UserSettingsView}.vue`、`stores/userSettings.ts`、`styles/redesign.css` 及对应测试与 E2E。
- 审查重点：三格式渲染与产物校验（Markdown 转义/围栏/UTF-8、题目卷不泄露答案、答案卷与错题集标记完整）、扩展名与下载文件名/存储键、幂等哈希与默认格式、错题冻结口径（归属校验、排序、跨课程、空作答快照、状态为已移除或已掌握、题目已停用）、Worker 进度总量/重试/过期清理键、迁移升级与降级、偏好移除后旧数据兼容、助手参数严格校验、前端勾选边界（200 上限、跨页、失效 404、移除错题、筛选/切标签清空）、默认仅 PDF 不读偏好、无障碍与窄屏溢出。

## 2. 审查结论

未发现阻断或高严重度问题。核心导出链路、幂等、迁移与旧偏好兼容正确；发现 1 项中等问题（确定性助手测试用 LLM 的跨课程考点匹配缺陷导致 E2E 回归失败，已修复并补单测）、2 项低风险和若干文档同步项（均已处理）。最终全量验证全部通过。

## 3. 问题与处置表

| 严重度 | 问题 | 根因与处置 |
|---|---|---|
| 中 | 全量 Chromium E2E 中 `e2e/assistant.spec.ts` 第 5 轮「生成 5 道关于{考点名}的练习题」未出现确认卡，页面报「所选考点不存在、已停用或不属于该课程。」；单独重跑仍失败 | **根因**：确定性假 LLM `_kp_catalog(system_text)` 在**整个系统提示词**中匹配 `代码（名称）` 后，只要名称是用户话语的子串就选用其编码。先跑后端全量 `pytest` 时，`test_document_processing.py` 会在共享测试库留下 `course-*`「处理测试课程」及名为「循环」的考点；助手 E2E 考点名「助手循环{suffix}」含「循环」，于是同时选出本课程编码与其它课程的 `loop`，`_resolve_point_codes` 在本课程下解析失败。**处置**：`_kp_catalog(system_text, subject_code)` 改为只在 `- 课程代码：{subject_code}；` 那一行内匹配，补充单测 `test_deterministic_assistant_only_uses_points_of_selected_subject`（跨课程同名子串只能命中本课程编码）。修复后单文件与全量 25 项 E2E 通过，先后跑 pytest → E2E 不再互相影响；同步写入交接文档 §13.3 与 §15 第 27 条。生产路径使用真实模型，不受该假适配器逻辑影响。 |
| 低 | `resolve_preferences` 旧实现直接合并落库 JSONB 的全部键，移除 `default_export_formats` 后旧用户读取会把该键透传给严格校验并报“不支持的偏好项” | 已修复：`resolve_preferences` 只取 `PREFERENCE_FIELDS` 内字段，旧键读取忽略、下次 PUT 后清除；新增集成测试 `test_legacy_export_format_preference_is_ignored_and_cleared`。 |
| 低 | 全量 pytest 首轮出现 1 项偶发失败：`tests/integration/test_document_processing.py::test_worker_polls_job_and_stops_gracefully` 的 `asyncio.wait_for(run_worker(), timeout=2)` 在机器高负载（同轮前段运行了长时间导出/PDF 测试）下超时 | 单独重跑 1 passed（5.52s）；随后完整重跑全量 855 项全部通过（835.31s），确认为负载下的时间阈值波动，非本轮代码问题，未改动该测试。 |
| 文档 | `README`、`docs/需求规格说明书.md`（升级 v1.7）、`docs/开发交接文档.md` 需同步三格式、错题导出、偏好 9 字段、迁移 0019、测试基线与剩余路线 | 已同步；交接文档 §5.4 改写为“练习册与错题集导出”，并更新 §1/§4/§5.10/§5.11.2/§9.2/§10/§13/§15/§16/§17/§18。`README` 与下载接口媒体类型核对一致（Starlette 对 `text/*` 自动补 `charset=utf-8`）。 |

## 4. 审查确认无问题的关键项

- **格式与默认值**：`normalize_formats(None)` 返回 `(PDF,)`；显式空列表仍 422/ValueError；去重后按 `ExportFormat` 声明顺序 docx → pdf → markdown 处理；两请求 Schema `max_length=3`、默认 `["pdf"]`；助手 `BuildWorkbookArgs.formats` 枚举与排序一致、未指定为空列表由服务层回落默认 PDF。
- **Markdown 渲染与校验**：`render_markdown` 对 HTML 实体（`& < >`）与 Markdown 元字符（`\`、`` ` ``、`*`、`_`、`[]`、`#`、`|`、`~`）转义，行首 `-`/`+`/`1.` 列表标记转义，多行段落用行尾两空格硬换行，代码块按内容最长反引号串动态取围栏（≥3 个反引号）；标题/题型/难度/来源标签为固定枚举文案；题目卷不输出答案段，答案卷与错题集输出答案/参考要点/参考答案/参考代码/解析/考点；`_validate_markdown` 严格 UTF-8 解码后用反转义文本执行 `_validate_markers`（复用既有答案标记校验），单测覆盖含反引号代码、`<script>`/实体、列表行首与空代码块。
- **错题冻结**：`freeze_wrong_questions` 按 `WrongQuestionRecord.id IN (...)` 且 `user_id` 过滤，长度不等即 `404 WRONG_QUESTION_NOT_FOUND`（缺失、他人、重复均覆盖；请求 Schema 先去重）；排序 `last_wrong_at DESC, id DESC` 后 `seq` 从 1 递增；取 `last_exercise_item_id` 对应 `exercise_items.snapshot` 经 `build_item_snapshot` 复用校验，非法快照映射 `409 WORKBOOK_SOURCE_INVALID`；按 `questions.subject_id` 去重判定单课程/多课程（`subject_name="多门课程"`、`subject_id=None`）；快照 `source_id=None` 且 `parse_export_snapshot` 对错题要求 `None`、其它来源要求 UUID；不限制错题状态（`active/removed/mastered` 均可导出）与题目状态，使用作答时快照而非当前题库。
- **幂等与进度**：错题导出哈希含 `source=wrong_questions`、排序后的 `wrong_ids` 与 `formats`，与练习册导出操作同为 `workbook.export`；同键同请求命中重放（先查幂等再冻结）；同键不同请求冲突；活动导出唯一与用户咨询锁沿用既有逻辑。进度总量 `expected_file_count(source, format_count)`：错题集 N 格式为 N，练习册为 2N；`retry_export` 重置总量同样按来源；`expire_stale_exports` 返回 `(user_id, workbook_id, source, formats)`，清理键按 `kinds_for_source(source)` 生成，工作簿缺失时回退两卷以清理干净。
- **迁移与模型**：`0019` 升级先删除/重建三条 CHECK（允许 `wrong_questions`、`wrong`、`markdown`），并将 `workbooks.subject_id`/`source_id` 改为可空，降级前校验无错题记录或清理后再恢复 NOT NULL 与原 CHECK；迁移测试覆盖升级、降级、再升级；ORM 模型约束与迁移一致。
- **偏好移除**：`UserPreferences` 与 `PreferencesUpdateRequest` 不再含 `default_export_formats`，`PREFERENCE_FIELDS`、`validate_preferences`、`resolve_preferences`、前端 `userSettings.ts`/`UserSettingsView.vue` 同步移除；预置卷详情、练习结果页、历史页均不再引用 `useOptionalUserSettings` 导出字段，默认仅 PDF，至少选一种时禁用导出；`export.spec.ts` 断言默认勾选状态与 `.docx`/`.pdf`/`.md` 下载。
- **错题本交互**：单次选择上限 `MAX_EXPORT_SELECTION=200`，全选本页在会超限时禁用并提示；跨分页保留选择，筛选/重置/切标签/移除错题/导出成功清空选择与错误；导出中禁用按钮；`404 WRONG_QUESTION_NOT_FOUND` 清空选择并重新加载列表；未选题时导出按钮禁用；错误以 `role="alert"` 展示；1366/375/320 无横向溢出（E2E 断言）。
- **助手**：`build_workbook` 工具描述、参数 Schema（`items.enum`、`maxItems=3`）、提示词（行宽合规）与确定性适配器“只要/仅 markdown/md”一致；集成测试覆盖默认 PDF 与 Markdown 确认导出确认卡与任务创建。
- **导出记录页**：`sourceLabels.wrong_questions="错题"`、`kindLabels.wrong="错题集"`、`formatLabels.markdown="Markdown"`，空态与说明更新；`source_id` 可空后前端类型与测试 fixture 同步。

## 5. 验证结果（2026-12-29 最终轮）

- 后端 `pytest`：**855 passed**（835.31s，全量单轮无失败；含 `tests/unit/test_export.py`、`test_export_render.py`、`test_assistant.py`、`test_user_settings.py`，`tests/integration/test_markdown_wrong_export_migration.py`、`test_workbook_export_api.py`、`test_user_settings_api.py`、`test_assistant_api.py` 等）。
- Ruff：`ruff check app tests alembic` 通过；mypy：`mypy app` 通过（193 个源文件）。
- 前端 Vitest：73 个文件、501 项全部通过；`npm run type-check` 与 `npm run build` 通过（仅既有单 chunk 体积提示）。
- Chromium E2E：**25 passed**（2.7m，`npx playwright test --trace off --output=test-results-e2e-20261230`，标准 `5173/8000` 端口连接测试库 + 假 Embedding/LLM；`export.spec.ts` 与新增 `wrong-export.spec.ts` 均通过；首轮 24 passed / 1 failed 即上表 assistant 失败，修复后全量重跑 25 项全过）。
- 测试库已由 Playwright `-Migrate` 升级到 `0019`；`git diff --check` 通过；`.local/run/processes.json` 已用 `processes.user.json` 恢复；沙箱测试输出目录已清理；未触碰、未提交 `docs/imports/` 与 `前端概念稿/`；未提交任何密钥或 `.local/` 内容。

## 6. Rulings 与 Deferred minors

- Ruling：错题导出排序固定 `last_wrong_at DESC, id DESC`（最近答错优先），不提供前端排序；单次上限 200，去重后计数。
- Ruling：跨课程错题集 `subject_name="多门课程"`、`subject_id`/`source_id` 为空；不创建聚合课程实体。
- Ruling：错题与练习册共用 `workbook.export` 幂等命名空间与用户级活动导出限制（同用户同时仅一个活动导出）。
- Ruling：导出格式偏好整体移除而非保留为“默认值”，每次导出默认仅 PDF；旧 JSONB 键静默忽略并在下次保存清除。
- Deferred minor（不阻塞合并）：错题导出暂不支持仅导出某几列字段或按课程拆分多卷；导出文件仍无自动过期清理；Linux/Docker 下 WeasyPrint PDF 路径待部署阶段复测；`test_worker_polls_job_and_stops_gracefully` 的 2 秒停机阈值在重负载下偏紧，后续可评估放宽或加标记，本轮不改。
