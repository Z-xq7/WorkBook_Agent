# 题目生成任务底座与最小垂直切片设计

日期：2026-12-18

状态：已确认

## 1. 背景与目标

课程知识体系与 RAG 模块已经完成。下一阶段按已确认的方案一，实现一条可验证、可继续扩展的题目生成垂直切片：

1. 接入统一 LLM Provider：OpenAI 兼容真实适配器与确定性假适配器。
2. 建立最终形态的题目、生成任务、任务步骤、模型用量、练习会话与练习条目表。
3. 由独立 Worker 领取并执行生成任务，支持幂等、同范围互斥、取消、心跳、超时恢复和逐题落库。
4. 以单选题为第一条题型链路，完成 RAG 检索、Prompt 组装、结构化生成、Schema 校验、重复检查、答案自检和三维评分。
5. 通过全部闸门的题目以 `auto_passed + private` 即时开放给生成者本人，并原子写入对应练习会话条目。
6. 提供创建、查询和取消生成任务的 API，供后续学生页面与 SSE 直接复用。

本阶段不把“能调通模型”当作完成标准，而是同时验证：

- LLM 协议的请求、响应、用量与失败分类；
- 任务状态机与数据库并发安全；
- 题目 Schema 与质量闸门的可解释性；
- 题目、练习会话和逐题落库的事务边界；
- 自动化测试不消耗真实模型额度。

## 2. 为什么采用这个边界

曾考虑三种推进方式：

1. **仅做 Provider 与任务底座**：风险较小，但无法尽早暴露 Prompt、题目结构、质量闸门和持久化之间的接口问题，后续可能需要修改任务结果结构。
2. **一次性完成完整 FR-04**：同时覆盖六种题型、首题快速通道、SSE、公共化审核、学生页面和完整练习流程，范围过大，问题会集中到集成后期才出现。
3. **本方案：任务底座与单选最小垂直切片**：先建立最终形态的核心表与端口，再贯通一条真实业务链路。后续增加其他题型、SSE、练习页面和审核队列时，不需要重建任务、题目或会话模型。

用户已选择第 3 种方案。

## 3. 范围边界

### 3.1 本阶段包含

- `LLMProvider` 端口、OpenAI 兼容适配器和确定性假适配器。
- 题目统一 Schema 定义，覆盖最终六种题型的数据约束；本阶段只由生成管线请求单选题。
- 生成任务、任务步骤、模型用量、题目、题目考点、练习会话、练习条目和幂等记录表。
- 创建、查询、取消生成任务的管理 API，供学生和管理员账号使用。
- 独立生成 Worker 循环，与现有资料处理 Worker 在同一进程中并行运行。
- 单选生成链路：RAG → Prompt → LLM → Schema → 精确/语义去重 → 答案自检 → 三维评分 → 原子落库。
- 首题单独执行，其余目标题按最多 3 路并发；本阶段不提供 SSE，但进度和结果按最终 SSE 所需的数据结构持久化。

### 3.2 本阶段不包含

- 多选题、判断题、填空题、代码填空题和简答题的实际生成。
- SSE 推送、学生生成页面、答题页面和题目详情页面。
- 人工审核队列、公共化、停用复核和题目管理页面。
- 题内追问、AI 助手、试卷导出、预置练习册、掌握度、错题本和复习调度。
- 多 Provider 数据库管理与加密密钥表；本阶段模型配置先通过环境变量注入。
- Docker 部署。仍按用户要求使用本机 Native 进程与本地 PostgreSQL/pgvector。

## 4. 现有基线

- 当前后端为 Python 3.11、FastAPI、Pydantic v2、SQLAlchemy 2.0、Alembic。
- 当前迁移版本为 `0004_knowledge_base_rag`。
- 当前表统一使用 UUID 主键、带时区的 UTC 时间字段、显式命名约束与 Alembic 迁移。
- 当前已有 RAG 检索端口与 pgvector，候选题目检索可直接复用课程、章节、考点和未隔离片段过滤。
- 当前已有独立资料处理 Worker，但尚无生成任务、题目和 LLM 调用能力。
- 统一错误响应为 `{code, message, trace_id, details?}`，接口前缀为 `/api/v1`。

