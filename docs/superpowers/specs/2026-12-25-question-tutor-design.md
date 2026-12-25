# 题内三级提示与追问设计（FR-17、FR-06-06）

日期：2026-12-25

状态：已确认（2026-12-25 用户确认：入口仅作答页与结果页；提示与追问合计每卷 10 次、每题追问 5 轮；按本次练习状态决定答案释放）

依据：`docs/需求规格说明书.md`（FR-06-06、FR-17）、`docs/概要设计说明书.md` 5.13.7/5.13.8、`docs/superpowers/specs/2026-12-24-ai-assistant-design.md`（独立助手 API Key、平台月度保护、`ai_response_cache` 预留）、`docs/开发交接文档.md` 5.5/5.7。

## 1. 目标与已确认取舍

在作答页题卡与练习结果页提供独立的“题内提示与追问”能力，复用 AI 助手作用域模型与 `ai_response_cache`，与 AI 助手会话上下文完全隔离：

- 进行中练习：题卡只提供 L1 方向引导、L2 关键步骤、L3 具体线索三级渐进提示与追问，任何提示/追问都不展示答案、解析或可直接照抄的完整解答；
- 已提交练习：结果页每题可查看完整讲解（含参考答案与解析）并发起追问；
- 缓存：提示、完整讲解、追问均按 `(question_id, question_version, kind, level, context_hash)` 缓存到既有 `ai_response_cache`，同题同版同级同上下文命中不调用模型；
- 安全与成本：复用 `assistant` 作用域的模型配置与平台默认模型月度保护（助手与题内共用同一阈值）、按练习与按题限额、RAG 证据展示、AI 生成标识。

### 1.1 已确认决策

| 编号 | 决策 | 说明 |
|---|---|---|
| C1 | 入口范围：作答页题卡 + 练习结果页 | 进行中练习在 `ExerciseView` 当前题卡展示渐进提示与追问；已提交练习在 `ExerciseResultView` 每题展示完整讲解与追问；错题本/复习页暂不接独立入口（页面已直接展示答案与解析，仍可使用 AI 助手） |
| C2 | 次数口径：提示与追问合计每卷 10 次，每题追问 5 轮 | 每成功生成一条新内容计 1 次：L1/L2/L3 每解锁一级、首次完整讲解、每次追问都计入；重复查看已解锁内容或已生成的完整讲解不计次数，不调用模型；用完返回明确错误并禁用按钮；配置项 `TUTOR_EXERCISE_LIMIT=10`、`TUTOR_FOLLOWUP_LIMIT=5` |
| C3 | 答案释放规则：按本次练习状态判断 | 练习为 `ongoing` 时，即使草稿已填或该题历史上作答过，也一律只返回渐进提示且提示词不含答案/解析；练习为 `submitted` 时进入完整讲解模式；`preparing`/`abandoned` 不支持题内提示与追问（409） |

### 1.2 非目标

- 不新增或复用 `assistant_conversations` 会话表，不进入助手历史列表、不占助手轮次日限额、不触发任何写操作工具；
- 不在错题本/复习页增加题内提示入口；
- 不做提示内容的人工审核页面、提示缓存管理页面、提示词在线配置、跨课程检索、简答题提示、多模态；
- 不改 AI 助手现有工具、确认卡、会话接口契约；不改变普通生成/组卷/导出行为；
- 不新增前端依赖、不使用流式 SSE（题内提示与追问为单次 JSON 响应，前端按钮禁用防重复；提示生成控制在分钟级超时内）。

## 2. 规则设计

### 2.1 模式与释放边界

- 请求必须携带 `exercise_id`；服务端校验练习归属当前用户、状态与题目属于该练习：
  - 练习不存在或不属于当前用户 → `404 EXERCISE_NOT_FOUND`（不暴露存在性）；
  - 练习状态 `preparing` / `abandoned` → `409 TUTOR_NOT_AVAILABLE`；
  - 题目不在该练习题条中 → `404 TUTOR_QUESTION_NOT_FOUND`。
