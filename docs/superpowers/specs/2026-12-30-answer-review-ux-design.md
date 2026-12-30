# 作答与复习体验改造 + AI 助手五项能力 设计文档

- 日期：2026-12-30
- 分支：`codex/answer-review-ux`（基线 `c60fb3a`）
- 范围：练习作答页、错题复习页、主观题参考评分文案、AI 学习助手
- 状态：待确认

## 1. 背景与目标

产品评审在首页信息架构改造之后，对作答与复习链路提出 6 项问题，并对 AI 助手能力提出补充要求。用户已确认全部按推荐方案执行，并确定 AI 助手「五个工具一起做」。

目标：

1. 学生端不再出现原生 `window.confirm`，改为与全站视觉一致的确认弹窗；提交整卷的未作答确认列出未答题号。
2. 增加「练习模式 / 考试模式」：练习模式下客观题逐题提交后立即判定并可展开解析；考试模式保持整卷提交。
3. 错题本卡片与今日复习结果接入现有 `QuestionTutor`（题内提示与追问）。
4. 主观题在作答前、结果页都能看懂「0—5 分、≥3 分达标、不执行代码、折算计入掌握度」的规则。
5. 作答页的「题量缺口与补题」横幅只对存在缺口或补题活动的练习册渲染，正常补齐的卷不再挤占首屏。
6. AI 助手补齐五项只读能力：`plan_learning`、`explain_knowledge_point`、`list_preset_papers`、`search_wrong_questions`、`query_learning_state` 增加 `report` 段；页面文案如实描述能力。

非目标：

- 不做浏览器推送 / PWA；不改参考评分算法与权重配置；代码编写题仍不执行代码。
- 不替换管理端页面（`ReviewView`、`PresetManagementView`、`PresetPaperEditorView`）的原生确认弹窗。
- 不新增错题维度的题内提示上下文（今日复习提交前不提供渐进提示，见 §2 决策 3）。
- 不新增除 `exercises.mode` 以外的表结构；不改判分规则、不加分项得分。

约束：

- 后端四层单向依赖：`domain` 纯规则 → `application` 用例/端口 → `infrastructure` ORM/存储 → `interfaces/http`。
- 所有 HTTP 请求模型 `extra="forbid"`；新迁移 `0020`；注释、文档、提交说明用汉字。
- 新界面遵守 `docs/UI视觉规范.md` 的核心原则与 16 条执行规则。
- 后端 pytest 与 Chromium E2E 串行（共用 `workbook_agent_test`）；沙箱内 E2E 用 `--trace off --output=<新目录>`；跑完恢复 `.local/run/processes.json`。

## 2. 已确认决策

| # | 问题 | 结论 |
|---|---|---|
| 决策 1 | 新练习默认模式 | **默认练习模式**，作答页顶部可随时切换并持久化 |
| 决策 2 | 单题判定是否立即计入掌握度/错题本 | **立即入账**，与整卷提交同一套落库逻辑；整卷提交只补未判定题并结算，不重复计分；有判定记录后该卷不可放弃 |
| 决策 3 | 今日复习的题内提示时机 | **提交本题后**挂载完整讲解与追问；错题本卡片随时可用；提交前不挂载以免泄露答案 |
| 决策 4 | AI 助手工具 | 五个一起做：`plan_learning`、`explain_knowledge_point`、`query_learning_state` 新增 `report` 段、`list_preset_papers`、`search_wrong_questions` |

### 方案取舍（已确认）

- **练习模式判定落库**：选「单题判定即写 `answer_records`、错题本、掌握度」，整卷提交时跳过已有记录。备选「判定只回显、整卷提交统一入账」需要额外暂存判定状态且用户已看到解析，易出现提交结果与展示不一致，放弃。
- **题内提示接入**：复用现有 `(exercise_id, question_id)` 上下文，错题列表响应补 `exercise_id`；不新建「错题维度」提示表。备选新增错题/复习上下文需扩展 `question_tutor_turns` 与额度口径，成本高，留待以后。
- **缺口横幅**：仅收紧渲染条件，不删除补题功能与已有接口。

## 3. 确认弹窗（全站一致）

### 3.1 组件 `frontend/src/components/ConfirmDialog.vue`

- Props：`open: boolean`、`title: string`、`confirmText?: string`（默认「确定」）、`cancelText?: string`（默认「取消」）、`danger?: boolean`、`busy?: boolean`；默认插槽放正文；emits：`confirm`、`cancel`。
- 实现：`<Teleport to="body">`；`open` 为真时渲染遮罩 `.confirm-dialog__backdrop` + 面板 `.confirm-dialog`（`role="alertdialog"`、`aria-modal="true"`、`aria-labelledby` 指向标题 `h2`）。
- 交互：打开时记录 `document.activeElement` 并把焦点放到取消按钮（「取消」更安全）；`Escape` 或点击遮罩触发 `cancel`（`busy` 时不响应）；`Tab` 在取消/确认按钮间循环；关闭或卸载后焦点归还触发元素（元素仍 connected 时）。
- 样式：加入 `redesign.css`；白底、圆角 14px、细边框 + 轻阴影（不套多层边框）；确认按钮在 `danger` 时为红色实心，否则沿用主渐变 `.primary-action`。
- 无障碍：`busy` 时按钮禁用并显示进行中文案（由调用方传入，如「正在提交…」）。