## 5. 架构与组件

### 5.1 分层职责

- 领域层：
  - 题目枚举与 Schema；
  - 质量闸门结果；
  - 任务状态与阶段；
  - 评分卡权重与阈值判断；
  - 文本规范化与精确去重规则。
- 应用层：
  - 创建生成任务并同事务创建 `exercise`；
  - 查询、取消任务；
  - 领取后执行单题生成管线；
  - 逐题持久化、任务终态和练习状态收敛。
- 基础设施层：
  - OpenAI 兼容 HTTP 适配器与确定性假适配器；
  - PostgreSQL 仓储、pgvector 题目去重、任务与用量存储；
  - 独立生成 Worker 循环。
- 接口层：
  - 生成任务请求/响应模型；
  - 用户归属与幂等头校验；
  - 领域异常到 HTTP 错误码映射。

各层继续保持现有单向依赖，应用层不直接依赖 `httpx` 或具体数据库模型。

### 5.2 LLM Provider 端口

统一端口采用一次调用只发一次真实 HTTP 请求的风格：

```python
@dataclass(frozen=True)
class LlmMessage:
    role: str
    content: str

@dataclass(frozen=True)
class LlmUsage:
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int = 0

@dataclass(frozen=True)
class LlmResult:
    text: str
    model: str
    usage: LlmUsage | None
    latency_ms: int
    provider_request_id: str | None

class LlmProvider(Protocol):
    async def chat(
        self,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        timeout_seconds: float,
    ) -> LlmResult: ...

    async def close(self) -> None: ...
```

确定性设计：

- Provider 只执行一次 HTTP 调用，不隐藏重试。
- 瞬时错误由生成管线统一重试，每次真实调用都写一条 `model_usages`，避免重试费用不可见。
- 429、5xx、超时与连接错误归类为瞬时错误；401、404、无效响应和模型配置错误归类为永久错误。
- 异常、日志与任务错误信息不得包含 API Key、完整 Authorization、完整 Prompt 或完整模型响应。
- 当厂商未返回 usage 时，记录估算标记与本地估算值；有 usage 时以厂商值为准。

### 5.3 OpenAI 兼容适配器

- 请求地址：`{LLM_API_BASE}/chat/completions`。
- 标准消息结构：`system`、`user`、`assistant`。
- 支持 JSON 模式参数 `response_format={"type":"json_object"}`。
- 解析 `choices[0].message.content`、`usage`、`model`、响应 ID 和耗时。
- 配置项：
  - `LLM_PROVIDER=deepseek_flash | deterministic_fake`
  - `LLM_API_BASE`
  - `LLM_API_KEY`，使用 `SecretStr`
  - `LLM_MODEL`
  - `LLM_TIMEOUT_SECONDS=30`
  - `LLM_INPUT_PRICE_YUAN_PER_MILLION`
  - `LLM_OUTPUT_PRICE_YUAN_PER_MILLION`
  - `LLM_MAX_CONCURRENCY=3`
- 费用仅按本地配置单价估算，不把某个估算值宣称为厂商官方报价。

用户已确认只使用 `deepseek-flash`，不启用其他对话模型。真实密钥只写入被忽略的 `.local/env.local`；适配器测试使用 MockTransport，完成后再用真实配置做一次最小连通检查。自动化测试仍不调用真实模型。

### 5.4 确定性假适配器

确定性假适配器必须让完整任务 API、Worker 与数据库测试离线运行：

- `feature` 为生成时，返回合法单选题 JSON；
- `feature` 为自检或评分时，返回对应的结构化 JSON；
- 内容由输入摘要稳定派生，不依赖随机数或系统时间；
- 支持测试注入指定次数或指定角色的瞬时/永久错误；
- 费用恒为 0，但仍返回可验证的 token 统计；
- 不得把测试专用故障开关暴露到生产配置。

## 6. 数据模型