- 模式：`exercise.status == 'submitted'` → `explain`；`exercise.status == 'ongoing'` → `hint`。
- 题目内容一律取 `exercise_items.snapshot`（题干、选项、题型、难度、层次、考点编码、答案、解析、免责声明），题目后续修订/停用不影响正在进行的练习；`question_version` 取 `questions.version`（当前题目版本，题目修订后版本递增使旧缓存不复用；快照若带 `question_version` 优先用快照值）。
- 知识点信息按快照中的考点编码回查启用/停用均不限制的 `knowledge_points`（课程内匹配），用于证据检索与展示；主考点缺失时检索降级为空证据。

### 2.2 三级渐进提示（`mode=hint`）

| 层级 | 名称 | 内容边界 | 触发 |
|---|---|---|---|
| L1 | 方向引导 | 只指出涉及考点与思考方向，禁止答案、关键步骤、完整推导 | 首次请求（`level=1` 或省略） |
| L2 | 关键步骤 | 给出解题步骤框架，禁止最终答案、正确选项、数值结果、完整代码与完整推导 | L1 已解锁后（`level=2` 或省略） |
| L3 | 具体线索 | 针对学生具体卡点给线索，可含部分推导，仍不得直接给出完整答案/可照抄解答 | L2 已解锁后（`level=3` 或省略） |

- 解锁规则：同一 `(user_id, exercise_id, question_id)` 每级最多一条；首次省略 `level` 自动取 `已解锁最高级 + 1`；显式 `level` 超过 `已解锁最高级 + 1` 返回 `409 TUTOR_HINT_LOCKED`；请求已解锁层级直接返回已有内容（`cached=true`、不新增记录、不扣次数）；三级全部解锁后省略 `level` 或请求 L4 不存在 → `409 TUTOR_HINT_LEVEL_EXHAUSTED`。
- 提示词只传题干、选项、题型、难度、层次、考点、证据与已解锁的前序提示，不传 `answer`、`analysis`、正确答案键与等价答案；强制约束“不得输出答案/最终结果/可直接照抄的完整解答”。

### 2.3 完整讲解（`mode=explain`）

- `POST /questions/{question_id}/hint` 在 `mode=explain` 时忽略 `level`（始终为 1），返回该用户该题在该练习的完整讲解：
  - 已存在完整讲解记录 → 直接返回（`cached=true`、不扣次数、不调用模型）；
  - 不存在 → 检查练习次数余额后生成/命中全局缓存，保存完整讲解记录，扣 1 次；提示词包含参考答案与解析，要求给出正确结论、推理过程与易错提醒。
- `GET` 状态接口在 `mode=explain` 返回 `explain` 对象（若已生成）与 `can_request_explain`。

### 2.4 追问（`POST /questions/{question_id}/ask`）

- 请求体：`{"exercise_id": UUID, "content": str}`；`content` 去除首尾空白后 1—200 字（超限/空 422 `VALIDATION_ERROR`）。
- 前提：该题在此练习至少已有一条提示（`hint`）或完整讲解（`explain`），否则 `409 TUTOR_ASK_LOCKED`（“请先查看提示或完整讲解后再追问”）；每题追问累计达到 `TUTOR_FOLLOWUP_LIMIT`（默认 5）→ `409 TUTOR_FOLLOWUP_LIMIT_REACHED`。
- 上下文（仅该题）：题目信息（`mode=hint` 不含答案/解析，`mode=explain` 含答案/解析）、证据列表、已解锁提示或完整讲解、此前追问历史（最多 5 轮，单条截断 800 字）、当前追问文本；不携带其他题目、其他学生或助手会话内容。
- 提示词约束：`mode=hint` 只给思路提示，不展示答案与完整过程；`mode=explain` 可结合参考答案解释。追问内容与提示同样受缓存、AI 生成标识与次数限制约束。
- 每次追问成功落一条 `ask` 记录（`turn` 连续递增 1—5，`level` 记录当前提示层级，`mode` 记录当次模式）。

