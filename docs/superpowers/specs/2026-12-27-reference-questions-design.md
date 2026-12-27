# 简答题与代码编写题支持设计（FR-20 + 代码编写题）

日期：2026-12-27

状态：已确认并实施（用户确认四项方向：提交后异步参考评分、计入错题本与学情看板、支持双卷导出、≥3 分达标且掌握度配置默认关闭；并追加确认 C5：选题范围内所有原本支持选择/填空等题型的模块全量接入简答题与代码编写题）

依据：`docs/需求规格说明书.md`（FR-20、FR-06-07、FR-04 业务规则 3、FR-10）、`docs/概要设计说明书.md`（5.7 掌握度、5.8 难度标定）、`docs/开发交接文档.md`、`docs/UI视觉规范.md`、现有练习判分/错题复习/导出/审核实现。

## 1. 目标与已确认决策

在现有五种客观题之上新增两种“参考评分题”：

- **简答题 `short_answer`**：题干 + 3–5 条参考要点 + 完整参考答案文本；
- **代码编写题 `coding`**：题干（可含代码块）+ 3–5 条评分要点 + 完整参考代码；**只做 AI 参考评分，不执行代码**.

两类题统一走“提交后后台异步参考评分”链路：Embedding 语义匹配要点命中 + LLM 0–5 参考评分并给出理由；明确标注“AI 参考评分，非教师评分”。

### 1.1 已确认决策

| 编号 | 决策 | 说明 |
|---|---|---|
| C1 | 提交后后台异步参考评分 | 提交立即返回；独立 Worker 进程按任务领取并逐题评分；结果页自动轮询，失败可在结果页重试。错题复习为单题同步评分 |
| C2 | 计入错题本与学情看板 | 参考评分 < 3 分进入错题本并参与复习计划；已完成参考评分的作答计入练习正确数、学习报告题量与正确率；待评分/失败不计数 |
| C3 | 支持双卷导出 | 题目卷为主观题留作答区；答案卷输出参考要点、完整参考答案（代码用等宽块）与解析 |
| C4 | ≥3 分达标，掌握度默认关闭 | 参考分为 0–5 整数；`>= 3` 视为达标。`MASTERY_INCLUDE_SHORT_ANSWER=false` 默认关闭；开启后简答与代码编写统一按 `MASTERY_SHORT_ANSWER_WEIGHT`（默认 0.5）折算计入掌握度 |
| C5 | 既有题型能力全量接入 | 自动组卷（含手动增删/替换与缺口补题）、预置卷编排与开练、薄弱点推荐、错题驱动变式、AI 助手的题型参数与检索，全部支持 `short_answer` 与 `coding`，与五种客观题同入口、同流程 |

### 1.2 非目标

- 不执行任何学生代码，不做沙箱/判题机/测试用例执行；代码编写题仅提供参考答案与 AI 参考分；
- 不做教师评分、人工复核评分、分数申诉/改分、参考评分历史多次重评（仅失败重试）；
- 不做按考点/按题型统计的参考评分报表、参考评分导出、参考评分缓存/复用；
- 不改变客观题既有规则判分、掌握度公式（除新增可选权重参数）与错题间隔规则；
- 不展示金额、余额、免费、付费文案；不触碰 `docs/imports/`、`前端概念稿/`。

## 2. 数据模型与迁移

### 2.1 迁移 `0018_reference_grading`

1. **题目类型约束**：删除并重建 `questions.ck_questions_type`，允许值在原有 6 个基础上加入 `'coding'`；同步重建 `preset_papers.ck_preset_papers_question_type`，使题型专练卷可指定 `short_answer` 与 `coding`。
2. **新表 `reference_grades`**（参考评分记录，一条作答记录最多一条）：

| 列 | 类型 | 约束/说明 |
|---|---|---|
| `id` | UUID | 主键 |
| `answer_record_id` | UUID | NOT NULL，唯一，FK `answer_records.id` ON DELETE CASCADE |
| `exercise_id` | UUID | NOT NULL，FK `exercises.id` ON DELETE CASCADE |
| `user_id` | UUID | NOT NULL，FK `users.id` |
| `status` | varchar(16) | NOT NULL，`CHECK IN ('pending','running','completed','failed')` |
| `attempts` | integer | NOT NULL DEFAULT 0，`>= 0` |
| `score` | smallint | NULL，`CHECK (score IS NULL OR (score >= 0 AND score <= 5))` |
| `points` | JSONB | NOT NULL DEFAULT `'[]'`；元素 `{text, hit, similarity}` |
| `reason` | text | NULL；参考评分理由 |
| `model` | varchar(128) | NULL；实际评分模型 |
| `prompt_version` | varchar(32) | NULL；参考评分提示词版本 |
| `error_message` | varchar(200) | NULL；失败提示（对外只展示通用文案） |
| `worker_id` | varchar(128) | NULL |
| `claimed_at` | timestamptz | NULL |
| `completed_at` | timestamptz | NULL |
| `created_at` / `updated_at` | timestamptz | NOT NULL DEFAULT now() |