### 3.2 替换范围（学生端）

| 位置 | 文案与行为 |
|---|---|
| `ExerciseView.vue` 提交整卷且有未答题 | 标题「仍有题目未作答」；正文「第 {seq 列表} 题尚未作答，提交后未作答题目按答错计分。」；取消「继续作答」，确认「仍要提交」 |
| `ExerciseView.vue` 放弃练习 | 标题「放弃本次练习？」；正文「放弃后本次练习不计分，且无法恢复。」；取消「继续练习」，确认「放弃练习」（danger） |
| `WrongReviewView.vue` 移出错题本 | 标题「移出错题本？」；正文「移出后该题不再进入复习计划，此操作不影响掌握度。」；取消「取消」，确认「移出错题本」（danger） |
| `GenerationProgress.vue` 取消生成任务 | 标题「取消本次生成？」；正文「取消后本次生成将停止，已生成的题目会保留。」；取消「继续等待」，确认「取消任务」（danger） |

- `ExerciseView.vue` 用 `dialog: "submit" | "abandon" | null` 管理；`unansweredSeqs` 由 `store.items` 与 `store.answers` 计算（口径同 `answeredCount`）；未答题直接用回车/提交时不经过弹窗直接提交。
- 管理端 `ReviewView`、`PresetManagementView`、`PresetPaperEditorView` 保持原生弹窗（本轮不改）。

## 4. 练习模式 / 考试模式

### 4.1 数据模型与迁移

- 新迁移 `backend/alembic/versions/0020_exercise_mode.py`：
  - 升级：`exercises` 增加列 `mode VARCHAR(16) NOT NULL DEFAULT 'practice'`，并加约束 `ck_exercises_mode CHECK (mode IN ('practice','exam'))`；存量行由默认值补为 `practice`。
  - 降级：删除约束与列。
- ORM `ExerciseRecord` 同步：`CheckConstraint` + `mode: Mapped[str] = mapped_column(String(16), nullable=False, default="practice", server_default="practice")`。
- 领域 `backend/app/domain/exercise_mode.py`：`ExerciseMode(StrEnum)`（`PRACTICE = "practice"`、`EXAM = "exam"`）、`DEFAULT_EXERCISE_MODE = ExerciseMode.PRACTICE`。

### 4.2 接口

| 接口 | 请求 | 响应 | 规则 |
|---|---|---|---|
| `PUT /api/v1/exercises/{exercise_id}/mode` | `{"mode": "practice" \| "exam"}`（严格） | `{"exercise_id": "...", "mode": "..."}` | 仅本人、仅 `ongoing`；已提交/已放弃 `409 EXERCISE_STATE_INVALID`；未知值 422；不存在/非本人 `404 EXERCISE_NOT_FOUND`。幂等，随时可切换（已判定题不回退） |
| `POST /api/v1/exercises/{exercise_id}/items/{item_id}/check` | `{"answer": SubmittedAnswerModel, "duration_ms": int \| null}` | `{"item_id", "is_correct", "score", "submitted_answer", "correct_answer", "analysis", "error_cause_hint", "duration_ms", "attribution"}` | 见 §4.3 |

- 练习详情 `ExerciseDetailResponse` 增加 `mode`；题目项 `ExerciseItemResponse` 增加 `check_result`（`PracticeCheckResultResponse | None`，字段同上除 `item_id`）。
- 新异常 `PracticeCheckUnsupported`（code `EXERCISE_CHECK_UNSUPPORTED`，HTTP 422）：「主观题不支持单题判定，请整卷提交后查看 AI 参考评分」。
- 复用现有错误映射：`EXERCISE_NOT_FOUND` 404、`EXERCISE_STATE_INVALID` 409、`EXERCISE_INVALID_ANSWER` 422、`EXERCISE_NOT_SUBMITTED` 409。
- 端口/用例：`ExerciseQueryStore` 新增 `set_mode(exercise_id, user_id, mode) -> str`、`check_item(PracticeCheckCommand) -> ExerciseCheckResultView`；`ExerciseQueryService` 对应包装；`PracticeCheckCommand(exercise_id, item_id, user_id, answer, duration_ms)`；视图 `ExerciseCheckResultView`；`ExerciseDetailView.mode`、`ExerciseItemView.check_result`。

### 4.3 单题判定事务（`SqlAlchemyExerciseStore.check_item`）

在单个事务中按顺序：

