# 题目反馈与复核闭环设计（FR-16、FR-14-04、FR-12）

日期：2026-12-25

状态：已确认（2026-12-25 用户确认：入口为作答页与结果页；同学生同题同类去重且默认 3 个不同学生同类反馈自动停用；管理员逐条处理并联动改题/改考点；学生首页通知 + `/feedback` 反馈页）

依据：`docs/需求规格说明书.md`（FR-16、FR-12-01、FR-14-04、SR-09）、`docs/概要设计说明书.md` 5.2.5/5.13、`docs/开发交接文档.md` 5.7/5.8。

## 1. 目标与已确认取舍

让学生能对练习中的题目提交结构化反馈，反馈自动进入管理员复核池；同类反馈达到阈值时自动停用题目并保存停用前原态；管理员逐条处理反馈（采纳并改题、采纳并改知识体系、不采纳）或对题目执行恢复/废弃，处理结果通知学生并在审计日志留痕。

### 1.1 已确认决策

| 编号 | 决策 | 说明 |
|---|---|---|
| C1 | 入口范围：作答页当前题卡 + 结果页每题 | `ExerciseView` 当前题卡与 `ExerciseResultView` 每题卡展示可折叠“题目反馈”面板；错题本、复习页本期不接 |
| C2 | 自动停用计数：同学生同题同类去重 | `(user_id, question_id, feedback_type)` 唯一；同一学生重复提交复用原记录不重复计数；同题同类累计达到阈值（默认 3，配置 `QUESTION_FEEDBACK_SUSPEND_THRESHOLD`）时自动停用；累计口径为 `status != 'rejected'` 的不同学生数，已采纳与待处理均不扣减，不采纳不计入 |
| C3 | 管理员处理：逐条处理 + 联动改题/改考点 | 复核池详情列出该题全部反馈与计数；待处理反馈可“采纳并改题”（复用题目编辑对话框）、“采纳并改知识体系”（调整题目主考点与关联考点）、“不采纳”；同时保留题目级恢复/修改后恢复/废弃动作；恢复联动写 `feedback.rejected_by_restore`，废弃联动写 `feedback.question_discarded`，其余处理写 `feedback.adopt_question` / `feedback.adopt_knowledge` / `feedback.reject` 并全部写入审计日志 |
| C4 | 学生通知：首页通知卡 + `/feedback` 页 | 新增“我的反馈”页列出本人全部反馈与处理结果/备注；学生首页展示未处理结果通知卡，支持全部或单条标为已读 |

### 1.2 非目标

- 不在错题本、今日复习、AI 助手卡片中新增反馈入口；
- 不做反馈内容的人工编辑、驳回理由模板管理、通知邮件/站内信推送；
- 不做完整题库质量统计页（FR-14-04）；仅复核池条目展示待处理反馈数、题目反馈详情返回类型分布；
- 不自动修改知识图谱的前驱/后继关系；管理员处理“改知识体系”时可在详情中跳转知识体系管理页调整关系；
- 不自动回滚历史作答、掌握度或错题；题目修订/考点调整只影响后续作答与后续组卷；
- 不新增前端依赖，不引入流式或消息队列。

## 2. 规则设计

### 2.1 反馈类型与内容

| 枚举值 | 中文标签 | 说明 |
|---|---|---|
| `wrong_answer` | 答案错误 | 标准答案或解析有误 |
| `ambiguous_stem` | 题干歧义 | 题意不清、缺少条件 |
| `out_of_scope` | 超出课程范围 | 不属于当前课程/考点范围 |
| `duplicate` | 与已做题重复 | 与练习/历史题重复 |
| `difficulty_mismatch` | 难度不符 | 标注难度或实际难度偏差 |
| `wrong_knowledge_point` | 知识点标记有误 | 主考点或关联考点归属有误 |
| `other` | 其他 | 必须填写补充说明 |