索引：`(status, created_at)`（领取）、`exercise_id`（结果聚合/重试）、`user_id`（数据导出/注销清理）。

### 2.2 模型与清理

- `ReferenceGradeRecord` 放入 `app/infrastructure/attempt_models.py`（复用 `Base` 与 `ATTEMPT_METADATA`）；
- 用户数据导出 `user_export_store` 增加 `reference_grades` 列表；注销清理 `user_purge_store` 在删除 `answer_records` 前显式删除 `reference_grades`；
- 不新增其他表；`answer_records` 表结构不改（未完成/失败的主观作答以 `is_correct=false, score=0` 占位，完成时更新）。

## 3. 领域规则

### 3.1 题型与题目 Schema（`app/domain/questions.py`）

- `QuestionType` 新增 `CODING = "coding"`；新增 `REFERENCE_QUESTION_TYPES = (SHORT_ANSWER, CODING)`；
- `QuestionAnswer` 新增 `reference_answer: str = ""`（清洗控制字符、去首尾空白，≤ 6000 字符）；
- 两种参考评分题校验：
  - `options`、`correct_keys`、`blank_answers` 必须为空，`judge_value` 必须为 `null`；
  - `reference_points` 恰好 3–5 条且每条非空；
  - `reference_answer` 非空（简答为完整参考答案文本；代码编写题为完整参考代码文本）；
  - 其余题型不允许出现 `reference_points`/`reference_answer`；
- 统一题型中文标签集中在领域模块并对外复用：代码编写题 -> “代码编写题”。

### 3.2 参考评分纯规则（新增 `app/domain/reference_grade.py`）

| 规则 | 定义 |
|---|---|
| 分数 | 整数 `0–5`；`MAX_SCORE = 5`，`PASS_SCORE = 3` |
| 达标 | `score >= 3`；写入 `answer_records.is_correct`，`score = round(score / 5, 3)` |
| 要点命中 | 学生作答与每条参考要点各做一次 Embedding；余弦相似度 `>= REFERENCE_POINT_HIT_THRESHOLD`（默认 0.60）记为命中；`similarity` 对外保留 3 位小数（`ROUND_HALF_UP`），命中判定用未舍入值 |
| 输出解析 | LLM 必须只返回 `{"score": 0–5 整数, "reason": 1–500 字非空字符串}`；其他字段、浮点分数、越界分数视为无效输出 |
| 标签 | `短答题`/`代码编写题` 统一校验类型；播种相似度计算纯函数（零向量安全） |

### 3.3 配置项（`app/core/config.py`，环境变量）

| 配置 | 默认 | 校验 | 说明 |
|---|---|---|---|
| `REFERENCE_POINT_HIT_THRESHOLD` | `0.60` | 0–1 | 要点命中余弦阈值 |
| `REFERENCE_GRADE_TIMEOUT_SECONDS` | `45` | > 0 | 单次参考评分 LLM 调用超时 |
| `MASTERY_INCLUDE_SHORT_ANSWER` | `false` | bool | 是否将参考评分题计入掌握度；对 `short_answer` 与 `coding` 统一生效（与 FR-20-03 对齐） |
| `MASTERY_SHORT_ANSWER_WEIGHT` | `0.5` | 0–1 | 开启计入时掌握度增量折算权重 |

### 3.4 掌握度折算

- 默认关闭：提交、异步评分完成、错题复习均**不**写入掌握度与掌握度历史（`mastery_changes` 为空）；
- 开启时：参考评分题按 `is_correct = score >= 3` 参与 BKT 更新，实际增量 = `weight × (after - before)`，结果按 3 位小数保存；`window_rate` 仍按该次 `is_correct` 计入最近 N 次滑窗；
- `SqlAlchemyMasteryStore.apply_answer` 新增 `weight: float = 1.0` 参数；客观题始终 1.0。

## 4. 生成链路（`short_answer` / `coding`）

### 4.1 允许题型与入参

- `POST /api/v1/generation-tasks` 的 `question_counts` 允许 7 种题型键（新增 `short_answer`、`coding`）；每种 0–20 整数，总题量 5–20 不变；未知题型返回既有 `422 GENERATION_TYPE_NOT_SUPPORTED`，文案更新为“当前只支持单选、多选、判断、填空、代码填空、简答、代码编写七种题型”；
- 存储和任务展开的题型顺序固定为：`single_choice → multiple_choice → judge → fill_blank → code_fill → short_answer → coding`；
- 自动组卷、预置卷、推荐、错题变式、AI 助手及错题复习等既有能力按 4.3 同步支持两种新题型；对外统一使用 7 种题型的领域常量，禁止在各模块继续硬编码“五种客观题”白名单。

