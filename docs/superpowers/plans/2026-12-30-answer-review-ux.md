# 作答与复习体验改造 + AI 助手五项能力 实施计划

- 设计：`docs/superpowers/specs/2026-12-30-answer-review-ux-design.md`
- 分支：`codex/answer-review-ux`（基线 `c60fb3a`，设计提交 `273fdba`）
- 测试库：`workbook_agent_test`，迁移跑到 `0020`（Task 2 时升级）
- 约定：每个 Task 先红后绿、逐任务提交、跑定向 pytest / vitest + ruff / mypy / vue-tsc；后端 pytest 与 E2E 串行。

## Task 1 确认弹窗（学生端四处）

改动：
- 新增 `frontend/src/components/ConfirmDialog.vue`：props `open/title/confirmText/cancelText/danger/busy`，默认插槽正文，emits `confirm/cancel`；`Teleport to="body"`、`role="alertdialog"`、`aria-modal`、`aria-labelledby`；打开记录 `document.activeElement` 并聚焦取消按钮；Esc/遮罩取消（busy 时无效）；Tab 在取消/确认间循环；关闭或卸载后焦点归还触发元素（connected 时）；busy 时按钮禁用、确认按钮由调用方传 `busyText`（放默认插槽外，用 `confirmText` 动态传入）。
- `frontend/src/styles/redesign.css` 新增 `.confirm-dialog__backdrop` / `.confirm-dialog` / `__actions` 等样式（白底、圆角 14px、细边框、轻阴影、危险红色实心）。
- `ExerciseView.vue`：`dialog: "submit" | "abandon" | null`；`unansweredSeqs` 与 `answeredCount` 同口径；提交整卷有未答题弹「仍有题目未作答」（正文列题号“第 2、4 题尚未作答，提交后未作答题目按答错计分。”，取消「继续作答」/确认「仍要提交」），无未答直接提交；放弃弹「放弃本次练习？」（取消「继续练习」/确认「放弃练习」danger）。
- `WrongReviewView.vue`：`pendingRemove: WrongQuestion | null`，移出按钮打开弹窗「移出错题本？」（确认「移出错题本」danger），确认后执行原逻辑。
- `frontend/src/components/generation/GenerationProgress.vue`：取消生成改弹窗「取消本次生成？」（取消「继续等待」/确认「取消任务」danger）。
- 测试：新增 `frontend/src/components/ConfirmDialog.test.ts`；更新 `ExerciseView.test.ts`（替换原 `window.confirm` 断言）、`WrongReviewView.test.ts`、`GenerationProgress.test.ts`（若存在则更新）。

验证：`npx vitest run src/components/ConfirmDialog.test.ts src/views/ExerciseView.test.ts src/views/WrongReviewView.test.ts src/components/generation/`；`npm run type-check`。

## Task 2 迁移 0020 + 模式字段与切换接口

改动：
- 新增 `backend/alembic/versions/0020_exercise_mode.py`：`exercises` 加 `mode VARCHAR(16) NOT NULL DEFAULT 'practice'` + `ck_exercises_mode CHECK (mode IN ('practice','exam'))`；降级删约束与列。
- 新增 `backend/app/domain/exercise_mode.py`：`ExerciseMode(StrEnum)`、`DEFAULT_EXERCISE_MODE`、`parse_exercise_mode`（非法抛 ValueError）。
- `question_models.ExerciseRecord`：加约束与 `mode` 列（`server_default="practice"`）。
- `exercise_ports.py`：新增 `PracticeCheckUnsupported`（`EXERCISE_CHECK_UNSUPPORTED`）、`SetExerciseModeCommand`、`ExerciseDetailView.mode: str`、`ExerciseItemView.check_result: PracticeCheckResultView | None`、`PracticeCheckResultView`（`is_correct/score/submitted_answer/correct_answer/analysis/error_cause_hint/duration_ms/attribution/reference=None`）、`PracticeCheckCommand`、`ExerciseCheckResultView`（多 `item_id`），Protocol 加 `set_mode`、`check_item`。
- `exercise_query.py`：`set_mode(exercise_id, user_id, mode)`、`check_item(command)` 包装。
- `exercise_store.py`：`get_for_user` 返回 `mode=exercise.mode`；`_map_item` 增 `check_result=None`；实现 `set_mode`（锁练习行、非 ongoing 409、写 mode、返回）。`submit`/`abandon`/`get_for_user` 本轮只加 mode 相关，不改判定（Task 3）。
- `exercise_schemas.py`：`ExerciseDetailResponse.mode`、`ExerciseItemResponse.check_result`、`ExerciseModeRequest`、`ExerciseModeResponse`、`PracticeCheckRequest`（`answer` + `duration_ms`）、`PracticeCheckResponse`（含 `item_id` 及结果字段）。
- `exercises.py`：`PUT /{exercise_id}/mode`、`POST /{exercise_id}/items/{item_id}/check`（Task 3 实现调用，先给 422 占位? 否 —— 两个接口一起在 Task 3 接通更简单；Task 2 只做 mode 与 schema 字段）。
- `errors.py`：注册 `PracticeCheckUnsupported`（422）。
- 测试：新增 `backend/tests/integration/test_exercise_mode_migration.py`（升级/降级/再升级、默认值、CHECK 拒绝非法值）；`backend/tests/integration/test_exercise_mode_api.py`（详情返回 mode、切换成功/幂等、考试->练习、非 ongoing 409、未知值 422、他人 404）。

