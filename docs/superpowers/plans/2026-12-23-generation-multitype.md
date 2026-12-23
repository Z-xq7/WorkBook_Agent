# 生成模块题型与题量补全实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 按 FR-04-01 把生成任务补全为五种客观题、单题型 1–20 且总量 5–20，并贯通提示词、管线、仓储、接口、前端表单与作答页。

**Architecture:** 题目 Schema、判分与数据库约束已预留五种题型；本次只改生成参数链路：接口 Schema 的 `question_counts` 改为 `dict[str, int]`，业务校验（题型白名单、单题型 1–20、总量 5–20）集中到 `generation_store._prepare_command`；`GenerationTarget` 增加 `question_type`，`_build_targets` 按固定题型顺序展开题型序列；提示词按题型生成规则与示例；前端表单改为五题型数量输入。

**Tech Stack:** Python 3.11、FastAPI、Pydantic v2、SQLAlchemy 2.0、pytest；Vue 3、TypeScript、Pinia、Vitest、Playwright。

**Spec:** `docs/superpowers/specs/2026-12-23-generation-multitype-design.md`

## Global Constraints

- Native 开发，不使用 Docker；开发库 `workbook_agent_dev`，测试库 `workbook_agent_test`。
- 全部注释、用户可见文案、错误消息、提交说明使用汉字；错误码与代码标识符用英文。
- 无数据库迁移；`questions.type` 检查约束已覆盖五种题型。
- 自动化测试只用确定性假模型；真实模型只做实施完成后的 15 题混合冒烟，结果写入审查记录。
- 自动化测试中不得出现真实密钥；不得修改或暂存 `docs/imports/`。
- 题型白名单严格为单选、多选、判断、填空、代码填空；`short_answer` 与未知题型一律 `GENERATION_TYPE_NOT_SUPPORTED`。
- 单题型数量必须为 1–20 的整数（拒绝布尔值），总量必须为 5–20；否则 `GENERATION_COUNT_NOT_SUPPORTED`。
- 默认超时（单题 20 秒、整任务 90 秒）、并发（Provider 3、首题后 3）、评分卡与阈值 4.0 不变。
- 每完成一个任务运行针对性测试；全部完成后运行后端 `pytest -q`、`ruff check app tests alembic`、`mypy app`，前端 `npm test -- --run`、`npm run type-check`、`npm run build` 与 Playwright 全量。

## Review Focus

1. 正常生成模型返回的题型与目标题型不一致时必须按结构失败重试（最多 3 次）并记 `GENERATION_SCHEMA_FAILED`，不得静默落库成错误题型；变式保持原题题型校验。
2. `question_counts` 中出现 `short_answer`、未知键、零、负数、布尔值、超 20 或总量 4/21 时必须稳定返回 422 专用错误码，不得被全局校验处理成 `VALIDATION_ERROR`。
3. 旧任务 `params["question_counts"] = {"single_choice": N}`（N 为旧值）仍能被 `_build_targets` 解析，不崩溃；配比总数与目标题量不一致时报内部错误而不是少生成/多生成。
4. 混合题型任务的逐题落库题型、快照与练习条目一致，作答判分按各题型处理器执行（多选全对、判断布尔、填空等价、代码填空大小写敏感）。
5. 前端表单合计不在 5–20 或某题型非 0–20 整数时禁用提交；320/375px 视口无横向溢出；代码填空在作答页为等宽多行输入且写入 `blanks`。

---

### Task 1: 后端题型提示词、目标题与管线多题型支持

**Files:**
- Modify: `backend/app/application/generation_prompts.py`
- Modify: `backend/app/application/question_generation.py`
- Test: `backend/tests/unit/test_generation_prompts.py`
- Test: `backend/tests/unit/test_question_generation_targets.py`（新建，或并入现有单测）
- Test: `backend/tests/integration/test_question_generation.py`
- Test: `backend/tests/unit/test_deterministic_llm.py`