1. `_owned_locked(exercise_id, user_id)` 锁练习行（同一练习的判定/提交/模式切换串行）。
2. 状态必须 `ongoing`，否则 `409`；`mode` 必须 `practice`，否则 `ExerciseStateInvalid("考试模式不支持单题判定")`。
3. 存在活动补题任务 → `ExerciseStateInvalid("补题任务进行中，请等待补题完成或取消补题后再提交")`（与整卷提交一致）。
4. 条目必须属于该练习，否则 `ExerciseInvalidAnswer("练习条目不属于当前练习")`。
5. 题目类型属于 `REFERENCE_QUESTION_TYPES` → `PracticeCheckUnsupported`。
6. 查询该条目已有 `AnswerRecord`：存在则直接按已有记录返回结果（**幂等**，不重复写记录、不重复计分；即使请求答案不同也以首次判定为准）。
7. 新判定：答案为空（`answer.is_empty()`）→ `ExerciseInvalidAnswer("请先作答再提交本题")`；用 `grade_question` 判分；写入 `AnswerRecord`（字段与整卷提交客观题路径完全一致：`answer`、`is_correct`、`score`、`difficulty`、`bloom_level`、`duration_ms`、`created_at`、`is_review=False`）；更新 `item.answer`、`item.is_correct`、`item.duration_ms`。
8. 答错时 `WrongReviewStore.record_wrong_answer(record, item, beijing_today())`。
9. 关联知识点：取 `QuestionKnowledgePointRecord` 全部 `knowledge_point_id`，空则 `ExerciseInvalidAnswer("题目缺少关联知识点，无法更新掌握度")`；逐个 `SqlAlchemyMasteryStore.apply_answer(record, point_id, type, difficulty)`（默认权重 1.0）；主知识点存在时写 `attribution = AttributionService.diagnose(...)`，不存在写 `insufficient_attribution`。
10. 返回 `ExerciseCheckResultView`：`submitted_answer` 取记录、`correct_answer=dict(_snapshot_answer(snapshot))`、`analysis`、`error_cause_hint`、`score=float(score)`、`attribution`。

### 4.4 整卷提交与放弃的调整

- `submit`：
  - 读取该练习所有条目的已有 `AnswerRecord`（`exercise_item_id -> record`）。
  - 循环中若条目已有记录：`correct += int(record.is_correct)` 后 `continue`，不重新判分、不重复写错题本/掌握度/归因；使用原记录（提交载荷里该题答案被忽略）。
  - 其余条目按原逻辑判分（包括未作答的客观题按错判）。`exercise.correct_count = correct`、`total_count = len(items)` 等不变。
  - 主观题永远不会预先有记录，仍走参考评分异步链路。
- `abandon`：
  - 若该练习任一条目已有 `AnswerRecord` → `ExerciseStateInvalid("已有单题判定记录，不能放弃练习")`（HTTP 409）。
  - 无判定记录时行为不变。
- `get_for_user`：
  - 仅当 `exercise.status == "ongoing"` 且条目为客观题（非参考评分题型）且存在对应 `AnswerRecord` 时：`draft_answer` 用记录的 `answer`（覆盖草稿，保证刷新后答案一致）、`is_correct`/`duration_ms` 取记录、`check_result` 由记录生成；其他情况 `check_result=None`，其余保持现状。
  - 已提交/已放弃练习的详情不返回 `check_result`、也不覆盖 `draft_answer`（结果以 `/result` 为准，避免主观题参考评分的 `is_correct=false` 被误当成单题判定结果）。
- `_result_in_tx` 不变（已按 `AnswerRecord` 组装结果）；练习历史、学情报告、错题本自然看到已判定记录。

### 4.5 前端作答页

- 类型（`src/api/generation.ts` / `src/api/exercises.ts`）：`ExerciseMode = "practice" | "exam"`；`ExerciseDetail.mode: ExerciseMode`；`ExerciseItem.check_result?: ExerciseCheckResult | null`；新增 `setExerciseMode(exerciseId, mode)`、`checkExerciseItem(exerciseId, itemId, {answer, duration_ms})`。
- Pinia `stores/exercise.ts`：
  - 状态新增 `modeSaving: boolean`、`checking: boolean`。
  - `setMode(mode)`：同值跳过；调用接口成功后写 `detail.mode`；失败写 `error`（`ApiError.message`）。
  - `checkCurrent()`：仅当前题；停下草稿定时器、累计当前用时；调用 `checkExerciseItem(id, current.id, { answer: answers[current.id], duration_ms: elapsedFor(current.id) })`；成功后写 `item.check_result = 结果（不含 item_id）`、`answers[current.id] = 结果.submitted_answer`、`item.is_correct`、清 `dirtyItems[current.id]`；失败写 `error`。`checking` 全程置位。
  - `load` 仍以 `draft_answer` 初始化 `answers`（后端已对已判定题覆盖为记录答案）；`mergeDetail` 保留服务端返回的 `check_result`。
- `ExerciseView.vue`：
  - 进度条区域增加模式切换 `.exercise-mode-switch`（`role="group"`、`aria-label="作答模式"`，两个 `button`，`aria-pressed`）：`练习模式` / `考试模式`；`modeSaving || store.saving || status !== "ongoing"` 时禁用。练习模式当前为默认高亮。不附加解释文案。
  - 已判定题（`checkedResult` 存在）：所有作答控件 `disabled`；选项/输入框保持已选状态；提交本题按钮不再出现。
  - 练习模式下、客观题（非 `short_answer`/`coding`）、未判定当前题：底部操作区显示主按钮「提交本题」（`!已作答 || checking || saving || 活动补题` 时禁用；进行中文案「正在判定…」），「提交整卷」降为次要按钮；其余情况（考试模式、主观题、已判定题）「提交整卷」为主按钮。
  - 判定结果块 `.exercise-check-result`（`role="status"`）：绿色/红色边框与「回答正确」/「回答错误」标签；「你的答案 / 正确答案」两列（复用结果页格式函数）；`<details>`「查看解析」（答错默认 `open`，答对默认折叠），内含解析、错因提示、`AttributionPanel`。
  - 格式函数复用：把 `ExerciseResultView.vue` 的 `formatSubmitted`、`formatCorrect` 抽到 `src/utils/answerFormat.ts`（附单元测试），结果页与作答页共同引用，保证「解析走现有结果页逻辑」。
  - `QuestionTutor` 的 `:key` 改为 `` `${current.id}-${checkedResult ? "checked" : "pending"}` ``，判定后重新加载为完整讲解模式。
  - 放弃按钮：`checkedCount > 0` 时禁用并显示一行说明「已有单题判定记录，提交整卷后才能结束本次练习。」（补题进行中的禁用与文案保持现状）。
  - 提交整卷改走 §3.2 的确认弹窗；放弃改走弹窗。
  - 主观题辅助文案：见 §6。
  - 不显示缺口横幅的条件见 §7。
