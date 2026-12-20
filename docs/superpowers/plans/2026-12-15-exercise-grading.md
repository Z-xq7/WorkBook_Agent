# 练习作答与客观判分实施计划

> **给自动化执行者：** 必须使用 `superpowers:subagent-driven-development` 或 `superpowers:executing-plans` 按任务实施。步骤使用复选框 `- [ ]` 跟踪。

**目标：** 交付“生成题 → 草稿与标记 → 整卷提交 → 服务端客观判分 → 结果与历史回看”的完整练习闭环。

**架构：** 迁移新增草稿和最终作答记录；题型注册表对不可变快照做纯规则判分；练习仓储用行锁与幂等记录原子提交；Vue 答题页自动保存草稿、恢复状态并展示服务端结果。

**技术栈：** Python 3.11、FastAPI、SQLAlchemy Async、Alembic、PostgreSQL、Vue 3、Pinia、TypeScript、Vitest、Playwright。

**设计：** `docs/superpowers/specs/2026-12-15-exercise-grading-design.md`

## 全局约束

- Native 本机运行；本阶段仅新增 `0006_exercise_attempts`，不得破坏已有练习与 pgvector。
- 注释、文档与用户文案使用汉字；代码标识符和稳定错误码英文。
- 所有接口按当前用户过滤；他人练习统一 `404 EXERCISE_NOT_FOUND`。
- 判分只读 `exercise_items.snapshot`，分母必须 `count(exercise_items)`，禁止使用 `exercises.total_count`。
- 只允许 `ongoing` 提交；提交后 `submitted` 永久锁定，空答允许但判错。
- 草稿只允许 owner 且 `ongoing`；草稿不判分、不更新正确数。
- 提交必须 `Idempotency-Key`；失败不产生部分答案记录；重复/并发提交不覆盖。
- 客户端不提供对错、分数、标准答案；简答题本阶段明确不支持评分。
- 页面遵循 `prototype/exercise.html`、`result.html` 与既有 `base.css` 视觉 token，不新增依赖。
- 每个任务先写失败测试，完成定向验证和代码复核后单独提交。

## 审查重点

1. **判分分母与完整性**：`total_count` 被污染或大于实际条目时，成绩、进度与结果仍严格使用真实条目数。
2. **提交幂等与并发**：同键同请求重放、同键异请求 409、不同键重复提交不改数据；并发只产生一组答案记录。
3. **草稿作用域与回落**：他人/跨练习条目不可写；提交缺失项回落本人草稿或空答；已提交/放弃后拒绝草稿。
4. **快照与输入归一化**：审核改题后结果不变；全半角、大小写、多空、代码空白按题型正确处理，不执行代码。
5. **前端自动保存与刷新**：防抖计时器不丢最后修改、不串题、不卸后写；提交后不重复改答案，历史与结果按真实状态跳转。

---

### Task 1：作答表迁移与 ORM 模型

**文件：**
- 新建：`backend/alembic/versions/0006_exercise_attempts.py`
- 新建：`backend/app/infrastructure/attempt_models.py`
- 修改：`backend/alembic/env.py`
- 新建：`backend/tests/integration/test_exercise_attempt_migration.py`

**接口：**
- 产出：`AnswerDraftRecord`、`AnswerRecord` ORM 模型与 `0006_exercise_attempts`。

**字段：** 按设计第 5 节建立 `answer_drafts`（`exercise_item_id` 主键、`exercise_id/user_id/answer/marked_for_review/duration_ms/updated_at`）与 `answer_records`（id、user、question、item、answer、is_correct、`score numeric(4,3)`、error_cause、difficulty、bloom、attribution、is_review、duration_ms、created_at）。

- [ ] **步骤 1：写失败迁移测试**
  - `test_attempt_migration_creates_tables_constraints_and_indexes`
  - `test_attempt_migration_round_trips_without_removing_existing_data_or_pgvector`
  - `test_draft_and_answer_records_enforce_ownership_and_unique_item`

  先建立已有课程/练习/条目及向量数据，再升级、降级到 `0005_generation_foundation`、重新升级，断言已有快照和 vector 扩展不变。

- [ ] **步骤 2：运行红灯**

  `..\.venv\Scripts\python.exe -m pytest tests/integration/test_exercise_attempt_migration.py -q`，预期 revision 不存在。

