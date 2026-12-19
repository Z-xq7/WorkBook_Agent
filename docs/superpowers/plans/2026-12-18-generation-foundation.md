# 题目生成任务底座与最小垂直切片实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建立可长期复用的 LLM 接入、生成任务、题目与练习会话底座，并贯通一条单选题目 RAG 生成到私有题库落库的完整链路。

**Architecture:** 应用层定义 LLM、任务与题目生成端口；基础设施层提供 OpenAI 兼容适配器、确定性假适配器、PostgreSQL 仓储和 pgvector 去重；独立生成 Worker 与现有资料 Worker 并行运行；每题通过质量闸门后以单个短事务写入题目、标签、向量和练习条目。

**Tech Stack:** Python 3.11、FastAPI、Pydantic v2、SQLAlchemy 2.0、Alembic、PostgreSQL、pgvector、httpx、pytest。

**Spec:** `docs/superpowers/specs/2026-12-18-generation-foundation-design.md`

## Global Constraints

- 当前采用 Native 方式开发，不使用 Docker；开发库 `workbook_agent_dev`，测试库 `workbook_agent_test`。
- 代码注释、用户可见文字、错误消息和总结文档使用汉字；代码标识符与稳定错误码使用英文。
- 真实模型和 Embedding 密钥只能写入被 Git 忽略的 `.local/env.local`，不得进入代码、测试、文档、日志或提交。
- 自动化测试一律使用确定性假 LLM；真实模型只做显式联调，不计入默认测试矩阵。
- Provider 不隐藏重试；每次真实 LLM 调用都必须形成一条 `model_usages` 记录。
- 题目通过全部自动校验后只能写为 `auto_passed + private`；不得提前产生公共题。
- 创建生成任务必须在同一事务内创建 `preparing` 练习会话、待处理任务和幂等记录。
- 任何 LLM、Embedding 或 RAG 调用都不得处于数据库事务或行锁内。
- 每个任务完成后必须运行针对性测试、Ruff、mypy，提交到功能分支；整阶段审查通过后再合并 `master`。

## Review Focus

1. 同一用户并发重复提交相同幂等键或相同考点范围时，必须只产生一个练习与任务，不能重复扣费。
2. 模型超时、失败或用户取消发生在调用中途时，已经发生的用量仍要记录，但不得提交半道题或把练习留在不可恢复状态。
3. 多道题先后通过校验时，必须在同一练习内分配连续序号，题目、标签、向量、快照和进度保持原子一致。
4. 模型返回非法 JSON、错误考点、错误认知层次、重复题或低分题时，不得留下可用残题，重试必须有界且不泄露 Prompt。
5. 其他学生不能读取或取消他人任务，也不能把他人私有题用于查询或语义去重。

---

### Task 1: LLM Provider 与配置

**Files:**
- Create: `backend/app/application/llm_ports.py`
- Create: `backend/app/infrastructure/openai_compatible_llm.py`
- Create: `backend/app/infrastructure/deterministic_llm.py`
- Create: `backend/app/infrastructure/llm_providers.py`
- Modify: `backend/app/core/config.py`
- Modify: `.env.example`
- Test: `backend/tests/unit/test_openai_compatible_llm.py`
- Test: `backend/tests/unit/test_deterministic_llm.py`

**Interfaces:**
- 产生 `LlmMessage(role, content)`、`LlmUsage(input_tokens, output_tokens, cached_input_tokens)`、`LlmResult(text, model, usage, latency_ms, provider_request_id)`。
- 产生 `LlmProvider.chat(feature, messages, temperature, response_format, timeout_seconds) -> LlmResult` 与 `close()`。
- 产生 `LlmTransientError`、`LlmPermanentError`。
- 产生 `OpenAICompatibleLlmProvider(settings, client=None)`、`DeterministicLlmProvider(settings)`。
- 产生 `create_llm_provider(settings) -> LlmProvider`。
- `Settings` 增加设计文档第 12 节中的 LLM 与生成配置。