### 4.2 提示词与校验

- 生成 Prompt 版本升级为 `generation.v4`，自检 Prompt 升级为 `selfcheck.v3`，评分卡保持 `scorecard.v1`；生成系统提示与用户提示改为“生成符合课程约束的题目”（不再限定客观题）；
- 两种新题型规则与输出示例：
  - `short_answer`：`options=[]`；`answer.reference_points` 3–5 条；`answer.reference_answer` 完整参考答案；题干明确要求简答；
  - `coding`：`options=[]`；`answer.reference_points` 3–5 条评分要点（思路、边界、复杂度等）；`answer.reference_answer` 为完整 Python 参考代码；题干可含代码块/函数签名；不要求输出测试用例；
- 自检提示补充两类题型的核对要点：参考要点与参考答案/参考代码是否一致且正确、要点是否覆盖关键步骤、代码参考答案是否满足题干要求（只做文本核对，不执行代码）；
- 原有结构校验、去重、Embedding、评分卡、持久化快照逻辑复用；`ExerciseItem` 快照的 `answer` 保留 `reference_points`、`reference_answer`；
- 确定性假模型 `DeterministicLlmProvider._generation_json` 支持两种新题型输出（合法 JSON、3 条要点、参考答案/参考代码），自检/评分卡沿用现有成功响应；
- 现有测试中断言“简答题不支持”的生成用例改为覆盖 `unknown_type`/非法数量，并新增新题型生成/校验单元与集成覆盖。

### 4.3 既有题型能力全量接入

统一把“允许题型”收敛为领域常量 `ALL_QUESTION_TYPES`（7 种，固定顺序同上）与 `REFERENCE_QUESTION_TYPES`（2 种）；各模块改动如下：

1. **自动组卷（FR-09，`workbook_store`、`workbook_schemas`、`paper_supplement`、前端 `WorkbookView`）**
   - 候选池查询（共享/个人合并、候选列表筛选、手动添加/替换/移除校验）改用 7 种题型；`workbook_schemas` 的题型白名单同步扩展，错误文案改为“仅支持受支持的七种题型”；
   - 组卷策略（学情驱动/难度梯度/随机）与报告、配额、题目顺序逻辑不变；快照构造复用 `build_item_snapshot`（已支持新题型）；
   - 一键补题 `QUESTION_TYPE_CYCLE` 扩为 7 种（顺序同上），补题任务继续经生成管线创建新题型；补题追加的主观题在提交后走异步参考评分；
   - 手动添加/候选列表前端题型选项补齐 7 种。

2. **预置卷（FR-26，`preset.py`、`preset_paper_store`、`preset_models`、`preset_papers.py`、前端 `PresetPaperEditorView`/`PresetPaperDetailView`）**
   - 领域允许题型扩为 7 种；题型专练卷可选 `short_answer`/`coding`；编排/校验/候选查询/自动替换（按同题型补位）/缺口 AI 补齐均支持 7 种；迁移 0018 同步放开 `preset_papers.question_type` 约束；
   - 学生开练预置卷生成的练习包含参考评分题时，走同一提交与异步评分链路；Worker 评分完成且答对时同步更新 `preset_paper_attempts.correct_count` 与 `correct_rate`（按该练习条目总数计算，与提交时口径一致），答错不增；空作答不改动；重复完成不重复累加；
   - 编排页题型选择与候选过滤选项补齐 7 种；预置卷详情/导出复用新题型展示与双卷导出。

3. **薄弱点推荐（FR-19，`recommendation.py`、`recommendation_service`、前端推荐页）**
   - 10 题专项练习固定配比调整为：单选 3、多选 2、判断 1、填空 1、代码填空 1、简答 1、代码编写 1（合计仍为 10，FR-19-03 不变）；
   - `POST /recommendations/{...}/start` 经生成任务创建包含简答与代码编写的练习；推荐路径、薄弱点排序与理由不变；前端无需新增配置，文案继续展示“10 题”。

4. **错因驱动变式（FR-07，`domain/variant.py`、`variant_prompts.py`、`assistant_service` 变式工具、前端错题复习页）**
   - `_SUPPORTED_TYPES` 与 `is_variant_type_supported` 扩为 7 种；提示词版本升级为 `variant.v2`，新增两种题型的规则与输出示例（保持同题型、3–5 条参考要点与参考答案/参考代码，禁止照抄原题）；
   - 变式任务对原题为新题型的快照（`answer.reference_points`/`reference_answer`）正常读取并生成；变式练习提交后按同一参考评分链路评分、入错题/学情；
   - 错题复习页“生成变式练习”对 `short_answer`/`coding` 恢复可用（不再排除），旧题型行为不变。

