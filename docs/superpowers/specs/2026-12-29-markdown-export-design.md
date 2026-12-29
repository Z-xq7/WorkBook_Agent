# Markdown 导出与错题导出设计

日期：2026-12-29

依据：`docs/需求规格说明书.md`（FR-09-03、FR-09-04、FR-09-05、FR-24、NFR-13）、`docs/概要设计说明书.md` 5.12 导出模块设计与 13.1 功能级扩展点 E-06、`docs/superpowers/specs/2026-12-24-double-volume-export-design.md`，以及用户 2026-12-29 明确调整：**不做 Anki TSV 导出，只新增 Markdown 格式；所有导出（组卷导出、错题导出等）统一支持 Word / PDF / Markdown 三种格式；错题导出由用户自主勾选要导出的题目；导出格式不再由用户偏好驱动，每次导出都由用户在前端自主选择，初始默认只选 PDF，个人设置页不再提供默认导出格式**。

> 本设计覆盖旧口径：FR-24-01 的「错题导出 Anki 卡片（TSV）」取消，改为「错题导出 Markdown 且由用户勾选题目」；FR-09-03 的「Word / PDF / Anki 三种输出」改为「Word / PDF / Markdown 三种输出」；`default_export_formats` 用户偏好字段整体移除（偏好字段 10 → 9），导出入口不再读取偏好。

## 1. 目标

1. 新增 Markdown（`.md`）导出格式，作为 `ExportView` 的第三个渲染器，与 Word、PDF 共用同一不可变快照、同一视图模型与同一套题号/答案文本规则（FR-24-03）。
2. 练习册导出（预置卷详情、练习结果页、练习历史页、AI 学习助手「组卷并导出」）与错题导出均支持 `docx`、`pdf`、`markdown` 三种格式任选非空子集。
3. 错题本页面新增「错题导出」：用户在错题卡片上自主勾选题目、选择格式，异步生成一份「错题集」文档（每个所选格式一个文件），进入现有 `/workbooks` 导出记录，支持进度轮询、失败重试与登录鉴权下载。

### 1.1 已确认取舍

| 主题 | 选择 | 说明 |
|---|---|---|
| 导出链路 | 复用现有异步导出管线 | 错题导出沿用 `workbooks`、`workbook_files`、`generation_tasks(task_type='export', task_group='export')`、导出 Worker、`Idempotency-Key` 幂等、活动任务唯一限制、失败重试、`/workbooks` 导出记录与鉴权下载；不新建第二套导出流程。 |
| 新增格式 | 只加 Markdown，不做 Anki | 用户 2026-12-29 决定取消 Anki TSV。 |
| 错题选择方式 | 用户自主勾选题目 | 错题卡片增加复选框；未选任何题时禁止导出；按所选 `wrong_questions.id` 冻结，不再按筛选条件全量导出。 |
| 错题导出卷数 | 单卷「错题集」 | 新增导出类型 `kind=wrong`，每个所选格式生成一份文件；练习册仍为题目卷 + 答案卷两卷。 |
| 错题导出的 `ExportView` | 复用答案卷视图语义 | 错题集每道题同时展示题干、选项、答案与解析、考点；与答案卷共用 `ExportView`，仅标题、副标题、文末提示按类型区分。 |
| 练习册 Markdown 卷数 | 题目卷 + 答案卷两份 `.md` | 与 Word/PDF 同构，题号严格对应，复用同一 `ExportRender` 流程（`2 × len(formats)` 个文件）。 |
| 跨课程错题 | 允许 | 错题本本身不按课程过滤；所选错题同属一门课程时 `subject_id` 取该课程、`subject_name` 取课程名，跨课程时 `subject_id` 为空、`subject_name` 固定为「多门课程」。 |
| 格式选择方式 | 每次导出由用户在前端自主选择 | 每个导出入口都提供 Word（.docx）/ PDF / Markdown（.md）三个选择框（或下拉），初始默认只勾选 PDF；不记忆上次选择、不读用户偏好。 |
| 用户偏好 | 移除 `default_export_formats` | 偏好字段由 10 个减为 9 个；个人设置页删除「默认导出格式」区块；接口与前端默认值均改为单一 PDF。旧已保存 JSONB 中残留的 `default_export_formats` 键在读取时忽略，下一次保存偏好后自然清除，不需要数据迁移。 |
| 个人数据导出 | 不在此范围 | `GET /api/v1/me/export` 是 JSON 个人数据导出，不是文档导出，保持 JSON 不变。 |

### 1.2 不在本期

- Anki TSV 导出、Anki 双向同步、卡片模板自定义。
- 错题按当前筛选条件一键全量导出（必须勾选题目）。
- 错题集输出错次、错因、最近一次作答等额外字段（沿用统一 `ExportView`，只含题干、选项、答案、解析、考点与题型/难度标签）。
- 导出文件自动过期清理（`workbook_files.expires_at` 继续保留为空）、10 分钟 HMAC 短链、导出任务取消接口、同参数复用已有文件。
- 错题导出单独的任务队列或单独的历史页面；错题导出与练习册导出共享「同一用户同时仅一个活动导出任务」限制。
- 教师端导出、Markdown 自定义模板或主题。
- 用户级默认导出格式偏好、记住上次所选格式（偏好字段已移除）。

### 1.3 方案取舍（为什么这样做）

