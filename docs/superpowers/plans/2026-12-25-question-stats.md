# 题库质量统计页实施计划

依据 `docs/superpowers/specs/2026-12-25-question-stats-design.md`，分支 `codex/question-stats`（自 `master` 拉出）。后端命令在 `backend/` 下执行（`../.venv/Scripts/python.exe -m pytest ... --basetemp=E:/WorkBook_Agent/.local/pytest_full_tmp/<name>`、`../.venv/Scripts/python.exe -m ruff check app tests alembic`、`../.venv/Scripts/python.exe -m mypy app`），前端在 `frontend/` 下执行（`npm test -- --run`、`npm run type-check`、`npm run build`、`npx playwright test --trace off`）。

## Task 1：领域规则与单元测试
- `backend/app/domain/question_stats.py`：`POOL_STATUSES`、状态/难度/来源固定顺序与中文标签、`FEEDBACK_TOP_LIMIT=10`、`STEM_PREVIEW_LENGTH=80`、`preview_stem`、`pick_top_feedback_type`（计数降序、并列按 `FeedbackType` 声明顺序）。
- `backend/tests/unit/test_question_stats.py`：标签与顺序、题干预览边界、主要反馈类型选择。

## Task 2：应用端口、存储与接口
- `backend/app/application/question_stats_ports.py`：视图数据类、`QuestionStatsSubjectNotFound`、`QuestionStatsStore` 协议。
- `backend/app/application/question_stats_service.py`：薄服务。
- `backend/app/infrastructure/question_stats_store.py`：课程查询与 404；状态计数；概览（有效题库总数、待公共化、复核池积压与审核复核池同口径、待处理反馈）；难度/来源分布补零；考点题目数（全部关联、含停用/零题考点、章节与考点排序）；反馈 Top 10（全部/待处理计数、最近时间、主要类型、题干预览）。
- `backend/app/interfaces/http/question_stats_schemas.py`、`question_stats.py`：`GET /api/v1/admin/question-stats?subject_id=`；`dependencies.py` 新增服务依赖；`app.py` 注册路由；`errors.py` 注册 `SUBJECT_NOT_FOUND` 404。
- `backend/tests/integration/test_question_stats_api.py`：权限与校验、概览与分布精确计数、考点统计与排序、反馈 Top 10 排序/并列/截断/截断预览、与审核队列 `total` 一致性、反馈与审核操作后的联动变化、跨课程/已删除/生成中/已废弃隔离。

## Task 3：后端定向验证
- 运行新增单测与接口测试、既有反馈/审核相关测试；`ruff check app tests alembic`、`mypy app`；修正类型与风格问题。

## Task 4：前端 API 与页面
- `frontend/src/api/questionStats.ts`、`questionStats.test.ts`：类型、`parseQuestionStats` 严格校验、`getQuestionStats`。
- `frontend/src/views/QuestionStatsView.vue`、`QuestionStatsView.test.ts`：课程下拉默认首门启用课程；请求序号防过期响应；概览卡、难度/来源/状态分布百分比与进度条、考点横条列表、反馈 Top 10；加载/错误重试/无课程/空数据状态。
- 路由 `/admin/question-stats`、`AppShell.vue` 管理员导航“题库统计”、`AdminHomeView.vue` 统计卡片与说明文案、`AdminHomeView.test.ts`。
- `frontend/src/styles/base.css`：统计页样式与 1366/375/320 响应式适配，无横向溢出、无金额类文案。

## Task 5：E2E、全量回归、审查与文档
- `frontend/e2e/question-stats.spec.ts`：管理员准备课程/考点并生成题目、学生提交反馈 → 打开题库统计核对概览/分布/考点/反馈 Top 10 与刷新更新 → 三档视口无横向溢出。
- 前端全量单元、类型检查、构建；E2E 全量；后端全量 `pytest`（等待实际完成确认数字）。
- 独立只读审查并修复全部问题，补足测试缺口；写 `docs/reviews/2026-12-25-question-stats-review.md`；同步 `README.md`、`docs/开发交接文档.md`、设计文档、`.workbuddy/memory/2026-12-25.md`。
- `git diff --check`，不暂存 `docs/imports/`、`前端概念稿/`、`.local/`；提交 `feat: 实现题库质量统计页`，`--ff-only` 合并 `master` 并尝试推送。