5. **AI 学习助手（FR-25，`domain/assistant.py`、`assistant_service.py`、`assistant_prompts.py`、`assistant_store.py`、前端助手确认卡）**
   - `GenerateExerciseArgs.question_types` 允许 7 种题型、上限由 5 改为 7；工具 JSON Schema 枚举与 `_OBJECTIVE_TYPES`/`_TYPE_ORDER` 扩为 7；`SearchQuestionsArgs.question_type` 允许 7 种；检索 SQL 不再排除 `short_answer`/`coding`；
   - 默认未指定 `question_types` 时按 7 种顺序平均分配题量；确认卡文案列出各题型数量（含“简答题”“代码编写题”）；系统提示与工具描述中的“客观题”改为“练习题/题目”，并说明参考评分题由 AI 给出参考分、不执行代码；
   - 助手生成的练习走同一生成任务与参考评分链路；确定性假助手的意图识别无需改动（允许型号列表更新后仍通过校验）；“生成变式”工具随第 4 点自然支持新题型。

6. **错题复习（FR-07）与学情联动**
   - 见第 8 章：主观题错题可进入错题本与复习计划；变式入口恢复；复习提交同步 AI 参考评分。

## 5. 作答与提交

### 5.1 作答界面与草稿

- 学生答案统一使用 `SubmittedAnswer.text`（已存在字段，最大 5000 字符）；简答题多行文本输入，代码编写题多行等宽代码输入（`spellcheck=false`，不使用代码编辑器依赖）；
- 前端 `answeredCount`、草稿保存与答题卡已答状态把 `text.trim()` 计入；
- 草稿沿用 `POST /exercises/{id}/draft`，不改变请求结构；超长由既有 422 校验拒绝。

### 5.2 提交事务（`SqlAlchemyExerciseStore.submit`）

对每道题：

1. **客观题**：完全沿用既有规则判分、错题记录、掌握度、归因逻辑；
2. **参考评分题，作答非空**：
   - 创建 `answer_records`（`is_correct=false`, `score=0`, `answer.text` 保存原文）；
   - 创建 `reference_grades`（`status='pending'`, `attempts=0`, `points=[]`）；
   - 此时不写错题本、不更新掌握度、不写归因（`attribution=null`）；不调用模型；
3. **参考评分题，作答为空**：
   - 视为未作答：`answer_records` 记 `is_correct=false, score=0`；
   - 不创建 `reference_grades` 行；按错题处理（写错题本与复习计划、计算归因）；若 `MASTERY_INCLUDE_SHORT_ANSWER=true` 按权重更新掌握度；
   - 结果页参考评分状态返回 `unanswered`；
4. `exercises.correct_count` = 客观题答对数（初始值）；`total_count` 仍为题目总数；
5. 幂等重放返回当前结果（含当前参考评分状态），不重复创建评分记录。

## 6. 异步参考评分 Worker

### 6.1 参考评分服务（`app/application/reference_grade_service.py`）

- 输入：题目快照（题干、题型、答案中的参考要点/参考答案）、学生作答文本、用户；
- 流程：
  1. 一次 Embedding 批次计算 `[学生作答, 参考要点 1..n]` 向量，按 3.2 计算每条要点的 `similarity` 与 `hit`；
  2. 组装提示词（系统提示声明不可信数据边界，不执行代码）：
     - 题型、题干、参考要点（含相似度与是否命中提示）、参考答案/参考代码、学生作答；
     - 要求输出整数 `score`（0–5）与 `reason`（不超过 500 字）；明确“代码编写题不执行代码，仅按参考要点与参考代码给出参考分”；
  3. 调用 LLM（`feature="reference_grade"`, `temperature=0.0`, `response_format={"type":"json_object"}`, 超时 `REFERENCE_GRADE_TIMEOUT_SECONDS`）；
  4. 严格解析并校验输出；JSON/字段无效时允许再调用一次，两次失败视为本次评分失败；
  5. 记录模型用量（`model_usages.feature='reference_grade'`，模型来源为解析出的生成作用域模型）与 Embedding 用量（`feature='reference_grade'`）。
- 模型来源：沿用生成作用域 `resolve_generation_llm`（平台默认 `deepseek-flash` 或用户自定义生成模型）；自定义模型不可用/调用失败/Embedding 失败统一抛出 `ReferenceGradeUnavailable`，不向外暴露底层错误细节；
- 提示词版本 `reference_grade.v1`。

### 6.2 Worker 进程（`app/application/reference_grade_worker.py`）