- **复用导出管线 vs 独立同步接口**：独立同步接口实现快，但会绕开异步任务、导出历史、失败重试与任务超时回收，也要另写一套下载鉴权与幂等。错题导出可能涉及 PDF 渲染（较慢）和选中题目被移出错题本等并发场景，复用现有 Worker 与记录更稳，迁移只需放宽三处检查约束并允许两列可空。
- **新格式进 `ExportFormat` 枚举 vs 另一条 Markdown 专用链路**：进入统一枚举后，请求 Schema、助手、Worker、重试、下载文件名、前端类型全部走既有分支，符合 FR-24-03「新增格式只需增加一个渲染器实现」与 E-06 扩展点。
- **错题单卷 `kind=wrong` vs 复用题目卷/答案卷**：错题集天然是「题目 + 答案 + 解析」一体的复习资料，复用 `answer` 类型会让界面显示「答案卷」且下载按钮语义错误；新增 `wrong` 类型并在数据库约束中放开，代价小、语义清楚。

## 2. 总体结构与分层

沿用四层单向依赖，所有改动落在既有导出模块内，不新建模块：

| 层 | 修改 | 职责 |
|---|---|---|
| 领域层 | `backend/app/domain/export.py` | `ExportFormat` 新增 `markdown`（扩展名 `md`、标签 `Markdown`）；`ExportKind` 新增 `wrong`（标签「错题集」）；`ExportSource` 新增 `wrong_questions`；`ExportSnapshot.source_id` 允许为空（仅错题集）；`ExportMetaView` 增加 `kind_label`、`document_subtitle`、`foot_note`，`is_answer` 对 `answer` 与 `wrong` 均为真；`normalize_formats` 接受三格式且 `None` 默认 `(PDF,)`（默认 PDF）；新增 `kinds_for_source(source)` 与 `expected_file_count(source, formats)` 供 Worker 与存储共用；文件名与对象键按格式扩展名生成。 |
| 领域层（偏好） | `backend/app/domain/user_settings.py` | 删除偏好中的 `ExportFormat` 与 `default_export_formats` 字段及 `_preference_formats`（偏好从 10 字段减为 9 字段）；读取已落库 JSON 时忽略未知旧键，保存时不再写出该字段；PUT 严格校验拒绝未知字段。 |
| 应用层 | `backend/app/application/export_ports.py`、`export_service.py`、`export_worker.py` | 端口新增 `freeze_wrong_questions`、`create_export(subject_id: UUID | None)`、`create_wrong_export`；Worker 按题源决定渲染卷别（练习册两卷、错题集单卷）、新增 Markdown 渲染分支与超时清扫键计算。 |
| 基础设施层 | `backend/app/infrastructure/workbook_export_models.py`、`workbook_export_store.py`、`infrastructure/export/markdown_renderer.py`（新）、`docx_renderer.py`、`templates/workbook.html.j2`、`validation.py` | ORM 与迁移对齐；错题快照冻结与错题导出创建/重试/列表/下载适配；Markdown 渲染器；Word/HTML 模板按卷别输出标题、副标题、文末提示；产物校验新增 Markdown 校验与 `wrong` 卷别校验。 |
| 接口层 | `backend/app/interfaces/http/workbook_exports.py`、`workbook_export_schemas.py`、`app.py` | 新增 `POST /api/v1/wrong-questions/export`；格式字面量扩为三格式与 `max_length=3`；下载 `kind` 支持 `wrong`、`format` 支持 `markdown`；响应 `source_id` 允许为空；注册新路由。 |
| 助手 | `backend/app/domain/assistant.py`、`application/assistant_service.py`（及提示词中提及导出格式处） | `build_workbook` 工具 `formats` 枚举扩为三格式、`maxItems=3`、去重与规范化；确认卡格式标签增加 `markdown`。 |
| 前端 | `frontend/src/api/workbookExports.ts`、`api/userSettings.ts`、`stores/userSettings.ts`、`views/WorkbookExportView.vue`、`PresetPaperDetailView.vue`、`ExerciseResultView.vue`、`HistoryView.vue`、`WrongReviewView.vue`、`UserSettingsView.vue`、样式文件与对应 `*.test.ts` | 三格式类型与文案；导出记录页识别 `wrong`/`markdown`/`wrong_questions`；所有导出入口提供三格式选择且默认只选 PDF；错题本勾选与导出区；个人设置页删除「默认导出格式」区块并从偏好类型/解析/默认值中移除该字段；响应式样式。 |
| 迁移 | `backend/alembic/versions/0019_markdown_wrong_export.py`（新） | 放宽检查约束、允许 `workbooks.subject_id`/`source_id` 为空。 |

依赖与配置：不新增任何 Python/前端依赖，不调用模型，不新增环境变量。

## 3. 数据模型与迁移

新增迁移 `backend/alembic/versions/0019_markdown_wrong_export.py`，`revision = "0019_markdown_wrong_export"`，`down_revision = "0018_reference_grading"`。

### 3.1 约束与列变更

| 对象 | 变更 | 说明 |
|---|---|---|
| `workbooks.ck_workbooks_source` | 检查集合扩为 `('preset_paper','exercise','wrong_questions')` | 新增错题导出记录。 |
| `workbooks.subject_id` | `NOT NULL` 取消（可空，外键 `fk_workbooks_subject` 保留） | 跨课程错题集没有单一课程。 |
| `workbooks.source_id` | `NOT NULL` 取消 | 错题集不对应单个来源实体。 |
| `workbook_files.ck_workbook_files_kind` | 检查集合扩为 `('question','answer','wrong')` | 错题集单卷。 |
| `workbook_files.ck_workbook_files_format` | 检查集合扩为 `('docx','pdf','markdown')` | 新增 Markdown 格式。 |
| 唯一约束 `uq_workbook_files_kind_format` | 不变 | `(workbook_id, kind, format)` 天然适配单卷错题集。 |