- [ ] **步骤 3：实现迁移与模型**

  外键与约束按设计；迁移 `downgrade` 只删除 `answer_records`、`answer_drafts`。将 `ATTEMPT_METADATA` 加入 `alembic/env.py` 现有元数据导入。

- [ ] **步骤 4：运行定向验证**

  运行迁移测试、Ruff、mypy，预期通过；开发库仅执行到 head。

- [ ] **步骤 5：提交**

  提交四个文件，信息 `feat: persist exercise drafts and answers`。

---

### Task 2：题型处理器与服务端判分

**文件：**
- 新建：`backend/app/domain/grading.py`
- 新建：`backend/tests/unit/test_grading.py`

**接口：**
- 使用：`QuestionType`、`ChoiceOption`、`QuestionAnswer`
- 产出：`SubmittedAnswer(keys, judge_value, blanks, text)`、`GradeResult(score,is_correct,normalized_answer)`、`GradingPolicy(multiple_partial_credit=False)`、`grade_question(question_type, snapshot_options, snapshot_answer, submitted, policy) -> GradeResult`、`UnsupportedGradingType`

- [ ] **步骤 1：写失败判分矩阵测试**
  - `test_single_choice_ignores_key_order_and_rejects_missing_or_extra`
  - `test_multiple_choice_requires_exact_set_and_supports_future_partial_policy`
  - `test_judge_requires_exact_boolean`
  - `test_fill_blank_normalizes_nfkc_case_and_whitespace_per_blank`
  - `test_code_fill_collapses_meaningless_whitespace_but_keeps_case`
  - `test_empty_answer_scores_zero_for_every_objective_type`
  - `test_short_answer_is_explicitly_unsupported`

- [ ] **步骤 2：运行红灯**

  `pytest tests/unit/test_grading.py -q`，预期模块不存在。

- [ ] **步骤 3：实现注册表**

  使用类型处理器字典，不在主函数写 `if/elif` 题型链。归一化函数集中于领域模块；多选半分只在策略开启时计算漏选比例，错选仍为 0；本阶段调用固定默认策略。

- [ ] **步骤 4：运行绿灯**

  运行判分单测、Ruff、mypy，预期通过。

- [ ] **步骤 5：提交**

  提交领域模块与测试，信息 `feat: add objective grading handlers`。

---

### Task 3：练习详情、草稿与历史仓储

**文件：**
- 修改：`backend/app/application/exercise_ports.py`
- 修改：`backend/app/infrastructure/exercise_store.py`
- 新建：`backend/tests/integration/test_exercise_attempt_store.py`

**接口：**
- 产出：`SubmittedAnswerView`、`ExerciseDraftView`、扩展后的 `ExerciseItemView/ExerciseDetailView`、`ExerciseHistoryItemView/Page`
- 产出：在现有 `ExerciseQueryStore`/`SqlAlchemyExerciseStore` 上扩展 `get_detail_for_user`、`save_draft(command)`、`list_history(user_id,status,page,size)`

- [ ] **步骤 1：写失败 PostgreSQL 测试**
  - `test_detail_merges_owner_drafts_and_marks_without_exposing_answers`
  - `test_draft_upsert_updates_answer_mark_and_duration_once`
  - `test_draft_rejects_other_user_foreign_item_submitted_or_abandoned`
  - `test_history_uses_real_item_and_answer_counts_not_total_count`
  - `test_history_status_filter_pagination_and_owner_isolation`

  种一条 `total_count=99` 但仅两个条目的练习，断言详情 `item_count=2`、历史 answered/item_count 来自真实数据。

- [ ] **步骤 2：运行红灯**

  `pytest tests/integration/test_exercise_attempt_store.py -q`，预期新端口/方法缺失。

- [ ] **步骤 3：实现读取与草稿 upsert**

  草稿事务先 `SELECT exercise FOR UPDATE` 验证 owner/status，再验证 item 归属后 PostgreSQL `INSERT ... ON CONFLICT (exercise_item_id) DO UPDATE`。历史用批量聚合查询答案、草稿和条目数，不逐行查询。

- [ ] **步骤 4：运行定向验证**

  运行新测试、原有生成 API/练习预览测试、Ruff、mypy。

- [ ] **步骤 5：提交**

  提交端口、仓储与测试，信息 `feat: store exercise drafts and history`。

---

### Task 4：提交事务、幂等、结果与放弃

**文件：**
- 修改：`backend/app/application/exercise_ports.py`
- 修改：`backend/app/application/exercise_query.py`（或拆出 `exercise_service.py`）
- 修改：`backend/app/infrastructure/exercise_store.py`
- 新建：`backend/tests/integration/test_exercise_submission.py`

