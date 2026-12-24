# AI 学习助手与用户自定义模型实施计划

依据 `docs/superpowers/specs/2026-12-24-ai-assistant-design.md`，分支 `codex/ai-assistant`。后端命令在 `backend/` 下执行（`../.venv/Scripts/python.exe -m pytest -q`），前端在 `frontend/` 下执行。

## Task 1：模型设置数据层与领域规则
- `0013_user_model_settings` 迁移：`user_model_settings` 表、`model_usages.model_source` 列与索引；ORM 模型。
- `app/domain/model_settings.py`：`ModelScope`、URL 校验（HTTPS、无凭据/查询/片段、禁止 IP 字面量与内网/本地域名与私网解析）、模型名/密钥校验、错误文案。
- `app/infrastructure/model_settings_store.py` + `model_gateway.py`：Fernet 加解密（`MODEL_SETTINGS_ENCRYPTION_KEY` 或 `JWT_SECRET` 派生）、配置 CRUD、官方/自定义 Provider 选择、`model_usages` 记录封装。
- 迁移测试 `test_user_model_settings_migration.py`。

## Task 2：模型端口扩展与 Provider
- `llm_ports.py`：`LlmToolCall`、消息 `tool_call_id`/`tool_calls`、结果 `tool_calls`、`chat` 可选 `tools`/`tool_choice`/`max_tokens`。
- `openai_compatible_llm.py`：显式运行时配置构造（官方/自定义）、工具调用解析、响应体 1 MiB 限制、自定义禁用重定向/代理/不发送 DeepSeek 专有 `thinking`。
- `deterministic_llm.py`：助手 `feature="assistant"` 意图→固定工具调用与工具摘要回复，测试模式不访问外网。
- `generation_worker.py`：按任务 `user_id` 的 `generation` 作用域选择 Provider 与模型配置，用量写 `model_source`。
- 配置项与 `.env.example` 占位（真实助手密钥仅写 `.local/env.local`）。
- 单元测试：Provider 扩展、模型设置领域与加密、网关选择。

## Task 3：助手数据层与领域协议
- `0014_assistant` 迁移：`assistant_conversations`、`assistant_messages`、`tool_calls`、`ai_response_cache` 与 ORM 模型。
- `app/domain/assistant.py`：6 个工具名、白名单、参数 Pydantic 模型（严格）、卡片类型/事件常量、固定兜底文案、作用域校验；工具 Schema。
- `assistant_store.py`：会话/消息/工具调用/缓存/课程目录/学情摘要/题目检索/讲解查询/用量统计。
- 迁移测试 `test_assistant_migration.py`。

## Task 4：助手应用服务与 HTTP
- `assistant_ports.py`、`assistant_prompts.py`、`assistant_tools.py`、`assistant_service.py`：SSE 编排、Function Calling 循环、只读工具执行、写工具确认与幂等执行、缓存、限额、平台默认模型保护、模型来源记录。
- 工具复用 `GenerationTaskService`、`VariantTaskService`、`WorkbookService`、`WorkbookExportService`；导出模块允许 `source=workbook` 进行中练习。
- `model_settings_service.py` 与 HTTP `/api/v1/me/model-settings*`（GET/PUT/DELETE/test）。
- HTTP `/api/v1/assistant/*`（会话 CRUD、消息 SSE、工具确认）、错误码、依赖装配、路由注册。
- 集成测试 `test_assistant_api.py`、`test_model_settings_api.py`、导出模块回归断言。

## Task 5：前端
- `api/http.ts` 增加 `postEventStream`（鉴权、401 刷新、非 2xx 解析、SSE 流）。
- `api/assistant.ts`、`api/modelSettings.ts` 与类型。
- `/assistant` 页面：历史会话、新建/删除、流式气泡、工具卡片、确认卡片、模型来源与兜底入口。
- `/settings/model` 页面：两作用域卡片、密钥只写、保存、测试连接、清除、恢复默认；不展示费用文案。
- 路由、`AppShell`、学生首页入口；生成页与组卷页模型来源提示；`base.css` 响应式（1366/375/320 无横向溢出）。
- 单测：API、HTTP、两个页面、路由与受影响视图。

## Task 6：端到端与全量回归
- `frontend/e2e/assistant.spec.ts`：只读/讲解/学情/生成确认/组卷导出、模型设置保存测试恢复与来源提示、删除与历史、三档视口无溢出；测试模式不访问外网。
- 全量：后端 `pytest -q`、`ruff check app tests alembic`、`mypy app`；前端 `npm test -- --run`、`type-check`、`build`；`npx playwright test --trace off`；迁移升级/降级/再升级。

## Task 7：审查、文档与合并
- 独立只读审查分支差异并修复发现、补测。
- `docs/reviews/2026-12-24-ai-assistant-review.md`；同步 `README.md`、`docs/开发交接文档.md`、`.workbuddy/memory/2026-12-24.md`、导出设计 §4.2 口径。
- `git diff --check`，确认无密钥/`.local/` 被跟踪；提交、`--ff-only` 合并 `master` 并推送。