迁移写法沿用 `0018_reference_grading` 的 `op.drop_constraint` + `op.create_check_constraint` 模式；ORM 模型 `WorkbookRecord.subject_id`、`source_id` 改为 `Mapped[uuid.UUID | None]`，检查约束文案同步修改。降级按相反顺序恢复原约束与非空（仅在无新格式/新来源数据时可降级，迁移测试在空库上验证升级 → 降级 → 再升级）。

### 3.2 快照结构

复用现有 `workbooks.snapshot` 结构，仅两处放宽：

- `source` 可为 `"wrong_questions"`；
- 错题集的 `source_id` 为 `null`（其余来源仍为 UUID 字符串）。

`ExportSnapshot` 的 `source_id` 类型改为 `UUID | None`；`parse_export_snapshot` 对 `wrong_questions` 要求 `source_id` 为 `None`，对其他来源仍要求合法 UUID；`to_dict()` 原样写出 `null`。其余 `title`、`subject_name`、`difficulty_mix`、`replaced_count`、`items` 字段与题目快照字段完全复用，不新增字段。

### 3.3 迁移测试

新增 `backend/tests/integration/test_markdown_wrong_export_migration.py`（写法同 `test_workbook_export_migration.py`）：`upgrade head` 后五处约束/可空状态正确；`downgrade 0018_reference_grading` 后两表仍存在、旧约束与 `NOT NULL` 恢复；再次 `upgrade head` 恢复新结构。

## 4. 题源与快照冻结

### 4.1 错题集题源（新增）

`SqlAlchemyWorkbookExportStore.freeze_wrong_questions(*, user_id, wrong_ids: Sequence[UUID]) -> tuple[ExportSnapshot, UUID | None]`：

1. 去重后的 `wrong_ids` 必须非空（Schema 已保证 1—200 个）；按 `(id, user_id)` 查询 `wrong_questions` 并连接 `exercise_items`（`last_exercise_item_id`）与 `questions`（取 `question.subject_id`）。
2. 任一 ID 不存在、不属于当前用户（含其他用户的错题）时统一抛 `WrongQuestionNotFound` → `404 WRONG_QUESTION_NOT_FOUND`（文案「错题不存在」），不暴露其他用户数据。错题状态为 `active`/`mastered`/`removed` 均可导出；题目当前状态不作限制（已下架题也按快照导出，与错题本展示「题目已下架」一致）。
3. 排序：按 `wrong_questions.last_wrong_at DESC, wrong_questions.id DESC`（与错题本列表一致），题号 `seq = 1..N` 连续编号；与请求里 `wrong_ids` 顺序无关。
4. 逐条读取 `exercise_items.snapshot`，调用现有 `build_item_snapshot` 冻结题干、选项、答案、解析、难度、Bloom、全部考点编码与主考点（`paper_source` 传 `None`）；快照字段缺失或不合法（历史异常快照等）抛 `WorkbookSourceInvalid("当前错题内容不支持导出")` → `409 WORKBOOK_SOURCE_INVALID`，不创建导出记录。
5. 课程归属：统计所选错题（按 `questions.subject_id`）涉及的不同课程；仅一门时 `subject_id` 取该课程 ID、`subject_name` 取 `subjects.name`；多门时 `subject_id = None`、`subject_name = "多门课程"`。
6. 生成快照：`title = "错题集"`、`source = "wrong_questions"`、`source_id = None`、`replaced_count = 0`、`difficulty_mix = format_difficulty_counts(...)`（同练习导出格式，如「基础 2 题 / 提高 1 题 / 综合 0 题」）、`items` 为上述冻结条目。

### 4.2 既有题源

- 预置卷、已提交练习的冻结逻辑不变，仍只产出来源 `preset_paper` / `exercise` 与两卷（`question`、`answer`）。
- 卷别由来源决定：`wrong_questions` → `(ExportKind.WRONG,)`；其余 → `(ExportKind.QUESTION, ExportKind.ANSWER)`。该规则收口在领域函数 `kinds_for_source(source)`，Worker、存储进度、超时清扫共同调用，避免三处各写一遍。

### 4.3 创建错题导出与幂等

操作名仍为 `workbook.export`（同一用户维度的幂等记录、同一活动任务限制）。请求哈希对规范化 JSON 计算 SHA-256：

```json
{"source": "wrong_questions", "wrong_ids": ["<按字符串排序的所选 ID>"], "formats": ["<按枚举顺序的格式>"]}
```

1. 复用 `find_idempotency`：24 小时内同键同请求重放 `{workbook_id, task_id}`（202）；同键不同选择或不同格式返回 `409 IDEMPOTENCY_KEY_CONFLICT`。
2. 冻结错题快照（见 4.1）后调用 `create_export`：咨询锁与行锁顺序、活动导出检查、`generation_tasks` 与 `workbooks`、`idempotency_records` 的创建流程与现有创建完全一致；`params = {"workbook_id", "formats"}`；`progress = {"done": 0, "total": len(formats)}`；`workbooks.subject_id` 可为空。
3. 任一失败（404/409）不落库、不占用幂等键；`EXPORT_ACTIVE_EXISTS` 与练习册导出共用同一限制。

## 5. 渲染与排版

### 5.1 统一视图模型

`build_export_view(snapshot, kind, export_date)` 扩展：