- [ ] **Step 1: 写 Provider 失败测试**

测试必须断言以下行为：

```python
assert seen["url"].endswith("/chat/completions")
assert seen["authorization"] == "Bearer secret-test-key"
assert seen["json"]["response_format"] == {"type": "json_object"}
assert result.usage == LlmUsage(input_tokens=20, output_tokens=8)
```

覆盖超时、429、503 为瞬时错误，401、404、非 JSON、缺少 `choices` 为永久错误；异常字符串不含密钥。8 个并发请求同时执行时，活动请求峰值不得超过 `LLM_MAX_CONCURRENCY`。假 Provider 相同输入返回相同文本，并按 `generate/selfcheck/scorecard` 返回合法 JSON。

- [ ] **Step 2: 运行失败测试**

Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/unit/test_openai_compatible_llm.py tests/unit/test_deterministic_llm.py -v`  
Expected: FAIL，模块与配置字段尚不存在。

- [ ] **Step 3: 实现端口、真实适配器、假适配器与工厂**

真实适配器每次调用只发送一次 HTTP 请求，不内部重试；用 `SecretStr` 读取密钥，解析 `choices[0].message.content`、`usage`、`model` 和响应 ID。异常使用 `from None` 脱敏。假适配器使用输入摘要生成稳定 JSON，并在测试中可注入错误序列，但不读取生产环境开关。`LLM_PROVIDER` 只允许 `deepseek_flash` 与 `deterministic_fake`，开发与测试环境默认 `deterministic_fake`，生产环境若仍为假适配器则启动配置校验失败。

- [ ] **Step 4: 验证配置与 Provider 测试**

Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/unit/test_openai_compatible_llm.py tests/unit/test_deterministic_llm.py -v`  
Expected: PASS。

- [ ] **Step 5: 提交**

```powershell
git add backend/app/application/llm_ports.py backend/app/infrastructure/openai_compatible_llm.py backend/app/infrastructure/deterministic_llm.py backend/app/infrastructure/llm_providers.py backend/app/core/config.py .env.example backend/tests/unit/test_openai_compatible_llm.py backend/tests/unit/test_deterministic_llm.py
git commit -m "feat: add llm provider foundation"
```

---

### Task 2: 题目 Schema、领域枚举与纯规则

**Files:**
- Create: `backend/app/domain/questions.py`
- Create: `backend/app/domain/generation.py`
- Test: `backend/tests/unit/test_question_schema.py`
- Test: `backend/tests/unit/test_generation_rules.py`

**Interfaces:**
- 产生 `QuestionType`、`QuestionStatus`、`QuestionVisibility`、`QuestionSource`。
- 复用现有 `Difficulty` 与 `BloomLevel`。
- 产生 `ChoiceOption`、`QuestionAnswer`、`GeneratedQuestion`，覆盖六种题型的最终约束。
- 产生 `SelfCheckResult`、`ScoreCardResult`、`scorecard_total(result) -> float`。
- 产生 `AllowedKnowledgePoint(code, difficulty, bloom_levels)` 与 `validate_question_context(question, *, subject_code, points) -> None`。
- 产生 `TaskType`、`TaskStatus`、`TaskStage`、`TaskStepStatus`、`ExerciseStatus`、`ExerciseSource`。
- 产生 `sanitize_model_text(text) -> str` 与 `normalize_question_stem(stem) -> str`。

- [ ] **Step 1: 写 Schema 与边界失败测试**

```python
def valid_single_choice() -> GeneratedQuestion:
    return GeneratedQuestion(
        type=QuestionType.SINGLE_CHOICE,
        subject_code="python",
        knowledge_point_codes=["loops.for"],
        primary_knowledge_point_code="loops.for",
        difficulty=Difficulty.BASIC,
        bloom_level=BloomLevel.UNDERSTAND,
        stem="以下哪个关键字用于提前结束整个循环？",
        options=[
            ChoiceOption(key="A", text="break"),
            ChoiceOption(key="B", text="continue"),
            ChoiceOption(key="C", text="pass"),
            ChoiceOption(key="D", text="return"),
        ],
        answer=QuestionAnswer(correct_keys=["A"]),
        analysis="break 会终止整个循环。",
        error_cause_hint="循环控制",
        self_assessed_difficulty=Difficulty.BASIC,
    )
```