- 在 `app/worker.py` 中与文档、生成、导出、注销清理并列启动 `run_reference_grade_worker`；默认轮询间隔 1s；
- 领取：每轮最多领取 3 条 `status='pending'` 记录（`ORDER BY created_at, id`，`FOR UPDATE SKIP LOCKED`），在同事务内置为 `running`，`attempts += 1`、`worker_id`、`claimed_at`、`updated_at`；单用户多题可并发，整体并发上限沿用 3；
- 僵尸恢复：启动后每轮扫描 `status='running' AND claimed_at < now - 180s`（`DEFAULT_STALE_SECONDS=180`，覆盖单次 45 秒超时与最多两次调用）的记录：`attempts < 2` 回退 `pending`，否则置 `failed`（对外通用失败文案）；
- 完成事务（`SqlAlchemyReferenceGradeStore.complete`）：
  1. 锁评分行；仅 `status='running'` 才生效（幂等，重复完成直接返回）；
  2. 写入 `status='completed'`、`score`、`points`、`reason`、`model`、`prompt_version`、`completed_at`；
  3. 更新 `answer_records`：`is_correct = score >= 3`、`score = round(score/5, 3)`；并计算 `attribution`（有主考点时用归因服务诊断，否则不足归因）；
  4. 若 `is_correct=true`：`exercises.correct_count += 1`；若该练习关联 `preset_paper_attempts`（预置卷开练），同步将其 `correct_count += 1` 并按题目总数重算 `correct_rate`；
  5. 若 `is_correct=false`：调用错题本记录逻辑（写入 `wrong_questions` 并生成第 1 轮复习计划）；
  6. 若 `MASTERY_INCLUDE_SHORT_ANSWER=true`：对题目全部关联考点按 `MASTERY_SHORT_ANSWER_WEIGHT` 调用掌握度更新并写历史；
  7. 上述副作用与状态写入在同一事务提交，保证不重复计数/不重复入错题本；
- 失败事务（`fail`）：锁评分行；仅 `running` 可置 `failed`，写 `error_message`（截断 200 字通用文案）与 `completed_at`；不写错题/掌握度/正确数；
- Worker 为确定性假模型提供 `feature="reference_grade"`：根据学生作答文本确定性地返回合法 JSON（空作答/包含“不会/不知道”时返回 2 分，其余返回 4 分与固定理由）。

## 7. 结果页与重试接口

### 7.1 `GET /api/v1/exercises/{id}/result` 响应扩展（向后兼容）

- 顶层新增：
  - `reference_pending`: 该练习 `reference_grades.status IN ('pending','running')` 数量；
  - `reference_failed`: 该练习 `reference_grades.status='failed'` 数量；
- 每道题新增 `reference_grade`（客观题为 `null`；参考评分题为对象）：
  ```json
  {
    "status": "pending | completed | failed | unanswered",
    "score": 4,
    "max_score": 5,
    "pass_score": 3,
    "points": [{"text": "要点", "hit": true, "similarity": 0.812}],
    "reason": "参考评分理由",
    "error": null,
    "ai_notice": "AI 参考评分，非教师评分"
  }
  ```
  - `pending`/`failed` 时 `score=null`、`points=[]`、`reason=null`；`error` 为通用失败提示（`failed` 时）；
  - `unanswered` 时 `score=null`、`points=[]`、`reason=null`、`error=null`；
  - `completed` 时 `score` 为 0–5 整数，`points` 按参考要点顺序给出命中与相似度；
- `correct_answer` 对参考评分题返回快照 `answer`（含 `reference_points`、`reference_answer`），既有字段语义不变；`correct_count` 随完成评分实时增加；待评分/失败的主观题不计入 `correct_count`，但仍占 `total`。

### 7.2 重试接口

`POST /api/v1/exercises/{exercise_id}/reference-grades/retry`

- 需登录且为练习所有者；练习不存在 404 `EXERCISE_NOT_FOUND`；未提交 409 `EXERCISE_NOT_SUBMITTED`；
- 将该练习下 `status='failed'` 的评分记录重置为 `pending`：`attempts=0`、`error_message=null`、`worker_id=null`、`claimed_at=null`、`updated_at=now`；其他状态不动；
- 响应 `{"retried": N, "reference_pending": P, "reference_failed": F}`（幂等：无失败记录时 `retried=0`）；
- 被重置的记录由 Worker 在下一轮领取评分；重复点击/并发调用只重置一次（行锁）。

## 8. 错题本与错题复习

- 参考评分完成后 `is_correct=false`（<3 分）的题目进入错题本并生成第 1 轮复习计划；空作答在提交时即按既有错题逻辑处理；
- 错题卡（`GET /wrong-questions`）原样返回快照 `answer`（含参考要点/参考答案）与 `last_submitted_answer.text`；前端错题卡对参考评分题展示作答文本、参考答案（代码等宽）与参考要点；错因标签、收藏、移除、诊断、搜索等既有能力沿用；
- 变式生成入口对 `short_answer`/`coding` 开放（与第 4.3 节变式支持一致）；
- **错题复习 `POST /review/{plan_id}/finish`**：
  - 客观题：既有同步规则判分与流程不变；
  - 参考评分题：复用参考评分服务做**单题同步评分**（耗时预期 2–8 秒，按钮显示“AI 参考评分中…”）；成功后与客观题一致地完成复习结果更新（`is_correct = score >= 3`，写 `reference_grades` completed 行、答对推进/答错回到第 1 天/连续两次答对已掌握、生成下一轮计划、写归因）；掌握度仅在 `MASTERY_INCLUDE_SHORT_ANSWER=true` 时按权重更新，否则 `mastery_changes=[]`；
  - 响应在既有字段基础上新增 `reference_grade` 对象（结构同 7.1，`completed`；空作答按 `unanswered` 计 0 分且不调模型）；复习页展示“AI 参考评分 X / 5”、要点命中与理由，并明确标注非教师评分；
  - 评分服务不可用返回 `503 REFERENCE_GRADE_UNAVAILABLE`（“AI 参考评分暂时不可用，请稍后重试”），不产生半完成记录，学生重新提交即可（幂等键未消费）；
  - 为避免长事务，先只读预检/幂等重放，AI 调用在事务外完成，最终写入在统一事务中重新校验幂等与状态。