**Interfaces:**
- `GENERATION_PROMPT_VERSION = "generation.objective.v3"`、`SELFCHECK_PROMPT_VERSION = "selfcheck.v2"`，`SCORECARD_PROMPT_VERSION` 不变。
- `GenerationTarget` 增加字段 `question_type: QuestionType`。
- `build_generation_messages(target, evidence, *, feedback=None)` 用户提示含 `question_type: <题型值>`，输出示例按五种题型给出对应结构；系统提示不再写死单选。
- `QuestionGenerator._build_targets(task, scope)` 读取 `task.params["question_counts"]`，按固定顺序 `single_choice → multiple_choice → judge → fill_blank → code_fill` 展开题型序列，长度必须等于 `progress.target`，否则 `ValueError`。
- `QuestionGenerator._build_variant_targets` 为每个目标设置 `question_type=question_type`。
- `_process_target` 结构校验：`parsed.type is not target.question_type` 抛出 `ValueError("输出题型必须与目标题型一致")`，走既有结构失败重试。

- [ ] **Step 1: 写失败测试**

单元测试断言五个题型分别生成提示词：包含 `question_type: <value>`、对应题型规则与输出示例字段（如多选 `correct_keys` 两项、判断 `judge_value`、填空 `blank_answers`、代码填空 `question_type: code_fill`），版本号 `generation.objective.v3` 与 `selfcheck.v2`。`_build_targets` 对 `{"single_choice":2,"judge":1,"code_fill":2}` 目标 5 得到题型序列 `[single_choice, single_choice, judge, code_fill, code_fill]`，考点仍按顺序轮流；目标数不一致抛 `ValueError`；旧参数 `{"single_choice":5}` 可解析。管线测试用确定性假模型跑混合题型任务，断言落库题目题型集合与配比一致；注入一次“输出题型与目标不一致”的假响应时按结构失败重试并最终记 `GENERATION_SCHEMA_FAILED`（或重试后成功）。

- [ ] **Step 2: 运行失败测试**

Run: `cd backend && ../.venv/Scripts/python.exe -m pytest tests/unit/test_generation_prompts.py tests/integration/test_question_generation.py -q`
Expected: FAIL（`GenerationTarget` 无 `question_type`、版本号不符、提示词缺题型规则）。

- [ ] **Step 3: 实现提示词与目标题扩展**

`generation_prompts.py`：按题型提供规则映射与输出示例构造；`question_type` 行供确定性假模型解析；保留安全规则与失败反馈行。`question_generation.py`：新增 `_ordered_types(params, target_count)` 解析与展开；`GenerationTarget` 构造处传 `question_type`；结构校验覆盖正常生成与变式。自检系统提示补充五题型核对要点（多选正确项齐全且唯一、判断布尔值、填空每空等价答案覆盖正确答案）并升级版本。

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && ../.venv/Scripts/python.exe -m pytest tests/unit/test_generation_prompts.py tests/unit/test_deterministic_llm.py tests/integration/test_question_generation.py -q`
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add backend/app/application/generation_prompts.py backend/app/application/question_generation.py backend/tests/unit/test_generation_prompts.py backend/tests/unit/test_deterministic_llm.py backend/tests/integration/test_question_generation.py
git commit -m "feat: 生成提示词与管线支持五种客观题型"
```

---

### Task 2: 后端仓储、命令与接口校验下沉

**Files:**
- Modify: `backend/app/interfaces/http/generation_schemas.py`
- Modify: `backend/app/application/generation_ports.py`
- Modify: `backend/app/application/generation_task_service.py`
- Modify: `backend/app/infrastructure/generation_store.py`
- Test: `backend/tests/integration/test_generation_api.py`
- Test: `backend/tests/integration/test_generation_persistence.py`
- Test: `backend/tests/integration/test_generation_worker.py`

**Interfaces:**
- `GenerationTaskCreateRequest.question_counts: dict[str, int] = Field(min_length=1)`，移除题型与 1–20 的 Pydantic 校验器。
- `CreateGenerationTaskCommand.question_counts: dict[str, int]`。
- `GenerationTaskService.create` 按题型键字符串排序规范化并计算请求哈希（值不变）。
- `GenerationTypeNotSupported` 默认文案“当前只支持单选、多选、判断、填空、代码填空五种客观题”；`GenerationCountNotSupported` 默认文案“每种题型数量必须在 1 到 20 之间，且总题量必须在 5 到 20 之间”。
- `generation_store._prepare_command`：键必须为五种客观题，任意顺序输入按固定顺序写入 `params["question_counts"]`（仅含非零项）；单题型 1–20 整数；总和 5–20；`target_count` 为总和。
- 请求体结构错误仍为 `VALIDATION_ERROR`。