- `kind` 为 `question` 时不含答案信息；`answer` 与 `wrong` 均输出 `answer_text`、`analysis`、`kp_codes` 以及参考评分题的 `reference_points`/`reference_answer`（`is_reference`、`is_code_answer` 规则不变）。
- `ExportMetaView` 新增：
  - `kind_label`：题目卷 / 答案卷 / 错题集；
  - `document_subtitle`：`题目卷（请在作答区作答）` / `答案卷（含答案与解析）` / `错题集（含答案与解析）`；
  - `foot_note`：`题目卷与答案卷题号严格对应` / `错题集按错题最近答错时间排序`。
- `is_answer` 属性对 `answer` 与 `wrong` 为真（Word/HTML 据此输出答案块、不输出作答区）。
- 题号、题型/难度/来源标签、答案文本格式化、考点顺序全部复用现有实现；七种题型均支持 Markdown 与 `wrong` 卷别。

### 5.2 Markdown 渲染器（新增）

`backend/app/infrastructure/export/markdown_renderer.py` 提供纯函数 `render_markdown(view: ExportView) -> bytes`（UTF-8，LF 换行，无 BOM），不访问数据库与模板引擎：

- 文档头：`# {title}`，随后一行引用块元信息：`> {document_subtitle} · 共 {item_count} 题 · 课程：{subject_name} · 难度配比：{difficulty_mix} · {ai_notice} · 导出日期：{export_date}`。
- 每题：二级标题 `## 第 {index} 题 · {type_label} · {difficulty_label}`（有来源标签时追加 ` · {source_label}`）；题干段落（或围栏代码块）；选项列表 `- A. 选项文本`；`question` 卷到此为止，`answer` 与 `wrong` 卷追加答案块：
  - 单选/多选/判断/填空/代码填空：`**答案：** {answer_text}`；
  - 简答/代码编写：`**参考要点：**` 编号列表 + `**参考答案：**` 文本或 `**参考代码：**` 围栏代码块；
  - 统一追加 `**解析：** {analysis}` 与 `**考点：** {kp_codes 以 " / " 连接}`。
- 文末：`---` 分割线后一行 `{ai_notice} · {foot_note}`。
- 防格式串扰与安全：
  - 普通文本（题干、选项、答案、解析等）先做 HTML 实体转义（`&`、`<`、`>` → `&amp;`、`&lt;`、`&gt;`），再对 Markdown 行内元字符（`` ` ``、`*`、`_`、`[`、`]`、`#`、`|`、`\`）加反斜杠转义；换行转为硬换行（行尾两个空格 + 换行）；
  - `code_fill`/`coding` 题干与 `参考代码` 放入围栏代码块，围栏长度取内容中最长连续反引号数加 1（至少 3 个），代码内容原样保留、不做转义；
  - 选项文本不能以 `- ` 结构外内容影响列表层级，转义后以固定 `- ` 前缀输出；
  - 不写入任何 HTML 标签与内联样式，Markdown 仅含纯文本与标准语法，便于直接粘贴进笔记系统。

### 5.3 Word/HTML/PDF 适配 `wrong` 卷别

- `templates/workbook.html.j2`：`<title>`、副标题、文末提示改用 `meta.kind_label`、`meta.document_subtitle`、`meta.foot_note`；`meta.is_answer` 为真时输出答案块且不渲染作答虚线区（`wrong` 卷即为「每题题干 + 选项 + 答案块」的错题集样式）；试卷头信息表保留（课程、姓名/日期填写位、难度配比）。
- `docx_renderer.py`：副标题与文末提示改用上述 `meta` 字段；其余结构（每题 1×1 表格 `cantSplit`、`code_fill` Consolas 灰底、页脚 PAGE/NUMPAGES 域、答案卷答案块 `答案：`/`解析：`/`考点：` 与参考要点/参考代码）完全复用，`wrong` 卷与答案卷共用答案块分支。
- PDF 路径不变：Markdown 不经过 HTML/PDF 渲染器；PDF 仍只渲染 `question`/`answer`/`wrong` 的 HTML 模板。

### 5.4 产物校验

`validate_rendered_export(kind, fmt, data, view)` 调整分派：

- `docx`：`question`/`answer`/`wrong` 均走 `_validate_docx`（标题、AI 提示、逐题题号、答案标记计数、`cantSplit`、代码等宽字体、页脚域）；`question` 仍禁止出现 `答案：`/`解析：`/`考点：`/`参考要点：`/`参考代码：`；`answer`/`wrong` 按题项类型校验答案标记数量（复用 `_validate_markers`，其非 `question` 分支已按参考答案/参考代码/客观题计数）。
- `pdf`：三种卷别均走 `_validate_pdf`（可打开、页数 ≥ 1、标记校验）。
- `markdown`：新增 `_validate_markdown`：严格 UTF-8 解码、非空、复用 `_validate_markers`（标题、AI 提示、`第 N 题`、题目卷禁泄答案、答案卷/错题集标记齐全）。
- 其余 `kind`/`format` 组合抛 `ExportRenderFailed`。

### 5.5 文件名与下载响应

- `ExportFormat` 增加 `extension`：`docx → docx`、`pdf → pdf`、`markdown → md`；`build_export_filename` 与 `export_storage_key` 改用 `fmt.extension`。
- 错题集文件名：`错题集_{课程名或"多门课程"}_{YYYY-MM-DD}_{workbook_id 前 8 位}.{docx|pdf|md}`；练习册仍为 `题目卷_…` / `答案卷_…`，Markdown 两份文件同规则 `.md`。
- 下载 `Content-Type`：`markdown` 为 `text/markdown`（响应自动带 `charset=utf-8`）；`docx`/`pdf` 不变。`Content-Disposition`、`Cache-Control`、`X-Content-Type-Options` 沿用现有实现。