## 9. 学情看板、掌握度与统计口径

- **练习正确数**：`exercises.correct_count` 初值为客观题答对数，参考评分完成后答对 +1；待评分/失败不计数；
- **学情看板 `GET /mastery/report`**：在既有“仅本人正式作答”基础上，把参考评分题的纳入条件限定为：`reference_grades` 已完成（`completed`）或空作答（无评分行）。`pending`/`running`/`failed` 的参考评分题不计入练习天数、累计题量、趋势、正确率与标定偏差；错题消化率经错题表自然纳入已评分错题；
- 一旦参考评分完成，其作答按 `created_at`（提交时间）与 `is_correct` 计入累计/趋势/标定，口径不变；
- 掌握度与推荐：默认不计入掌握度；开启配置后仅在完成评分时按权重计入，学情看板与结果页的掌握度变化在评分完成后可见；薄弱点推荐按 4.3 第 3 点接入新题型，归因记录随评分完成写入；
- 题库质量统计 `question_stats` 的题型标签补充“代码编写题”，其余统计自然覆盖新题型；
- 预置卷开练记录 `preset_paper_attempts` 的 `correct_count/correct_rate` 随 Worker 完成评分同步更新（见 6.2 第 4 步）。

## 10. 双卷导出

- `domain/export.py`：
  - `build_item_snapshot` 放开 `short_answer`/`coding`：校验收敛为 3–5 条非空参考要点 + 非空 `reference_answer`（≤6000），`options=[]`；仍拒绝未知题型；
  - `ExportViewItem` 新增 `is_reference: bool`、`is_code_answer: bool`、`reference_points: tuple[str, ...]`、`reference_answer: str | None`；题目卷 `answer_text=null`；
  - 参考评分题答案卷 `answer_text` 保留空串/不用于展示，模板与 DOCX 渲染改为输出“参考要点”列表、“参考答案”/“参考代码”（代码用等宽字体块）与解析；
- HTML/PDF 模板：题目卷对参考评分题显示更高作答区（简答 36mm、代码编写 50mm）；答案卷代码参考答案使用 `<pre class="code">`；
- DOCX 渲染器：答案卷输出“参考要点：”逐条编号、“参考答案：”后普通文本或 `_add_code_paragraph` 等宽分条；“题目卷”参考评分题增加更多空白作答段；
- 导出仍只允许 `exercise`/`preset_paper` 来源；含参考评分题的智能生成练习、自动组卷、预置卷均可正常导出（含待评分/失败状态——答案取自题目快照参考内容，不依赖评分结果）。

## 11. 审核与后台

- 审核队列（`GET /admin/review-queue` 等）自然包含新题型；题型筛选支持全部 7 种；
- `ReviewDetailDrawer` 展示参考要点、参考答案/参考代码（代码块），无选项时不渲染选项区；
- `ReviewEditDialog` 支持参考评分题编辑：题干、参考要点（每行一条，3–5 条）、参考答案/参考代码、解析、错因提示、难度/认知层次/自评难度；按原 `ReviewPatch` 契约提交（`answer.reference_points`/`answer.reference_answer`）；其他题型维持现有行为；
- 反馈采纳改题（`adopt_edit`）自动复用同一补丁校验；审核/停用/废弃/恢复规则不变；
- 助手搜索题目的题型标签补充代码编写题，工具允许题型扩为七种（见 4.3 第 5 点）。

## 12. 前端设计

### 12.1 题型与生成

- `src/api/generation.ts`：新增 `GENERATION_QUESTION_TYPES`（含 7 种）与 `GenerationQuestionType`；`QUESTION_TYPE_LABELS` 增加 `coding: "代码编写题"`；`generating store` 的 `questionCounts` 改用 `GenerationQuestionType`；
- `GenerationForm.vue`：题型数量网格新增“简答题”“代码编写题”输入（0–20，总数 5–20 校验）；说明文案补充“参考评分题提交后由 AI 给出参考分，代码编写题不执行代码”。

