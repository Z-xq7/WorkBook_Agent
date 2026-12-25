# 题目反馈与复核闭环实施计划

依据 `docs/superpowers/specs/2026-12-25-question-feedback-design.md`，分支 `codex/question-feedback`（自 `master` 拉出）。后端命令在 `backend/` 下执行（`../.venv/Scripts/python.exe -m pytest ... --basetemp=E:/WorkBook_Agent/.local/pytest_full_tmp/<name>`、`../.venv/Scripts/python.exe -m ruff check app tests alembic`、`../.venv/Scripts/python.exe -m mypy app`），前端在 `frontend/` 下执行。

## Task 1：领域规则与迁移模型
- `backend/app/domain/question_feedback.py`：七类枚举与中文标签、状态/处理方式枚举与标签、说明字段校验、可反馈状态、阈值判断、知识补丁基础校验、错误类与文案。
- `backend/app/domain/review.py`：公开题目补丁校验函数供采纳改题复用。
- `backend/app/infrastructure/question_feedback_models.py`、`backend/alembic/versions/0016_question_feedback.py`：`question_feedbacks` 表、检查约束、唯一约束与索引、升级/降级。
- `backend/app/core/config.py`、`.env.example`：`QUESTION_FEEDBACK_SUSPEND_THRESHOLD=3`（1—20）。
- `backend/tests/unit/test_question_feedback.py`、`backend/tests/integration/test_question_feedback_migration.py`。

## Task 2：存储、应用服务与接口
- `backend/app/application/question_feedback_ports.py`、`question_feedback_service.py`：提交、本人列表、标记已读/全部已读、管理员题目反馈列表、逐条处理；端口数据类与 `QuestionFeedbackStore` Protocol。
- `backend/app/infrastructure/question_feedback_store.py`：事务锁、查重、阈值自动停用、审计、题目内容更新、考点替换、列表查询、已读更新、管理员详情汇总。
- `backend/app/interfaces/http/question_feedback.py`、`question_feedback_schemas.py`、`errors.py`、`dependencies.py`、`app.py`：五个学生/管理员端点与错误码映射。
- `backend/app/infrastructure/review_store.py`、`app/application/review_ports.py`、`interfaces/http/review_schemas.py`：复核池并集条件、`feedback_count`、恢复/废弃联动待处理反馈并写审计。
- `backend/tests/integration/test_question_feedback_api.py`：提交、校验、自动停用、列表与已读、管理员处理、改题/改考点、版本冲突、复核池与审核联动。

## Task 3：前端 API 与学生端
- `frontend/src/api/feedback.ts`、`frontend/src/api/feedback.test.ts`。
- `frontend/src/components/QuestionFeedback.vue`、`QuestionFeedback.test.ts`：作答页/结果页反馈面板。
- `frontend/src/views/FeedbackView.vue`、`FeedbackView.test.ts`、路由 `/feedback`、`AppShell` 学生导航“我的反馈”。
- `frontend/src/views/StudentHomeView.vue`、`StudentHomeView.test.ts`：未读处理结果通知卡与全部标为已读。
- `ExerciseView.vue`、`ExerciseResultView.vue` 接入组件及单测；`styles/base.css` 相关样式与响应式适配。

## Task 4：前端管理员审核端
- `frontend/src/api/review.ts`、`reviewFixture.ts`：`feedback_count`、`listQuestionFeedbacks`、`resolveQuestionFeedback` 或复用 feedback API。
- `ReviewQueueTable.vue`、`ReviewQueueTable.test.ts`：待处理反馈数标签。
- `stores/review.ts`、`stores/review.test.ts`：选中加载反馈、串包防护、逐条处理成功刷新、版本冲突/已处理错误处理。
- `ReviewDetailDrawer.vue`、`ReviewDetailDrawer.test.ts`：反馈区块、处理说明、三动作按钮与重试。
- `KnowledgeEditDialog.vue`、`KnowledgeEditDialog.test.ts`：主/关联考点编辑。
- `ReviewEditDialog.vue`、`ReviewView.vue`：采纳改题复用编辑弹窗、采纳改考点、不采纳、刷新与链接；扩展组件测试。

## Task 5：E2E、全量回归、审查与文档
- `frontend/e2e/feedback.spec.ts`：提交反馈 → 管理员复核池处理改考点/不采纳 → 学生首页通知与 `/feedback` 标为已读 → 三档视口无横向溢出。
- 全量后端 `pytest`、ruff、mypy；前端 `npm test -- --run`、`type-check`、`build`；`npx playwright test --trace off`。
- 独立只读审查并修复；`docs/reviews/2026-12-25-question-feedback-review.md`；同步 `README.md`、`docs/开发交接文档.md`、设计文档、`.workbuddy/memory/2026-12-25.md`；`git diff --check`，不暂存 `docs/imports/`、`前端概念稿/` 与 `.local/`；提交并 `--ff-only` 合并 `master` 推送。
