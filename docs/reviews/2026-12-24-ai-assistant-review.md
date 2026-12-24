# AI 学习助手与用户自定义模型审查与验证记录

日期：2026-12-24
分支：`codex/ai-assistant`（设计提交 `41b6a70`，自 `master` `be76532` 拉出）
依据：`docs/superpowers/specs/2026-12-24-ai-assistant-design.md`、`docs/superpowers/plans/2026-12-24-ai-assistant.md`

## 1. 独立只读审查结论

由独立只读审查对工作区改动进行通读检查，未发现 P0 阻断项；提出 4 项 P1 与 9 项 P2。审查确认以下范围无问题：

- 作用域与越权：会话、消息、工具调用、模型配置均按 `user_id` 与软删除过滤；非本人或已删除资源 404；题目检索仅启用课程、active、未删除、五种客观题、public 或本人可见；组卷范围/错题/课程编码均复核归属。
- 确认状态机与幂等：写工具在发送阶段只落 `awaiting_confirm`；确认使用工具调用 ID 派生幂等键；取消后反向确认 409；重复确认返回当前结果；会话级/工具调用级 `pg_try_advisory_lock` 与 finally 解锁。
- 讲解答案伦理：`hint` 提示词不含答案/解析，缓存键包含模式，卡片/摘要不泄题。
- SSE 协议：事件顺序、切片还原、前端严格解码与缺 `done` 失败。
- 密钥保护：Fernet 加密、密钥不回显、无日志泄漏、`.local/` 未跟踪。
- 数据与迁移：`0013`/`0014` 与 ORM 一致，升级/降级/再升级与旧用量保留通过。

## 2. 问题处置

| 级别 | 发现 | 处置 |
|---|---|---|
| P1 | 平台默认模型月度保护查询按用户过滤，与“平台默认模型保护”口径不一致；且默认单价配置为 0 时保护不会触发 | 改为全平台累计 `feature='assistant' AND model_source='official'`（`assistant_service.py`/`assistant_store.py`）；新增集成测试：其他用户的官方成本达到阈值也会触发保护，启用自定义模型后不受限且 `cost_yuan=0`。说明：`explain_question` 虽在 Provider 入参传 `feature="explain"`，但用量统一通过 `_record_llm_usage` 写入 `feature='assistant'`，已计入保护。部署时需在环境配置真实单价，`.env.example` 保留占位说明 |
| P1 | `MODEL_SETTINGS_ENCRYPTION_KEY=`（空串）被当作短密钥拒绝，违背“留空由 `JWT_SECRET` 派生” | 校验器将 `None` 与空串统一归一化为 `None`，加密回退 `JWT_SECRET`；补充单元测试与 `.env.example` 注释 |
| P1 | Worker 解析自定义生成模型后，任务记录仍为 `deepseek-flash` | 新增 `SqlAlchemyGenerationTaskStore.set_runtime_model`，Worker 解析 Provider 后回写实际模型；题目 `source_model` 与 `model_usages.model` 原本即取实际模型；新增 Worker 集成测试验证任务、题目与用量均为实际模型且 `cost=0` |
| P1 | 组卷导出“练习已组好但导出失败”的结果卡丢失 `exercise_url` | `AssistantToolCard.vue` 的 result 分支渲染 `exercise_url` 为“进入练习”链接；补充组件测试 |
| P2 | 确认阶段范围失效/幂等冲突只落通用“操作执行失败” | `_execute_write_tool` 新增捕获 `AssistantToolPrepareError`（保留具体中文原因）与 `IdempotencyKeyConflict`（“请求参数已发生变化，请重新发起操作。”） |
| P2 | 主机校验未处理尾点；`validate_public_host` 在 async 路径同步 DNS 解析阻塞事件循环 | 拒绝主机尾点与连续点；`model_gateway.py` 与 `model_settings_service.py` 改为 `await asyncio.to_thread(validate_public_host, host)` |
| P2 | 测试连接上游 429 返回通用“暂时不可用”，无“模型服务限流”文案 | Provider 对 429 抛 `LlmTransientError("LLM 服务请求限流")`，测试连接映射为“模型服务限流，请稍后重试”；补充单测 |
| P2 | `RefusalReason` 缺少 `no_tool` 枚举，服务层用字面量 | 新增 `RefusalReason.NO_TOOL` 并在服务层引用；领域单测覆盖 |
| P2 | 输入框 Enter 未排除 IME 组合输入 | `AssistantView.vue` 增加 `handleEnter`，`event.isComposing` 为真时不发送 |
| P2 | `.env.example` 加密占位值恰好 ≥32 字节，被直接复制会成为公开已知密钥 | 改为留空并注释“留空由 `JWT_SECRET` 派生；请填高熵随机值，勿使用示例文本” |
| P2 | 测试缺口：保护阈值、自定义 Worker 模型、导出进行中组卷、429 文案等 | 已补：平台保护集成测试、自定义生成 Worker 集成测试、导出进行中组卷回归断言（`test_workbook_export_api.py`）、429/尾点/空密钥/未知工具等单测 |
| P2 | 模型设置并发读改写、首次并发插入唯一冲突、测试连接计数非原子 | 暂留：当前单用户配置页串行保存、冲突概率低；并发写入不会泄漏密钥或越权，后续如开放多端同时编辑再统一改为单事务条件更新 |
| P2 | `validate_public_host` 与 httpx 实际解析间存在 DNS rebinding 理论窗口；用量响应字段过严；会话视图仍返回内部 token/cost 字段 | 暂留：自定义端点已禁止重定向/代理并仅允许 HTTPS 公网域名，DNS 固定解析需更换 HTTP 客户端，超出本期范围；内部字段前端不展示，保持与现有接口兼容 |

