# 学情看板补全实施计划

依据 `docs/superpowers/specs/2026-12-26-learning-report-design.md`，分支 `codex/learning-report`（自 `master` 拉出）。

后端命令在 `backend/`：`../.venv/Scripts/python.exe -m pytest ... --basetemp=E:/WorkBook_Agent/.local/pytest_full_tmp/<name>`、`../.venv/Scripts/python.exe -m ruff check app tests alembic`、`../.venv/Scripts/python.exe -m mypy app`。前端在 `frontend/`：`npm test -- --run`、`npm run type-check`、`npm run build`、`npx playwright test --trace off`。

## Task 1：后端领域与单测
- `domain/learning_report.py`：窗口常量、三档目标正确率（0.85/0.65/0.45）、`ratio`（Decimal 四舍五入 3 位）、`build_trend`（连续补零）、`compute_digestion`（`removed` 不进分母）、`compute_calibration`（三档 + 作答加权平均绝对偏差）、数据类与标签。
- `tests/unit/test_learning_report.py`：舍入与空分母、趋势补齐与窗口外忽略、消化率口径、标定偏差加权与空档。

## Task 2：端口、服务、存储与接口
- `application/learning_report_ports.py`、`learning_report_service.py`：视图数据类、`LearningReportStore` 协议、`LearningReportSubjectNotFound`、北京时间当日计算与窗口校验。
- `infrastructure/learning_report_store.py`：只读聚合——课程存在性、累计与去重北京时间日期、窗口趋势（UTC 边界）、错题三态、快照自评难度回退 `answer_records.difficulty` 的 SQL `CASE` 聚合。
- `interfaces/http/learning_report_schemas.py`、`learning_report.py`：`GET /mastery/report`（`days: Literal[7,30]`、可选 `subject_id`）；`dependencies.py`、`app.py`、`errors.py` 接入。
- `tests/integration/test_learning_report_api.py`：鉴权/校验/404、空用户、跨北京日期边界、课程过滤、错题消化、标定回退与加权、用户隔离、复习作答计入、实时性。
- 定向运行 + ruff + mypy。

## Task 3：前端 API 与解析
- `api/mastery.ts`：新增学情报告类型、`parseLearningReport` 严格校验（`REPORT_RESPONSE_INVALID`）、`getLearningReport(days, subjectId?)`。
- `api/mastery.test.ts`：请求路径/编码、完整解析、非法响应用例。

## Task 4：学情看板页面与样式
- `views/MasteryView.vue`：并行加载概览与看板；`reportSerial` 丢弃过期响应；课程下拉移至看板标题行；四张指标卡、原生 SVG 趋势图（7/30 天切换、空态、读屏列表）、难度标定偏差卡（内部观测）、错题本/薄弱点推荐入口；独立加载/错误/重试。
- `styles/redesign.css`：`.learning-*` 区块，桌面临两列、窄屏单列；1366/375/320 无横向溢出。
- `views/MasteryView.test.ts`：保留既有用例并补充看板渲染、切换、竞态、错误隔离、空态、入口链接。

## Task 5：E2E、全量回归、审查与文档
- 新增 `frontend/e2e/learning-report.spec.ts`（学生作答后看板变化、趋势点、入口跳转、7/30 天切换、三档视口无溢出，数据自清理）。
- 跑全量 Vitest、type-check、build、后端全量 pytest/ruff/mypy、全量 Chromium E2E。
- 独立只读审查并修复，写 `docs/reviews/2026-12-26-learning-report-review.md`；同步 `README.md`、`docs/开发交接文档.md`、`docs/UI视觉规范.md`、`.workbuddy/memory/`。
- `git diff --check`，不暂存 `docs/imports/`、`前端概念稿/`、`.local/`；提交 `feat: 补齐学情看板与学习报告接口`，`--ff-only` 合并 `master` 并尝试推送。
