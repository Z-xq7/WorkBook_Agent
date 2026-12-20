# 题目公共化审核与复核池实施计划

> **给自动化执行者：** 必须使用 `superpowers:subagent-driven-development` 或 `superpowers:executing-plans` 按任务实施。步骤使用复选框（`- [ ]`）跟踪。

**目标：** 交付管理端“生成题 → 待公共化 → 修改后公共化 / 驳回 → 主动停用 → 复核恢复或废弃”的完整、可审计、并发安全治理链路。

**架构：** 用纯领域状态机统一约束题目状态、补丁校验、版本递增和前态保存；仓储在单事务中行锁题目、写审计；HTTP 提供管理员队列、单题、批量和停用接口；Vue 管理页复用现有视觉系统完成列表、详情、编辑和键盘审核流。

**技术栈：** Python 3.11、FastAPI、SQLAlchemy Async、PostgreSQL、Vue 3、Pinia、TypeScript、Vitest、Playwright。

**设计：** `docs/superpowers/specs/2026-12-15-question-review-governance-design.md`

## 全局约束

- Native 本机运行，不新增数据库迁移、表、队列、Redis 或前端依赖。
- 注释、文档、提交说明和用户文案使用汉字；代码标识符与稳定错误码使用英文。
- 所有治理接口仅 `admin` 可用；学生得到 `403 ADMIN_REQUIRED`。
- `auto_passed` 只能是 `private`，`active` 只能是 `public`；恢复只能按保存前态原路返回。
- 每题写操作在单事务内更新题目、版本和 `audit_logs`；版本不一致返回 `409 REVIEW_CONFLICT`。
- 批量公共化/驳回逐题独立事务，真实返回成功、冲突和不可用；冲突不写伪造审计。
- 编辑只能使用内容字段白名单并重新通过题目领域校验；不得修改归属、状态、版本、评分和来源。
- 编辑修改正文后清空旧向量模型与维度，保留精确题干哈希；不新增同步 Embedding。
- 永不修改 `exercise_items.snapshot`；历史练习保持原样。
- 页面遵循 `prototype/` 与现有 `base.css`，主色 `#4f46e5`，支持 1366、375、320px。
- 每个任务先写失败测试，再最小实现；完成定向验证和代码复核后单独提交。

## 审查重点

1. **陈旧版本与并发覆盖**：两个管理员以同一版本操作时只允许先提交者成功，后提交者得到稳定冲突且不覆盖。
2. **停用前态与恢复安全**：缺失、组合非法或被篡改的 `previous_status/previous_visibility` 必须拒绝恢复，私有题不能绕过公共化。
3. **编辑白名单与历史隔离**：禁止补丁夹带状态、归属或版本；非法答案和选项被拒绝；编辑后旧向量和哈希正确更新，历史快照不变。
4. **批量部分失败与审计**：成功项独立提交并写审计，冲突/不可用项不改数据、不写审计，响应逐项可解释。
5. **队列隔离与输入焦点**：待公共化和复核池筛选、选择与动作不能串用；键盘快捷键不能在输入框或弹窗错误触发危险动作。

---

### Task 1：题目审核领域状态机

**文件：**
- 新建：`backend/app/domain/review.py`
- 新建：`backend/tests/unit/test_review_rules.py`

**接口：**
- 使用：`GeneratedQuestion`、`ChoiceOption`、`QuestionAnswer`、`QuestionStatus`、`QuestionVisibility`、`Difficulty`、`BloomLevel`
- 产出：`ReviewAction`、`ReviewContent`、`ReviewQuestionState`、`ReviewMutation`、`ReviewConflict`、`QuestionStateInvalid`、`apply_review_action(state, *, action, expected_version, patch) -> ReviewMutation`

**状态字段：** `ReviewPatch` 使用 Pydantic 模型并设置 `extra="forbid"`，只包含八个可编辑内容字段。`ReviewQuestionState` 包含题 ID、题型、`subject_code`、`knowledge_point_codes`、`primary_knowledge_point_code`、主考点允许的 `BloomLevel`、当前 `ReviewContent`、状态、可见域、版本、`previous_status`、`previous_visibility`。`ReviewMutation` 包含新状态、可见域、版本、前态、可选 `GeneratedQuestion` 新内容及 `content_changed`。