验证：`pytest tests/integration/test_exercise_mode_migration.py tests/integration/test_exercise_mode_api.py`；`ruff`；`mypy app`；然后在测试库执行 `alembic upgrade head`（需确认 vector 扩展已在）。

## Task 3 单题判定事务与整卷提交/放弃/详情适配

改动（`exercise_store.py`）：
- 抽出 `_grade_objective_item` 等共用 helper：给定 item、answer、duration、now、stores 执行判分、写 `AnswerRecord`、错题本、掌握度、归因，返回 record；整卷提交与单题判定共用。
- `check_item(command)`：单事务：锁练习；非 ongoing 409；mode != practice -> 409「考试模式不支持单题判定」；活动补题 409（沿用现有文案）；条目归属校验；`REFERENCE_QUESTION_TYPES` -> `PracticeCheckUnsupported`；已有记录直接按记录返回（幂等）；空答案 `ExerciseInvalidAnswer("请先作答再提交本题")`；判分落库并更新 item `answer/is_correct/duration_ms`；返回 `ExerciseCheckResultView`。
- `submit`：进循环前查 `AnswerRecord`（按 `exercise_item_id in item ids`）；已有记录则 `correct += int(record.is_correct)` 并 `continue`。
- `abandon`：存在任何 `AnswerRecord` -> 409「已有单题判定记录，不能放弃练习」。
- `get_for_user`：仅 ongoing 且客观题且存在记录时覆盖 `draft_answer`、`is_correct`、`duration_ms` 并生成 `check_result`；其他 `check_result=None`。
- `exercises.py`：接通 `POST /{exercise_id}/items/{item_id}/check`。
- 测试：新增 `backend/tests/integration/test_practice_mode_api.py`（详见设计 §10），覆盖成功/错误题、幂等、错题本/掌握度/归因、空答、主观题、考试模式、补题中、跨练习条目、他人、整卷提交不重复计分与结果一致、放弃被拒、未判定放弃正常、详情 check_result 刷新恢复、已提交详情不返回 check_result。

验证：`pytest tests/integration/test_practice_mode_api.py tests/integration/test_exercise*.py tests/integration/test_wrong_review*.py`；`ruff`；`mypy app`。

## Task 4 前端练习模式（store、作答页、格式化工具、文案、缺口条件）

改动：
- `src/api/generation.ts`：`ExerciseMode`、`ExerciseDetail.mode`、`ExerciseItem.check_result`、`ExerciseCheckResult` 类型。
- `src/api/exercises.ts`：`setExerciseMode`、`checkExerciseItem`。
- `src/stores/exercise.ts`：`modeSaving/checking`、`setMode(mode)`、`checkCurrent()`（仅当前题；停草稿定时器、累计用时、调接口、写 `item.check_result`/`answers`/`is_correct`、清 dirty；失败写 `error`；`checking` 全程置位）；`mergeDetail` 保留服务端 `check_result`（已存在）。
- 新增 `src/utils/answerFormat.ts`（`formatSubmitted`、`formatCorrect`，按结果页现有逻辑，抽单元测试）；`ExerciseResultView.vue` 改用该工具函数。
- `ExerciseView.vue`：
  - 进度条区加 `.exercise-mode-switch`（`role="group"`、`aria-label="作答模式"`、两按钮 `aria-pressed`），`modeSaving||saving||status!=="ongoing"` 禁用。
  - `checkedResult = current?.check_result ?? null`；已判定题控件 `disabled`。
  - 练习模式客观题未判定：「提交本题」主按钮（未作答/checking/saving/活动补题禁用，进行中「正在判定…」），「提交整卷」次要；其余情况「提交整卷」主按钮。
  - `.exercise-check-result`（`role="status"`）绿/红边框、正确/错误标签、你的答案/正确答案、`<details>` 查看解析（答错默认 open）含解析、错因提示、`AttributionPanel`。
  - `QuestionTutor` key 改 `${current.id}-${checkedResult ? "checked" : "pending"}`。
  - 放弃按钮：`checkedCount > 0` 禁用并显示说明；活动补题禁用保持。
  - 缺口横幅条件收紧为 `(shortfall > 0 || activeSupplement || supplementNoticeText || store.supplementError || store.supplementPollFailed)`。
  - 主观题文案改新共享文案（见 Task 6，本轮先放 `src/utils/referenceGradeCopy.ts` 并接入）。