### 12.2 作答页（`ExerciseView.vue`）

- 简答题：多行 `textarea`，`aria-label` 明确，绑定 `answer.text`；提示“由 AI 给出参考评分，非教师评分”；
- 代码编写题：多行等宽 `textarea`（`spellcheck=false`），提示“不执行代码，仅由 AI 参考评分”；
- 答题卡“已答”状态与统计包含 `text.trim()`；草稿沿用既有 500ms 防抖保存。

### 12.3 结果页（`ExerciseResultView.vue`）

- 解析新增响应字段（`reference_grade`、`reference_pending`、`reference_failed`）；
- 逐题卡片：
  - 参考评分题不再用“回答正确/错误”徽标：按状态显示“待评分/AI 参考评分 X / 5 · 参考达标（≥3 分）/参考待加强/参考评分失败/未作答”；完成时同时展示“AI 参考评分，非教师评分”标注；
  - “你的作答”以普通文本或等宽代码块展示；“参考答案”展示参考要点（完成时按 `points` 标注命中/未命中与相似度）、参考代码/参考答案与解析；
  - 失败时展示通用错误提示与“重试 AI 参考评分”按钮；
- 顶部汇总/统计：待评分/失败题不计入“答错”，正确数使用服务端 `correct_count`；正确率与环形图分母为已评分题数（`total − reference_pending − reference_failed`），标题在存在未评分题时显示“已评分 X 题 / 共 Y 题”；存在待评分时显示“主观题 AI 参考评分生成中，当前正确数暂不含待评分题”；存在失败时显示失败提示与重试入口；
- 轮询：加载结果后若 `reference_pending > 0`，每 1.5s 重新拉取结果，最多 40 次（约 60 秒），直到无待评分或组件卸载；达到上限后停止并提示“AI 参考评分仍在生成，可稍后刷新查看”；轮询失败不覆盖当前结果，显示“自动刷新失败，可点击刷新结果重试”，不自动续排；重试接口成功后先清理旧定时器再立即恢复轮询；用 `serial` 防止旧响应覆盖；
- 导出功能保持可用。

### 12.4 错题复习页（`WrongReviewView.vue`）

- 支持 `short_answer`/`coding` 的作答卡片（多行文本/代码输入）与提交；提交中按钮显示“AI 参考评分中…”；
- 结果区展示“AI 参考评分 X / 5”、要点命中、理由与“AI 参考评分，非教师评分”标注；掌握度变化区域在空时隐藏；
- 错题本卡片展示参考评分题的作答文本、参考答案/代码与要点，变式按钮对参考评分题可用；
- 类型标签补充“代码编写题”。

### 12.5 审核与统计

- `src/api/review.ts` 题型扩展为 7 种；`ReviewPatch` 答案字段扩展；`ReviewDetailDrawer`、`ReviewEditDialog`、`ReviewQueueTable` 按第 11 章适配；审核页题型筛选选项补齐 7 种；
- `ReadyQuestionList.vue` 预览支持代码编写题标签与参考答案提示；
- 样式追加到 `src/styles/redesign.css`：结果页参考评分卡/进度/代码块、作答页主观题输入、错题复习主观题与审核参考要点；1366/375/320 三档无横向溢出。

### 12.6 组卷、预置卷、推荐与助手页面

- 自动组卷页/手动增改弹窗：题型筛选与“添加题目”候选列表选项补齐 7 种；预览与报告展示新题型标签；
- 预置卷管理端编排页：题型选择（题型专练）与候选过滤选项补齐 7 种；详情/书架沿用题型标签，参考评分题显示“AI 参考评分”说明；
- 薄弱点推荐页：文案仍为“10 题专项练习”，无需新增操作项；
- AI 助手确认卡：题型配比明细展示简答题/代码编写题；不新增工具。

## 13. 测试与验收

### 13.1 后端单元测试

- 题目 Schema：`short_answer`/`coding` 合法与非法组合（要点 2/6 条、空要点、缺参考答案、选项/键/填空残留）；`QuestionAnswer.reference_answer` 清洗与长度；
- 参考评分领域：整数分解析（越界/浮点/缺字段/多余字段拒绝）、余弦相似度（相同/正交/零向量）、要点命中阈值与 3 位小数舍入、达标映射 `score/5` 与 `>=3`；
- 生成 Prompt：两种新题型规则与示例 JSON、版本常量、自检提示包含新题型；确定性模型两种输出通过 `GeneratedQuestion` 校验；题型顺序包含新题型；
- 变式 Prompt：两种新题型规则与示例；变式题型支持集合为 7 种；
- 推荐配比：合计仍为 10 题且包含简答 1、代码编写 1；助手参数校验：`question_types` 接受 7 种、上限 7，非法题型仍拒绝；
- 导出：两种新题型快照校验、答案卷视图与 HTML 渲染包含要点/参考答案/代码块、题目卷模板含作答题区；未知题型仍拒绝；
- 掌握度权重：`apply_answer(weight=...)` 增量折算与历史值。