**接口：**
- 产出：`SubmitExerciseCommand`、`AbandonCommand`、`ExerciseResultView`、`ExerciseResultItemView`
- 产出：`submit(command, idempotency_key)`、`abandon(command)`、`get_result(exercise_id,user_id)`
- 使用：Task 2 `grade_question`、Task 3 草稿与快照读取、现有 `idempotency_records`

- [ ] **步骤 1：写失败事务测试**
  - `test_submit_grades_snapshot_uses_actual_items_and_returns_complete_result`
  - `test_missing_answers_fall_back_to_saved_drafts_or_empty`
  - `test_submit_rejects_duplicate_foreign_items_and_invalid_answer_shape`
  - `test_submit_writes_records_items_exercise_and_idempotency_atomically`
  - `test_repeat_submit_same_key_replays_and_different_payload_conflicts`
  - `test_different_key_after_submitted_returns_existing_result_without_mutation`
  - `test_two_concurrent_submissions_produce_one_record_set`
  - `test_abandon_keeps_no_scoring_and_submitted_cannot_abandon`
  - `test_result_reads_original_snapshot_after_question_review_edit`

- [ ] **步骤 2：运行红灯**

  `pytest tests/integration/test_exercise_submission.py -q`，预期方法缺失。

- [ ] **步骤 3：实现提交与结果**

  生成规范化请求摘要：answers 按 item_id、选项键排序，填空顺序保留。提交事务锁练习行，处理幂等记录前驱，读取实际 items 与 owner 草稿，逐项 `grade_question`，一次写全部 `answer_records`、更新 items/exercise/idempotency。结果读取以 item 快照和学生答案构造响应。

- [ ] **步骤 4：运行定向验证**

  运行新测试、判分单测、Ruff、mypy。

- [ ] **步骤 5：提交**

  提交服务、仓储与测试，信息 `feat: submit and grade exercises atomically`。

---

### Task 5：作答、结果与历史 HTTP API

**文件：**
- 修改：`backend/app/interfaces/http/exercise_schemas.py`
- 修改：`backend/app/interfaces/http/exercises.py`
- 修改：`backend/app/interfaces/http/dependencies.py`
- 修改：`backend/app/interfaces/http/errors.py`
- 新建：`backend/tests/integration/test_exercise_api.py`

**接口：**
- 产出：扩展 `GET /exercises/{id}`、`GET /exercises`、`POST /exercises/{id}/draft`、`POST /exercises/{id}/submit`、`POST /exercises/{id}/abandon`、`GET /exercises/{id}/result`
- 稳定错误：`EXERCISE_INVALID_ANSWER`、`EXERCISE_STATE_INVALID`、`EXERCISE_NOT_SUBMITTED`、`UNSUPPORTED_GRADING_TYPE`

- [ ] **步骤 1：写失败接口测试**
  - `test_owner_loads_detail_saves_draft_and_refreshes_state`
  - `test_submit_requires_valid_idempotency_key_and_returns_result`
  - `test_result_returns_answer_correctness_analysis_and_durations`
  - `test_abandon_and_history_endpoints_reflect_real_states`
  - `test_other_user_gets_404_for_detail_draft_submit_result_abandon`
  - `test_error_codes_are_stable_and_no_correct_answer_leaks_before_submit`

- [ ] **步骤 2：运行红灯**

  `pytest tests/integration/test_exercise_api.py -q`，预期路由/字段失败。

- [ ] **步骤 3：实现路由与映射**

  请求模型 `extra=forbid`，作答值对象限制键数、空白字符串长度及耗时。提交头复用现有 16–64 位幂等键规则。详情答题阶段白名单不含标准答案；结果接口仅提交后映射快照答案。

- [ ] **步骤 4：运行定向验证**

  运行 API 测试与前序练习/生成测试、Ruff、mypy。

- [ ] **步骤 5：提交**

  提交接口、错误和测试，信息 `feat: expose exercise attempt api`。

---

### Task 6：前端练习 API 与类型

**文件：**
- 新建：`frontend/src/api/exercises.ts`
- 新建：`frontend/src/api/exercises.test.ts`