- `description` 去首尾空白后存储：`other` 必填 1—500 字；其他类型可省略（空则存 `NULL`），填写时 1—500 字；超过 500 或 `other` 为空返回 `422 VALIDATION_ERROR`。
- 提交需携带 `exercise_id`：服务端校验练习归属当前学生（不存在/非本人 → `404 EXERCISE_NOT_FOUND`），且该题在练习条目中（否则 → `404 FEEDBACK_QUESTION_NOT_FOUND`）。
- 题目状态为 `generating`、`discarded` 时不可反馈（`409 FEEDBACK_NOT_AVAILABLE`）；`auto_passed`、`active`、`suspended` 可反馈。
- 幂等与去重：同一学生同一题目同一类型只保留一条记录；重复提交返回原记录（`200`）并带 `already_submitted=true`，不重复计数、不再触发停用；首次成功返回 `201`。不要求 `Idempotency-Key`，以自然唯一键保证幂等。

### 2.2 累计阈值与自动停用

- 新反馈写入后，若题目当前为 `auto_passed + private` 或 `active + public`，统计该题该类型 `status != 'rejected'` 的记录数；达到 `QUESTION_FEEDBACK_SUSPEND_THRESHOLD`（默认 3，1—20）时在同一事务内自动停用：
  - 保存 `previous_status` 与 `previous_visibility`；
  - 状态转 `suspended`、可见域转 `private`、`version + 1`、`updated_at` 更新；
  - 取消该题在错题本中的待复习计划（复用 `WrongReviewStore.cancel_for_question`）；
  - 写审计日志 `question.feedback_suspend`（`actor_id=NULL`，`target_type='question'`，`after` 含触发反馈类型、计数与阈值）。
- 已停用/已废弃/生成中的题目收到反馈只落库，不重复触发停用。
- 并发：反馈提交事务内先 `SELECT ... FOR UPDATE` 锁定题目行，再查重、写入并计数，避免并发越过阈值或重复插入触发唯一约束错误。
- 提交响应带 `auto_suspended` 表示本次是否触发自动停用。

### 2.3 复核池范围

- 复核池（`queue=revision`）包含：`status='suspended'` 的题目，或存在待处理反馈（`status='pending'`）且题目状态不为 `discarded` 的题目；去重按题目统计。
- 待公共化队列（`queue=pending`）保持原口径：`status='auto_passed' AND visibility='private'`，不因反馈改变；同一题可能同时出现在两个队列中，各自解决不同问题。
- `counts.revision` 按上述并集统计；复核池条目新增 `feedback_count`（该题待处理反馈数）。
- 停用题上的待处理反馈与状态恢复/废弃的联动（保证闭环不留悬空反馈）：
  - 管理员在审核接口执行 `restore` / `edit_restore` 时，该题待处理反馈统一记为 `rejected`（`resolution_note` 记录“管理员恢复题目”，`resolved_by=管理员`，`resolved_at=now`），学生收到处理结果；
  - 执行 `discard`（含批量驳回）时，该题待处理反馈统一记为 `adopted`、`resolution_kind='question_discarded'`（“已废弃题目”），学生收到处理结果；
  - 逐条处理完待处理反馈且题目不是 `suspended` 时，该题自然离开复核池。

### 2.4 管理员逐条处理

待处理反馈的三种处理动作：

| 动作 | 请求字段 | 效果 |
|---|---|---|
| 采纳并改题 `adopt_edit` | `version`、`patch`（既有 `ReviewPatch` 完整题目补丁）、`note?` | 校验版本（冲突 `409 REVIEW_CONFLICT`）与 `ReviewPatch` 领域校验（失败 `422 QUESTION_VALIDATION_FAILED` / `REVIEW_PATCH_INVALID`）；更新题目内容、归一化题干哈希、清空旧 Embedding、`version+1`；题目状态与可见域不变；反馈转 `adopted` + `question_edit` |
| 采纳并改知识体系 `adopt_knowledge` | `version`、`knowledge_patch`、`note?` | 校验版本与考点选择；替换题目主/关联考点、`version+1`；题目状态不变；反馈转 `adopted` + `knowledge_edit` |
| 不采纳 `reject` | `note?` | 反馈转 `rejected`、`resolution_kind=NULL`；不改变题目；无需版本 |