- 测试：`ExerciseView.test.ts` 增练习模式各用例（默认练习、提交本题禁用/进行中/成功展开解析并锁定、已判定 tutor key、模式切换、主观题无提交本题、已判定后放弃禁用、缺口横幅不渲染）；新增 `src/utils/answerFormat.test.ts`；`src/stores/exercise.test.ts`（若存在补 `setMode/checkCurrent/mergeDetail`，否则新建）。

验证：`npx vitest run src/views/ExerciseView.test.ts src/views/ExerciseResultView.test.ts src/utils/answerFormat.test.ts`；`npm run type-check`。

## Task 5 错题列表 `exercise_id` + 题内提示模式规则 + 错题页挂载 `QuestionTutor`

改动：
- `wrong_review_store._wrong_view` 增 `"exercise_id": str(item.exercise_id)`；`api/wrongReview.ts` `WrongQuestion.exercise_id`。
- `domain/tutor.resolve_mode(exercise_status, *, item_answered=False)`：已答或 submitted -> explain；ongoing -> hint；其他抛 `TutorNotAvailable`；`TutorContext.item_answered: bool`；`TutorRepository.load_context` 查 `AnswerRecord` 存在性并写入；`question_tutor_service` 三处 `resolve_mode(..., item_answered=context.item_answered)`。
- `WrongReviewView.vue`：错题卡片在 `</details>` 后挂 `QuestionTutor v-if="item.question_available" :key="tutor-${item.id}" :exercise-id="item.exercise_id" :question-id="item.question_id"`；今日复习结果块内、完成并收起按钮前挂 `QuestionTutor :key="tutor-${item.plan_id}" :exercise-id="results[item.plan_id]!.exercise_id" :question-id="item.question_id"`（提交前不挂）。
- 测试：`backend/tests/unit/test_tutor.py` 补 `resolve_mode` 新参数；后端集成（`test_question_tutor_api.py` 或新增）覆盖进行中已判定题返回 explain、未判定 hint、错题列表含 exercise_id；`WrongReviewView.test.ts` 覆盖错题卡片 tutor、复习结果提交前后挂载。

验证：`pytest tests/unit/test_tutor.py tests/integration/test_question_tutor*.py tests/integration/test_wrong_review*.py`；`npx vitest run src/views/WrongReviewView.test.ts`。

## Task 6 主观题参考评分口径文案

改动：
- 新增 `frontend/src/utils/referenceGradeCopy.ts` 三个常量（设计 §6 原文）。
- `ExerciseView.vue` 主观题辅助文案用 `REFERENCE_GRADE_HINT_CODING/TEXT`；`ExerciseResultView.vue` 与 `WrongReviewView.vue` 的 `.reference-grade-detail` 在现有 AI 提示后展示 `REFERENCE_GRADE_RULE`（并调整 `ExerciseView.test.ts` 原“提交后由 AI 给出参考评分，非教师评分。”断言；`ExerciseResultView.test.ts`、`WrongReviewView.test.ts` 增断言）。

验证：`npx vitest run src/views/ExerciseView.test.ts src/views/ExerciseResultView.test.ts src/views/WrongReviewView.test.ts`。

## Task 7 后端 AI 助手五项能力