### 2.5 次数与并发

- 每卷次数：`SELECT count(*) FROM question_tutor_turns WHERE user_id=? AND exercise_id=?`（`hint` + `explain` + `ask` 全部计入），达到 `TUTOR_EXERCISE_LIMIT` 后新的提示/完整讲解/追问返回 `429 TUTOR_LIMIT_REACHED`（“本次练习的提示与追问次数已用完（上限 10 次）”）；返回已解锁提示/已生成讲解不检查余额。
- 每题追问轮数：`count(kind='ask')` 对该题该练习，达到上限 `409 TUTOR_FOLLOWUP_LIMIT_REACHED`。
- 并发控制：按 `(user_id, exercise_id)` 获取会话级 `pg_try_advisory_lock`（键由 `tutor:{user_id}:{exercise_id}` 的 SHA-256 前 8 字节派生），获取失败返回 `409 TUTOR_BUSY`（“正在生成上一条提示或追问，请稍候重试”）；提示/追问成功或失败后在 `finally` 释放锁。锁覆盖“计数检查 → 调用模型 → 写记录”，保证不超次数、不超线索级、不并发生成重复记录。
- 失败不扣次数：模型不可用、超时、返回空内容或保护触发时不写 `question_tutor_turns`；模型调用失败若有点数用量按既有规则记 `model_usages`（`status='failed'`）。
- 配置项：
  - `TUTOR_EXERCISE_LIMIT`（默认 10，1—50 整数）；
  - `TUTOR_FOLLOWUP_LIMIT`（默认 5，1—10 整数）；
  - 模型与超时复用 `assistant_llm_*`、`assistant_max_output_tokens`、`assistant_monthly_protection_yuan`；输出 token 上限取 `assistant_max_output_tokens`。

## 3. 数据模型

新增迁移 `0015_question_tutor`，仅新增一张表，不改既有表结构；`ai_response_cache` 保持既有约束（`kind IN ('hint','explain')`、`level 1..3`）。

### 3.1 `question_tutor_turns`

| 列 | 类型 | 约束 / 说明 |
|---|---|---|
| `id` | uuid | 主键 |
| `user_id` | uuid | FK `users(id)` ON DELETE CASCADE，非空 |
| `exercise_id` | uuid | FK `exercises(id)` ON DELETE CASCADE，非空 |
| `question_id` | uuid | FK `questions(id)` ON DELETE CASCADE，非空 |
| `kind` | varchar(16) | 非空，`hint` / `explain` / `ask` |
| `mode` | varchar(16) | 非空，`hint` / `explain`（记录生成时模式） |
| `level` | smallint | 非空，1—3（提示层级；`explain` 固定 1；`ask` 为当前提示层级或 1） |
| `turn` | smallint | 可空；`ask` 为 1—5，其余为空 |
| `user_content` | text | 可空；`ask` 非空，其余为空 |
| `assistant_content` | text | 非空，生成内容 |
| `evidence` | jsonb | 非空默认 `[]`；`[{document_title, page, snippet}]` |
| `model` | varchar(64) | 可空，实际模型名（缓存命中时为缓存模型名） |
| `tokens_in` / `tokens_out` | integer | 非空默认 0；本次实际调用消耗（缓存命中为 0） |
| `created_at` | timestamptz | 非空默认 `now()` |

索引与约束：

