# 题目生成任务底座与 DeepSeek Flash 接入审查报告

日期：2026-12-18

审查范围：`codex/generation-foundation` 分支，自基线 `ebea8bf` 起的题目生成基础模块全部变更，包括 DeepSeek Flash 适配器、六种题型领域 Schema、生成任务与练习会话持久化、生成任务 API、单选生成与质量闸门、独立 Worker，以及相关文档和端到端验证。

## 审查结论

- 结论：通过整模块作者自审，可以合并到 `master`。
- Critical：无未修复项。
- Important：发现并修复 2 项，均有真实联调证据或失败测试，再完成修复与回归。
- Minor：2 项记录为已知限制，不影响本阶段验收。

本环境不主动派发独立审查代理，因此本次采用完整差异审查、设计条款逐项核对、数据库并发与故障测试、真实 DeepSeek Flash 联调、安全扫描和全量回归完成作者自审。该限制将在交付说明中如实保留，不把作者自审表述为独立复核。

## 审查重点核对

### 1. 事务边界与题目原子落库

- RAG 查询、Embedding、LLM 生成、自检和评分卡全部在数据库事务外执行。
- 已接受题目的 `questions`、`question_kp`、`exercises`、`exercise_items`、任务进度和步骤终态使用单事务提交。
- 已通过测试验证两题落库时题目、标签、向量、快照、连续序号 `1/2`、练习状态和用量一致；其中任一题失败不影响已提交题目。
- Schema、精确去重、语义去重、自检或评分卡拒绝的候选不写题目、考点标签或练习条目。
- 首题单独运行，后续题最多三路并发计算，但只由主协程顺序调用数据库仓储，避免共享 `AsyncSession` 与序号竞争。

### 2. 幂等、范围互斥与全局并发

- 创建任务在单事务中写入 `preparing` 练习、任务和幂等记录，并通过规范化请求摘要校验同键异参冲突。
- 幂等记录保留 24 小时；相同键相同请求重放原任务，不同摘要返回 `IDEMPOTENCY_KEY_CONFLICT`，过期后可复用。
- 同一用户、同一排序考点集合只允许一个 `preparing/ongoing` 练习，部分唯一索引和事务级咨询锁共同防止并发穿透。
- Worker 使用 `FOR UPDATE SKIP LOCKED` 领取任务；两个 Worker 并发测试确认只产生一组真实生成用量和一道题。
- 全局运行数达到 5 时，新任务保持 `pending` 并返回稳定排队位置。

### 3. 取消、超时、心跳与异常恢复

- 待处理任务取消后直接为 `cancelled`，对应练习为 `abandoned`。
- 运行中任务取消后允许正在进行的模型调用自然结束并记录真实用量，但后续归属检查禁止写入候选题目。
- 心跳只刷新租约和进度计数，不覆盖生成管线的实际阶段；任务超时或异常会保留已经落库的题目，并按实际成功数收尾。
- 过期心跳任务不会自动重放模型调用；无已接受题目的超时任务将练习置为 `abandoned`，不会暴露半成品练习。
- 资料处理循环与题目生成循环可在同一 `app.worker` 进程内并行运行并共享优雅退出。

### 4. 模型适配、重试与用量

- 配置只允许 `deepseek_flash` 和 `deterministic_fake`；生产环境拒绝假 LLM；请求模型硬编码为 `deepseek-flash`，未发现其他 DeepSeek 模型引用。
- 真实请求使用 `/chat/completions`、JSON Object 模式并显式关闭思考模式。
- Provider 单次方法只发起一次 HTTP 请求；生成管线负责瞬时错误重试，普通成功、失败和重试分别写入 `model_usages`。
- 每次成功调用保存输入 Token、输出 Token、缓存命中 Token、模型、延迟与功能类型；真实最终验证中 4 次调用全部为 `deepseek-flash`。
- Provider 异常不携带 API Key 或认证请求头，结构化日志仅记录任务 ID、Worker ID、状态和异常类型。

### 5. 所有权、隐私与失败闸门

- 查询与取消任务按任务 UUID 和当前用户共同过滤；其他用户统一得到 `404`，不泄露任务存在性。
- 精确题干哈希按用户隔离，语义去重只比较公开有效题或当前用户自己的私有题，不跨用户泄露私题库。
- 全部质量闸门通过后才以 `auto_passed + private` 落库，练习首题成功后进入 `ongoing`。
- 真实 DeepSeek Flash 首次输出不合约时被正确拒绝且零题目落库；后续真实运行只有在生成、自检和评分卡通过后才写入一道私有题。
- 模型 JSON 非法、低分、自检失败、重复题和超时场景均有不落库集成测试。

## 审查发现与修复

### Important