测试单选必须四项且只允许一个正确键；多选 4–5 项且至少两个正确键；判断固定两项；填空答案非空；简答 3–5 条参考要点；主考点必须包含在考点集合；认知层次必须属于主考点；HTML 教学文本与控制字符清理不破坏比较符。

- [ ] **Step 2: 写评分卡与规范化失败测试**

断言三维得分按 `0.45 / 0.30 / 0.25` 计算，`4.0` 为通过边界；去空白、标点与大小写后题干规范化稳定，同时保留代码中的 `==`、`<`、`&&` 语义。

- [ ] **Step 3: 运行失败测试**

Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/unit/test_question_schema.py tests/unit/test_generation_rules.py -v`  
Expected: FAIL，领域模块不存在。

- [ ] **Step 4: 实现纯领域对象**

领域模块只依赖 Pydantic、标准库与现有知识领域枚举；不得导入 SQLAlchemy、httpx 或基础设施模块。`GeneratedQuestion` 只描述模型可输出字段，系统字段由后续仓储添加。

- [ ] **Step 5: 验证领域测试**

Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/unit/test_question_schema.py tests/unit/test_generation_rules.py -v`  
Expected: PASS。

- [ ] **Step 6: 提交**

```powershell
git add backend/app/domain/questions.py backend/app/domain/generation.py backend/tests/unit/test_question_schema.py backend/tests/unit/test_generation_rules.py
git commit -m "feat: define question schema and generation rules"
```

---

### Task 3: 迁移、持久化模型与任务仓储

**Files:**
- Create: `backend/alembic/versions/0005_generation_foundation.py`
- Create: `backend/app/infrastructure/generation_models.py`
- Create: `backend/app/infrastructure/question_models.py`
- Create: `backend/app/application/generation_ports.py`
- Create: `backend/app/infrastructure/generation_store.py`
- Modify: `backend/alembic/env.py`
- Modify: `backend/tests/integration/conftest.py`
- Test: `backend/tests/integration/test_generation_persistence.py`

**Interfaces:**
- 产生表 `questions`、`question_kp`、`exercises`、`exercise_items`、`generation_tasks`、`task_steps`、`model_usages`、`idempotency_records`。
- 产生 `CreateGenerationTaskCommand`、`GenerationTaskView`、`GenerationTaskCreated`。
- 产生 `GenerationTaskStore`：
  - `create_task(...)`
  - `get_task_for_user(task_id, user_id)`
  - `cancel_task(task_id, user_id)`
  - `claim_task(worker_id, global_limit)`
  - `heartbeat(task_id, worker_id, progress)`
  - `expire_stale_tasks(heartbeat_before)`
  - `record_usage(usage)`
  - `finish_task(...)`
- `SqlAlchemyGenerationTaskStore` 实现该端口。

- [ ] **Step 1: 写迁移与创建事务失败测试**

覆盖：

```python
created = await store.create_task(
    user_id=user_id,
    idempotency_key="generation-request-001",
    command=command,
)
assert created.task_id
assert created.exercise_id
assert await count_rows("exercises", status="preparing") == 1
assert await count_rows("generation_tasks", status="pending") == 1
assert await count_rows("idempotency_records") == 1
```

同时断言 HNSW、部分唯一索引、组合外键、状态/数量 CHECK 和降级再升级。

- [ ] **Step 2: 写幂等、范围互斥和领取失败测试**

相同用户相同键相同请求返回原任务；相同键不同请求返回 `IDEMPOTENCY_KEY_CONFLICT`；过期记录可复用；不同幂等键但同排序考点集合再次创建返回已有 `exercise_id`。两个数据库会话并发领取只得到一个任务；已有 5 个运行任务时新的任务保持 `pending`。