- `ck_question_tutor_turns_kind`、`ck_question_tutor_turns_mode`、`ck_question_tutor_turns_level`；
- `ck_question_tutor_turns_turn`：`(kind='ask' AND turn IS NOT NULL AND turn >= 1) OR (kind<>'ask' AND turn IS NULL)`；
- `ck_question_tutor_turns_user_content`：`(kind='ask' AND user_content IS NOT NULL AND char_length(user_content) > 0) OR (kind<>'ask' AND user_content IS NULL)`；
- 唯一部分索引 `uq_question_tutor_hint_level (user_id, exercise_id, question_id, level) WHERE kind='hint'`；
- 唯一部分索引 `uq_question_tutor_explain (user_id, exercise_id, question_id) WHERE kind='explain'`；
- 唯一部分索引 `uq_question_tutor_ask_turn (user_id, exercise_id, question_id, turn) WHERE kind='ask'`；
- 普通索引 `ix_question_tutor_exercise (user_id, exercise_id, created_at, id)`、`ix_question_tutor_question (user_id, exercise_id, question_id, created_at, id)`。

### 3.2 既有表使用

- `ai_response_cache`：写入 `kind='hint'`（L1-L3 与提示模式追问）或 `kind='explain'`（完整讲解与讲解模式追问）；`level` 取提示层级（1—3，讲解模式固定 1）；`context_hash` 包含提示词版本、题目 ID、题目版本、快照内容摘要（`context_digest`）、模式、kind、level、追问文本摘要、历史摘要、前序内容摘要、证据片段摘要与降级标记；命中不写模型用量。
- `model_usages`：题内调用记录 `feature='tutor'`、`model_source`、token、成本、耗时与成败；Embedding 用量写入 `embedding_usages.feature='tutor'`。
- 平台月度保护：`monthly_official_assistant_cost` 统计范围扩展为 `feature IN ('assistant','tutor') AND model_source='official'`；题内提示与助手共享阈值，触发时返回 `429 TUTOR_PROTECTION_LIMIT`（固定文案复用 `PROTECTION_MESSAGE`），自定义模型不受限。
- `exercises` / `exercise_items` / `questions` / `knowledge_points` / `knowledge_base`：只读，不修改。

## 4. 接口契约

统一前缀 `/api/v1`，全部要求登录；越权/不存在按归属隐藏。错误响应沿用既有 `{"code","message","details"}` 结构。

### 4.1 查询题内辅导状态

`GET /api/v1/exercises/{exercise_id}/tutor?question_id={question_id}`（只读，无副作用，不计次、不调用模型）

```json
{
  "exercise_id": "uuid",
  "question_id": "uuid",
  "mode": "hint",
  "mode_label": "渐进提示",
  "unlocked_level": 2,
  "max_level": 3,
  "next_hint_level": 3,
  "can_request_hint": true,
  "can_request_explain": false,
  "hints": [
    {
      "level": 1,
      "level_name": "方向引导",
      "content": "...",
      "evidence": [
        {"document_title": "循环结构讲义", "page": 3, "snippet": "..."}
      ],
      "cached": true,
      "created_at": "2026-12-25T05:00:00Z"
    }
  ],
  "explain": null,
  "followups": [
    {
      "turn": 1,
      "mode": "hint",
      "question": "举个例子",
      "answer": "...",
      "evidence": [],
      "created_at": "2026-12-25T05:01:00Z"
    }
  ],
  "followup_used": 1,
  "followup_limit": 5,
  "usage": {"used": 3, "limit": 10, "remaining": 7},
  "can_ask": true,
  "ai_notice": "内容由 AI 生成，仅用于学习参考。"
}
```

- `mode=explain` 时 `mode_label="完整讲解"`、`explain` 为 `{content, evidence, created_at}` 或 `null`、`can_request_hint=false`、`can_request_explain` 表示尚未生成完整讲解且次数有余额；`hints` 仍返回该题此前进行中阶段已解锁的提示（历史）。
- `can_ask`＝已有至少一条提示或完整讲解且 `followup_used < followup_limit` 且 `usage.remaining > 0`。
- 仅返回当前用户该练习该题的记录；`GET` 不消耗次数、不触发模型保护提示（是否可用由后续 POST 错误返回）。

### 4.2 请求提示 / 完整讲解

`POST /api/v1/questions/{question_id}/hint`

请求体（严格 Schema，`extra=forbid`）：

```json
{"exercise_id": "uuid", "level": 2}
```