1. **真实 DeepSeek Flash 对嵌套输出结构存在歧义**
   - 真实 API 与 Worker 首次联调返回 HTTP 200，但模型把 `options` 输出为对象，并给出不允许的 `self_assessed_difficulty` 值；在三次 Schema 尝试后任务按设计返回 `GENERATION_SCHEMA_FAILED`，未落库任何题目。
   - 根因是 v1 生成 Prompt 只列出顶层字段，没有明确嵌套字段类型和完整 JSON 示例。
   - 已先将 Prompt 版本提升为 `generation.single_choice.v2`，补充完整可解析示例、`options` 对象列表约束、答案结构和允许难度值，并新增 Prompt 契约单元测试。修复后再次通过真实 API 与独立 Worker 完成生成。

2. **任务终态阶段被心跳覆盖为 `generating`**
   - 真实成功任务的查询结果曾出现 `status=succeeded`、`stage=generating`；落库后的 `persisting` 被后续进度心跳覆盖，阶段展示不能反映实际流程。
   - 已使步骤写入同步推进任务阶段，并让心跳仅刷新租约与计数，不再写死阶段；新增集成断言要求成功任务最终阶段为 `persisting`。真实复验接口最终返回 `stage=persisting`。

### Minor（暂缓）

1. 本地 LLM 费用估算单价默认仍为 `0`，真实联调的 Token 与缓存 Token 均准确记录，但 `cost_yuan` 为 `0`。这是未配置正式单价时的明确占位语义，不代表模型免费；后续应按账号实际价格更新 `.local/env.local`，无需修改代码或迁移。
2. 真实联调需要显式配置密钥并产生网络调用，因此不进入默认自动化测试矩阵。默认测试继续使用确定性假 LLM 覆盖状态机和故障分支，真实模型验证通过开发环境 API 与 Worker 手动执行并记录结果。

## 真实 DeepSeek Flash 验证

### 最终开发环境链路

- 使用本机 `workbook_agent_dev`、真实 DeepSeek Flash 与真实 Embedding 配置启动后端、Worker 和前端。
- 通过管理员 API 创建临时课程、章节、考点，并以 `POST /api/v1/generation-tasks` 创建单选题任务。
- `app.worker` 领取任务并完成；最终任务状态 `succeeded`、阶段 `persisting`、模型 `deepseek-flash`。
- 题目以 `auto_passed + private` 落库，来源模型为 `deepseek-flash`；练习状态为 `ongoing`，条目数为 `1`。
- 任务记录输入 Token `2084`、输出 Token `580`、缓存命中 Token `768`；`model_usages` 共 4 条，功能为 `generate` 两次、`selfcheck` 一次、`scorecard` 一次，全部使用 `deepseek-flash`。
- 最终 API 结果记录 Prompt 版本 `generation.single_choice.v2`、`selfcheck.v1`、`scorecard.v1`。

### 清理与安全检查

- 验证后按精确 ID 删除临时账号、课程、章节、考点、任务、题目、练习、条目、用量、幂等记录、刷新会话、安全事件与审计；复查各相关表均无残留。
- 扫描运行日志与 Git 跟踪文件：未出现真实 LLM 密钥、Embedding 密钥、签名密钥、数据库密码、Authorization、Prompt 正文或完整模型响应。
- 真实密钥仅存在于被 Git 忽略的 `.local/env.local`，未进入代码、测试、文档或提交。

## 验证矩阵

以下结果来自最终代码状态的新鲜执行：

- 后端全量测试：`248 passed`，命令 `python -m pytest -q`，耗时约 187 秒。
- 后端静态检查：`ruff check .` 通过；`mypy app` 通过，检查 61 个源文件。
- 前端单元测试：`44 passed`，共 13 个测试文件。
- 前端类型检查：`npm run type-check` 通过。
- 前端生产构建：`npm run build` 通过。
- 浏览器端到端：`3 passed`，命令 `npm run e2e -- --project=chromium`。
- 生成迁移往返：`test_migration_creates_generation_schema_indexes_and_round_trips` 通过，确认降级到 `0004_knowledge_base_rag` 后重新升级成功且保留 pgvector。
- 开发库迁移版本：`0005_generation_foundation (head)`。
- 本地服务：验证结束后已停止，进程记录显示无残留。

## 已知范围与限制

- 按用户要求仅使用 Native 本地开发，不包含 Docker 部署。
- 当前只真实生成单选题，单任务 1 到 5 题；其他五种题型只完成最终 Schema 与字段设计，未暴露真实生成能力。
- 本阶段不包含 SSE、学生生成页面、审核队列与作答页面；任务结果结构已为后续扩展保留。
- 真实模型输出质量会随服务变化，系统依靠 Schema、去重、自检、三维评分、超时与重试闸门兜底。
- 本次为作者完整自审，不是独立第三方审查；用户仍可在合并前复核真实证据与变更。

## 合并建议

无未解决的 Critical 或 Important 问题。建议将 `codex/generation-foundation` 推送后快进合并到 `master`，保持当前项目目录干净、迁移到最新版本并可继续下一阶段开发。