## 6. 异步任务与 Worker

- `claim_export_task` 返回值保持 `(task, snapshot, formats)`；Worker 由 `kinds_for_source(snapshot.source)` 得出卷别列表，逐卷别 × 逐格式渲染，`total = len(kinds) × len(formats)`，进度每完成一个文件 `done += 1`。
- `process_next_export_task` 的 `_render_file` 增加分支：`fmt is ExportFormat.MARKDOWN` 时调用 `render_markdown(view)`；`docx`/`pdf` 逻辑不变；`render_html` 与 PDF 渲染器只服务 `docx` 以外的 PDF 路径。
- `run_export_worker` 无需新增循环；超时清扫 `expire_stale_exports` 返回 `(user_id, workbook_id, source, formats)`，清理键按 `kinds_for_source(source)` 生成，避免为错题集清扫不存在的 `question`/`answer` 键；`_progress_map` 缺省 `total` 也按来源计算（错题为 `len(formats)`，其余 `2 × len(formats)`）。
- `retry_export` 重置的 `progress.total` 按 `workbook.source` 计算；其余失败清理、幂等、心跳、丢权保护逻辑不变。
- 导出任务仍由 `app.worker` 第三条循环处理，不调用模型、不写 `model_usages`；`generation_tasks` 的生成侧过滤条件不变（`task_type IN ('generate','variant')`）。

## 7. HTTP 接口与错误

### 7.1 接口

| 方法/路径 | 请求 | 成功响应 | 说明 |
|---|---|---|---|
| `POST /api/v1/wrong-questions/export`（新增） | 头 `Idempotency-Key` 必填；体 `{"wrong_ids": [uuid, ...], "formats": ["docx","pdf","markdown"] 可选}` | `202 {"workbook_id","task_id"}` | 错题导出创建。`wrong_ids` 去重后 1—200 个（重复 ID 静默去重、保持集合语义；超过 200 或为空 422）；`formats` 非空、去重、仅三格式，省略时默认 `["pdf"]`；严格 Schema `extra="forbid"`。 |
| `POST /api/v1/preset-papers/{paper_id}/export`（既有） | 体 `formats` 支持三格式 | 不变 | 默认改为 `["pdf"]`。 |
| `POST /api/v1/workbooks`（既有） | 体 `formats` 支持三格式；`source` 仍限 `preset_paper`/`exercise` | 不变 | 错题不走该入口；默认改为 `["pdf"]`。 |
| `GET /api/v1/workbooks`、`GET /api/v1/workbooks/{id}`（既有） | — | item 增加可能值：`source="wrong_questions"`、`source_id=null`、`formats` 含 `"markdown"`、`files[].kind="wrong"`、`files[].format="markdown"` | 响应结构不变，`source_id` 改为 `UUID | None`。 |
| `GET /api/v1/workbooks/{id}/download`（既有） | Query `kind=question|answer|wrong`、`format=docx|pdf|markdown` | 文件字节流 | 错题集下载 `kind=wrong`；请求未生成的文件仍 `404 WORKBOOK_FILE_NOT_FOUND`。 |
| `POST /api/v1/workbooks/{id}/retry`（既有） | 无体 | `202` | 错题集失败重试与练习册共用，进度总量按来源计算。 |

### 7.2 错误码

| 状态 | 错误码 | 触发条件 |
|---|---|---|
| 400 | `IDEMPOTENCY_KEY_REQUIRED` / `IDEMPOTENCY_KEY_INVALID` | 创建错题导出缺少或非法幂等键（复用既有） |
| 401 | 既有认证错误码 | 未登录/令牌失效 |
| 404 | `WRONG_QUESTION_NOT_FOUND`（新增） | `wrong_ids` 任一 ID 不存在或不属于当前用户 |
| 404 | `WORKBOOK_NOT_FOUND` / `WORKBOOK_FILE_NOT_FOUND` | 既有 |
| 409 | `IDEMPOTENCY_KEY_CONFLICT` | 同键不同错题集合、不同格式或不同来源（复用既有） |
| 409 | `EXPORT_ACTIVE_EXISTS` | 当前用户已有排队/进行中的导出任务（含练习册与错题导出共用） |
| 409 | `WORKBOOK_SOURCE_INVALID` | 所选错题的快照内容不可导出（复用既有，文案「当前错题内容不支持导出」） |
| 409 | `EXPORT_NOT_READY` / `EXPORT_FAILED` / `WORKBOOK_STATE_INVALID` | 既有 |
| 422 | `VALIDATION_ERROR` | `wrong_ids` 为空/超过 200/含非 UUID、`formats` 为空/非法/超过 3 项、多余字段等 |

错误响应体沿用 `{code, message, trace_id, details?}`；`errors.py` 注册 `WrongQuestionNotFound` 映射。`WRONG_QUESTION_NOT_FOUND` 与既有错题接口同名同码。

## 8. 前端设计

### 8.1 API 与类型

`frontend/src/api/workbookExports.ts`：

- `ExportFormat = "docx" | "pdf" | "markdown"`；`ExportKind = "question" | "answer" | "wrong"`；`ExportSource = "preset_paper" | "exercise" | "wrong_questions"`；`WorkbookExportItem.source_id: string | null`。
- 新增 `createWrongQuestionsExport(wrongIds: string[], formats: ExportFormat[], idempotencyKey: string): Promise<WorkbookExportCreated>`，`POST /wrong-questions/export`，头 `Idempotency-Key`，体 `{ wrong_ids, formats }`。