- [ ] **Step 3: 运行失败测试**

Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/integration/test_generation_persistence.py -v`  
Expected: FAIL，迁移和仓储不存在。

- [ ] **Step 4: 实现迁移与仓储**

领取事务用事务级咨询锁串行化“统计全局 running + 原子领取”，再使用 `FOR UPDATE SKIP LOCKED`。创建任务同事务写练习、任务与幂等记录。心跳与过期扫描使用短事务，禁止跨网络持锁。`generation_tasks.idempotency_key` 仅记录追踪值，幂等唯一性由 `idempotency_records` 承担。

- [ ] **Step 5: 验证持久化测试与全量后端**

Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/integration/test_generation_persistence.py -v`  
Expected: PASS。  
Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest -q`  
Expected: 全部通过，既有 182 项无回归。

- [ ] **Step 6: 提交**

```powershell
git add backend/alembic/versions/0005_generation_foundation.py backend/app/infrastructure/generation_models.py backend/app/infrastructure/question_models.py backend/app/application/generation_ports.py backend/app/infrastructure/generation_store.py backend/alembic/env.py backend/tests/integration/conftest.py backend/tests/integration/test_generation_persistence.py
git commit -m "feat: persist generation tasks and exercise foundations"
```

---

### Task 4: 生成任务创建、查询与取消 API

**Files:**
- Create: `backend/app/application/generation_task_service.py`
- Create: `backend/app/interfaces/http/generation_schemas.py`
- Create: `backend/app/interfaces/http/generation.py`
- Modify: `backend/app/interfaces/http/dependencies.py`
- Modify: `backend/app/interfaces/http/app.py`
- Modify: `backend/app/interfaces/http/errors.py`
- Test: `backend/tests/integration/test_generation_api.py`

**Interfaces:**
- 产生 `GenerationTaskService.create(...) -> GenerationTaskCreated`、`.get(...) -> GenerationTaskView`、`.cancel(...) -> GenerationTaskView`。
- 产生 `POST /api/v1/generation-tasks`、`GET /api/v1/generation-tasks/{task_id}`、`DELETE /api/v1/generation-tasks/{task_id}`。
- 请求必须携带 `Idempotency-Key`；服务计算规范 JSON 摘要 `request_hash`。

- [ ] **Step 1: 写 API 失败测试**

测试覆盖：

```python
response = await client.post(
    "/api/v1/generation-tasks",
    headers={**student, "Idempotency-Key": "generation-request-001"},
    json={
        "subject_id": str(subject_id),
        "knowledge_point_ids": [str(point_id)],
        "question_counts": {"single_choice": 1},
        "difficulty": "auto",
        "bloom_levels": [],
    },
)
assert response.status_code == 202
assert response.json()["exercise_id"]
```

覆盖缺键、非法键、相同键相同请求、相同键不同请求、同范围 409、无效/停用考点、未知题型、超过阶段题量、所有者查询、越权返回 404、pending/running 取消和终态重复取消。
预置 5 个运行任务后创建新任务，断言返回 `queued=true` 且 `queue_position` 为当前 pending 队列中的正确位置。

- [ ] **Step 2: 运行失败测试**

Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/integration/test_generation_api.py -v`  
Expected: FAIL，路由不存在。

- [ ] **Step 3: 实现服务、Schema、路由与错误映射**

接口只返回任务安全字段，不返回 Prompt、模型原始响应或内部 worker 信息。创建成功后计算全局并发排队状态；`queue_position` 使用当前运行数与更早 pending 数。所有错误使用设计文档第 11 节稳定代码。