`level` 可省略（1—3 整数）；`mode=explain` 时忽略。成功 `200`：

```json
{
  "exercise_id": "uuid",
  "question_id": "uuid",
  "mode": "hint",
  "kind": "hint",
  "level": 2,
  "level_name": "关键步骤",
  "content": "...",
  "cached": false,
  "evidence": [{"document_title": "...", "page": 3, "snippet": "..."}],
  "usage": {"used": 4, "limit": 10, "remaining": 6},
  "followup": {"used": 1, "limit": 5, "remaining": 4},
  "ai_notice": "内容由 AI 生成，仅用于学习参考。"
}
```

- `cached=true` 表示本次未调用模型（命中 `ai_response_cache` 或复用已解锁内容/已生成讲解）；新生成并落记录时扣除 1 次。
- 已解锁层级重复请求返回原内容，`level` 为请求层级（或该级），不扣次数。
- `mode=explain` 时 `kind="explain"`、`level=1`、`level_name="完整讲解"`。

### 4.3 发起追问

`POST /api/v1/questions/{question_id}/ask`

请求体严格 Schema：

```json
{"exercise_id": "uuid", "content": "这一步为什么？"}
```

成功 `200`：

```json
{
  "exercise_id": "uuid",
  "question_id": "uuid",
  "mode": "hint",
  "turn": 2,
  "content": "...",
  "cached": false,
  "evidence": [{"document_title": "...", "page": null, "snippet": "..."}],
  "usage": {"used": 5, "limit": 10, "remaining": 5},
  "followup": {"used": 2, "limit": 5, "remaining": 3},
  "ai_notice": "内容由 AI 生成，仅用于学习参考。"
}
```

### 4.4 错误码

| HTTP | code | 触发 |
|---|---|---|
| 404 | `EXERCISE_NOT_FOUND` | 练习不存在、非本人或已删除 |
| 404 | `TUTOR_QUESTION_NOT_FOUND` | 题目不属于该练习 |
| 409 | `TUTOR_NOT_AVAILABLE` | 练习状态 `preparing`/`abandoned` |
| 409 | `TUTOR_BUSY` | 同一用户同一练习已有提示/追问请求在处理 |
| 409 | `TUTOR_HINT_LOCKED` | 请求层级超过已解锁的下一级（跳过 L1/L2） |
| 409 | `TUTOR_HINT_LEVEL_EXHAUSTED` | 已三级全部解锁后继续请求提示 |
| 409 | `TUTOR_ASK_LOCKED` | 尚无提示/完整讲解即发起追问 |
| 409 | `TUTOR_FOLLOWUP_LIMIT_REACHED` | 该题追问达到 5 轮上限 |
| 429 | `TUTOR_LIMIT_REACHED` | 本次练习提示与追问合计达到 10 次上限 |
| 429 | `TUTOR_PROTECTION_LIMIT` | 平台默认模型月度保护触发（未启用自定义模型） |
| 503 | `TUTOR_MODEL_UNAVAILABLE` | 自定义模型不可用/解密失败、模型调用失败或超时 |
| 422 | `VALIDATION_ERROR` | 请求结构、`level`、`content` 长度等非法 |

- `TUTOR_MODEL_UNAVAILABLE` 文案：自定义模型不可用返回“自定义模型不可用，请检查模型设置或恢复平台默认模型。”；其他模型失败返回“模型服务暂时不可用，请稍后重试。”；均附 `details.alternatives` 含 `/settings/model`（前端据此展示“前往模型设置”）。
- `TUTOR_PROTECTION_LIMIT` 文案复用 `PROTECTION_MESSAGE`，`details.alternatives` 含 `/settings/model`。
- 校验/锁冲突、次数限制与模型不可用均在写库前失败，不产生 `question_tutor_turns` 记录。

## 5. 领域、应用与基础设施分层