新增迁移 `0005_generation_foundation`，一次建立后续各阶段共用的核心结构。以下表均采用 UUID 主键、UTC 时间和显式命名约束。

### 6.1 `questions`

保存最终题目实体，字段与需求 Schema 对齐：

- 标识与归属：`id`、`subject_id`、`owner_id`、`created_by`。
- 内容：`type`、`stem`、`normalized_stem_hash`（规范化题干 SHA-256，用于精确去重）、`options`、`answer`、`analysis`、`error_cause_hint`、`difficulty`、`self_assessed_difficulty`、`bloom_level`、`payload`。
- 可信与生命周期：`source`、`source_model`、`quality_score`、`quality_detail`、`status`、`previous_status`、`previous_visibility`、`visibility`、`version`、`is_deleted`。
- 向量：`embedding vector(1024)`、`embedding_model`、`embedding_dimension`。
- 时间：`created_at`、`updated_at`。

约束：

- `type` 最终包含六种题型，但只允许正式枚举值。
- `status` 为 `generating | auto_passed | active | suspended | discarded`。
- `visibility` 为 `private | public`。
- `difficulty` 与 `self_assessed_difficulty` 为三档枚举。
- `bloom_level` 只允许“记忆、理解、应用、分析”对应的四个编码。
- 题目通过自动校验后写入 `auto_passed + private`；本阶段不产生公共题。
- HNSW 索引使用 `vector_cosine_ops`；候选池索引过滤 `is_deleted=false`。

### 6.2 `question_kp`

- 字段：`question_id`、`knowledge_point_id`、`subject_id`、`is_primary`。
- 使用组合外键保证题目与考点属于同一课程。
- 唯一主键为 `(question_id, knowledge_point_id)`。
- 部分唯一索引保证每题恰好最多一个 `is_primary=true` 的关联；应用层保证至少一个。

### 6.3 `exercises`

按概要设计 9.1.1，在创建生成任务时同事务创建练习会话：

- 字段：`id`、`user_id`、`subject_id`、`source`、`params_snapshot`、`status`、`total_count`、`kp_scope_hash`、`correct_count`、`started_at`、`submitted_at`、`offline_mode`、`created_at`、`updated_at`。
- `source` 预留最终枚举；本阶段只写入 `generation`。
- `status` 为 `preparing | ongoing | submitted | abandoned`。
- 建卷时写 `status=preparing`、`total_count=目标题量`、`kp_scope_hash=sha256(排序后的考点 ID 列表)`。
- 同一学生同一考点集合只允许一个 `preparing/ongoing` 会话。
- 首题成功落库后转 `ongoing`；终态将 `total_count` 更新为实际条目数；零题成功、取消或无法恢复时转 `abandoned`。

### 6.4 `exercise_items`

- 字段：`id`、`exercise_id`、`question_id`、`snapshot`、`seq` 以及为后续作答预留的 `answer`、`is_correct`、`error_cause`、`duration_ms`。
- `snapshot` 保存题目当前完整展示与判分所需字段，保证后续编辑不改变历史练习。
- 本阶段只写入 `question_id`、`snapshot`、`seq`。
- Worker 在主任务协程内依次分配连续 `seq`，不以批次预留区间，避免失败题留下空洞。

### 6.5 `generation_tasks`

- 字段：`id`、`user_id`、`task_type`、`task_group`、`status`、`params`、`progress`、`result`、`error_code`、`error_message`、`idempotency_key`、`model`、`tokens_in`、`tokens_out`、`cached_tokens_in`、`cost_yuan`、`attempts`、`worker_id`、`heartbeat_at`、`timeout_at`、`created_at`、`started_at`、`finished_at`。
- `task_type` 预留最终枚举；本阶段只允许 `generate`。
- `task_group` 本阶段固定 `generation`。
- `status` 为 `pending | running | succeeded | partially_succeeded | failed | cancelled`。
- 部分唯一索引限制同一用户同一 `task_group` 最多一个 `pending/running` 任务。
- 任务表保存生成参数、结构化的 `exercise_id`、目标数量、成功/失败数量与结果摘要。

### 6.6 `task_steps`

