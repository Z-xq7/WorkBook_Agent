# 管理端洞察补全 + AI 助手纯文本与 Markdown 实施计划

- 设计：`docs/superpowers/specs/2026-12-30-admin-insight-assistant-md-design.md`
- 分支：`codex/admin-insight-assistant-md`（基线 `d9044d8`）
- 数据库：无新迁移（最新仍为 `0020_exercise_mode`）；测试库 `workbook_agent_test`
- 约定：每个 Task 先红后绿、逐任务提交、跑定向 pytest / vitest + ruff / mypy / vue-tsc；后端 pytest 与 E2E 串行。

## Task 1 后端：题库统计趋势与生成拦截

改动：
- `backend/app/domain/question_stats.py`：新增 `TREND_WINDOW_DAYS=(7,30)`、`DEFAULT_TREND_WINDOW_DAYS=7`、`REVIEW_PASS_ACTIONS`、`REVIEW_REJECT_ACTIONS`、`GENERATE_GATE_ORDER`、`GENERATE_GATE_LABELS`、`GENERATE_GATE_UNKNOWN_LABEL`、`generate_gate_label`。
- `backend/app/application/question_stats_ports.py`：新增 `QuestionStatsTrendPoint`、`QuestionStatsTrend`、`GenerationGateCountView`；`QuestionStatsView` 增 `trend`、`generation_gates`；端口签名 `stats_for_subject(subject_id, *, days=...)`。
- `backend/app/application/question_stats_service.py`：`get_stats(subject_id, *, days=...)` 透传。
- `backend/app/infrastructure/question_stats_store.py`：`stats_for_subject` 按设计 §3.3 聚合 5 类序列，窗口按北京时间自然日 `[today-days+1, today]`，空日补 0；`generation_gates` 按 gate 分组、固定顺序输出并追加未知 gate。
- `backend/app/interfaces/http/question_stats.py`：`days: Literal[7, 30] = Query(default=7)`。
- `backend/app/interfaces/http/question_stats_schemas.py`：新增三个 Response 与 `from_view`，`QuestionStatsResponse` 增字段。
- 测试：
  - `backend/tests/unit/test_question_stats.py`：`generate_gate_label` 已知/未知/空、动作集合覆盖 `ReviewAction` 七值。
  - `backend/tests/integration/test_question_stats_api.py`：默认 7 天与长度、`days=30`、非法 days 422、北京时间日界（UTC 16:30 属次日）、新增题目/审核通过/驳回/新增反馈/已处理反馈分类、课程隔离、`generation_gates` 按 gate 且只算窗口内本课程、课程不存在 404。

验证：`cd backend && python -m pytest tests/unit/test_question_stats.py tests/integration/test_question_stats_api.py -q`；`ruff check app tests`；`mypy app`。

## Task 2 后端：审核单题直达

改动：
- `backend/app/application/review_ports.py`：`ReviewFilter` 增 `question_id: UUID | None = None`。
- `backend/app/infrastructure/review_store.py`：`_conditions` 在 `question_id` 非空时只留 `is_deleted=false` + `id == question_id`，跳过队列状态条件与其余筛选；为空时逻辑不变。
- `backend/app/interfaces/http/review.py`：`list_review_queue` 增 `question_id: UUID | None = None`，传入 `ReviewFilter`。
- 测试：`backend/tests/integration/test_review_store.py`（或新建 `test_review_single_query.py` 按现有结构）：直达 active / suspended / auto_passed 题均命中 1 条；未知/删除题空列表；不传 `question_id` 原行为不变；`counts` 为全量；API 层校验 `question_id` 参数（可放现有审核 API 测试文件，若无则并入集成测试直测 service）。

验证：`pytest tests/integration/test_review_store.py -q`；`ruff`；`mypy app`。

## Task 3 后端：助手纯文本直出 + 提示词 v2 + 确定性模型帮助文本

改动：
- `backend/app/application/assistant_service.py`：`_run_model_turn` 的 `if not tool_calls:` 按设计 §8.1 改写。
- `backend/app/application/assistant_prompts.py`：`ASSISTANT_SYSTEM_PROMPT_VERSION = "assistant.system.v2"`；约束第 1 条替换、追加第 6 条 Markdown 约束。
- `backend/app/infrastructure/deterministic_llm.py`：`_assistant_result` 在意图匹配前加帮助类短语分支返回多级 Markdown 文本（`tool_calls=()`）。
- 测试：
  - `backend/tests/unit/test_assistant.py`：系统提示版本与文本断言更新。
  - `backend/tests/integration/test_assistant_api.py`：用可注入的假 provider 返回纯文本无工具 → 文本直出、无工具卡、`fallback=false`；返回空白 → `refused/no_tool` 卡 + 兜底；确定性模型「你可以帮我做什么」→ 文本含 `## 我可以帮你` 且无卡；工具型问句（「查一下我的学情」）仍走工具。

验证：`pytest tests/unit/test_assistant.py tests/integration/test_assistant_api.py -q`；`ruff`；`mypy app`。

## Task 4 前端：Markdown 渲染器与助手页接入