| 层次 | 文件 | 职责 |
|---|---|---|
| 领域层 | 新增 `backend/app/domain/tutor.py` | 提示层级枚举/中文标签、模式判定、追问与次数规则纯函数（级别校验、错误类与文案、`HINT_LEVELS`、`ask_count` 等）；不访问数据库 |
| 应用层 | 新增 `backend/app/application/tutor_prompts.py` | 版本化提示词（`TUTOR_PROMPT_VERSION="tutor.v1"`）：L1/L2/L3、完整讲解、追问提示组装；`tutor_context_hash`；`mode=hint` 严格不拼接答案/解析字段 |
| 应用层 | 新增 `backend/app/application/tutor_ports.py` | 视图与端口数据类（`TutorStateView`、`TutorHintView`、`TutorAskView`、`TutorQuestionContext`、`TutorStore` 协议） |
| 应用层 | 新增 `backend/app/application/question_tutor_service.py` | 用例编排：归属与状态校验、模式判定、咨询锁、级别/次数/追问限制、证据检索与 Embedding 用量、模型解析/保护/调用/缓存、落库；记录 `feature='tutor'` 用量 |
| 基础设施层 | 新增 `backend/app/infrastructure/tutor_models.py` | `QuestionTutorTurnRecord` |
| 基础设施层 | 新增 `backend/app/infrastructure/tutor_store.py` | 练习/题条快照加载、知识点与课程信息、`question_tutor_turns` 读写与计数、`ai_response_cache` 读写、模型/Embedding 用量与共享月度保护汇总（可复用 `AssistantRepository` 的用量方法或抽公共函数） |
| 迁移 | 新增 `backend/alembic/versions/0015_question_tutor.py` | 建表、约束与索引；降级删除 |
| 接口层 | 新增 `backend/app/interfaces/http/tutor.py`、`tutor_schemas.py` | `GET /exercises/{id}/tutor`、`POST /questions/{id}/hint`、`POST /questions/{id}/ask`；严格请求模型与响应映射 |
| 接口层 | 修改 `errors.py`、`dependencies.py`、`exercise_ports.py`、`exercise_schemas.py`、`exercise_schemas` 对应查询 | 新错误码映射；`QuestionTutorService` 装配；练习结果条目增加 `question_id`（向后兼容新增字段） |
| 接口层 | 修改 `assistant_store.py`（或共享用量模块） | `monthly_official_assistant_cost` 统计 `feature IN ('assistant','tutor')` 且 `model_source='official'` |
| 假模型 | 修改 `infrastructure/deterministic_llm.py` | 支持 `tutor_hint`/`tutor_explain`/`tutor_ask`：按 L1/L2/L3 返回不同固定中文提示且不含答案；explain 返回参考答案与解析；ask 按模式返回提示/讲解；确定性、无网络 |
| 配置 | 修改 `core/config.py`、`.env.example` | `tutor_exercise_limit=10`、`tutor_followup_limit=5` 及校验；注释说明 |

## 6. 前端设计

### 6.1 API 与组件