- `adopt_edit` 与 `adopt_knowledge` 不自动恢复题目状态：停用题仍需管理员通过“恢复原态/修改后恢复”重新上架（可先逐条处理再恢复）。
- 反馈已被处理（非 `pending`）再次处理 → `409 FEEDBACK_ALREADY_RESOLVED`。
- 逐条处理写入审计日志：`feedback.adopt_question` / `feedback.adopt_knowledge` / `feedback.reject`（`target_type='question_feedback'`），改题与改考点另写 `question.feedback_edit` / `question.knowledge_edit`（`target_type='question'`，含 before/after）。
- 并发：统一按“先锁题目行、再锁反馈行”的顺序（与审核恢复/废弃联动一致，避免死锁）；版本冲突返回 `409 REVIEW_CONFLICT` 并带 `current_version`。

### 2.5 改知识体系校验

`knowledge_patch`：

```json
{
  "primary_knowledge_point_id": "uuid",
  "knowledge_point_ids": ["uuid-primary", "uuid-linked"]
}
```

- `knowledge_point_ids` 去重后 1—5 个，且必须包含 `primary_knowledge_point_id`；
- 所有考点必须存在、属于题目所在课程、处于启用状态；
- 新主考点的 `bloom_levels` 必须包含题目当前 `bloom_level`；
- 违反任一项返回 `422 FEEDBACK_KNOWLEDGE_INVALID` 中文原因。
- 成功后替换 `question_kp` 中该题全部关联记录（`is_primary` 仅新主考点为真）；历史练习快照与既有作答记录不变，后续作答掌握度按新关联、后续组卷按新主考点过滤。

### 2.6 学生反馈查询与已读

- `unread` 定义：`status` 为 `adopted` 或 `rejected` 且 `read_at IS NULL`；待处理反馈不算未读通知。
- `GET /me/feedbacks` 返回本人反馈分页，支持 `unread_only`、`question_id`、`exercise_id` 过滤；响应顶层 `unread_count` 始终为本人全部未读已处理反馈数，用于首页通知角标。
- 标记已读只允许本人：待处理反馈标记已读 → `409 FEEDBACK_NOT_RESOLVED`；已读再标记幂等返回原 `read_at`；他人反馈隐藏为 `404 FEEDBACK_NOT_FOUND`。
- `read-all` 将本人全部已处理且未读反馈标记为已读，返回本次更新条数，幂等。

## 3. 数据模型

新增迁移 `0016_question_feedback`，仅新增一张表，不修改既有表结构。

### 3.1 `question_feedbacks`

| 列 | 类型 | 约束 / 说明 |
|---|---|---|
| `id` | uuid | 主键 |
| `question_id` | uuid | FK `questions(id)` ON DELETE CASCADE，非空 |
| `user_id` | uuid | FK `users(id)` ON DELETE CASCADE，非空（提交学生） |
| `exercise_id` | uuid | FK `exercises(id)` ON DELETE SET NULL，可空（提交时的练习上下文） |
| `feedback_type` | varchar(32) | 非空，`ck_question_feedbacks_type` 七类枚举 |
| `description` | text | 可空；非空时 1—500 字（`ck_question_feedbacks_description_len`）；`other` 必须有内容（`ck_question_feedbacks_other_description`） |
| `status` | varchar(16) | 非空默认 `pending`，`ck_question_feedbacks_status`：`pending`/`adopted`/`rejected` |
| `resolution_kind` | varchar(24) | 可空；`ck_question_feedbacks_resolution`：`status='adopted'` 时必须为 `question_edit`/`knowledge_edit`/`question_discarded`，`status<>'adopted'` 时必须为 NULL |
| `resolution_note` | text | 可空，≤500 字 |
| `resolved_by` | uuid | FK `users(id)` ON DELETE SET NULL，可空（自动停用/系统联动时可为空或记录管理员） |
| `resolved_at` | timestamptz | 可空 |
| `read_at` | timestamptz | 可空，学生阅读处理结果时间 |
| `created_at` | timestamptz | 非空默认 `now()` |