- [ ] **步骤 1：写失败领域单测**
  - `test_publish_edit_publish_and_reject_require_pending_state_and_increment_version`
  - `test_suspend_saves_private_or_public_origin_and_clears_visibility`
  - `test_restore_edit_restore_and_discard_only_use_valid_saved_origin`
  - `test_edit_patch_rejects_bad_option_answer_bloom_and_unknown_fields`
  - `test_patch_cannot_change_identity_status_quality_or_source`
  - `test_stale_version_conflicts_before_any_state_mutation`

  断言动作不适用返回 `QuestionStateInvalid`，旧版本返回 `ReviewConflict(current_version)`；私有停用后只能回 `auto_passed/private`，公共停用后只能回 `active/public`；编辑后 `content_changed=True`。

- [ ] **步骤 2：运行红灯**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/unit/test_review_rules.py -q`  
  预期：模块不存在。

- [ ] **步骤 3：实现纯状态转换**

  `ReviewAction` 使用六项稳定值 `publish/edit_publish/reject/restore/edit_restore/discard`。状态转移写成显式表，不依赖分支默认值。编辑用白名单构造 `GeneratedQuestion`，校验四项单选、唯一答案、主考点、感知层次和难度；不修改标识字段。所有成功转换 `version = expected_version + 1`。

- [ ] **步骤 4：运行绿灯**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/unit/test_review_rules.py -q`  
  再运行 Ruff 与 mypy，预期通过。

- [ ] **步骤 5：提交**

  `git add backend/app/domain/review.py backend/tests/unit/test_review_rules.py`  
  `git commit -m "feat: define question review state machine"`

---

### Task 2：审核端口与队列仓储

**文件：**
- 新建：`backend/app/application/review_ports.py`
- 新建：`backend/app/infrastructure/review_store.py`
- 新建：`backend/tests/integration/test_review_store.py`

**接口：**
- 使用：Task 1 状态模型、现有 `QuestionRecord`、`QuestionKnowledgePointRecord`、`SubjectRecord`、`TaskStepRecord`
- 产出：`ReviewQueueKind`、`ReviewFilter`、`ReviewQueueItemView`、`ReviewQueuePage`、`ReviewStore.list_queue(query: ReviewQueueQuery) -> ReviewQueuePage`

**查询字段：** `queue`、`subject_id`、`knowledge_point_id`、`question_type`、`model`、`task_id`、`page`、`size`、`sort`。

- [ ] **步骤 1：写失败 PostgreSQL 测试**
  - `test_pending_queue_contains_only_auto_passed_private_and_sorts_quality_desc`
  - `test_revision_queue_contains_only_suspended_questions`
  - `test_queue_filters_subject_point_type_model_and_generation_task`
  - `test_queue_response_includes_answer_analysis_quality_and_primary_point`
  - `test_queue_counts_ignore_filters_and_pagination_bounds_are_enforced`

  用真实表建立两队列、多个课程考点、模型和任务步骤，断言稳定排序、总数、全局 `counts` 与完整管理字段。`task_id` 通过 `task_steps.detail.question_id` 的持久化步骤关联。

- [ ] **步骤 2：运行红灯**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/integration/test_review_store.py -q`  
  预期：导入失败。

- [ ] **步骤 3：实现只读队列仓储**

  列表查询使用显式条件与分页；主考点/课程使用连接映射，题目列表一次查询返回，避免逐行查询。质量排序 `quality_score DESC NULLS LAST`，其后 `created_at DESC, id DESC`。`counts` 独立统计两个工作区。分页 `page>=1, 1<=size<=100`。

- [ ] **步骤 4：运行定向验证**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/integration/test_review_store.py tests/unit/test_review_rules.py -q`  
  再运行 Ruff 与 mypy，预期通过。

- [ ] **步骤 5：提交**

  提交四个文件，信息为 `feat: query question review queues`。

---

### Task 3：单题审核事务、审计与 API

**文件：**
- 新建：`backend/app/application/review_service.py`
- 修改：`backend/app/application/review_ports.py`
- 修改：`backend/app/infrastructure/review_store.py`
- 新建：`backend/app/interfaces/http/review_schemas.py`
- 新建：`backend/app/interfaces/http/review.py`
- 修改：`backend/app/interfaces/http/dependencies.py`
- 修改：`backend/app/interfaces/http/app.py`
- 修改：`backend/app/interfaces/http/errors.py`
- 新建：`backend/tests/integration/test_review_api.py`