- 状态切换边界：
  - 练习模式 → 考试模式：已判定题仍显示判定结果且锁定；未判定题恢复整卷模式；已判定记录不回滚。
  - 考试模式 → 练习模式：当前已填草稿可作为「提交本题」的答案；未作答时按钮禁用。
  - 活动补题期间：模式切换允许（不影响补题），判定与整卷提交禁用。

## 5. 错题复习页题内提示

### 5.1 后端

- 错题列表项（`WrongReviewStore._wrong_view`）新增 `"exercise_id": str(item.exercise_id)`（即该错题最近一次作答条目所属练习，属于本人）。`api/wrongReview.ts` 的 `WrongQuestion` 增加 `exercise_id: string`。今日复习列表结构与 `ReviewResult.exercise_id` 已具备，不改。
- 题内提示模式规则（`domain/tutor.py`）：
  - `resolve_mode(exercise_status: str, *, item_answered: bool = False) -> str`：`item_answered=True` 或 `exercise_status == "submitted"` → `"explain"`；`ongoing` → `"hint"`；其他抛 `TutorNotAvailable`。
  - `TutorContext` 增加 `item_answered: bool`；`TutorRepository.load_context` 在找到条目后查询 `AnswerRecord` 是否存在（`exercise_item_id == item.id`）并写入上下文；`QuestionTutorService` 三处 `resolve_mode(context.exercise_status, item_answered=context.item_answered)`。
  - 效果：练习模式刚判定的题、错题本关联练习处于进行中的题都可直接完整讲解；未作答的进行中练习仍只给渐进提示。

### 5.2 前端 `WrongReviewView.vue`

- 错题本卡片：在 `<details class="wrong-snapshot">` 之后挂载 `<QuestionTutor v-if="item.question_available" :key="`tutor-${item.id}`" :exercise-id="item.exercise_id" :question-id="item.question_id" />`。
- 额度口径（本轮的明确取舍）：题内提示与追问额度仍按关联练习计算（`tutor_exercise_limit`，默认 10 次），同一练习的作答页与错题卡片共享额度，用完后组件按现有文案提示；不新增错题维度额度或数据表。这是复用现有组件与接口的成本边界，若后续需要独立额度再扩展上下文。
- 今日复习卡片：在本次复习结果块 `.review-result` 内、`完成并收起` 按钮之前挂载 `<QuestionTutor :key="`tutor-${item.plan_id}`" :exercise-id="results[item.plan_id]!.exercise_id" :question-id="item.question_id" />`；提交前不挂载。
- `QuestionTutor` 自身不改（加载、提示、追问、错误提示、额度展示保持现有逻辑）。

## 6. 主观题预期管理

- 共享文案（`src/utils/displayLabels.ts` 或新 `src/utils/referenceGradeCopy.ts`）：
  - `REFERENCE_GRADE_HINT_CODING`：「代码编写题不执行代码；提交后由 AI 参考评分（0—5 分，≥3 分达标），非教师评分；评分按折算权重计入掌握度，可在个人设置关闭。」
  - `REFERENCE_GRADE_HINT_TEXT`：「提交后由 AI 参考评分（0—5 分，≥3 分达标），非教师评分；评分按折算权重计入掌握度，可在个人设置关闭。」
  - `REFERENCE_GRADE_RULE`：「评分口径：0—5 分，≥3 分视为达标；要点按语义相似度判定是否命中，仅作改进参考。」
- `ExerciseView.vue` 主观题区 helper 使用 `REFERENCE_GRADE_HINT_CODING` / `REFERENCE_GRADE_HINT_TEXT`（替换现有两段短文案；练习模式下同样适用，因为主观题只在整卷提交后评分）。
- `ExerciseResultView.vue` 的 `.reference-grade-detail` 在「AI 参考评分，非教师评分；代码编写题不执行代码。」之后固定展示 `REFERENCE_GRADE_RULE`；现有评分、`参考达标（≥3 分）` / `参考待加强（<3 分）`、评分理由、要点命中/相似度保持不变。
- `WrongReviewView.vue` 复习结果的 `.reference-grade-detail` 同样展示 `REFERENCE_GRADE_RULE`。

## 7. 作答页缺口横幅

- `showWorkbookGap` 条件收紧为：
  `source === "workbook" && status === "ongoing" && workbook !== null && (shortfall > 0 || activeSupplement !== null || supplementNoticeText !== "" || store.supplementError !== "" || store.supplementPollFailed)`。
- 正常补齐的卷（`shortfall=0`、无补题活动、无提示/错误）完全不渲染 `.workbook-gap-banner`；补题完成当页的提示仍展示，刷新后自然消失。
- 既有「无缺口时只展示题量已补齐」单元测试改为断言不渲染横幅；补题取消/部分成功/失败提示的用例保持。