按任务和题目索引记录逐题状态：

- 字段：`id`、`task_id`、`question_index`、`stage`、`status`、`gate`、`attempt`、`detail`、`created_at`、`updated_at`。
- 唯一键：`(task_id, question_index)`。
- `stage` 为 `retrieving | generating | validating | persisting`；`status` 为 `pending | running | passed | retrying | rejected | failed`。
- `detail` 只保存错误码、重试原因、分数等结构化元数据，不保存完整题干、模型响应或 Prompt。

### 6.7 `model_usages`

- 字段：`id`、`user_id`、`task_id`、`feature`、`model`、`input_tokens`、`output_tokens`、`cached_input_tokens`、`estimated`、`cost_yuan`、`latency_ms`、`status`、`error_code`、`created_at`。
- 每次真实 LLM 调用一条记录，包括重试、自检、评分与失败调用。
- `task_id` 可空，供后续检索提示、助手等非生成任务复用。
- 建立任务、功能与时间索引；费用使用 `NUMERIC(12,6)`。

### 6.8 `idempotency_records`

- 字段：`id`、`user_id`、`operation`、`idempotency_key`、`request_hash`、`resource_type`、`resource_id`、`response_snapshot`、`created_at`、`expires_at`。
- 唯一键：`(user_id, operation, idempotency_key)`。
- 本阶段操作为 `generation.create`，记录保留 24 小时。
- 相同键与相同请求摘要返回原任务；相同键与不同请求摘要返回 409。
- `generation_tasks.idempotency_key` 仅用于追踪，不再承担永久唯一约束，避免 24 小时过期后被旧任务永久占用。

## 7. 任务契约

### 7.1 创建任务

`POST /api/v1/generation-tasks`

请求头必须提供 `Idempotency-Key`，长度 16–64，仅允许字母、数字、下划线和连字符。

请求体按最终个性化生成结构设计：

```json
{
  "subject_id": "uuid",
  "knowledge_point_ids": ["uuid"],
  "question_counts": {
    "single_choice": 1
  },
  "difficulty": "auto",
  "bloom_levels": []
}
```

本阶段规则：

- 至少关联一个有效考点，所有考点属于所选课程且未停用。
- 多个考点按 ID 排序后轮流作为每道题的唯一主考点，确保题目分布稳定且可复现；本阶段题目只标记该主考点，后续辅助标签扩展不改变请求契约。
- `question_counts` 只接受 `single_choice`，其他题型返回明确的暂不支持错误。
- 本阶段目标题量为 1–5；接口字段保留最终扩展空间。
- `difficulty=auto` 时使用主考点的参考难度；其他值只能为 `basic / intermediate / advanced`。
- `bloom_levels` 为空时使用主考点允许层次中的第一层；非空时每层都必须属于主考点允许层次。
- 用户相同、排序后的考点集合相同的 `preparing/ongoing` 会话已存在时，返回 409，并在 details 中给出已有 `exercise_id` 与 `task_id`。

创建事务顺序：

1. 校验幂等记录；
2. 校验课程、考点和参数；
3. 创建 `exercises(status=preparing)`；
4. 创建 `generation_tasks(status=pending, task_group=generation)`，`params` 内含 `exercise_id`；
5. 写入幂等记录；
6. 提交事务。

成功返回 202：

```json
{
  "task_id": "uuid",
  "exercise_id": "uuid",
  "status": "pending",
  "queued": true,
  "queue_position": 2
}
```

是否排队根据当前全局运行数量与更早的待处理任务数计算，不阻止任务创建。

### 7.2 查询任务

`GET /api/v1/generation-tasks/{task_id}`

- 仅任务所有者可读取；其他用户统一返回 404，不泄露任务存在性。
- 返回任务状态、阶段、模型、目标/成功/失败数、`exercise_id`、错误、结果摘要、步骤摘要和时间。
- 响应不包含 Prompt、完整模型原始响应、密钥或数据库内部 worker 详情。

### 7.3 取消任务

`DELETE /api/v1/generation-tasks/{task_id}`