**接口：**
- 产出：`ReviewCommand`、`ReviewResult`、`ReviewStore.resolve(command) -> ReviewResult`、`ReviewService.resolve(command) -> ReviewResult`
- 产出：`GET /api/v1/admin/review-queue`、`POST /api/v1/admin/review/{question_id}/resolve`
- 稳定异常：`ReviewConflict(current_version)`、`QuestionStateInvalid`、`QuestionNotFound`

- [ ] **步骤 1：写失败接口与事务测试**
  - `test_admin_resolves_publish_reject_and_edit_publish`
  - `test_edit_publish_validates_content_updates_hash_clears_vector_and_increments_version`
  - `test_edit_cannot_override_owner_subject_status_quality_or_source`
  - `test_stale_version_returns_review_conflict_and_rolls_back`
  - `test_two_concurrent_resolvers_only_commit_one_winner`
  - `test_resolve_writes_exact_audit_before_after_and_reason`
  - `test_question_and_audit_not_changed_when_validation_or_version_fails`
  - `test_student_gets_admin_required_and_missing_question_gets_404`
  - `test_editing_question_does_not_change_existing_exercise_snapshot`

  对真实 PostgreSQL 建立题目、标签、质量字段、练习条目和已有快照，再走管理员 API。并发测试用两个 AsyncSession 将同版本命令同时提交，断言成功数与冲突数各 1。

- [ ] **步骤 2：运行红灯**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/integration/test_review_api.py -q`  
  预期：路由 `404` 或新接口未实现。

- [ ] **步骤 3：实现单题写入与接口**

  仓储在 `async with session.begin()` 中 `SELECT ... FOR UPDATE` 读取未删除题和主考点允许层次，调用 Task 1 纯状态机，保存白名单结果和版本；编辑时更新 `normalized_stem_hash`、清空 `embedding/embedding_model/embedding_dimension`；同事务写 `audit_logs`，动作 `question.publish/edit_publish/reject`，前态/后态只含安全字段和 `reason`。`ReviewService` 只做用例边界。

  队列接口与单题接口挂管理员路由。HTTP 请求直接复用领域 `ReviewPatch`，外层请求同样 `extra="forbid"`；`patch` 缺失或非编辑动作带补丁返回 `422 REVIEW_PATCH_INVALID`；领域校验失败返回 `422 QUESTION_VALIDATION_FAILED`；版本冲突 `409 REVIEW_CONFLICT`；状态错误 `409 QUESTION_STATE_INVALID`；未找到 `404 QUESTION_NOT_FOUND`。

- [ ] **步骤 4：运行定向验证**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/integration/test_review_api.py tests/integration/test_review_store.py tests/unit/test_review_rules.py -q`  
  再运行 Ruff 与 mypy，预期通过。

- [ ] **步骤 5：提交**

  提交上述实现与测试，信息为 `feat: resolve questions with audited optimistic locking`。

---

### Task 4：主动停用、恢复、批量回执

**文件：**
- 修改：`backend/app/application/review_ports.py`
- 修改：`backend/app/application/review_service.py`
- 修改：`backend/app/infrastructure/review_store.py`
- 修改：`backend/app/interfaces/http/review_schemas.py`
- 修改：`backend/app/interfaces/http/review.py`
- 修改：`backend/tests/integration/test_review_api.py`

**接口：**
- 产出：`SuspendQuestionCommand`、`ReviewStore.suspend(command) -> ReviewResult`、`ReviewService.suspend(command)`
- 产出：`POST /api/v1/admin/questions/{question_id}/suspend`
- 产出：`BatchReviewItem`、`BatchReviewReceipt`、`ReviewStore.resolve_batch(action, items, actor_id, reason) -> BatchReviewReceipt`、`POST /api/v1/admin/review/resolve`