### 13.2 后端集成测试（真实测试库）

- 迁移 `0018` 升级/降级/再升级：`questions` 类型约束允许 `coding`、`preset_papers` 题型约束允许 `short_answer`/`coding`；`reference_grades` 表、约束与索引存在；
- 生成任务：`question_counts` 接受新题型并生成成功（假模型）；未知题型仍 422 且新错误文案；
- 全模块接入：自动组卷候选池/手动增改与预览含新题型并可开练/导出；一键补题计划出现新题型并成功生成追加；预置卷编排、题型专练、开练、自动替换与缺口补齐支持新题型，开练后 Worker 评分完成更新 `preset_paper_attempts`；推荐创建 10 题任务含新题型；变式对两种新题型可创建并生成变式题（提交后走异步评分）；AI 助手 `generate_exercise` 接受 7 种题型并创建任务，`search_questions` 可按新题型筛选、`build_workbook` 预览可包含新题型；
- 提交与结果：混合客观题 + 简短答 + 代码编写题提交后立即返回，主观题 `reference_grade.status=pending`、`reference_pending` 正确、不入错题/掌握度/归因；空作答记 `unanswered` 并发错题、不入 pending；幂等重放不新增评分行；结果轮询到 worker 完成后 `completed`、分数/要点/理由齐全、`correct_count` 增加、错题本仅在 <3 分出现、掌握度仅在配置开启时按权重写入、归因写入；`pending/failed` 不计入学习报告，完成后计入；重试接口权限/状态/幂等与 Worker 继续评分；失败路径（LLM/Embedding 失败）写 `failed` 与通用错误，不入错题/正确数；
- 错题复习：主观题错题进入错题本、复习页返回、`finish` 同步评分成功（正确推进计划/错误回第 1 天/连续两次已掌握）、失败返回 503 不留半状态、幂等重放不重复调用模型、空/非法状态错误码；主观题变式入口可用；
- 导出：含主观题的已提交练习、自动组卷与预置卷可创建导出任务并成功渲染（DOCX 校验器通过；PDF 视环境可用性沿用既有规则）；快照含参考要点/参考答案；
- 用户数据导出与注销清理包含/删除 `reference_grades`。

### 13.3 前端测试

- 生成表单新增两种题型计数、总数校验、提交载荷；
- 作答页渲染与草稿保存 `text`、答题卡已答；
- 结果页待评分轮询→完成展示（评分、要点命中、理由、AI 标注）、失败重试、旧响应丢弃、卸载清理定时器、空作答/未作答、导出按钮仍可用；
- 错题复习页主观题作答/提交/结果/失败展示；错题本卡片参考评分题展示与变式按钮可用；
- 审核详情/编辑支持参考评分题；API 类型与解析变更；
- 组卷/预置卷/审核页题型选项含 7 种；助手确认卡题型配比文案；全部既有前端单测通过。

### 13.4 E2E 与视口

- Chromium E2E：学生生成含简答题与代码编写题的练习→作答并提交→结果页出现 AI 参考评分并自动更新→重试/错题入口可用；管理员审核队列可见并打开参考评分题详情；1366/375/320 结果页、作答页、错题复习页无横向溢出；
- 本地开发验证：`alembic upgrade head` 后启动本地服务与 Worker；更新 README/交接文档/UI 规范/审查记录与记忆。

## 14. 风险与取舍

| 风险 | 应对 |
|---|---|
| 提交后异步评分引入状态不一致（正确数/报告短暂滞后） | 结果页轮询与待评分提示；学习报告只纳入 completed/空作答；Worker 完成事务内统一写副作用并加行锁 |
| Worker 崩溃导致记录卡在 running | 领取置 running + 僵尸扫描回退/失败；重试接口重置 failed |
| AI 参考分不稳定/被质疑 | UI 与文档统一标注“AI 参考评分，非教师评分”；提示词固定 rubric 与低温度；分数为整数并展示理由与要点命中依据；不写入教师成绩 |
| 同步错题复习评分拖慢请求/长事务 | 仅单题同步；AI 调用在事务外，最终事务短；失败返回 503 不消费幂等键 |
| 掌握度配置开启后主观题污染 BKT | 默认关闭；开启时按权重折算并纳入滑窗；可随时回到默认口径（历史记录保留参数快照） |
| 导出模板改动影响既有客观题 | 保留客观题分支，仅对参考评分题追加字段与分支；导出校验器与快照测试覆盖 |
| 审核编辑表单现有仅支持单选 | 新增参考评分题分支，其他题型行为不变，避免回归 |
| 全模块放宽题型影响既有客观题用例 | 统一领域常量 `ALL_QUESTION_TYPES` 与固定顺序；逐模块补新题型正反用例，旧题型断言保留 |
