# 实施计划：助手真流式、今日计划、学情周报、管理端与体验统一（2027-01-01）

Spec: `docs/superpowers/specs/2027-01-01-ux-streaming-onboarding-design.md`
分支：`codex/ux-streaming-onboarding`（基线 `master@5997432`）
测试环境：后端 `cd backend && ../../.venv/Scripts/python.exe -m pytest ...`（用 `E:/WorkBook_Agent/.venv/Scripts/python.exe`）；前端 `cd frontend && npx vitest run ...`；E2E 沙箱内 `npx playwright test --trace off --output=<新目录>`，跑完 `cp .local/run/processes.user.json .local/run/processes.json`。

## Task 1 — LLM 流式端口与两个 Provider
- 文件：`backend/app/application/llm_ports.py`、`backend/app/infrastructure/openai_compatible_llm.py`、`backend/app/infrastructure/deterministic_llm.py`
- 新增 `LlmStreamChunk` / `LlmStreamProvider`；两个 Provider 实现 `chat_stream`；确定性 Provider 按 6 字分片。
- 测试：`tests/unit/test_llm_stream.py`（确定性分片拼回全文、工具调用终止块、OpenAI SSE 文本/工具分片聚合与错误映射）。
- 验证：`pytest tests/unit/test_llm_stream.py tests/unit/test_openai_compatible_llm.py tests/unit/test_deterministic_llm.py -q`、`ruff`、`mypy app`。

## Task 2 — 迁移 0022 + 助手消息状态与保存扩展
- 文件：`backend/alembic/versions/0022_assistant_message_status.py`、`app/infrastructure/assistant_models.py`、`assistant_store.py`（`save_turn` 支持预生成 id / `message_status` / `replace_message_id`，`get_conversation` 返回 `status`）、`domain/assistant.py`（`EventName.STAGE`、`AssistantMessageStatus`、`ASSISTANT_REGENERATE_UNSUPPORTED_MESSAGE`）。
- 测试：`tests/integration/test_assistant_message_status_migration.py`（0008 旧库升 0022、CHECK 约束、默认 complete）。

## Task 3 — 助手服务流式化、停止落库与重新生成
- 文件：`app/application/assistant_service.py`、`app/interfaces/http/assistant.py`、`assistant_schemas.py`（如需要）。
- `send_message` 协程返回异步事件迭代器；`_run_model_turn` 变为异步生成器并推送 `stage` / 工具事件 / 实时 `message_delta`；中断捕获保存 `stopped`；新增 `regenerate`；控制器新增 `POST /conversations/{id}/messages/{message_id}/regenerate`。
- 测试：`tests/integration/test_assistant_stream_api.py`（多段 delta == 全文、stage 顺序、工具事件先于文本、abort 后状态 stopped、重新生成替换最后一条 / 非最后一条 409 / 401/404）；既有 `test_assistant_api.py` 全量回归。

## Task 4 — 今日计划（`/me/today-plan`）与助手计划对齐
- 文件：`app/domain/today_plan.py`、`app/application/today_plan_ports.py`、`today_plan_service.py`、`app/infrastructure/today_plan_store.py`、`app/interfaces/http/today_plan.py` + schemas + 路由注册；`domain/learning_plan.py` 可选 `primary`；`assistant_service._plan_learning` 传入 `decide_primary` 结果。
- 测试：`tests/unit/test_today_plan.py`、`tests/integration/test_today_plan_api.py`（四分支优先级、ongoing 计算、onboarding 推导、未登录 401、隔离用户）；`test_assistant.py` 计划用例补充进行中分支。

## Task 5 — 学情周报对比与标定移出学生端
- 文件：`app/domain/learning_report.py`（`PeriodStats` / `WeakPointMove` / `PeriodComparison` + 纯函数）、`application/learning_report_ports.py`、`infrastructure/learning_report_store.py`（前后窗口、掌握度增量、薄弱点迁移）、`interfaces/http/learning_report_schemas.py`。
- 测试：`tests/unit/test_learning_report.py`（对比与迁移纯函数）、`tests/integration/test_learning_report_api.py`（7 天对比、历史基线缺省 null）。
- 前端：`api/mastery.ts` 严格解析 `comparison`、`MasteryView` 新增对比卡并移除难度标定块（Task 9 统一做前端）。