- [ ] **步骤 1：追加失败接口测试**
  - `test_suspend_public_question_removes_it_from_shared_visibility_and_saves_origin`
  - `test_suspend_private_question_restores_only_to_private`
  - `test_corrupt_or_missing_previous_state_returns_question_state_invalid`
  - `test_restore_edit_restore_and_discard_clear_previous_fields`
  - `test_suspend_and_review_write_audit_with_actor_and_reason`
  - `test_batch_publish_is_independent_and_reports_success_conflict_unavailable`
  - `test_batch_reject_and_only_successful_items_write_audit`
  - `test_batch_rejects_edit_actions_duplicate_ids_and_more_than_100_items`

- [ ] **步骤 2：运行红灯**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/integration/test_review_api.py -q`  
  预期：新路由与动作失败。

- [ ] **步骤 3：实现剩余动作**

  `suspend` 在单事务行锁题目，仅允许 `auto_passed/private` 或 `active/public`，保存两个前态字段、设 `suspended/private`、版本递增并写 `question.suspend` 审计。

  `restore/edit_restore/discard` 使用 Task 1 状态机，成功后清空前态；`edit_restore` 执行与编辑相同的白名单、领域校验、哈希和向量处理。批量接口最多 100 项、拒绝重复 ID 且只允许 `publish/reject`；服务逐项调用独立事务并分别捕获稳定冲突/不可用异常，返回三类回执，只有成功项写审计。

- [ ] **步骤 4：运行定向验证**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/integration/test_review_api.py tests/unit/test_review_rules.py -q`  
  再运行 Ruff 与 mypy，预期通过。

- [ ] **步骤 5：提交**

  提交实现与测试，信息为 `feat: complete suspension and batch review workflow`。

---

### Task 5：前端审核 API 与类型

**文件：**
- 新建：`frontend/src/api/review.ts`
- 新建：`frontend/src/api/review.test.ts`

**接口：**
- 产出：`ReviewQueueKind`、`ReviewAction`、`ReviewQuestion`、`ReviewQueueResponse`、`ReviewFilters`、`ReviewPatch`、`ReviewResult`、`BatchReviewReceipt`
- 产出：`listReviewQueue(filters)`、`resolveQuestion(id, payload)`、`batchResolveReview(payload)`、`suspendQuestion(id, payload)`

- [ ] **步骤 1：写失败 API 客户端测试**
  - `test_lists_review_queue_with_encoded_filters_and_pagination`
  - `test_sends_single_and_batch_resolve_with_versions`
  - `test_sends_suspend_reason_and_version`
  - `test_preserves_review_conflict_details_and_safe_api_error`

- [ ] **步骤 2：运行红灯**

  运行：`npm test -- --run src/api/review.test.ts`  
  预期：模块不存在。

- [ ] **步骤 3：实现 API**

  全部通过 `apiClient.request`。查询参数省略空值、保留 `page/size/queue`；POST 体与设计 6.1–6.4 字段一一对应。类型中的 status/visibility/action 使用字面量联合，不允许任意字符串。无答案脱敏逻辑，因为该模块只供管理员页使用。

- [ ] **步骤 4：运行定向验证**

  运行：`npm test -- --run src/api/review.test.ts src/api/http.test.ts` 与 `npm run type-check`  
  预期：通过。

- [ ] **步骤 5：提交**

  提交 API 与测试，信息为 `feat: add admin review api client`。

---

### Task 6：审核状态仓库与并发回执

**文件：**
- 新建：`frontend/src/stores/review.ts`
- 新建：`frontend/src/stores/review.test.ts`

**接口：**
- 使用：Task 5 的 API、`ApiError`、`listTree(true)` 或管理端课程树
- 产出：`useReviewStore()` 状态 `queue`、`filters`、`items`、`total`、`counts`、`selected`、`current`、`loading`、`mutating`、`receipt`、`error`；动作 `initialize()`、`switchQueue(kind)`、`load(page?)`、`select(item)`、`toggle(item)`、`selectPage()`、`clearSelection()`、`resolve(action,patch?,reason?)`、`suspend(reason)`、`batch(action,reason?)`、`refreshAfterConflict()`

- [ ] **步骤 1：写失败仓库测试**
  - `test_loads_pending_queue_with_counts_and_sorted_items`
  - `test_switching_queue_clears_filters_selection_detail_and_receipt`
  - `test_selection_only_contains_current_page_pending_items`
  - `test_resolve_refreshes_counts_and_current_item`
  - `test_conflict_sets_notice_removes_stale_selection_and_reloads`
  - `test_batch_exposes_resolved_conflicts_unavailable_without_hiding_partial_success`
  - `test_switch_queue_ignores_older_inflight_list_response`