改动：
- 新增 `backend/app/domain/learning_plan.py`：`PlanDay`、`build_learning_plan(...)`、`learning_plan_summary(...)`（设计 §8.2）；新增 `tests/unit/test_learning_plan.py`。
- `domain/assistant.py`：`ToolName` 增 `PLAN_LEARNING/EXPLAIN_KNOWLEDGE_POINT/LIST_PRESET_PAPERS/SEARCH_WRONG_QUESTIONS`；参数模型 `PlanLearningArgs`（`subject_code?`、`days 3-7 默认 7`）、`ExplainKnowledgePointArgs`（`subject_code`、`knowledge_point_code`、`focus?`）、`ListPresetPapersArgs`（`subject_code?`、`limit 1-10 默认 5`）、`SearchWrongQuestionsArgs`（`subject_code?`、`knowledge_point_code?`、`error_cause?`、`status? 默认 active`、`query? <=100`、`limit 1-10 默认 5`）；`QueryLearningStateArgs.sections` 增 `"report"`、`max_length=5`；`TOOL_DEFINITIONS` 与 `_TOOL_SCHEMAS` 同步；新增常量 `KNOWLEDGE_POINT_NOT_FOUND_MESSAGE`、`PRESET_PAPER_EMPTY_MESSAGE`。
- `infrastructure/assistant_store.py` 新方法：`recommendations(user_id, subject_id, now)`（`load_recommendation_points` + `RecommendationItem` 映射）、`daily_goal(user_id)`、`learning_report(user_id, today, days=7, subject_id=None)`（转摘要 + 消化率）、`list_published_presets(user_id, subject_id, limit, now)`（复用 `SqlAlchemyPresetPaperStore.list_shelf`）、`search_wrong_questions(...)`。
- `application/assistant_service.py`：`_execute_read_tool` 分支接入 4 个新工具；`_query_learning_state` 增 `report` 段（默认五段全返回）；`_plan_learning`、`_explain_knowledge_point`（`resolve_point_records` + `_embed_and_record` + `SqlAlchemyDocumentStore.retrieve_chunks` + `build_knowledge_point_messages` + `resolved.provider.chat(feature="explain", ...)` + `_record_llm_usage` 失败分支）、`_list_preset_papers`、`_search_wrong_questions`。
- `application/assistant_prompts.py`：`build_system_prompt` 工具说明补 4 行 + `query_learning_state` 行补「及近 7 天学习报告」；新增 `build_knowledge_point_messages(...)`。
- 测试：`tests/unit/test_assistant.py`（schema/参数/校验/确定性 LLM 新路由）、`tests/unit/test_learning_plan.py`、`tests/integration/test_assistant_api.py`（五能力成功与关键失败；可用确定性 LLM + 假 Embedding）。

验证：`pytest tests/unit/test_assistant.py tests/unit/test_learning_plan.py tests/integration/test_assistant*.py`；`ruff`；`mypy app`。

## Task 8 提示词/确定性 LLM 收尾 + 前端助手卡片与快捷提问

改动：
- `infrastructure/deterministic_llm.py`：`_assistant_result` 顺序插 `plan_learning`、`explain_knowledge_point`、`list_preset_papers`、`search_wrong_questions`（设计 §8.4）；保留 `_kp_catalog` 按课程行匹配。
- `frontend/src/api/assistant.ts`：`AssistantCardData` 增 `scope/basis/days/report/preset_papers/wrong_items/mastery` 等类型。
- `AssistantToolCard.vue`：`learning_state` 增 `report` 区块（链接 `/mastery`）；新卡片 `learning_plan`、`preset_paper_list`、`wrong_list`；`explanation` 兼容 `mode_label=考点讲解` 与 `mastery`。
- `AssistantView.vue`：快捷提问加「制定一周学习计划」；副标题改为「可以查学情、讲题目、梳理考点、制定学习计划、生成练习和组卷。」。
- `styles/redesign.css`：`.assistant-plan-*`、`.assistant-preset-*`、`.assistant-wrong-*` 卡片样式。
- 测试：`AssistantToolCard.test.ts` 新卡片与 report；`AssistantView.test.ts` 快捷提问与副标题；`backend/tests/unit/test_assistant.py` 确定性路由补测。

验证：`pytest tests/unit/test_assistant.py`；`npx vitest run src/components/AssistantToolCard.test.ts src/views/AssistantView.test.ts`；`npm run type-check`。

## Task 9 E2E 与全量回归

改动：
- `frontend/e2e/exercise.spec.ts`：改用确认弹窗流程。
- 新增 `frontend/e2e/practice-mode.spec.ts`：生成 5 道单选 -> 练习模式答对/答错各判定一题展示解析 -> 刷新保留 -> 放弃禁用 -> 提交整卷 -> 结果页；切考试模式无提交本题；375px 无横向溢出。
- `frontend/e2e/assistant.spec.ts`：新增一轮「帮我制定一周学习计划」验证计划卡片；清理`page.once("dialog")`。
- 全量：后端 pytest、ruff、mypy；前端 vitest、type-check、build；Chromium E2E 全量（`--trace off --output=<新目录>`）；跑完恢复 `.local/run/processes.json`，清理输出目录。

## Task 10 文档、审查、合并

- 同步 `docs/需求规格说明书.md`（v1.8）、`docs/UI视觉规范.md`、`docs/开发交接文档.md`（§5.15 等）、`README.md`。
- 写 `docs/reviews/2026-12-30-answer-review-ux-review.md`、`.workbuddy/memory/` 日志与长期记忆、`.superpowers/sdd/2026-12-30-answer-review-ux/progress.md`。
- `git diff --check`、提交、`git switch master && git merge --ff-only codex/answer-review-ux`；`git push` 请在沙箱外执行。