`frontend/src/api/userSettings.ts`、`stores/userSettings.ts`：删除 `ExportFormat` 类型、`default_export_formats` 字段、`EXPORT_FORMAT_VALUES` 与响应解析分支；默认偏好对象不再包含该字段（10 字段 → 9 字段）；若服务端旧响应仍带该键按未知字段忽略。

### 8.2 导出记录页 `/workbooks`

- 文案：页面说明改为「导出异步生成，完成后在此下载题目卷、答案卷或错题集。」；空态说明同步提及错题导出。
- 字典：`sourceLabels` 增加 `wrong_questions: "错题"`；`formatLabels` 增加 `markdown: "Markdown"`；`kindLabels` 增加 `wrong: "错题集"`。
- 文件按钮与状态逻辑不变，按 `files` 实际项渲染；错题集成功记录显示「错题集 Word / PDF / Markdown」按钮（只显示已生成的格式）。

### 8.3 错题本页 `/wrong`（新增勾选与导出区）

- **勾选**：错题本标签页（`wrong` tab）每张错题卡片头部增加复选框（`<input type="checkbox">`，带可访问名称如「选择错题」），点击卡片复选框切换选中；卡片展开/操作按钮不触发勾选。点击「移出错题本」成功后，若该题在选中集合中则同时取消勾选（移除失败则保留）。
- **选择状态**：`selectedWrongIds` 为集合，跨分页保留；「应用筛选」「重置条件」「切换到今日复习」时清空选择，避免隐藏选中项；成功创建导出后清空。
- **数量上限**：单次最多导出 200 题（与后端一致）。已选数达到 200 时，未选中卡片的复选框禁用、全选按钮禁用，并显示提示「一次最多导出 200 道错题」；若「全选本页」会使已选数超过 200 则禁用该按钮（不做静默部分选中），用户可逐题勾选至上限；后端 422 作为接口直调或过期客户端的兜底。
- **选择工具栏**（位于结果计数与列表之间）：显示「已选 N 题」；提供「全选本页 / 取消全选本页」切换按钮与「清空选择」按钮（无选中时禁用）；当前页已全部选中时按钮文案为「取消全选本页」。
- **导出区**（同一工具栏内或列表上方独立区块）：
  - 格式复选框「Word（.docx）」「PDF」「Markdown（.md）」，初始状态固定为仅勾选 PDF（不读取偏好、不记忆上次选择）；至少选一种，否则禁用按钮并提示「请至少选择一种导出格式。」；
  - 按钮「导出所选错题（N）」：`N=0`、未选格式或创建中时禁用；提交中显示「正在创建导出任务…」；说明文案「将按所选错题生成错题集，可在导出记录中下载。」；
  - 点击调用 `createWrongQuestionsExport(selectedIds, formats, key)`；幂等键按「排序后的所选 ID + 当前格式组合」生成/复用：选择或格式变化换新键，网络/未知失败保留同键重试，成功后跳转 `/workbooks`；
  - 错误 `role="alert"` 展示 `ApiError.message`；收到 `WRONG_QUESTION_NOT_FOUND` 时清空全部选择并重新加载当前页（避免不可见的失效 ID 反复导致 404），保留错误提示；`EXPORT_ACTIVE_EXISTS` 等其它错误按通用提示展示；
  - `today` 标签页不显示选择与导出区。
- **样式与响应式**：新增选择工具栏与导出区样式，沿用现有 `kb-card`、`export-entry-card` 等类的风格；1366 / 375 / 320 三档视口无横向溢出，窄屏工具栏与按钮组换行，不与错题卡片操作区重叠。

### 8.4 练习册导出入口

- **预置卷详情 `/preset-papers/:id`、练习结果页 `/exercises/:id/result`**：格式复选框为「Word（.docx）」「PDF」「Markdown（.md）」，初始仅勾选 PDF；删除现有从 `userSettings.preferences.default_export_formats` 预填勾选的逻辑（`exportTouched` 及相关 watch 一并移除）；`selectedFormats` 按 docx → pdf → markdown 顺序提交；原有「至少一种」禁用、幂等键随格式组合变化、错误提示与成功跳转 `/workbooks` 逻辑不变；提示文案为「选择格式后生成题目卷与答案卷，可稍后在导出记录中下载。」。
- **练习历史 `/history`**：筛选栏增加紧凑的导出格式复选框组「Word（.docx）」「PDF」「Markdown（.md）」，初始仅勾选 PDF；至少选一种；改格式时清空既有幂等键缓存；已提交行的「导出」按钮按所选格式调用 `createWorkbookExport("exercise", id, formats, key)`；其余提交中禁用、错误 `role="alert"`、成功跳转 `/workbooks` 逻辑不变。不再写死 `["docx", "pdf"]`。
- **AI 学习助手的「组卷并导出」**：确认卡与执行结果按所选格式生成对应文件；用户在对话中要求 Markdown 时 `build_workbook` 工具可传 `["markdown"]` 等组合；未提供 `formats`（空列表）时默认改为仅 `["pdf"]`（与前端默认一致），工具描述与提示词说明「支持 pdf、word、markdown，未指定时默认 pdf」。前端助手页无需新增控件，确认卡由后端返回字段渲染。

### 8.5 个人设置 `/settings`

- 「学习偏好」分区删除「默认导出格式」区块（三个复选框及说明文案一并移除）；不再提供任何默认导出格式设置。
- 保存请求仍为 `PUT /api/v1/me/preferences` 全量替换，但只含 9 个字段，不再包含 `default_export_formats`；服务端保存后旧 JSONB 中残留的同名键随之清除。

## 9. 测试与验收