索引与约束：

- 唯一约束 `uq_question_feedbacks_user_question_type (user_id, question_id, feedback_type)`；
- 索引 `ix_question_feedbacks_question_status (question_id, status, created_at, id)`；
- 索引 `ix_question_feedbacks_user_created (user_id, created_at, id)`；
- 部分索引 `ix_question_feedbacks_user_unread (user_id, resolved_at, id) WHERE status <> 'pending' AND read_at IS NULL`。

### 3.2 既有表与端口

- `questions`：沿用 `previous_status`、`previous_visibility`、`version`；自动停用与审核停用一致。
- `review_ports.ReviewQueueItemView` 增加 `feedback_count: int`（待处理反馈数），由 `SqlAlchemyReviewStore._map_item` 注入。
- `audit_logs`：新增上述 `feedback.*`、`question.feedback_edit`、`question.knowledge_edit`、`question.feedback_suspend` 记录。
- 配置：`QUESTION_FEEDBACK_SUSPEND_THRESHOLD`（默认 3，1—20 整数），写入 `.env.example`。

## 4. 接口契约

统一前缀 `/api/v1`，均要求登录；学生接口仅能访问本人数据，管理员接口要求管理员角色（否则 `403`）。

### 4.1 提交题目反馈

`POST /api/v1/questions/{question_id}/feedback`（严格 Schema，`extra=forbid`）

```json
{
  "exercise_id": "uuid",
  "feedback_type": "wrong_knowledge_point",
  "description": "主考点应为循环嵌套，不是条件判断"
}
```

成功 `201`（重复提交返回 `200`）：

```json
{
  "id": "uuid",
  "question_id": "uuid",
  "exercise_id": "uuid",
  "feedback_type": "wrong_knowledge_point",
  "feedback_type_label": "知识点标记有误",
  "description": "主考点应为循环嵌套，不是条件判断",
  "status": "pending",
  "status_label": "待处理",
  "already_submitted": false,
  "auto_suspended": false,
  "created_at": "2026-12-25T09:00:00Z"
}
```

### 4.2 我的反馈列表

`GET /api/v1/me/feedbacks?page=1&size=10&unread_only=false&question_id=&exercise_id=`

```json
{
  "items": [
    {
      "id": "uuid",
      "question_id": "uuid",
      "question_stem_preview": "关于循环结构的说法哪项正确？",
      "exercise_id": "uuid",
      "feedback_type": "wrong_answer",
      "feedback_type_label": "答案错误",
      "description": "正确答案应为 B",
      "status": "adopted",
      "status_label": "已采纳",
      "resolution_kind": "question_edit",
      "resolution_label": "已修改题目",
      "resolution_note": "已修正答案",
      "created_at": "2026-12-25T09:00:00Z",
      "resolved_at": "2026-12-25T10:00:00Z",
      "read_at": null,
      "unread": true
    }
  ],
  "total": 1,
  "page": 1,
  "size": 10,
  "unread_count": 1
}
```

- `status_label`：待处理 / 已采纳 / 不采纳；`resolution_label`：已修改题目 / 已调整考点 / 已废弃题目；待处理或不采纳时为 NULL。

### 4.3 标记已读

- `POST /api/v1/me/feedbacks/{feedback_id}/read` → `200 {"id": "...", "read_at": "..."}`
- `POST /api/v1/me/feedbacks/read-all` → `200 {"updated": 2}`

### 4.4 管理员查看题目反馈

`GET /api/v1/admin/questions/{question_id}/feedbacks`

```json
{
  "question_id": "uuid",
  "items": [
    {
      "id": "uuid",
      "feedback_type": "wrong_answer",
      "feedback_type_label": "答案错误",
      "description": "正确答案应为 B",
      "status": "pending",
      "status_label": "待处理",
      "resolution_kind": null,
      "resolution_label": null,
      "resolution_note": null,
      "student": {"id": "uuid", "login": "student@example.com"},
      "resolved_by_login": null,
      "created_at": "2026-12-25T09:00:00Z",
      "resolved_at": null
    }
  ],
  "summary": {
    "pending": 1,
    "adopted": 0,
    "rejected": 0,
    "by_type": [
      {"feedback_type": "wrong_answer", "feedback_type_label": "答案错误", "pending": 1, "adopted": 0, "rejected": 0}
    ]
  }
}
```