- [ ] **Step 1: 更新并新增失败测试**

API 测试：多题型配比创建成功且 `params["question_counts"]` 保存完整配比；`short_answer` 与未知题型返回 422 `GENERATION_TYPE_NOT_SUPPORTED`；单题型 0、21、总量 4、21 返回 422 `GENERATION_COUNT_NOT_SUPPORTED`；缺字段/非整数/空字典返回 `VALIDATION_ERROR`；幂等同键同配比重放、同键不同配比 409。既有使用 1–4 题的生成测试统一把配比调整到至少 5 题（多为 `single_choice: 5`），并同步更新依赖题量的断言（如 `item_count`、`wrong_count`、`target` 等）。

- [ ] **Step 2: 运行失败测试**

Run: `cd backend && ../.venv/Scripts/python.exe -m pytest tests/integration/test_generation_api.py tests/integration/test_generation_persistence.py tests/integration/test_generation_worker.py -q`
Expected: FAIL（未支持多题型、错误文案与边界不符）。

- [ ] **Step 3: 实现校验与参数保存**

修改请求 Schema、命令类型、服务规范化与仓储校验；无迁移。

- [ ] **Step 4: 运行测试确认通过**

Run: 同上
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add backend/app/interfaces/http/generation_schemas.py backend/app/application/generation_ports.py backend/app/application/generation_task_service.py backend/app/infrastructure/generation_store.py backend/tests/integration/test_generation_api.py backend/tests/integration/test_generation_persistence.py backend/tests/integration/test_generation_worker.py
git commit -m "feat: 生成任务校验支持五种客观题型与五到二十题"
```

---

### Task 3: 前端表单、接口类型与状态

**Files:**
- Modify: `frontend/src/api/generation.ts`
- Modify: `frontend/src/stores/generation.ts`
- Modify: `frontend/src/components/generation/GenerationForm.vue`
- Modify: `frontend/src/styles/base.css`（如需表单行样式）
- Test: `frontend/src/components/generation/GenerationForm.test.ts`
- Test: `frontend/src/stores/generation.test.ts`

**Interfaces:**
- `api/generation.ts`：`export type ObjectiveQuestionType = "single_choice" | "multiple_choice" | "judge" | "fill_blank" | "code_fill";`、`export const QUESTION_TYPE_LABELS: Record<string, string>`；`CreateGenerationInput.question_counts: Record<string, number>`。
- `stores/generation.ts`：`GenerationInput.questionCounts: Partial<Record<ObjectiveQuestionType, number>>`；`canonicalInput` 只输出 `> 0` 且按题型名排序的 `question_counts`。
- `GenerationForm.vue`：五行数量输入（单选默认 15，其余 0，范围 0–20 整数），显示“合计 X 题（需 5–20 题）”，不合法时禁用提交；点击提交发出 `questionCounts`；标签“五种客观题”。

- [ ] **Step 1: 写失败测试**

表单测试断言默认值（单选 15、其余 0）、合计 15、改成总量 4 或 21 时提交按钮禁用、清零某题型后提交载荷不含该键、320/375 样式类存在；状态测试断言 `canonicalInput` 输出排序后的 `question_counts` 与幂等键在载荷变化时更新。

- [ ] **Step 2: 运行失败测试**

Run: `cd frontend && npm test -- --run frontend/src/components/generation/GenerationForm.test.ts frontend/src/stores/generation.test.ts`
Expected: FAIL。

- [ ] **Step 3: 实现前端表单与状态**

改造表单与 store，补充必要响应式样式，保证 320px 不横向溢出。

- [ ] **Step 4: 运行测试与类型检查**

Run: `cd frontend && npm test -- --run && npm run type-check`
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add frontend/src/api/generation.ts frontend/src/stores/generation.ts frontend/src/components/generation/GenerationForm.vue frontend/src/styles/base.css frontend/src/components/generation/GenerationForm.test.ts frontend/src/stores/generation.test.ts
git commit -m "feat: 前端生成表单支持五题型与题量配比"
```