### 9.1 后端单元测试

- `tests/unit/test_export.py`：`normalize_formats` 支持三格式（含 `markdown` 单独、三格式全选、顺序规范化、非法/空仍报错）；`ExportSnapshot` 解析 `wrong_questions` + `source_id=None`、非错题缺 `source_id` 仍报错；`build_export_view` 的 `wrong` 卷包含答案/解析/考点与参考要点/参考代码，`question` 卷不含；`meta` 的 `kind_label`/`document_subtitle`/`foot_note` 按卷别取值；`build_export_filename` 与 `export_storage_key` 的 `.md` 扩展名与「错题集」前缀；`kinds_for_source`/`expected_file_count`。
- `tests/unit/test_export_render.py`（或新建 `test_export_markdown.py`）：七种题型在 `question`/`answer`/`wrong` 三种卷别下的 Markdown 输出结构、答案文本格式、参考要点/参考代码围栏、题目卷无答案标签、答案卷/错题集标记齐全；转义验证（`#`、`*`、反引号、`&`、`<script>`、超长反引号串围栏升级）；超长题干与多行代码完整性；`_validate_markers` 在 Markdown 中的校验；损坏 UTF-8/缺题号/题目卷泄露答案等样本被 `validate_rendered_export` 拒绝；HTML/Word 模板在 `wrong` 卷别下的标题、副标题、文末提示、无作答区、有答案块（Word 仍校验 `cantSplit`、Consolas、页脚域）。
- `tests/unit/test_user_settings.py` 等用户偏好测试：偏好字段集合为 9 个且不含 `default_export_formats`；PUT 校验拒绝携带该字段（未知字段 422）；已落库 JSON 残留 `default_export_formats` 时 `resolve_preferences` 能正常读取并忽略该键，下次保存后序列化结果不再含该键。
- `tests/unit/` 助手：`build_workbook` 参数允许 `markdown`、三格式去重与规范化、工具 schema `enum`/`maxItems`、`_FORMAT_LABELS` 与确认卡文案；`formats` 为空/未提供时默认仅 `pdf`。

### 9.2 后端集成测试

- `tests/integration/test_markdown_wrong_export_migration.py`：迁移升级/降级/再升级。
- `tests/integration/test_workbook_export_api.py` 扩展：
  - 预置卷/练习导出 `["docx","pdf","markdown"]` → Worker 生成 6 个文件（两种卷别 × 三格式），题目卷/答案卷 Markdown 内容与校验通过；仅 `["markdown"]` → 2 个文件；下载 Markdown 响应头与中文文件名 `.md`；
  - 错题导出：准备一名学生多道错题（覆盖七题型中至少客观题 + 参考评分题、不同课程/同课程两组）→ `POST /wrong-questions/export` 202 → Worker 生成所选格式对应的 `kind=wrong` 文件（每个格式 1 份）→ 列表/详情可见 `source=wrong_questions`、`kind=wrong`、`formats` → 下载内容含「错题集」标题、仅所选题目且按 `last_wrong_at` 倒序编号、包含答案与解析与考点、题目卷/答案卷类请求 404；
  - 错题导出校验：空 `wrong_ids` 422、超过 200 422、字段多余/非法格式/非 UUID 422、重复 ID 去重；不存在或他人错题 404 `WRONG_QUESTION_NOT_FOUND` 且不创建记录；快照非法 409 `WORKBOOK_SOURCE_INVALID`；`mastered`/`removed` 状态可选；已下架题目按快照导出；跨课程 `subject_name="多门课程"`、`subject_id` 空；单课程取课程名；
  - 幂等与并发：同键同选择同格式重放；同键不同 `wrong_ids` 或不同 `formats` → 409；过期键可新建；与练习册导出共享活动导出限制；并发创建只落一条；错题导出不占用生成任务队列/查询（`/generation-tasks` 不可见、不可取消）；
  - 失败与重试：注入渲染失败 → 任务 `failed`、无 `workbook_files`、残留键清理；错题导出重试成功后 `progress.total = len(formats)` 且产出同一 workbook 文件；心跳过期清扫按 `wrong` 键清理；
  - 既有关卡回归：`workbooks.source` 检查约束拒绝非法来源；`workbook_files` 检查约束拒绝非法 kind/format。
- 助手集成测试：通过确认卡执行「组卷并导出」且 `formats` 含 `markdown` 时可创建导出任务并产出 Markdown 答案/题目卷（按现有助手导出测试结构补充）；`formats` 未提供时创建的任务格式仅为 `["pdf"]`。
- 用户设置接口集成测试：`PUT /api/v1/me/preferences` 传 9 字段成功、带 `default_export_formats` 返回 422；`GET /api/v1/me/settings` 返回的偏好不含该键；旧 JSONB 含该键时读取正常。

### 9.3 前端单元测试