### 4.5 管理员处理反馈

`POST /api/v1/admin/feedbacks/{feedback_id}/resolve`

```json
{
  "action": "adopt_edit",
  "version": 3,
  "patch": {"stem": "...", "options": [], "answer": {}, "analysis": "...", "error_cause_hint": "", "difficulty": "basic", "bloom_level": "understand", "self_assessed_difficulty": "basic"},
  "note": "已修正答案"
}
```

- `action` 取值 `adopt_edit` / `adopt_knowledge` / `reject`；`adopt_edit` 必须且只能携带 `version` + `patch`；`adopt_knowledge` 必须且只能携带 `version` + `knowledge_patch`；`reject` 不得携带 `version`/`patch`/`knowledge_patch`。违反 → `422 VALIDATION_ERROR`。
- 成功 `200`：

```json
{
  "id": "uuid",
  "question_id": "uuid",
  "status": "adopted",
  "status_label": "已采纳",
  "resolution_kind": "question_edit",
  "resolution_label": "已修改题目",
  "resolution_note": "已修正答案",
  "resolved_at": "2026-12-25T10:00:00Z",
  "question_version": 4,
  "question_status": "suspended",
  "question_visibility": "private",
  "pending_count": 0
}
```

### 4.6 错误码

| HTTP | code | 触发 |
|---|---|---|
| 404 | `EXERCISE_NOT_FOUND` | 练习不存在或不属于当前学生 |
| 404 | `FEEDBACK_QUESTION_NOT_FOUND` | 题目不在该练习条目中或题目不存在 |
| 404 | `FEEDBACK_NOT_FOUND` | 反馈不存在或不属于当前学生 |
| 404 | `QUESTION_NOT_FOUND` | 管理员查看/处理时题目不存在 |
| 409 | `FEEDBACK_NOT_AVAILABLE` | 题目处于 `generating`/`discarded`，不可反馈 |
| 409 | `FEEDBACK_ALREADY_RESOLVED` | 反馈已处理，不能再次处理或重复处理 |
| 409 | `FEEDBACK_NOT_RESOLVED` | 待处理反馈不能标记已读 |
| 409 | `REVIEW_CONFLICT` | 管理员处理反馈时题目版本已变化，带 `details.current_version` |
| 409 | `QUESTION_STATE_INVALID` | 题目当前状态不能改题/改考点 |
| 422 | `VALIDATION_ERROR` | 请求体字段/类型/长度非法 |
| 422 | `REVIEW_PATCH_INVALID` | 题目补丁缺字段或结构无效 |
| 422 | `QUESTION_VALIDATION_FAILED` | 题目内容领域校验失败 |
| 422 | `FEEDBACK_KNOWLEDGE_INVALID` | 考点选择非法（重复、缺失、停用、跨课程、主考点不支持当前 Bloom 层次） |

## 5. 分层职责