- [ ] **步骤 2：运行红灯**

  运行：`npm test -- --run src/stores/review.test.ts`  
  预期：仓库不存在。

- [ ] **步骤 3：实现仓库**

  用递增请求序号丢弃旧筛选响应；切换队列重置筛选、分页、选择、详情和回执。选择保存 `{id,version}`，仅当前页 `auto_passed` 项可被选中。单题/停用/批量后重新加载当前队列和全局 counts；批次冲突逐项保留在 `receipt`，并用稳定中文提示。

- [ ] **步骤 4：运行定向验证**

  运行：`npm test -- --run src/stores/review.test.ts src/api/review.test.ts` 与 `npm run type-check`  
  预期：通过。

- [ ] **步骤 5：提交**

  提交仓库与测试，信息为 `feat: manage review queues and conflicts`。

---

### Task 7：审核列表、标签、筛选与批量操作

**文件：**
- 新建：`frontend/src/components/review/ReviewQueueTable.vue`
- 新建：`frontend/src/components/review/ReviewQueueTable.test.ts`
- 新建：`frontend/src/views/ReviewView.vue`
- 修改：`frontend/src/router/index.ts`、`frontend/src/router/index.test.ts`
- 修改：`frontend/src/components/AppShell.vue`

**接口：**
- 使用：Task 6 的 `useReviewStore`
- 产出：管理员路由 `/admin/review`，学生访问返回管理首页

- [ ] **步骤 1：写失败组件与路由测试**
  - 列表：`test_renders_quality_stem_primary_point_model_version_and_status`
  - 列表：`test_pending_rows_have_only_pending_checkboxes_and_mobile_labels`
  - 筛选：`test_applies_course_point_type_model_task_sort_and_resets_page`
  - 标签：`test_switching_tabs_clears_selection_detail_and_batch_controls`
  - 批量：`test_batch_bar_shows_selected_count_partial_receipt_and_reload_action`
  - 路由：`test_review_route_is_admin_only`

- [ ] **步骤 2：运行红灯**

  运行：`npm test -- --run src/components/review src/router/index.test.ts`  
  预期：组件与路由不存在。

- [ ] **步骤 3：实现列表页**

  页面顶部为标题、两个带 counts 的标签、筛选卡和队列卡；查询支持课程、考点、题型、模型、任务 ID、排序与分页。待公共化页提供当前页全选与批量公共化/驳回，复核池不显示批量选择。操作回执明确列成功数、冲突数和不可用数，并支持查看冲突后刷新。列表列保持设计第 7.1 节字段；顶栏为管理员增加“题目审核”。

- [ ] **步骤 4：运行定向验证**

  运行：`npm test -- --run src/components/review src/router/index.test.ts src/stores/review.test.ts`  
  再运行类型检查，预期通过。

- [ ] **步骤 5：提交**

  提交组件、视图、路由、导航和测试，信息为 `feat: add question review queue workspace`。

---

### Task 8：详情、编辑、动作与键盘审核流

**文件：**
- 新建：`frontend/src/components/review/ReviewDetailDrawer.vue`
- 新建：`frontend/src/components/review/ReviewDetailDrawer.test.ts`
- 新建：`frontend/src/components/review/ReviewEditDialog.vue`
- 新建：`frontend/src/components/review/ReviewEditDialog.test.ts`
- 修改：`frontend/src/views/ReviewView.vue`
- 修改：`frontend/src/styles/base.css`

**接口：**
- 使用：Task 5 的 `ReviewPatch`、Task 6 的动作
- 产出：待公共化/复核池动作、原态恢复预览、编辑表单、J/K/A/X/E 快捷键与响应式视觉

- [ ] **步骤 1：写失败组件测试**
  - 详情：`test_pending_detail_offers_publish_edit_reject_and_suspend_where_valid`
  - 详情：`test_revision_detail_shows_saved_restore_target_and_actions`
  - 编辑：`test_edit_form_requires_stem_four_options_unique_answer_and_explanation`
  - 编辑：`test_edit_submits_whitelisted_complete_patch_and_preserves_identity`
  - 编辑：`test_server_validation_and_conflict_errors_stay_visible`
  - 键盘：`test_shortcuts_navigate_resolve_edit_and_ignore_inputs_dialogs`
  - 键盘：`test_dangerous_reject_discard_requires_confirmation`