## 8. AI 助手五项能力

### 8.1 工具清单（新增 4 个 + 1 个扩展段）

| 工具名 | 参数（严格） | 只读/确认 | 数据来源与行为 |
|---|---|---|---|
| `plan_learning`（新） | `subject_code?: pattern`、`days: int 3—7 默认 7` | 只读，无需确认 | 推荐（`load_recommendation_points` + `recommend`）+ 今日到期复习（`today_review`）+ 掌握度概览中的薄弱考点 + 用户 `daily_goal`；纯函数生成 N 天计划 |
| `explain_knowledge_point`（新） | `subject_code`（必填）、`knowledge_point_code`（必填）、`focus?: string ≤200` | 只读，无需确认 | 解析课程与考点 → Embedding 检索知识库证据（按考点过滤、top 3）→ 调用助手模型生成考点梳理/讲解；记录用量 |
| `list_preset_papers`（新） | `subject_code?: pattern`、`limit: int 1—10 默认 5` | 只读，无需确认 | 复用 `SqlAlchemyPresetPaperStore.list_shelf`（已上架 + 有效课程），返回标题、课程、题量、难度、练习进度 |
| `search_wrong_questions`（新） | `subject_code?`、`knowledge_point_code?`、`error_cause?: concept/review/calculation/method`、`status?: active/mastered/removed 默认 active`、`query?: ≤100`、`limit: int 1—10 默认 5` | 只读，无需确认 | 查 `wrong_questions` + 最近作答条目快照；返回错题摘要、题型、错因、错次、时间，不含标准答案 |
| `query_learning_state`（扩展） | `sections` 新增 `"report"`（`max_length=5`） | 只读，无需确认 | 新 `report` 段返回 `/mastery/report` 同口径的近 7 天摘要（今日已练、连续打卡、练习天数、累计作答与正确率、窗口作答与正确率、错题消化率）；`sections` 省略时默认五段全返回 |

- `TOOL_DEFINITIONS` 描述与 `_TOOL_SCHEMAS` 同步；`ToolName` 增加 4 个枚举；`QueryLearningStateArgs.sections` Literal 增加 `"report"`、`max_length=5`。
- 新常量：`KNOWLEDGE_POINT_NOT_FOUND_MESSAGE = "考点不存在或已停用。"`、`PRESET_PAPER_EMPTY_MESSAGE = "当前没有可用的预置练习册。"`。
- `AssistantRepository` 新方法：
  - `recommendations(user_id, subject_id, now) -> list[dict]`（使用 `load_recommendation_points` + `recommend`，返回 `kp_code/kp_name/subject_name/chapter_name/mastery/overall/recommended_path/path_label/reason`）；
  - `daily_goal(user_id) -> int`（`load_user_preferences` 默认值）；
  - `learning_report(user_id, today, days=7, subject_id=None) -> dict`（`SqlAlchemyLearningReportStore.report` 转摘要 + 错题消化率）；
  - `list_published_presets(user_id, subject_id, limit, now) -> list[dict]`（`PresetShelfFilters(subject_id=...)` 第 1 页 size=limit，映射 `preset_paper_id/title/subject_name/target_count/dominant_difficulty/attempt_count/completed/latest_score`）；
  - `search_wrong_questions(user_id, *, subject_id, knowledge_point_code, error_cause, status, query, limit) -> list[dict]`。

### 8.2 `plan_learning` 计划规则（纯函数 `app/domain/learning_plan.py`）

- 输入：`today`（北京日期）、`days`、`scope`（课程名或「全部课程」）、`recommendations`、`weak_points`、`due_review_count`、`due_item_previews`、`daily_goal`。
- 考点池：推荐项在前，其后补薄弱考点（按 `overall` 升序），按 `kp_code` 去重，最多 5 个；每个点保留名称、掌握度、推荐路径标签。
- 每日结构 `PlanDay`：`day`（1..days）、`date`（ISO）、`label`（第 1 天「今天」，其余「第 N 天」）、`focus`、`tasks: tuple[str, ...]`、`kp_code?: str | None`、`mastery?: float | None`、`path_label?: str | None`。
- 规则：
  - 第 1 天：有到期复习 → `focus="今日到期复习"`，任务「完成今日到期错题复习 N 题」；若考点池非空追加「复习后攻克「首考点」专项 10 题」。无到期复习且考点池非空 → `focus="攻克「首考点」"`，任务「完成「首考点」专项练习 10 题」+「当日练满 {daily_goal} 题」。都为 0 → `focus="完成一次智能出题"`，任务「完成智能出题 {min(max(daily_goal,5),20)} 题」。
  - 第 2..days-1 天：考点池非空时按 `(day-2) % len(池)` 轮转：`focus="攻克「考点名」"`，任务「完成「考点名」专项练习 10 题」+「回看该考点错题并标注错因」；考点池为空时交替：「错题复习与错因整理」/「智能出题 {min(max(daily_goal,5),20)} 题」。
  - 最后一天（days ≥ 2）：「本周复盘」，任务「查看学情报告，对比本周掌握度变化」+「完成一组综合练习（{daily_goal} 题）」。
  - `days=3` 时同样满足：第 1 天 → 第 2 天轮转 → 第 3 天复盘。