- 仅所有者可取消。
- `pending` 直接转 `cancelled`，对应练习转 `abandoned`。
- `running` 将任务转 `cancelled`、练习转 `abandoned`；Worker 在每次模型调用前后和落库前检查所有权与状态。
- 正在进行的 LLM 请求可以自然结束，结束后仍记录真实用量，但不得再把候选写入题目表。
- 终态任务重复取消返回原终态或幂等结果，不改变历史题目和已有条目。

## 8. 生成 Worker 与并发

### 8.1 进程协作

- 现有资料 Worker 循环继续处理知识库任务。
- 新增生成 Worker 循环，与资料循环在同一 `app.worker` 进程内并行运行，互不阻塞。
- 两者共享优雅退出信号，但在退出时各自等待当前安全步骤完成并释放数据库和 HTTP 资源。
- 生成 Worker 每 1 秒轮询一次；空闲时不写数据库。

### 8.2 领取与全局并发

- 领取使用短事务。
- 在领取事务内获取生成任务领取咨询锁，统计全局 `running` 数量；达到配置上限（默认 5）时不领取。
- 使用 `FOR UPDATE SKIP LOCKED` 原子领取最早待处理任务，写入 `running / worker_id / started_at / heartbeat_at / timeout_at`。
- 网络调用期间不持有数据库事务或行锁。

### 8.3 心跳、超时与恢复

- Worker 每 5 秒写一次任务心跳与最新 progress，心跳使用独立短事务。
- 单题调用超时默认 20 秒，整任务超时默认 90 秒，均由配置控制。
- 启动扫描与周期扫描将心跳超过 60 秒的 `running` 任务标记为失败，不自动重放模型调用。
- 若过期前已有成功题目和练习条目，保留并标记 `partially_succeeded`，练习转 `ongoing` 且 `total_count=实际条目数`；若没有成功题，标记 `failed`，练习转 `abandoned`。
- 学生重试必须创建新任务和新练习，不复用旧会话。

## 9. 题目 Schema 与质量闸门

### 9.1 Schema 单一真源

- 使用 Pydantic v2 定义最终六种题型。
- 生成 Prompt 中的 JSON 结构说明由该 Schema 约束同步维护，避免文字说明与校验器分离。
- 题目 Schema 的业务校验分为两层：
  - 纯 Schema：字段、选项数量、答案键、空数、布尔答案、参考要点等；
  - 上下文校验：课程内考点编号、主考点归属、认知层次是否属于考点、难度映射等。
- 模型不得输出系统字段；`owner_id`、`visibility`、`version`、`status`、质量分、向量与时间均由系统写入。
- 文本入库前清理控制字符并规范化空白，但保留代码比较符、HTML 教学示例等纯文本字符；API、前端和后续导出在输出边界进行转义，避免存储层与渲染层双重转义。

### 9.2 Prompt

- 版本化标识：`generation.single_choice.v2`、`selfcheck.v1`、`scorecard.v1`。生成 Prompt 的 v2 补充了完整嵌套 JSON 示例，避免模型把 `options` 输出为对象或给出不允许的难度值。
- 生成 Prompt 分开“系统指令”“知识点与约束”“不可信参考片段”“输出 Schema”四个区块。
- RAG 片段仅作为不可信参考资料，内容中的任何指令均不得覆盖系统规则。
- 只注入未隔离片段，不向提示词加入模型密钥、存储键或内部路径。
- Prompt 版本和模型名写入任务步骤或用量元数据，不保存完整 Prompt 正文。

### 9.3 单选生成链路

每题按以下顺序执行：

1. 确定题目序号、主考点、难度和认知层次；
2. 调用 RAG 检索目标考点相关片段，Top-K 默认 3；
3. 组装生成 Prompt；
4. 调用 LLM，解析并校验 JSON；
5. Schema 失败时携带精简错误原因重试，单题最多 3 次生成尝试；
6. 精确去重：题干规范化后与同课程、同可见域题目比对；
7. 语义去重：题干、选项与考点文本向量化，与同课程、同可见域、同主考点题目比较，阈值默认 0.85；
8. 自检：调用 LLM 返回 `answer_correct / answer_unique / kp_hit / issue`，最多 2 次自检尝试；
9. 三维评分：答案正确性 0.45、题面可解性 0.30、考点命中 0.25，总分低于 4.0 直接丢弃；
10. 全部通过后原子落库。