**接口：**
- 产出：`SubmittedAnswer`、`ExerciseDraft`、`ExerciseAttemptDetail`、`ExerciseHistoryItem/Page`、`ExerciseResult`
- 产出：`listExercises`、`getExercise`（替换/扩展现有 `generation.ts` 类型）、`saveExerciseDraft`、`submitExercise`、`abandonExercise`、`getExerciseResult`

- [ ] **步骤 1：写失败 API 测试**
  - `test_lists_history_with_status_pagination`
  - `test_saves_draft_answer_mark_and_duration`
  - `test_submits_answers_with_idempotency_key`
  - `test_loads_result_and_preserves_safe_state_errors`

- [ ] **步骤 2：运行红灯**

  `npm test -- --run src/api/exercises.test.ts`，预期模块不存在。

- [ ] **步骤 3：实现 API**

  查询参数省略空值；提交头命名为 `Idempotency-Key`；类型严格区分答题详情（无标准答案）与结果（含标准答案）。移除或兼容 `generation.ts` 旧 `getExercise` 引用，确保生成页继续构建。

- [ ] **步骤 4：运行定向验证**

  运行 API/生成页相关测试与类型检查。

- [ ] **步骤 5：提交**

  提交 API 与测试，信息 `feat: add exercise attempt api client`。

---

### Task 7：答题状态仓库、自动保存与幂等提交

**文件：**
- 新建：`frontend/src/stores/exercise.ts`
- 新建：`frontend/src/stores/exercise.test.ts`

**接口：**
- 产出：`useExerciseStore()` 状态 `detail/currentIndex/answers/marks/durations/saveState/saving/error`；动作 `load(id)`、`selectItem`、`setAnswer`、`toggleMark`、`setDuration`、`saveCurrent`、`flushPending`、`submit()`、`abandon()`
- 使用：Task 6 API

- [ ] **步骤 1：写失败仓库测试**
  - `test_loads_detail_and_hydrates_server_drafts_and_marks`
  - `test_answer_changes_are_debounced_and_only_save_current_item`
  - `test_switching_item_flushes_previous_pending_save`
  - `test_flush_failure_keeps_pending_data_and_allows_retry`
  - `test_submit_uses_all_local_answers_and_reuses_key_after_unknown_result`
  - `test_submit_success_sets_result_state_and_clears_timer`
  - `test_load_ignores_older_response_after_id_or_exercise_changed`

- [ ] **步骤 2：运行红灯**

  `npm test -- --run src/stores/exercise.test.ts`，预期模块不存在。

- [ ] **步骤 3：实现仓库与可注入计时**

  用 500ms 防抖并保存 `dirtyItemId`，切题/卸载/提交前 flush；保存响应带请求序号避免旧响应覆盖新草稿。提交幂等键仅在首次提交生成，网络未知保留；收到结果后导航由页面负责。提交体始终包含当前全部条目答案，服务端仍负责草稿回落。

- [ ] **步骤 4：运行定向验证**

  运行仓库/API 测试与类型检查。

- [ ] **步骤 5：提交**

  提交仓库与测试，信息 `feat: coordinate autosave and exercise submission`。

---

### Task 8：答题页与题型控件

**文件：**
- 新建：`frontend/src/components/exercise/QuestionRenderer.vue`
- 新建：`frontend/src/components/exercise/QuestionRenderer.test.ts`
- 新建：`frontend/src/components/exercise/QuestionNavigator.vue`
- 新建：`frontend/src/views/ExerciseView.vue`
- 修改：`frontend/src/router/index.ts`、`frontend/src/router/index.test.ts`

**接口：**
- 使用：Task 6 类型、Task 7 仓库
- 产出：登录用户可访问 `/exercises/:id`；提交成功进入 `/exercises/:id/result`

- [ ] **步骤 1：写失败组件与路由测试**
  - 渲染：`test_renders_single_multiple_judge_fill_and_code_inputs_from_snapshot`
  - 渲染：`test_emits_typed_submitted_answer_and_never_calculates_correctness`
  - 渲染：`test_short_answer_shows_unsupported_notice`
  - 导航：`test_navigator_marks_answered_current_and_flagged_items`
  - 路由：`test_exercise_route_requires_login`

- [ ] **步骤 2：运行红灯**

  `npm test -- --run src/components/exercise src/router/index.test.ts`，预期组件/路由缺失。

- [ ] **步骤 3：实现答题页面**

  加载详情后若已提交跳结果、非 ongoing 显示状态；渲染题干/选项/题号、保存状态、疑难题标记、上下题、保存和提交。提交前统计未答并确认；失败保留页面与幂等键；放弃确认后返回历史。卸载前清计时器并尽力 flush。