## Task 6 — 管理端用量与运行参数接口 + 标定观测
- 文件：`app/domain/usage.py`、`app/application/usage_ports.py`、`usage_service.py`、`app/infrastructure/usage_store.py`、`app/interfaces/http/admin_usage.py` + schemas + 路由注册。
- 测试：`tests/unit/test_usage.py`（特征标签、成功率口径）、`tests/integration/test_admin_usage_api.py`（窗口过滤、按功能/模型聚合、月度成本、生成成功率、标定样本、配置只读、权限 401/403/422、days 白名单）。

## Task 7 — 前端：助手流式交互、停止/复制/重新生成/阶段提示
- 文件：`api/assistant.ts`（`stage` 事件解码、`regenerateAssistantMessage`、`AssistantMessage.status`）、`views/AssistantView.vue`（AbortController、停止按钮、阶段文案、复制回答、重新生成、中断保留）、`utils/markdown.ts`（代码块复制按钮 `data-copy`? 由 `AssistantMarkdown.vue` 事件委托实现复制，不改渲染 HTML 安全边界）、`AssistantMarkdown.vue`、`styles/*`。
- 测试：`api/assistant.test.ts`、`utils/markdown.test.ts`、`components/AssistantMarkdown.test.ts`、`views/AssistantView.test.ts`。

## Task 8 — 前端：todayPlan store、桌宠联动、首页任务卡与新手引导
- 文件：`stores/todayPlan.ts`、`api/todayPlan.ts`、`components/AppShell.vue`（学生挂载拉取并写 `petStore.setTodayStats`）、`stores/pagePet.ts`（不变或仅类型）、`views/StudentHomeView.vue`（任务卡使用后端 primary + 兜底；新手三步卡片；关闭记忆）、`styles/redesign/*`。
- 不改 `PagePagePet.vue`。
- 测试：`stores/todayPlan.test.ts`、`views/StudentHomeView.test.ts`（新增：后端 primary 渲染、新手卡片显示/关闭/完成态、加载失败兜底）、`components/AppShell.test.ts`（如存在）。

## Task 9 — 前端：学情周报对比卡、概念提示、生成入口定位、空态按钮
- 文件：`api/mastery.ts` + 测试、`views/MasteryView.vue` + 测试（对比卡、移除标定 `<details>`）、`components/ConceptHint.vue` + 测试、挂载到 `ExerciseView.vue`/`ExerciseResultView.vue`/`VariantGenerationDialog`/`QuestionTutor.vue` 等、`GenerationView.vue`/`WorkbookView.vue`/`PresetShelfView.vue` 页头定位句、`HistoryView.vue`/`FeedbackView.vue`/`WrongReviewView.vue` 空态按钮。

## Task 10 — 前端：管理端确认弹窗、用量页、出题结果区、日期控件、计时、辅助文字
- `ReviewView.vue`/`PresetManagementView.vue`/`PresetPaperEditorView.vue` 6 处 `ConfirmDialog`；`api/adminUsage.ts` + `views/AdminUsageView.vue` + 测试 + 路由 + `AppShell` 管理导航 + `AdminHomeView` 模块入口；`ReadyQuestionList.vue` 折叠切换 + `GenerationView.vue` sticky 左列与吸底操作条 + 生成器样式；`components/AppDateInput.vue` + `WrongReviewView.vue` 使用 + 测试；`ExerciseView.vue` 练习模式隐藏计时；`styles/redesign` 字号与对比度调整；`docs/UI视觉规范.md` 三层容器规范。

## Task 11 — 性能：路由懒加载与 CSS 清理
- `router/index.ts` 动态导入；核对受影响的路由测试；CSS 未引用规则清理脚本 + 构建体积对比；补一条路由懒加载测试。

## Task 12 — 文档、审查、全量回归与合并
- `docs/需求规格说明书.md` v2.0、`docs/UI视觉规范.md`、`README.md`、`docs/开发交接文档.md`（§5.17、§9.2、§15 坑、§16/§17 基线、迁移 0022）、`docs/reviews/2027-01-01-ux-streaming-onboarding-review.md`、`.workbuddy/memory`。
- 后端全量 pytest（`PYTEST_DEBUG_TEMPROOT=.local/pytest-temproot`）、ruff、mypy；前端 Vitest + type-check + build；E2E 全量。
- 提交合并 `master`，沙箱外由用户 `git push origin master`。