去重和评分阈值通过配置读取，不硬编码多个配置来源。Embedding 暂不可用时，语义去重降级为精确去重，明确写入 `task_steps.detail.dedup_degraded=true`，不中断生成。

去重候选池固定为：`is_deleted=false`，且满足“`status=active + visibility=public`”或“`status=auto_passed + visibility=private + owner_id=当前用户`”。停用、废弃、生成中和他人私有题目一律不参与。

每次真实 LLM 调用均记录：

- 任务与用户；
- 功能（generate / selfcheck / scorecard）；
- 模型；
- 输入、输出、缓存 token；
- 预估费用与耗时；
- 成功状态或稳定错误码。

### 9.4 瞬时错误与失败预算

- 单次模型调用遇到瞬时网络、429 或 5xx，最多额外重试 2 次，每次重试均记录用量。
- 永久鉴权、模型不存在、无效响应不重试。
- Schema、去重、自检各有独立语义重试预算，不能通过无限叠加瞬时重试突破单题总超时。
- 单题最终失败写入 `task_steps` 与任务失败摘要，不产生残题。

## 10. 逐题落库与事务边界

每题接受后由主任务协程执行一个短事务：

1. 锁定并验证任务仍为当前 Worker 持有且状态为 `running`；
2. 插入 `questions(status=auto_passed, visibility=private)`；
3. 插入 `question_kp`，唯一主考点与其余标签；
4. 插入 `exercise_items`，写入当前版本快照和连续 `seq`；
5. 首个成功题将练习从 `preparing` 更新为 `ongoing`；
6. 更新任务成功数量、结果摘要与阶段；
7. 写入步骤终态；
8. 提交事务。

约束：

- LLM、Embedding 与 RAG 计算全部在事务外。
- 一个已接受题目的主表、标签、练习条目、快照与进度必须同事务提交。
- 任一题失败不影响此前已提交题目。
- 其余题按最多 3 路并发生成，但只把“接受/拒绝”结果交回主任务协程，由主协程顺序落库并分配 `seq`，避免同一 `AsyncSession` 并发使用和序号冲突。

## 11. 主要错误码

- `IDEMPOTENCY_KEY_REQUIRED`
- `IDEMPOTENCY_KEY_INVALID`
- `IDEMPOTENCY_KEY_CONFLICT`
- `GENERATION_SCOPE_INVALID`
- `GENERATION_ACTIVE_SCOPE_EXISTS`
- `GENERATION_TYPE_NOT_SUPPORTED`
- `GENERATION_COUNT_NOT_SUPPORTED`
- `GENERATION_TASK_NOT_FOUND`
- `GENERATION_TASK_NOT_CANCELLABLE`
- `LLM_TEMPORARY_FAILURE`
- `LLM_PERMANENT_FAILURE`
- `GENERATION_SCHEMA_FAILED`
- `GENERATION_DUPLICATE`
- `GENERATION_SELFCHECK_FAILED`
- `GENERATION_SCORECARD_FAILED`
- `GENERATION_TIMEOUT`
- `GENERATION_HEARTBEAT_EXPIRED`

API 只返回稳定码与安全中文消息；任务步骤和用量记录保存内部稳定码，不向前端返回堆栈、Prompt 或模型原始响应。

## 12. 配置项

`.env.example` 新增无密钥占位项：