- 新增 `frontend/src/api/tutor.ts`：类型 `TutorState`、`TutorHintResult`、`TutorAskResult`、`TutorEvidence`、`TutorUsage`；函数 `getQuestionTutor(exerciseId, questionId)`、`requestQuestionHint(questionId, exerciseId, level?)`、`askQuestionTutor(questionId, exerciseId, content)`；对响应做基本结构校验；错误复用 `ApiError`。
- 新增 `frontend/src/components/QuestionTutor.vue`：props `{ exerciseId: string; questionId: string }`；`key` 由父页面按题目条目变化重置。
  - 折叠入口按钮“题内提示与追问”（`aria-expanded`）；首次展开调用 `getQuestionTutor`；加载/错误/重试状态完备。
  - 头部展示模式标签“渐进提示（未提交）”/“完整讲解（已提交）”、AI 生成说明与“本次练习提示与追问剩余 X/Y 次”。
  - 渐进提示：按已解锁顺序显示 L1 方向引导、L2 关键步骤、L3 具体线索卡片（正文、证据折叠列表、`cached` 可选标签“缓存”）；`next_hint_level` 存在且 `usage.remaining>0` 时显示“获取 L{n} 提示”/“继续获取 L{n} 提示”按钮，请求中禁用并显示“正在生成提示…”；`unlocked_level=3` 显示“该题三级提示已全部解锁”；`usage.remaining=0` 显示次数用尽提示并禁用。
  - 完整讲解：无 `explain` 且 `can_request_explain` 时按钮“查看完整讲解”，加载后展示正文与证据；已生成直接展示。
  - 追问区：`can_ask` 为真时显示历史列表（用户追问 + AI 回答 + 追问模式标签 + 证据折叠）与输入框（`maxlength=200`，placeholder“例如：再讲一遍 / 举个例子 / 这一步为什么”，回车提交排除 IME 组合输入）；提交按钮“发送追问”，提交中禁用显示“正在思考…”；显示“本题追问 {used}/{limit} 轮”；追问未解锁提示“先查看提示或完整讲解后再追问”；达到轮数或次数上限禁用并显示中文提示。
  - 错误：`role="alert"` 展示 `ApiError.message`；当错误码为 `TUTOR_PROTECTION_LIMIT` 或 `TUTOR_MODEL_UNAVAILABLE` 时显示“前往模型设置”链接 `/settings/model`；失败保留当前已解锁内容与输入，不重置状态。
  - 文案不出现金额、余额、“免费/付费”、模型内部费用字段；固定标注“内容由 AI 生成，仅用于学习参考。”；未提交模式固定提示“未提交练习仅提供渐进提示，不展示答案与解析。”。
  - 响应式：1366/375/320 无横向溢出；按钮/输入在窄屏换行或占满宽度；与现有 `.kb-card` 视觉变量一致。

### 6.2 页面接入

- `ExerciseView.vue`：在当前题卡答案区之后、底部操作按钮之前渲染 `<QuestionTutor :key="current.id" :exercise-id="store.detail.id" :question-id="current.question_id" />`；切换题目组件重置，已保存草稿不影响模式。
- `ExerciseResultView.vue`：每个结果题卡（含题目、答案、解析之后）渲染 `<QuestionTutor :key="item.item_id" :exercise-id="result.exercise_id" :question-id="item.question_id" />`；`ExerciseResult` 类型与后端结果响应新增 `question_id`。
- `styles/base.css`：追加 `.question-tutor*` 样式与 680px/420px 断点适配。
- 路由无需新增；导航不变。

## 7. 测试与验收

### 7.1 后端单元

- `tests/unit/test_tutor.py`：提示层级标签/规则、非法 level 与锁定/耗尽错误、次数/追问边界纯函数；`tutor_prompts` 的 L1/L2/L3 提示词在 `hint` 模式不含 `【参考答案】`、`【解析】` 与答案字段，`explain` 模式包含；`tutor_context_hash` 随题目版本、level、追问文本、历史、证据、降级标记变化；确定性假模型按层级/模式输出稳定且 hint 不含答案。

### 7.2 后端集成

- `tests/integration/test_tutor_api.py`（复用测试数据库与假模型、假 Embedding）：
  - 状态与归属：未登录 401；他人练习 404；跨课程/不存在题目 404；`abandoned`/`preparing` 409；进行中题卡 `mode=hint`、提交后 `mode=explain`；快照内容优先于题库修订；
  - 三级渐进：L1→L2→L3 顺序、跳级 409、重复请求已有层级不扣次、三级后 409；每级 `usage.used` 递增；每次响应含证据与 AI 标识；G1 hint 模式答案伦理（答案/解析关键词不出现在响应、落库内容、发送给模型的 Prompt 中）；
  - 完整讲解：提交前不可得（hint 模式），提交后首次生成、再次请求复用不扣次；含答案解析；
  - 追问：未解锁提示前 409；成功追问后 `turn`/`followup`/`usage` 递增；5 轮上限 409；每卷 10 次上限 429；提示与追问合计跨题共享；缓存命中不新增模型用量但计次；
  - 缓存：同题同版同级第二次命中 `ai_response_cache`，`cached=true`，不新增用量；题目版本提升后重新生成；追问文本/历史不同不串缓存；
  - 并发：同用户同练习并发请求一个成功、一个 409 `TUTOR_BUSY`；不同用户互不阻塞；
  - 模型与保护：自定义 `assistant` 模型用于题内调用并记录 `model_usages.feature='tutor'`、`model_source='custom'`、`cost_yuan=0`；自定义不可用/解密失败 503；平台默认模型月度成本达到阈值（包含 `feature='tutor'` 官方成本）时未配置自定义模型返回 429 `TUTOR_PROTECTION_LIMIT`，配置自定义后不受限；模型失败不写记录不扣次；
  - 结果响应 `question_id` 字段与练习详情/历史无回归。