| 层 | 文件 | 职责 |
|---|---|---|
| 领域层 | 新增 `backend/app/domain/question_feedback.py` | 反馈类型/状态/处理方式枚举与中文标签、说明字段校验、可反馈状态判断、阈值判断、知识补丁基础校验、错误类与文案 |
| 领域层 | 修改 `backend/app/domain/review.py` | 公开题目补丁校验复用函数（供反馈采纳改题复用同一领域校验） |
| 应用层 | 新增 `backend/app/application/question_feedback_ports.py`、`question_feedback_service.py` | 提交（归属/去重/阈值停用）、本人列表与已读、管理员题目反馈列表与逐条处理编排；端口数据类与 `QuestionFeedbackStore` Protocol |
| 基础设施层 | 新增 `backend/app/infrastructure/question_feedback_models.py`、`question_feedback_store.py` | 表模型与约束；事务锁、查重、计数停用、审计、题目内容/考点更新、列表查询、已读更新 |
| 基础设施层 | 修改 `backend/app/infrastructure/review_store.py`、`app/application/review_ports.py`、`app/interfaces/http/review_schemas.py` | 复核池并集条件、`feedback_count`；题目恢复/废弃时联动处理待处理反馈并写审计 |
| 接口层 | 新增 `backend/app/interfaces/http/question_feedback.py`、`question_feedback_schemas.py`；修改 `errors.py`、`dependencies.py`、`app.py` | 五个学生/管理员端点、严格 Schema、错误码映射、服务装配 |
| 配置 | 修改 `backend/app/core/config.py`、`.env.example` | `QUESTION_FEEDBACK_SUSPEND_THRESHOLD` 及校验 |
| 迁移 | 新增 `backend/alembic/versions/0016_question_feedback.py` | `question_feedbacks` 建表、约束、索引与降级 |

## 6. 前端设计

### 6.1 API 与公共组件

- 新增 `frontend/src/api/feedback.ts`：类型 `FeedbackType`、`FeedbackStatus`、`FeedbackResolutionKind`、`FeedbackItem`、`MyFeedbackPage`、`AdminQuestionFeedbacks`、`FeedbackResolvePayload`、`FeedbackSubmitResult`；函数 `submitQuestionFeedback`、`listMyFeedbacks`、`markFeedbackRead`、`markAllFeedbacksRead`、`listQuestionFeedbacks`、`resolveQuestionFeedback`；对响应做基本结构校验；复用 `ApiError`。
- 新增 `frontend/src/components/QuestionFeedback.vue`：props `{ exerciseId: string; questionId: string }`；折叠入口“题目反馈”（`aria-expanded`）；按组件实例生成唯一面板 `id` 与 `radio` 名称，避免结果页多题串扰；首次展开加载该题本人已有反馈（跨练习去重）并展示类型状态；表单提供 7 类单选（已提交类型禁用并标注状态）、补充说明输入（`maxlength=500`，`other` 时必填并有必填提示）、提交按钮“提交反馈”；提交中禁用并显示“正在提交…”，成功显示“反馈已提交，等待管理员处理”或重复提交提示“你已提交过该类型反馈”；失败 `role="alert"` 保留输入；`key` 由父页面按题目条目变化重置。
- 修改 `ExerciseView.vue`：当前题卡 `QuestionTutor` 之后渲染 `<QuestionFeedback :key="current.id" :exercise-id="store.detail.id" :question-id="current.question_id" />`。
- 修改 `ExerciseResultView.vue`：每题结果卡末尾渲染 `<QuestionFeedback :key="item.item_id" :exercise-id="result.exercise_id" :question-id="item.question_id" />`。

### 6.2 学生反馈页与首页通知

- 新增 `frontend/src/views/FeedbackView.vue`（路由 `/feedback`，学生/管理员均可查看自己的反馈，但管理员通常无反馈；导航学生可见“我的反馈”）：
  - 头部展示未读数与“全部标为已读”按钮（无未读时禁用/隐藏）；
  - 列表展示题干预览、反馈类型、补充说明、状态标签、处理结果标签与备注、提交/处理时间；未读已处理项带“新结果”标记与“标为已读”按钮；
  - 分页、加载中、空状态（“还没有提交过题目反馈”）、错误重试；
  - 1366/375/320 无横向溢出，不展示内部枚举编码。
- 修改 `StudentHomeView.vue`：加载 `listMyFeedbacks({ unreadOnly: true, page: 1, size: 3 })`；`unread_count > 0` 时展示“题目反馈处理结果”通知卡（数量、最近条目摘要与处理结果、链接“查看我的反馈”和“全部标为已读”按钮）；加载失败不阻塞首页其它入口，可静默隐藏或展示轻量重试。

### 6.3 管理员审核页扩展