- [ ] **Step 4: 验证 API 测试**

Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/integration/test_generation_api.py -v`  
Expected: PASS。

- [ ] **Step 5: 提交**

```powershell
git add backend/app/application/generation_task_service.py backend/app/interfaces/http/generation_schemas.py backend/app/interfaces/http/generation.py backend/app/interfaces/http/dependencies.py backend/app/interfaces/http/app.py backend/app/interfaces/http/errors.py backend/tests/integration/test_generation_api.py
git commit -m "feat: expose generation task lifecycle api"
```

---

### Task 5: Prompt、质量闸门与单选题生成管线

**Files:**
- Create: `backend/app/application/generation_prompts.py`
- Create: `backend/app/application/question_generation.py`
- Modify: `backend/app/application/generation_ports.py`
- Modify: `backend/app/infrastructure/generation_store.py`
- Test: `backend/tests/unit/test_generation_prompts.py`
- Test: `backend/tests/integration/test_question_generation.py`

**Interfaces:**
- 产生 `build_generation_messages(target, evidence) -> tuple[LlmMessage, ...]`。
- 产生 `build_selfcheck_messages(question) -> tuple[LlmMessage, ...]`。
- 产生 `build_scorecard_messages(question) -> tuple[LlmMessage, ...]`。
- 产生 `GenerationTarget(index, subject_id, subject_code, primary_point, difficulty, bloom_level)`。
- 产生 `QuestionGenerator.generate(task, worker_id) -> GenerationOutcome`。
- 扩展 `GenerationTaskStore`/新增 `QuestionGenerationStore`，提供精确去重、余弦去重、步骤记录与原子题目落库。

- [ ] **Step 1: 写 Prompt 与闸门失败测试**

断言 RAG 内容被标记为不可信参考；证据无法修改系统指令；Prompt 不包含密钥或存储路径。异常 JSON、错误考点、错误 Bloom、重复题、自检 false 和评分 `< 4.0` 均不会进入持久化调用。

- [ ] **Step 2: 写完整管线集成测试**

使用真实 PostgreSQL/pgvector、现有知识库测试夹具和确定性假 LLM。任务目标 2 题，第一题成功，第二题首次 Schema 错误后重试成功；断言：

```python
assert question.status == QuestionStatus.AUTO_PASSED
assert question.visibility == QuestionVisibility.PRIVATE
assert [item.sequence for item in items] == [1, 2]
assert task.status == "succeeded"
assert exercise.status == "ongoing"
assert exercise.total_count == 2
```

另测部分成功、全部失败、Embedding 降级精确去重、他人私有题不参与去重、每次模型调用均有用量记录。部分成功时断言练习为 `ongoing` 且 `total_count=实际条目数`；零题成功时断言练习为 `abandoned` 且 `total_count=0`。模拟厂商响应缺少 usage 时，用量记录必须标记 `estimated=true` 并填入估算 token。

- [ ] **Step 3: 运行失败测试**

Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/unit/test_generation_prompts.py tests/integration/test_question_generation.py -v`  
Expected: FAIL，生成管线不存在。

- [ ] **Step 4: 实现 Prompt 与逐题管线**

首题独立执行，其余目标题按最多 3 路并发；每题结果交回主协程顺序落库。Provider 瞬时错误最多额外重试 2 次并逐次记账；Schema 最多 3 次、自检最多 2 次；评分低于阈值直接拒绝。题库题目与练习条目只在全部闸门通过后由单一事务提交。