---

### Task 4: 前端作答页题型标签与代码填空输入

**Files:**
- Modify: `frontend/src/views/ExerciseView.vue`
- Test: `frontend/src/views/ExerciseView.test.ts`（如无则新建）

**Interfaces:**
- 顶部题型标签使用 `QUESTION_TYPE_LABELS[current.type] ?? current.type`。
- `code_fill` 使用 `textarea`（等宽、4 行）并绑定 `setBlank`；`fill_blank` 保持 `input`；提交结构 `blanks` 不变。

- [ ] **Step 1: 写失败测试**

断言题型标签显示中文；`code_fill` 渲染 `textarea` 且输入写入 `store.answers[id].blanks`；`fill_blank` 仍为单行 `input`。

- [ ] **Step 2: 运行失败测试**

Run: `cd frontend && npm test -- --run src/views/ExerciseView.test.ts`
Expected: FAIL。

- [ ] **Step 3: 实现作答页调整**

- [ ] **Step 4: 运行测试与构建**

Run: `cd frontend && npm test -- --run && npm run type-check && npm run build`
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add frontend/src/views/ExerciseView.vue frontend/src/views/ExerciseView.test.ts
git commit -m "feat: 作答页支持代码填空多行输入与题型中文标签"
```

---

### Task 5: 浏览器端到端更新与新增混合题型用例

**Files:**
- Modify: `frontend/e2e/generation.spec.ts`
- Modify: `frontend/e2e/question-review.spec.ts`
- Modify: `frontend/e2e/exercise.spec.ts`
- Modify: `frontend/e2e/attribution-diagnosis.spec.ts`
- Modify: `frontend/e2e/wrong-review.spec.ts`
- Modify: `frontend/e2e/wrong-review-variants.spec.ts`
- Create: `frontend/e2e/generation-multitype.spec.ts`

**Interfaces:**
- 既有端到端造数统一改到 `question_counts: { single_choice: 5 }`（或表单显式设为 5 题）并同步题目数断言。
- 新用例：表单配置五种题型各 1 题，生成完成后列表出现五种中文题型标签，进入作答页逐题作答提交成功。

- [ ] **Step 1: 更新既有端到端造数与断言**

- [ ] **Step 2: 编写混合题型新用例**

- [ ] **Step 3: 运行 Playwright 全量**

Run: `cd frontend && npx playwright test`
Expected: PASS。

- [ ] **Step 4: 提交**

```bash
git add frontend/e2e
git commit -m "test: 端到端覆盖混合题型生成与作答"
```

---

### Task 6: 全量回归、真实模型冒烟与审查合并

**Files:**
- Create: `docs/reviews/2026-12-23-generation-multitype-review.md`
- Modify: `docs/需求规格说明书.md`、`docs/概要设计说明书.md`（仅当现状口径描述需同步时）

- [ ] **Step 1: 全量回归**

Run: 后端 `pytest -q`、`ruff check app tests alembic`、`mypy app`；前端 `npm test -- --run`、`npm run type-check`、`npm run build`、`npx playwright test`。
Expected: 全部 PASS。

- [ ] **Step 2: 真实模型 15 题混合冒烟**

用 `.local/env.local` 的 DeepSeek Flash 通过创建接口或脚本跑一次 15 题混合（五种题型均有），记录总耗时、成功/失败题数与失败原因；不改默认超时，若超时比例明显偏高另提提案。

- [ ] **Step 3: 独立审查并记录**

派发审阅者检查分支差异与设计一致性，处理其发现的问题；把结果与冒烟数据写入审查记录。

- [ ] **Step 4: 合并推送 `master`**

`git merge --ff-only codex/generation-multitype` 后 `git push`，确认工作区干净、无密钥与 `.local/` 被跟踪。