- [ ] **步骤 2：运行红灯**

  运行：`npm test -- --run src/components/review`  
  预期：详情、编辑与快捷键测试失败。

- [ ] **步骤 3：实现详情与编辑**

  详情抽屉按当前队列显示完整题干、A-D 选项、答案、解析、错因提示、课程/考点、质量分、模型、版本及前态恢复说明。动作提交当前版本；成功后刷新并保持最新详情。编辑弹窗只编辑设计第 6.2 节内容字段，使用完整表单提交 `ReviewPatch`，不出现归属、状态、版本、评分或来源输入。

  键盘监听仅在无打开弹窗、焦点不是输入/选择/文本域且未按修饰键时生效；J/K 选择相邻题，E 编辑，A 执行当前队列无编辑动作，X 确认后驳回/废弃。弹窗支持焦点进入、Escape、关闭后焦点返回。CSS 按 1366 两栏、820 以下单列，复用颜色、卡片、标签和按钮，移动端触控高度不小于 44px。

- [ ] **步骤 4：运行前端完整验证**

  运行：`npm test -- --run`、`npm run type-check`、`npm run build`  
  预期：全部通过。

- [ ] **步骤 5：提交**

  提交组件、视图、样式与测试，信息为 `feat: complete review actions and keyboard flow`。

---

### Task 9：E2E、文档、整模块审查与合并

**文件：**
- 新建：`frontend/e2e/question-review.spec.ts`
- 修改：`README.md`
- 新建：`docs/reviews/2026-12-15-question-review-governance-review.md`

**接口：**
- 使用：全部前八项交付

- [ ] **步骤 1：写并运行浏览器场景**

  E2E 显式使用 `-UseFakeLlm`，通过管理员 API 准备课程与考点、创建一项生成任务并等待终态，再登录 `/admin/review`：
  1. 待公共化找到该题并打开详情；
  2. 修改后公共化，修改题干并提交，断言版本递增且进入公共状态；
  3. 主动停用，断言进入复核池并显示将恢复为公共可用；
  4. 复核恢复，断言回到 `active/public`；
  5. 检查 1366px 与 375px 截图和 320px 无横向溢出。

  后端集成测试已覆盖私有题恢复与历史快照，不在浏览器重复制造无入口场景。

- [ ] **步骤 2：更新 README**

  记录 `/admin/review`、队列与接口、六项审核动作、主动停用/原态恢复、乐观锁、批量部分回执、审计、编辑白名单和“不提供学生公共题库浏览页”的本阶段边界。

- [ ] **步骤 3：执行完整验证矩阵**

  后端运行 `python -m pytest -q`、`ruff check .`、`mypy app`；前端运行单测、类型检查、生产构建和完整 Chromium E2E。记录真实数量、耗时与失败。

- [ ] **步骤 4：整模块自审与报告**

  按五个审查重点检查全部差异、迁移无变化、真实截图、键盘焦点、日志与密钥扫描。Critical/Important 必须补失败测试后修复并重跑全量。报告使用汉字，如实记录作者自审限制、发现、修复、验证和暂缓项；提交 README 与报告，信息为 `docs: record question review governance review`。

- [ ] **步骤 5：推送并合并**

  推送功能分支，切到 `master` 后 `git merge --ff-only`，再推送 `origin/master`；确认本地与远端同提交、工作区干净、服务停止。

---

## 自审记录

- 设计覆盖：队列、单题六动作、主动停用、批量部分回执、编辑校验、历史快照、乐观锁、审计、管理页面和验证均有任务。
- 类型一致性：领域 `ReviewQuestionState/ReviewMutation` 被仓储消费；端口命令/结果被 HTTP 与前端类型逐项对应。
- 风险覆盖：五个审查重点均在领域单测、PostgreSQL 集成测试、仓库/组件测试或浏览器场景中固定。
- 范围控制：无新迁移、无反馈自动停用、无公共题库浏览页、无新依赖；编辑后向量处理采用已确认的“清除旧向量”取舍。