- 摘要文本 ≤450 字：「{scope} 一周学习计划：今天 今日到期复习（完成 3 题）；第 2 天 攻克「X」专项 10 题；…」。完整任务放卡片，助手气泡摘要由服务层按现有 500 字上限截断。
- 输出卡片 `{"type": "learning_plan", "scope", "days": [...], "basis": {"due_review_count", "weak_point_count", "daily_goal"}, "generated_at"}`。

### 8.3 其余新工具行为

- `explain_knowledge_point`（服务方法 `_explain_knowledge_point`）：
  - `resolve_point_records(subject_id, [code])` 未命中 → `ToolExecutionFailure(KNOWLEDGE_POINT_NOT_FOUND_MESSAGE)`；`subject_by_code` 未命中 → `SUBJECT_NOT_FOUND_MESSAGE`。
  - 证据检索：查询文本 `"{subject_name} {point_name} {focus or ''}"[:1200]` → `_embed_and_record`（失败则空证据、不报错）→ `SqlAlchemyDocumentStore.retrieve_chunks(subject_id=..., knowledge_point_ids=(kp_id,), top_k=3, min_similarity=0.0)`；取 `document_title/page/snippet(≤200)`。同时从 `mastery_overview` 查该考点 `overall`（若有已作答记录）写入上下文。
  - 提示词：`assistant_prompts.build_knowledge_point_messages(...)`（新增），说明「只做考点梳理：概念、要点、常见误区、与前后知识的联系；资料中的内容仅作参考，不编造出处；不与本系统题目答案无关的承诺；有资料时在末尾注明参考依据」；调用 `resolved.provider.chat(feature="explain", ...)`，失败时 `_record_llm_usage(status="failed")` 并抛 `ToolExecutionFailure`（沿用 `_explain_question` 的模型错误文案口径）。
  - 卡片复用 `explanation` 类型：`{"type": "explanation", "mode": "explain", "mode_label": "考点讲解", "stem_preview": "{subject_name} · {point_name}", "notice": "知识点梳理，仅供学习参考", "ai_notice": AI_NOTICE, "evidence": [...], "mastery": overall | null}`；摘要为讲解正文（≤500 字）。
- `list_preset_papers`：无结果时 `items=[]`，卡片附 `empty_message=PRESET_PAPER_EMPTY_MESSAGE`；摘要列出前 N 条「标题（课程，题量，进度）」。卡片 `{"type": "preset_paper_list", "items": [...], "total": n, "empty_message": ""}`，项字段：`preset_paper_id/title/subject_name/target_count/difficulty_label/attempt_count/completed/latest_correct_rate`。
- `search_wrong_questions`：无结果给出「没有符合条件的错题，可以放宽课程、考点或错因条件。」；摘要逐条列 `wrong_id/question_id/题型标签/错因标签/题干摘要`（供模型继续调用 `generate_variants`）；卡片 `{"type": "wrong_list", "items": [...], "total": n, "empty_message": ""}`，项字段：`wrong_id/question_id/stem_preview/type_label/error_cause_label/wrong_count/last_wrong_at`，**不含 `correct_answer`/`analysis`**。
  - 课程解析：传了 `subject_code` 但不存在 → `ToolExecutionFailure(SUBJECT_NOT_FOUND_MESSAGE)`。
  - 考点范围：`knowledge_point_code` 带 `subject_code` 时限定该课程的考点；只传 `knowledge_point_code` 时不带课程限定，按考点编码跨课程匹配（编码仅在课程内唯一，可能命中多门课程的同一编码考点）；考点不存在时返回空列表与提示，不单独报错。
- `query_learning_state` 的 `report` 段：默认五段全返回；卡片 `report` 字段：`{"days": 7, "today_answered", "streak_days", "practice_days", "total_answered", "overall_correct_rate", "window_answered", "window_correct_rate", "wrong_digestion": {"digested", "total", "rate"}}`；摘要追加「近 7 天：今日已练 N 题，连续打卡 M 天，累计作答 T 题，正确率 X%」。

### 8.4 提示词、确定性假 LLM 与前端

- `assistant_prompts.build_system_prompt`：工具说明追加 4 行（`plan_learning`、`explain_knowledge_point`、`list_preset_papers`、`search_wrong_questions`），`query_learning_state` 行补「及近 7 天学习报告」。
- `deterministic_llm._assistant_result` 识别顺序与参数（判分行为写死，不调真实模型）：
  1. 已有：`explain_question`（讲解/解释 + UUID）、`generate_variants`、`build_workbook`、`generate_exercise`；
  2. `plan_learning`：含「学习计划 / 一周计划 / 周计划 / 复习计划」；`days` 由「三天/3天 → 3、五天/5天 → 5」否则 7；
  3. `explain_knowledge_point`：含「知识点/考点」且含「讲解/梳理/总结/讲讲/讲一下」时，用 `_kp_catalog(system_text, subject_code)` 按考点名匹配（名称出现在用户文本中）；匹配到则 `{"subject_code", "knowledge_point_code"}`；匹配不到不调用（走无工具兜底）；
  4. `list_preset_papers`：含「预置卷 / 预置练习册 / 预置练习」；
  5. `search_wrong_questions`：含「错题」且含「找 / 搜 / 筛选 / 列表 / 有哪些 / 关于」；
  6. 已有 `query_learning_state`、`search_questions` 顺序不变。
  - 保持现有 `_kp_catalog(system_text, subject_code)` 只匹配所选课程目录行的修复不回退。