- 修改 `frontend/src/api/review.ts`、`reviewFixture.ts`、`ReviewQueueTable.vue`：`ReviewQuestion` 增加 `feedback_count`；表格题目标题旁显示“待处理反馈 N”标签（0 不显示）。
- 修改 `frontend/src/stores/review.ts`：选中题目时加载该题反馈（序号防串包），保存 `feedbacks`、`feedbacksLoading`、`feedbacksError`；新增 `loadFeedbacks`、`resolveFeedback`（请求成功后刷新队列、当前题目与反馈列表；版本冲突 `REVIEW_CONFLICT` 提示并刷新；`FEEDBACK_ALREADY_RESOLVED` 提示并刷新；失败保留当前反馈列表）；新增题目反馈加载失败重试。
- 修改 `frontend/src/components/review/ReviewDetailDrawer.vue`：新增“题目反馈”区域（加载/错误重试/空状态/列表）；每条展示类型、学生账号、说明、提交时间、状态；待处理项展示“处理说明（可选）”输入与三个按钮“采纳并改题”“采纳并改知识体系”“不采纳”；处理中禁用；题目级恢复/修改后恢复/废弃按钮保留。
- 修改 `frontend/src/views/ReviewView.vue`：管理反馈弹窗状态；`采纳并改题` 复用 `ReviewEditDialog`（按钮文案“保存修改并采纳”，提交调用反馈处理接口而非审核 resolve）；新增 `frontend/src/components/review/KnowledgeEditDialog.vue`（主考点单选 + 关联考点多选，加载该课程启用考点，校验主考点必选且属于关联考点，按钮“保存考点并采纳”，调用 `adopt_knowledge`）；`不采纳` 二次确认后调用 `reject`（携带该条处理说明）；“改知识体系”区域提供“前往知识体系管理”链接 `/admin/knowledge`；成功后反馈区块、复核池计数与当前题版本同步。
- 修改 `frontend/src/components/review/ReviewEditDialog.vue`：支持可选 `submitLabel` 与标题文案 prop，不影响现有审核编辑流程。

### 6.4 样式

- `styles/base.css` 追加 `.question-feedback*`、`.feedback-page*`、`.home-feedback*`、`.review-feedback*`、`.knowledge-edit-dialog` 等样式与 680px/420px 断点适配：保证 1366/375/320 无横向溢出，按钮/输入在窄屏换行或占满宽度。

## 7. 测试与验收

### 7.1 后端

- 单元 `backend/tests/unit/test_question_feedback.py`：七类标签、说明字段校验（`other` 必填、长度边界、去空白）、可反馈状态判断、阈值判断、知识选择基础校验（主考点必须包含、非法去重/数量）。
- 迁移 `backend/tests/integration/test_question_feedback_migration.py`：`0015 → 0016` 建表、唯一约束、类型/状态/处理方式/说明长度/`other` 必填/处理结果一致性检查、降级移除新表并保留题目与练习数据、再升级。
- 集成 `backend/tests/integration/test_question_feedback_api.py`：
  - 提交：未登录 401、练习归属/题目不在练习 404、无效类型/`other` 空/超 500 422、首次 201 与重复 200 `already_submitted`、`generating`/`discarded` 409、`abandoned`/历史练习可提交、`description` 去空白；
  - 自动停用：3 个不同学生同类触发（`active + public` → `suspended + private`，保存原态、版本 +1、错题复习计划取消、审计日志、响应 `auto_suspended=true`）；同学生重复不计；不同类型不合并；已不采纳的不计入；`auto_passed + private` 自动停用后原态仍为私有；
  - 学生列表与已读：仅本人、分页、`unread_only`、`question_id`/`exercise_id` 过滤、`unread_count`；待处理标记已读 409；本人标记已读成功且幂等；他人 404；`read-all` 更新计数与幂等；
  - 管理员：非管理员 403；题目反馈列表包含学生账号与类型/状态汇总；`reject`、`adopt_edit`、`adopt_knowledge` 成功与审计日志；版本冲突 409 REVIEW_CONFLICT；已处理再处理 409；`adopt_edit` 清空 Embedding、更新题干/答案/解析/版本、状态不变且历史练习快照不变；`adopt_knowledge` 替换 `question_kp` 主/关联、版本 +1、校验非法考点（重复/缺失/停用/跨课程/Bloom 不支持）422 FEEDBACK_KNOWLEDGE_INVALID；
  - 复核池：有 pending 反馈的 `active`/`auto_passed` 题进入 revision 队列并显示 `feedback_count`；处理后无 pending 且非 suspended 时离开；`suspended` 题恒在；`discarded` 不因反馈进入；`counts.revision` 去重；待公共化队列口径不变；
  - 联动：审核 `restore`/`edit_restore` 将待处理反馈记为 `rejected`（带备注）并通知；`discard`/批量驳回将待处理反馈记为 `adopted + question_discarded`；审计记录完整。