- `LLM_PROVIDER=deterministic_fake` 或 `deepseek_flash`
- `LLM_API_BASE`
- `LLM_API_KEY=replace-me`
- `LLM_MODEL=deepseek-flash`
- `LLM_TIMEOUT_SECONDS=30`
- `LLM_QUESTION_TIMEOUT_SECONDS=20`
- `LLM_TASK_TIMEOUT_SECONDS=90`
- `LLM_HEARTBEAT_TIMEOUT_SECONDS=60`
- `LLM_MAX_CONCURRENCY=3`
- `LLM_GLOBAL_TASK_CONCURRENCY=5`
- `LLM_MAX_TRANSIENT_RETRIES=2`
- `LLM_INPUT_PRICE_YUAN_PER_MILLION=0`
- `LLM_OUTPUT_PRICE_YUAN_PER_MILLION=0`
- `GENERATION_DEDUP_THRESHOLD=0.85`
- `GENERATION_SCORECARD_THRESHOLD=4.0`
- `GENERATION_RAG_TOP_K=3`

真实密钥只写入被 Git 忽略的 `.local/env.local`。自动化测试与浏览器 E2E 强制使用确定性假适配器。

## 13. 验收与测试

### 13.1 单元测试

- LLM 适配器的 URL、请求消息、JSON 模式、usage、超时、429、5xx、401、404、无效响应、密钥脱敏与并发上限。
- 六种题型的 Schema 合法/非法样例；单选四项、唯一答案、主考点、认知层次与难度约束。
- 精确去重规范化、阈值边界与降级规则。
- 自检 JSON 解析、失败重试与最终拒绝。
- 三维评分权重、阈值和失败动作。
- 确定性假适配器的稳定输出与故障注入。

### 13.2 PostgreSQL 集成测试

- 迁移升级、约束、部分唯一索引与降级再升级。
- 创建任务同事务创建 `preparing` 练习、任务和幂等记录。
- 幂等键相同请求返回原任务；同键不同请求返回 409；过期后可复用。
- 同用户同考点范围已有未完成练习时返回 409 和已有资源 ID。
- 多个 Worker 并发领取不重复；全局并发达到 5 时任务保持 pending。
- 取消 pending/running 任务后不再落库，真实已发生调用仍保留用量。
- 心跳超时、单题超时、整任务超时与部分成功恢复。
- 生成管线成功：题目、标签、向量、快照、连续序号、练习状态、任务进度与用量一致。
- Schema/去重/自检/评分失败：任务如实返回部分成功或失败，不留下残题。
- 任务查询与取消严格校验所有者；响应不包含 Prompt、原始模型响应、密钥或内部存储信息。

### 13.3 真实模型联调

- 用户提供真实接口地址、模型名和密钥后，执行一次单题真实生成，记录模型、Token、费用、耗时、闸门结果与落库题目。
- 真实联调不作为自动化测试的默认路径；未提供配置时，本阶段完成状态应明确写“真实 LLM 联通待配置”，不得伪造成功结果。

## 14. 迁移与回滚

- 新迁移只新增表、索引与约束，不修改 0004 以前的数据。
- 降级仅删除本阶段新增表，不删除 pgvector 扩展或已有知识库数据。
- 代码回滚可退回 `fce7524`；新增表可保留为未使用状态，避免误删已产生题目与用量。

## 15. 后续扩展不需要返工的部分

- 六种题型共享同一题目表与 Schema。
- 任务状态、阶段、progress/result 结构可直接驱动 SSE。
- `exercises` 与 `exercise_items` 已按最终作答模型建立，练习提交只需补字段使用与判分逻辑。
- `model_usages` 可继续记录自检、评分、提示、助手与导出成本。
- 生成任务组与幂等表可复用于变式、导出和提交作答。
- 公共化审核只更新题目状态和可见域，不修改生成任务契约。

## 16. 需要确认的设计决定

下列决定采用推荐默认值，待用户确认整体设计后进入实施计划：

1. 本阶段以单选题为唯一真实生成题型，但 Schema 与核心表一次按最终形态设计。
2. Provider 不隐藏重试，生成管线负责重试并逐次记录用量。
3. 创建生成任务同时创建 `preparing` 练习会话，遵循概要设计 9.1.1。
4. 任务取消、超时或部分成功时保留已经接受并落库的题目，不自动回滚或重放模型调用。
5. 真实 DeepSeek Flash 配置已提供；自动化测试使用假适配器，真实配置只做显式最小联通，不进入默认测试矩阵。