改动：
- 新增 `frontend/src/utils/markdown.ts`、`frontend/src/utils/markdown.test.ts`（按设计 §9.1 的规则与 XSS 用例）。
- 新增 `frontend/src/components/AssistantMarkdown.vue`、`frontend/src/components/AssistantMarkdown.test.ts`。
- `frontend/src/views/AssistantView.vue`：历史 assistant 气泡与 pending 流式气泡改用 `<AssistantMarkdown>`；用户气泡保持纯文本。
- `frontend/src/styles/redesign.css`：`.assistant-bubble--assistant .assistant-md` 与 `.assistant-md` 子元素样式（含表格横向滚动、代码块）。
- `frontend/src/views/AssistantView.test.ts`：Markdown 渲染、用户气泡不解析、流式渲染。

验证：`npx vitest run src/utils/markdown.test.ts src/components/AssistantMarkdown.test.ts src/views/AssistantView.test.ts`；`npm run type-check`。

## Task 5 前端：统计页趋势、生成拦截、Top 跳转、考点排序

改动：
- `frontend/src/api/questionStats.ts`：新类型 + 严格解析（`trend.days` 7/30、`points.length === days`、日期格式、非负整数）；`getQuestionStats(subjectId, days=7)`。
- `frontend/src/api/questionStats.test.ts`：解析与错误用例、URL 含 `days`。
- `frontend/src/views/QuestionStatsView.vue`：7/30 切换（`statsSerial` 竞态、切换课程保留窗口）、趋势面板（结论行 + 两张原生 SVG 柱图 + 图例 + 空态）、生成拦截分布条形、Top 10 题干与「查看审核详情」`RouterLink`、考点排序下拉（过滤→排序→分页，切换回第一页）。
- `frontend/src/views/QuestionStatsView.test.ts`：对应渲染、请求次数与参数、链接 target、排序与分页复位。
- `frontend/src/styles/redesign.css`：`.stats-window-switch`、`.stats-trend*`、`.stats-gate*`、`.stats-top-item__link`、考点排序控件样式（遵守 UI 规范）。

验证：`npx vitest run src/api/questionStats.test.ts src/views/QuestionStatsView.test.ts`；`npm run type-check`。

## Task 6 前端：管理首页待办 + 审核页/预置卷页 query

改动：
- `frontend/src/views/AdminHomeView.vue`：三张待办卡（`RouterLink` 整卡、`0` 显示「已清空」、失败 `—`）、概览卡精简为 3 张；`pendingFeedbackCount` 聚合与 `maintenanceCount` 请求。
- `frontend/src/views/AdminHomeView.test.ts`：数字/链接/空态/失败态/卡片数量。
- `frontend/src/api/review.ts`：`ReviewFilters` 增 `question_id?: string`。
- `frontend/src/stores/review.ts`：`pinnedQuestionId`、`openQuestion(questionId)`、`clearPinned()`；`switchQueue`/`load`/resolve 成功后清空定位（仅 `openQuestion` 设置）。
- `frontend/src/views/ReviewView.vue`：onMounted 读 `question_id` / `queue=revision`；定位条与「返回队列」；定位时隐藏批量条与改标题。
- `frontend/src/views/PresetManagementView.vue`：`status` 初值读取 `route.query.status`（白名单四值）。
- `frontend/src/stores/review.test.ts`、`frontend/src/views/ReviewView.test.ts`、`frontend/src/views/PresetManagementView.test.ts`：新增/更新用例。

验证：`npx vitest run src/views/AdminHomeView.test.ts src/stores/review.test.ts src/views/ReviewView.test.ts src/views/PresetManagementView.test.ts`；`npm run type-check`；`npm run build`。

## Task 7 E2E：助手 Markdown 直出 + 管理端洞察

改动：
- `frontend/e2e/assistant.spec.ts`：新增「你可以帮我做什么」用例（无 `refused` 卡、`.assistant-md strong` 与列表存在）；如现有断言受气泡结构影响同步。
- 新增 `frontend/e2e/admin-insight.spec.ts`：管理员登录 → 管理首页三张待办卡可见且可点 → 统计页趋势面板与 7/30 切换 → Top 10「查看审核详情」跳到 `/admin/review?question_id=` 并出现定位条 → 返回队列。
- `frontend/e2e/question-stats.spec.ts`：若现有断言与排序/链接变化冲突则同步。

验证：先确认无残留服务（`scripts/stop-local.ps1`），`npx playwright test --trace off --output=test-results-e2e-<时间>`；跑完 `cp .local/run/processes.user.json .local/run/processes.json` 并清理 `test-results-e2e-*`。

## Task 8 全量回归与文档同步

- 后端全量 `pytest -q`；`ruff check app tests alembic`；`mypy app`。
- 前端 `npx vitest run`、`npm run type-check`、`npm run build`、E2E 全量（串行）。
- 文档：`docs/需求规格说明书.md`（相关 FR 补一句趋势/单题直达/待办）、`docs/UI视觉规范.md`（新组件样式约定、基线）、`docs/开发交接文档.md`（§5 功能、§9.2 路由 query、§15 坑、基线数字）、`README.md`、新增 `docs/教师端_未来展望.md`、审查记录 `docs/reviews/2026-12-30-admin-insight-assistant-md-review.md`、`.workbuddy/memory/MEMORY.md` 与 `2026-12-30.md`、SDD 账本。
- `git switch master && git merge --ff-only codex/admin-insight-assistant-md`（沙箱内不 push）。

## Task 9 合并与交接

- 合并后确认工作区干净（仅用户未跟踪目录），向用户汇报基线、变更文件、需本机执行的动作（`git push origin master`）。