## 3. 修复后新增/加强的验证

- 后端单元：`test_assistant.py`（工具白名单/Schema、严格参数、`validate_tool_args` JSON 回读、拒答、提示词隔离与缓存键、确定性工具调用）、`test_model_settings.py`（URL/主机/模型名/密钥校验、尾点拒绝、Fernet 加解密、空加密密钥回退、失败文案与 429 文案）、`test_openai_compatible_llm.py`（工具调用解析、自定义端点不发送 `thinking`、非法 tool_calls、429 文案）。
- 后端集成：`test_assistant_api.py`（会话生命周期、跨用户隔离、工具卡片、讲解 hint/explain 与缓存、非法参数拒绝、日限额、生成/组卷确认与幂等、平台默认模型保护与自定义模型绕过）、`test_model_settings_api.py`（默认视图、校验、加密落库、作用域隔离、测试连接与限流、清除恢复）、`test_assistant_migration.py`（`0013`/`0014` 升级/降级/再升级、约束与旧数据保留）、`test_generation_worker.py`（自定义生成模型实际模型记录）、`test_workbook_export_api.py`（进行中 `workbook` 可导出、其他来源仍 409）。
- 前端单测：`http.test.ts`（`postEventStream`）、`assistant.test.ts`（事件严格解码/流中断/请求路径）、`modelSettings.test.ts`、`AssistantToolCard.test.ts`（各卡片与结果链接）、`AssistantView.test.ts`（空态、流式、确认/取消、删除、结束态、错误保留输入）、`ModelSettingsView.test.ts`（加载、保存、字段标记、测试连接、清除确认）、`ModelSourceNotice.test.ts`、`router/index.test.ts`。
- E2E：`frontend/e2e/assistant.spec.ts` 覆盖登录、学生首页入口、学情/搜题/讲解提示/组卷确认/生成确认、导出记录跳转、历史回看、新建会话、行内删除、模型设置两作用域保存/测试连接/跨页来源提示/恢复默认、1366/375/320 三档无横向溢出与无费用文案。

## 4. 最终验证结果

- 后端 `pytest -q`：626 项通过（含新增助手/模型设置/迁移/Worker/导出回归用例；`EXIT:0`）
- 后端 `ruff check app tests alembic`：通过；
- 后端 `mypy app`：143 个源文件通过；
- 前端 `npm test -- --run`：51 个文件、271 项通过；
- 前端 `npm run type-check` / `npm run build`：通过；
- 前端 `npx playwright test --trace off`：16 项通过（新增助手 E2E 1 项，其余 15 项基线回归通过）
- 迁移 `0013`、`0014` 升级/降级/再升级测试通过（`test_assistant_migration.py`）。

## 5. 已知遗留与后续

- 并发编辑模型设置的冲突合并、DNS 固定解析、模型响应缺失部分 usage 的容错属 P2 改进，已在第 2 节说明，不阻断本期验收。
- 题内三级提示独立入口（FR-17 剩余部分）、手动组卷调整/缺口补题回填、简答题等仍按 `docs/后续开发实施流程.md` 推进。
- `.local/` 中的真实助手 API Key 与模型加密密钥保持本地忽略，未进入提交与文档。