- `tests/integration/test_tutor_migration.py`：`0015` 升级/降级/再升级，约束与部分唯一索引生效、既有表数据保留。

### 7.3 前端单测

- `api/tutor.test.ts`：请求路径、方法、请求体与响应字段解析。
- `components/QuestionTutor.test.ts`：折叠展开按需加载、状态展示（hint/explain、剩余次数、已解锁层级）、L1/L2/L3 请求与追加显示、重复/错误保留、完整讲解、追问提交/历史/上限禁用/空输入/IME、保护与模型错误展示设置链接、缓存标签、无费用/余额文案。
- `views/ExerciseView.test.ts`、`views/ExerciseResultView.test.ts`：接入组件、切换题目 key 重置、结果页新字段兼容。

### 7.4 E2E 与回归

- 扩展 `frontend/e2e/exercise.spec.ts` 或新增 `frontend/e2e/tutor.spec.ts`：学生打开已生成练习题卡展开题内提示，依次获取 L1/L2/L3，断言无标准答案泄露、按钮禁用与次数显示；提交整卷后在结果页查看完整讲解与追问，断言答案解析出现、追问历史与上限提示；三档视口 1366/375/320 无横向溢出。
- 全量回归：后端 `pytest -q --basetemp=...`、`ruff check app tests alembic`、`mypy app`；前端 `npm test -- --run`、`type-check`、`build`；`npx playwright test --trace off`；独立只读审查并写 `docs/reviews/2026-12-25-question-tutor-review.md`；同步 README、`docs/开发交接文档.md`、`.workbuddy/memory/2026-12-25.md`；`git diff --check`，确认不暂存 `docs/imports/` 与 `.local/`。

## 8. 风险与取舍

| 风险 | 处置 |
|---|---|
| 未提交题泄露答案 | 服务端按练习状态强制 `hint` 模式；提示词不拼接答案/解析字段；测试断言响应、落库与 Prompt 均无答案关键词；不采用“历史作答过即可讲解” |
| 模型成本失控 | 复用助手作用域模型与月度保护（含 tutor 成本）；每卷 10 次、每题 5 轮、三级提示上限、`ai_response_cache` 命中不调用模型、输出 token 上限复用 `assistant_max_output_tokens` |
| 并发绕过限制 | 按用户+练习会话级咨询锁；唯一部分索引兜底；锁冲突 409；模型失败不扣次 |
| 缓存串用 | 缓存键包含题目 ID/版本/kind/level，`context_hash` 包含提示词版本、题目版本、快照内容摘要（`context_digest`）、模式、追问文本与历史摘要、证据摘要与降级标记；题目修订版本递增或不同快照练习之间不复用旧缓存 |
| 追问依赖历史 | 仅取该用户该练习该题历史（最多 5 轮），单条截断，不携带其他题目或助手会话 |
| 自定义模型故障 | 不静默回退平台模型；返回 503 中文提示与模型设置入口 |
| 误用内部字段/费用文案 | 接口与页面不返回/展示金额、余额、费率；仅展示 AI 生成标识与次数 |