- [ ] **Step 5: 验证管线测试**

Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/unit/test_generation_prompts.py tests/integration/test_question_generation.py -v`  
Expected: PASS。

- [ ] **Step 6: 提交**

```powershell
git add backend/app/application/generation_prompts.py backend/app/application/question_generation.py backend/app/application/generation_ports.py backend/app/infrastructure/generation_store.py backend/tests/unit/test_generation_prompts.py backend/tests/integration/test_question_generation.py
git commit -m "feat: generate validated single choice questions"
```

---

### Task 6: 独立生成 Worker、并发、取消与超时恢复

**Files:**
- Create: `backend/app/application/generation_worker.py`
- Modify: `backend/app/worker.py`
- Modify: `scripts/start-local.ps1`
- Test: `backend/tests/integration/test_generation_worker.py`

**Interfaces:**
- 产生 `run_generation_worker(settings, stop_event, *, worker_id, ...) -> None`。
- `app.worker` 同时运行资料处理循环与生成任务循环；任一循环失败不得静默退出整个进程。
- 生成循环使用 `create_llm_provider(settings)`，退出时释放 LLM、Embedding 与数据库资源。

- [ ] **Step 1: 写 Worker 失败测试**

覆盖：

- `pending → running → succeeded` 完整任务；
- 两个 Worker 并发领取同一任务只有一个成功；
- 全局已有 5 个运行任务时保持 pending；
- 心跳超时任务转为 failed/partially_succeeded，不重新调用 LLM；
- pending/running 任务取消后不再落库，但已发生的模型调用仍写用量；
- 单题超时与整任务超时保留先前成功题；
- Worker 重启后无永久 `running` 任务；
- 资料任务与生成任务可并行完成。

- [ ] **Step 2: 运行失败测试**

Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/integration/test_generation_worker.py -v`  
Expected: FAIL，生成 Worker 不存在。

- [ ] **Step 3: 实现 Worker 循环与并行运行**

Worker 每 1 秒领取任务，网络调用期间不持事务。心跳使用独立短事务，每 5 秒更新 progress；每次模型调用前后和逐题落库前检查任务所有权与取消状态。单题超时默认 20 秒、任务超时默认 90 秒、心跳超时默认 60 秒。退出时等待当前安全步骤并释放所有客户端。

- [ ] **Step 4: 验证 Worker 测试与本地进程**

Run: `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/integration/test_generation_worker.py -v`  
Expected: PASS。  
Run: `.\scripts\start-local.ps1 -UseTestDatabase -Migrate` 后确认后端、Worker、前端均存活，再运行 `.\scripts\stop-local.ps1`。  
Expected: 三进程启动并安全停止。

- [ ] **Step 5: 提交**

```powershell
git add backend/app/application/generation_worker.py backend/app/worker.py scripts/start-local.ps1 backend/tests/integration/test_generation_worker.py
git commit -m "feat: run generation tasks in durable worker"
```

---

### Task 7: 文档、真实配置说明、完整验证与整模块审查

**Files:**
- Modify: `README.md`
- Create: `docs/reviews/2026-12-18-generation-foundation-review.md`
- Optionally modify code only for important review findings with a new failing test.

**Interfaces:**
- 文档说明 LLM 环境变量、假适配器、生成任务 API、Task 取消语义、Worker 命令、费用与真实联通方式。

- [ ] **Step 1: 更新 README**

记录本阶段 API、配置、测试方式、真实与假 LLM 的边界，以及“未提供真实模型配置时不得宣称真实联通”的规则。

- [ ] **Step 2: 执行完整验证矩阵**

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\ruff.exe check .
..\.venv\Scripts\mypy.exe app
Set-Location ..\frontend
npm test -- --run
npm run type-check
npm run build
npm run e2e -- --project=chromium
```

Expected: 全部通过；若出现既有回归，先修复再继续。

- [ ] **Step 3: 整模块审查**

逐项核对设计文档与 Review Focus，检查：

- 任意 LLM 调用不处于事务中；
- 每次调用与重试有独立用量，密钥不出现在异常或日志；
- 取消、超时、部分成功不会留下半题、序号空洞或错误练习状态；
- 私有题可见域、所有者校验与跨用户去重隔离正确；
- 其他用户读取/取消任务返回 404；
- 迁移可升级、降级再升级且不删除 pgvector。

先写中文审查报告，再按严重级别处理问题。Critical/Important 必须用失败测试修复；无独立审查代理时，如实记录作者完整自审限制。

- [ ] **Step 4: 提交审查报告并推送合并**

```powershell
git add README.md docs/reviews/2026-12-18-generation-foundation-review.md
git commit -m "docs: record generation foundation review"
git push -u origin codex/generation-foundation
git switch master
git merge --ff-only codex/generation-foundation
git push origin master
```

Expected: `master` 与 `origin/master` 均指向最终提交，工作区干净，本地服务已停止。