- `api/workbookExports.test.ts`：三格式类型、`createWrongQuestionsExport` 路径/头/体、`source_id` 可空。
- `api/userSettings.test.ts`、`stores/userSettings.test.ts`：偏好类型与默认对象不含 `default_export_formats`，响应带旧键时忽略。
- `WorkbookExportView.test.ts`：`wrong`/`markdown`/`wrong_questions` 文案；错题集记录只显示已生成格式按钮；既有轮询/分页/重试用例保持通过。
- `PresetPaperDetailView.test.ts`、`ExerciseResultView.test.ts`：三个格式复选框、初始仅勾选 PDF（不受偏好影响）、至少一种禁用、提交体三格式、幂等键随格式变化、错误提示与成功跳转。
- `HistoryView.test.ts`：导出格式复选框组初始仅勾选 PDF、至少选一种、行内导出体随所选格式、改格式换幂等键、未提交行无导出按钮。
- `WrongReviewView.test.ts`：卡片复选框渲染与切换、全选本页/取消本页、清空选择、跨分页保留选择、应用筛选/重置/切换标签页清空选择、移除错题后取消其勾选、200 题上限（达到上限后未选项禁用、全选超限禁用并提示）、未选中禁用导出按钮、格式复选框初始仅勾选 PDF 且至少一种、创建成功跳转 `/workbooks`、`ApiError` 展示 `role="alert"`、`WRONG_QUESTION_NOT_FOUND` 清空选择并重新加载当前页；`today` 标签页无导出区。
- `UserSettingsView.test.ts`：页面不再出现「默认导出格式」区块；保存请求体为 9 字段且不含 `default_export_formats`；其余偏好/通知保存用例保持通过。

### 9.4 浏览器端到端（Chromium）

- 扩展 `frontend/e2e/export.spec.ts` 或新增 `markdown-wrong-export.spec.ts`：
  1. 预置卷详情勾选 Word + Markdown → 导出 → `/workbooks` 完成 → 下载题目卷/答案卷 Word 与 Markdown，文件名含 `题目卷`/`答案卷` 与 `.md`，文件非空；答案卷与题目卷内容不同；
  2. 学生产生多道错题（复用既有生成/提交/错题本准备方式）→ 进入 `/wrong` → 勾选部分错题（留至少 1 道不选）→ 选择 Markdown（及另一格式）→ 导出所选 → `/workbooks` 完成 → 下载错题集文件，文件名为 `错题集_..._.md` 等，页面题量为所选数量；返回错题本验证选择状态已清空；
  3. 练习历史页格式复选框切换到 Markdown 后导出，导出记录出现对应 Markdown 文件；
  4. 错题导出区与选择工具栏在 1366 / 375 / 320 三档视口无横向溢出，导出记录页错题集按钮组不溢出；
  5. 全程 `-UseFakeLlm` 不触发真实模型账单；Playwright 加 `--trace off` 与全新输出目录，串行运行。

### 9.5 完成定义

- 后端：`pytest -q` 全量通过、`ruff check app tests alembic` 通过、`mypy app` 通过（strict）。
- 前端：`npm test -- --run`、`npm run type-check`、`npm run build` 通过。
- E2E：`npx playwright test --trace off` 全量通过（串行，不与后端 pytest 同时跑，跑完恢复 `.local/run/processes.json`）。
- 迁移：`0019_markdown_wrong_export` 升级、降级到 `0018_reference_grading`、再升级测试通过。
- 独立只读审查分支差异并处理发现，审查记录写入 `docs/reviews/2026-12-29-markdown-export-review.md`；同步 `docs/需求规格说明书.md`（FR-24、FR-09-03、NFR-13 与偏好 9 字段描述）、`README.md`、`docs/开发交接文档.md`、`.workbuddy/memory/2026-12-29.md`。

## 10. 风险与应对

- **答案泄漏**：题目卷 Markdown 只从 `kind=question` 视图构建，视图中不携带答案字段；`_validate_markdown` 复用题目卷禁用标签检查；单测与集测双重覆盖。
- **Markdown 格式串扰与注入**：普通文本做 HTML 实体与 Markdown 元字符转义，代码走围栏代码块并动态加长围栏；校验只接受 UTF-8 文本，不渲染 HTML。
- **错题内容变化**：错题导出在创建时冻结 `exercise_items.snapshot`，之后错题被移出、题目被停用或编辑都不影响已创建导出；冻结时快照非法直接 409，不产出半成品。
- **跨课程与可空列**：`workbooks.subject_id`/`source_id` 可空仅在错题导出路径使用，其余来源仍写入非空值；列表与详情响应 `source_id` 允许 `null`，前端类型同步为 `string | null`；迁移测试覆盖约束与可空状态。
- **既有导出回归**：`ExportFormat`/`ExportKind`/`ExportSource` 枚举扩展、默认格式改为 PDF、偏好字段 10 → 9 会触及请求 Schema、助手、Worker、校验、用户设置接口与前端类型、既有测试；通过全量后端/前端/E2E 回归与独立审查兜底。
- **偏好字段移除的兼容性**：后端 PUT 严格校验拒绝未知字段，前端设置页与请求体同步移除；旧客户端若仍提交 `default_export_formats` 会得到 422（预期）；已落库旧 JSONB 中的该键在读取路径忽略、下一次保存清除，无需迁移；个人数据 JSON 导出中若含原始 preferences 旧键不影响使用。
- **默认格式变更的兼容性**：所有导出接口与助手在省略格式时的默认由 `["docx","pdf"]` 改为 `["pdf"]`；前端各入口默认只勾选 PDF；既有测试中依赖旧默认值的断言需同步更新并在实现前先写失败测试确认改动范围。
- **错题选择与分页/筛选交互**：选择状态在筛选变化、重置、切换标签页时清空；`wrong_ids` 由前端显式提交并去重，后端只按 ID 与归属校验，不依赖客户端筛选状态；服务端上限 200 题防止超长文档超时。
- **与活动导出任务冲突**：错题导出与练习册导出共用同用户唯一活动任务限制，用户在前一个导出进行中时创建会收到 `409 EXPORT_ACTIVE_EXISTS`，前端展示既有提示文案。
- **AI 助手格式扩展**：仅放开 `formats` 枚举与文案，不改变工具集、确认卡流程与默认行为；助手单测/集测与既有导出链路回归验证。