- [ ] **步骤 4：运行组件测试与类型检查**

  运行定向测试和 `npm run type-check`。

- [ ] **步骤 5：提交**

  提交渲染器、导航、视图、路由与测试，信息 `feat: build exercise answering workspace`。

---

### Task 9：结果页、历史页与生成入口

**文件：**
- 新建：`frontend/src/views/ExerciseResultView.vue`
- 新建：`frontend/src/views/HistoryView.vue`
- 新建：`frontend/src/components/exercise/ExerciseResultCard.vue`
- 新建：`frontend/src/components/exercise/ExerciseResultCard.test.ts`
- 修改：`frontend/src/components/generation/ReadyQuestionList.vue` 及其测试
- 修改：`frontend/src/components/AppShell.vue`、`frontend/src/views/StudentHomeView.vue`
- 修改：`frontend/src/router/index.ts`、`frontend/src/styles/base.css`

**接口：**
- 产出：`/exercises/:id/result`、`/history`；生成页 ongoing 练习显示“开始作答”

- [ ] **步骤 1：写失败测试**
  - 结果卡：`test_renders_server_total_correctness_answers_analysis_and_duration`
  - 结果卡：`test_uses_green_and_red_semantic_status_not_client_recalculation`
  - 生成题卡：`test_ready_questions_link_to_exercise_when_ongoing`
  - 路由：`test_result_and_history_routes_require_login`

- [ ] **步骤 2：运行红灯**

  `npm test -- --run src/components/exercise src/components/generation src/router/index.test.ts`。

- [ ] **步骤 3：实现结果、历史与视觉**

  结果页只读取服务端 `score/correct_count/total`；历史页状态筛选、分页、状态与正确跳转。顶栏增加“练习记录”，首页更新入口。CSS 参考原型答题/结果页面，实现 1366 两栏、820 单列、375/320 无溢出、持久底部提交栏不遮挡内容、触控≥44px。

- [ ] **步骤 4：运行前端全量验证**

  `npm test -- --run`、`npm run type-check`、`npm run build` 全部通过。

- [ ] **步骤 5：提交**

  提交页面、入口、样式和测试，信息 `feat: add exercise results history and entry points`。

---

### Task 10：端到端、文档、整模块审查与合并

**文件：**
- 新建：`frontend/e2e/exercise.spec.ts`
- 修改：`README.md`
- 新建：`docs/reviews/2026-12-15-exercise-grading-review.md`

- [ ] **步骤 1：写并运行浏览器闭环**

  使用 `-UseFakeLlm`：管理员准备唯一课程考点，创建 2 题生成任务并等待成功；学生从生成页“开始作答”进入答题页，选择首题、标记疑难、等待自动保存，刷新后断言选择和标记恢复；切到第二题、提交前确认空答，系统判分后进入结果页，`total=2` 且空答为错；历史页可见提交记录并进入结果；直接重访答题页显示锁定/结果入口。

- [ ] **步骤 2：更新 README**

  记录迁移 0006、作答接口、草稿/标记/幂等提交、判分规则、结果与历史、客户端答案结构和本阶段边界。

- [ ] **步骤 3：完整验证**

  后端 `pytest -q`、Ruff、mypy；前端全量单测、类型检查、构建和完整 Chromium E2E。记录真实数量、耗时与失败。

- [ ] **步骤 4：整模块自审与报告**

  按五个审查重点检查差异、迁移往返、真实截图、键盘焦点、日志密钥扫描。Critical/Important 先写失败测试再修复并全量重跑。提交 README 与中文审查报告，信息 `docs: record exercise grading review`。

- [ ] **步骤 5：推送并合并**

  推送分支，切 `master` 后 `git merge --ff-only`，推送 `origin/master`；确认同提交、干净且服务停止，保留用户 `docs/imports/` 不动。

---

## 自审记录

- 设计覆盖：迁移、五种处理器、详情/草稿/历史/提交/放弃/结果、幂等并发、三页面、入口与验收均有任务。
- 类型一致性：`SubmittedAnswer` 从领域到 HTTP 到前端统一；结果 total 服务端计算；草稿字段由仓储到 Pinia 到渲染器一致。
- 风险覆盖：五个审查重点均有领域、PostgreSQL、组件或真实浏览器测试。
- 范围控制：无简答 AI 评分、掌握度、错题、提示；仅新增一次作答表迁移。