- 前端类型 `src/api/assistant.ts` 扩展 `AssistantCardData`：`days`（计划日）、`scope`、`basis`、`report`、`preset_papers`（项结构）、`wrong_items`（项结构）以及 explanation 的 `mode_label/mastery`。
- `AssistantToolCard.vue`：
  - `learning_state` 增加 `report` 区块（今日已练 / 连续打卡 / 近 7 天正确率 / 累计正确率，链接 `/mastery`）；
  - 新增 `learning_plan` 卡片：头部标签「学习计划」+ scope，按天列表（天标签 + 日期 + focus + 任务清单 + 掌握度/路径标签），底部「去薄弱点推荐」链接 `/recommendations`；
  - 新增 `preset_paper_list` 卡片：标题/课程/题量/难度/进度，每项 `RouterLink` 到 `/preset-papers/{id}`「去练习」；
  - 新增 `wrong_list` 卡片：题干摘要、题型/错因/错次标签，底部 `RouterLink` 到 `/wrong`「去错题本」，脚注「仅展示错题摘要与错因，不展示标准答案。」；
  - `explanation` 卡片兼容 `mode_label="考点讲解"` 与 `mastery`（显示「当前掌握度 xx%」若有）。
- `AssistantView.vue`：快捷提问增加「制定一周学习计划」；副标题改为「可以查学情、讲题目、梳理考点、制定学习计划、生成练习和组卷。」（如实对应 10 个工具）。
- 样式：新增 `.assistant-plan-*`、`.assistant-preset-*`、`.assistant-wrong-*` 等到 `redesign.css`，沿用卡片既有视觉。
- 不在本轮：新增写操作工具、知识库检索结果的引用页码跳转、计划进度打卡/持久化。

## 9. 错误与边界矩阵

| 场景 | 结果 |
|---|---|
| 非练习模式调用单题判定 | 409 `EXERCISE_STATE_INVALID` 「考试模式不支持单题判定」 |
| 判定主观题 | 422 `EXERCISE_CHECK_UNSUPPORTED` |
| 判定空答案 | 422 `EXERCISE_INVALID_ANSWER` 「请先作答再提交本题」 |
| 重复判定同一题（含并发） | 练习行锁串行，后到请求返回首次判定结果，不新增 `AnswerRecord`、不重复计分 |
| 判定/提交时补题进行中 | 409 `EXERCISE_STATE_INVALID`（沿用现有文案） |
| 已有判定记录后放弃 | 409 `EXERCISE_STATE_INVALID` 「已有单题判定记录，不能放弃练习」 |
| 已提交/已放弃练习切换模式或单题判定 | 409 `EXERCISE_STATE_INVALID` |
| 已判定题整卷提交时载荷答案不同 | 忽略载荷，结果取已存记录 |
| 已提交/已放弃练习的详情 | 不返回 `check_result`，不覆盖 `draft_answer` |
| `search_wrong_questions` 的 `subject_code` 不存在 | 工具失败 `SUBJECT_NOT_FOUND_MESSAGE` |
| `search_wrong_questions` 仅传 `knowledge_point_code` | 跨课程按编码匹配；无命中返回空卡片提示，不报错 |
| 错题卡片题内提示额度用完 | 按现有额度文案提示「本次练习提示与追问次数已用完」 |
| 错题所属练习处于进行中但该题已判定 | 题内提示进入完整讲解模式 |
| 今日复习未提交 | 不渲染 `QuestionTutor` |
| `plan_learning` 课程不存在 | 工具失败 `SUBJECT_NOT_FOUND_MESSAGE` |
| `plan_learning` 无任何学情/考点 | 返回通用一周计划（不报错） |
| `explain_knowledge_point` 考点不存在/停用 | 工具失败 `KNOWLEDGE_POINT_NOT_FOUND_MESSAGE` |
| `list_preset_papers` 无上架卷 | 空卡片 + `PRESET_PAPER_EMPTY_MESSAGE` |
| `search_wrong_questions` 无命中 | 空卡片 + 放宽条件提示 |
| `query_learning_state` 新用户 `report` | 今日已练 0、连续打卡 0、正确率文案按现有报告口径（`0.0`/空）处理 |
| 作答页刷新（已判定题） | 详情返回 `check_result` 与记录答案，界面恢复判定结果且锁定 |

## 10. 测试计划

- 后端单元：
  - `tests/unit/test_learning_plan.py`：到期复习优先、轮转与去重、无数据兜底、最后一天复盘、日期/标签、摘要长度。
  - `tests/unit/test_tutor.py`：`resolve_mode` 新参数（进行中未答/已答/已提交/已放弃）。
  - `tests/unit/test_assistant.py`：新工具 schema、参数校验、`query_learning_state` sections 含 `report`、确定性 LLM 对新意图的路由与既有路由不回退。
- 后端集成：
  - `tests/integration/test_exercise_mode_migration.py`：升级/降级/再升级，默认值 `practice`，CHECK 拒绝非法值。
  - `tests/integration/test_practice_mode_api.py`：模式读取与切换、权限与状态错误；单题判定成功/错误/幂等/错题本/掌握度/归因；空答案、主观题、考试模式、补题中、跨练习条目、他人练习；判定后整卷提交（不重复计分、结果一致）、判定后放弃被拒、未判定放弃正常；刷新详情返回 `check_result`。
  - 既有练习提交测试回归。
  - 错题列表返回 `exercise_id`；题内提示在「进行中且该题已判定」返回 `explain` 模式、未判定仍 `hint`。
  - 助手集成：五个能力各自成功用例与关键失败用例（含 `report` 段、`search_wrong_questions` 不含答案字段、`list_preset_papers` 只返回已上架、`plan_learning` 卡片 7 天）。