- 回归：既有审核测试、全量后端 pytest、ruff、mypy。

### 7.2 前端

- `api/feedback.test.ts`：路径、方法、查询参数、请求体、响应解析与结构校验失败。
- `components/QuestionFeedback.test.ts`：折叠按需加载、已有反馈禁用对应类型、各类型选择、`other` 必填与 500 字边界、提交成功/重复提示/失败保留、重试、无金额/免费付费文案。
- `components/review/KnowledgeEditDialog.test.ts`：预填当前考点、主考点必须包含、启用/停用筛选、提交载荷与错误展示。
- `components/review/ReviewDetailDrawer.test.ts`：反馈列表、计数、处理说明输入、三按钮事件、恢复/废弃动作保留、加载失败重试。
- `stores/review.test.ts`：选中加载反馈、序号防串包、逐条处理成功刷新队列/当前题/反馈、版本冲突刷新、已处理错误刷新、失败保留。
- `views/FeedbackView.test.ts`：列表/分页/未读标记/全部已读/空状态/错误重试。
- `views/StudentHomeView.test.ts`：未读通知卡展示、全部标为已读、无未读不显示、加载失败不影响其他入口。
- 扩展 `ExerciseView.test.ts`、`ExerciseResultView.test.ts`：挂载 `QuestionFeedback` 并传正确题目 ID、切换题目重置。
- `ReviewQueueTable.test.ts`：显示待处理反馈数标签。
- E2E `frontend/e2e/feedback.spec.ts`：生成练习 → 结果页提交“答案错误”与“知识点标记有误”两条反馈 → 管理员 `/admin/review` 复核池看到反馈计数与详情 → 对“知识点标记有误”采纳并改知识体系（选择主考点/关联考点）→ 对“答案错误”不采纳并填写说明 → 学生首页出现未读处理结果通知 → 进入 `/feedback` 查看两条结果并标为已读；三档视口 1366/375/320 无横向溢出。

## 8. 风险与取舍

| 风险 | 应对 |
|---|---|
| 恶意重复反馈刷停用 | 同学生同题同类唯一；不采纳不计入累计；阈值可配；自动停用保存原态可恢复/废弃 |
| 反馈与审核并发修改题目 | 反馈处理锁反馈行再锁题目行并校验版本，冲突 409 刷新；自动停用与反馈写入同事务 |
| 复核池范围扩大影响既有审核 | 仅当存在待处理反馈时 `active`/`auto_passed` 题进入 revision；无反馈时行为与既有完全一致；待公共化队列不变；补回归测试 |
| 恢复/废弃后反馈悬空 | `restore`/`edit_restore` 联动待处理反馈为 `rejected`，`discard` 联动为 `adopted + question_discarded` 并通知 |
| 改考点影响历史 | 只改 `question_kp` 与题目版本，历史练习快照/作答/掌握度不回滚；后续作答与组卷按新考点 |
| 管理员通过反馈入口绕过审核 | 反馈处理不能把 `auto_passed` 私有题直接变为公共题，也不能把停用题恢复；公共化/恢复仍走既有审核动作 |
| 首页通知影响主流程 | 通知加载失败静默降级，不阻塞首页入口；读取操作有错误提示 |
| 隐私 | 学生只能查看本人反馈；管理员查看包含学生账号用于核实；接口不返回其他学生信息 |