- 前端 Vitest：
  - `components/ConfirmDialog.test.ts`：打开聚焦取消、Esc/遮罩取消、Tab 循环、busy 禁用、焦点归还。
  - `ExerciseView.test.ts`：未答确认列出题号并可取消/确认、无未答直接提交、放弃弹窗；练习模式默认、提交本题禁用/进行中/判定成功展示解析并锁定、已判定题 tutor 换 key、模式切换、主观题无提交本题、已判定后放弃禁用与说明；缺口横幅新条件；主观题新文案。
  - `stores/exercise`相关测试补充 `setMode` / `checkCurrent` 成功失败、`mergeDetail` 保留 `check_result`。
  - `WrongReviewView.test.ts`：错题卡片挂载 tutor（带 exercise_id）；今日复习提交前无 tutor、提交后挂载（用返回 exercise_id）；移出确认弹窗替代 `window.confirm`。
  - `ExerciseResultView.test.ts` / `WrongReviewView.test.ts`：`REFERENCE_GRADE_RULE` 展示。
  - `utils/answerFormat.test.ts`、`referenceGradeCopy` 若需。
  - `AssistantToolCard.test.ts`：新卡片与 report 区块渲染；`AssistantView.test.ts`：快捷提问含学习计划、副标题文案。
- E2E：
  - `e2e/exercise.spec.ts` 改用自定义弹窗流程（提交整卷 → 弹窗列出未答题号 → 仍要提交 → 结果页）。
  - 新增 `e2e/practice-mode.spec.ts`：生成 5 道单选 → 练习模式答对/答错各判定一题展示解析 → 刷新后保留判定 → 放弃禁用 → 提交整卷 → 结果页正确数；切考试模式后无提交本题。
  - `e2e/assistant.spec.ts` 增加一轮「帮我制定一周学习计划」验证计划卡片（或等价最小用例）；其余既有 E2E 回归（学生端不再弹原生 `dialog` 事件，相关 `page.once("dialog")` 需清理）。
  - 375px 下作答页（模式切换 + 解析块）无横向溢出检查纳入练习模式 E2E。
- 全量回归：后端 pytest、`ruff check app tests alembic`、`mypy app`；前端 `npm test -- --run`、`npm run type-check`、`npm run build`；Chromium E2E 全量串行；测试库升级到迁移 `0020`。

## 11. 文档同步

- `docs/需求规格说明书.md` 升 v1.8：FR-05 作答（练习/考试模式、单题判定、放弃限制）、FR-17 复习（题内提示入口与时机）、FR-12/参考评分（作答与结果页口径说明）、FR-25（AI 助手 10 个工具含 5 项新增/扩展、文案口径），记变更记录。
- `docs/UI视觉规范.md`：确认弹窗、作答页模式切换与判定结果块、错题卡片题内提示、助手新卡片与 report 区块、快捷提问；回归基线更新。
- `docs/开发交接文档.md`：新增 §5.15（本轮作答与复习体验 + 助手工具）；§5.11.2 移除「错题/复习页题内提示入口（可选）」；§9.2 路由（`PUT /exercises/{id}/mode`、`POST /exercises/{id}/items/{item_id}/check`）；§13 迁移最新 `0020`；§14/§15 新增坑（练习模式幂等与放弃限制、tutor 已有作答记录即完整讲解、确定性 LLM 路由顺序、学生端确认弹窗统一用 `ConfirmDialog`）；§16/§17/§17.1/§18 基线与速查。
- `README.md`：作答模式、错题题内提示、参考评分口径、AI 助手工具清单与能力说明、E2E 数量。
- 审查记录 `docs/reviews/2026-12-30-answer-review-ux-review.md`；`.workbuddy/memory/` 日志与长期记忆更新。

## 12. 实施任务拆分（供计划）

1. 确认弹窗组件 + 作答页提交/放弃接入 + 错题页/生成进度替换（含测试）。
2. 迁移 `0020` + 领域模式枚举 + 详情 `mode` 字段与模式切换接口（含测试）。
3. 单题判定存储事务 + 接口 + 整卷提交/放弃/详情适配（含测试）。
4. 前端练习模式（store、作答页模式切换、判定按钮、结果块、格式化工具抽取、文案、缺口横幅条件）+ 单测。
5. 错题列表 `exercise_id` + tutor 模式规则 + 错题页/复习结果挂载 `QuestionTutor`（含测试）。
6. 主观题口径文案（作答页、结果页、错题复习结果）+ 测试。
7. 助手领域与存储：`plan_learning` 纯函数与工具、`explain_knowledge_point`（提示词/证据/用量）、`list_preset_papers`、`search_wrong_questions`、`query_learning_state.report`（含单测/集成）。
8. 确定性 LLM、提示词、前端助手卡片/快捷提问/类型与样式（含 Vitest）。
9. E2E 更新与新增、全量回归（后端/前端/E2E）、测试库迁移 `0020`。
10. 文档同步、审查记录、合并与交接。
