# 手动组卷与缺口补题设计（FR-09-01、FR-09-02）

日期：2026-12-24

状态：已确认（2026-12-24 用户确认：一键补题入口仅放作答页；补题自动补满剩余缺口；手动加题限制按推荐方案）

依据：`docs/需求规格说明书.md`（FR-09-01 手动组卷、FR-09-02 约束校验与一键补题）、`docs/开发交接文档.md` 5.2 节、`docs/superpowers/specs/2026-12-23-workbook-assembly-design.md`（自动组卷）、`docs/superpowers/specs/2026-12-23-preset-papers-design.md`（混合追加开练）。

范围：在自动组卷基础上补齐两块能力：

1. **手动调整组卷**（FR-09-01）：预览结果支持手动增删题目与调整题序，每次调整后服务端重算约束校验报告并实时返回预览；确认仍提交当前题序。
2. **缺口一键补题回填当前卷**（FR-09-02）：进行中的自动组卷练习存在题量缺口（`shortfall > 0`）时，一键创建补题生成任务（复用统一生成管线、质量闸门、任务组与自定义模型），通过校验的生成题逐题追加到当前练习末尾（`seq` 续编），并刷新练习的目标/缺口与补题记录。

不含：预置卷编排（FR-26）、双卷导出（FR-09-03 至 05）、简答题、跨课程取题、生成任务取消/重试体系重构、AI 助手工具扩展、配置中心比例调整。

## 1. 目标与已确认取舍

### 1.1 规则基线（沿用自动组卷，不改口径）

- 候选池、范围解析、考点配额、难度与 Bloom 规则、卷内去重（ID、题干哈希、余弦 `≥ 0.85`）、前驱补强、拓扑题序全部沿用 `2026-12-23-workbook-assembly-design.md` 第 4 节；本模块不新增比例常量，不改领域报告结构 `PaperReport`。
- 预览/手动调整只读、零模型调用、不写库；确认创建仍为幂等 `workbook.create`；补题是唯一会调用生成模型的动作。
- 组卷练习 `source='workbook'`、`offline_mode=true`、`kp_scope_hash=NULL`；不在生成/推荐的“同范围未完成练习”唯一约束里。

### 1.2 本模块的取舍（推荐方案）

| 主题 | 推荐方案 | 备选与否决理由 |
|---|---|---|
| 手动调整方式 | 在现有预览结果上操作：每题的「上移 / 下移 / 移除」与「添加题目」候选面板；每次操作提交完整 `question_ids` 顺序，服务端重新校验并返回新预览与报告 | 纯前端本地重排重新算报告：配额/难度/去重/拓扑规则都在服务端领域层，前端复刻会漂移，不采用 |
| 手动选择预览接口 | 扩展 `POST /api/v1/exercises/preview`：传入 `question_ids` 时按所选顺序校验并返回预览（只读），不传时维持自动选题 | 新增独立 `/preview-selection`：同一语义拆两个接口，前端与测试重复，不采用 |
| 手动加题候选范围 | 仅当前条件解析出的**分配考点**（含 `mastery_driven` 的前驱补强考点），排除已选题、近 30 天已答、卷内重复（哈希或余弦）题；支持考点/难度/题型/关键词筛选与分页 | 允许加入分配考点外的题：`evaluate_selection` 会按“超出当前分配考点”返回 `409 PAPER_QUESTION_UNAVAILABLE`，与校验口径矛盾，不采用 |
| 手动调整下限 | 卷内至少保留 1 题；只剩 1 题时「移除」禁用；到达目标题量后「添加」禁用（可先移除或调整题量重新预览） | 允许清空再补回：服务端选择校验要求 `1..total_count`，空卷中间态需额外协议，收益低，不采用 |
| 调整后的条件变化 | 课程/范围/策略/总题量任一变化，清空手动预览与幂等键，回到自动预览语义；提供「恢复自动组卷」按钮（不带 `question_ids` 重新预览） | 条件变化时保留手动选择：新分配考点下原选题目可能失效，需逐题迁移，不采用 |
| 补题入口 | 放在**进行中练习的作答页**：`ExerciseView` 顶部「题量缺口与补题」区，展示目标/已有/缺口，按钮「一键补题（补 N 题）」，进度轮询与「取消补题」；组卷预览页缺口提示区不直接创建练习后补题，只提示“创建后可在作答页一键补题”，保留“前往智能出题” | 预览页一键补题需要“创建练习 + 启动补题”两段事务且中途失败难呈现；作答页才是“当前卷”，且自然的进度/刷新/取消都在同一页，不采用双入口 |
| 补题量 | 自动补满当前剩余题量缺口 `shortfall = target_count - 当前题条数`（1—29 题），不需要用户填数量 | 让用户选择补几题、或固定补 5 题：缺口场景下一键即补满是需求本意，额外输入不改结果，不采用 |
| 补题生成内容 | 目标考点＝首次组卷报告 `kp_allocations` 中 `gap > 0` 的考点，按缺口降序（同缺口按报告规范顺序）逐轮分配槽位至 `shortfall` 个槽位；题型在五种客观题间按固定顺序轮流分配；难度取报告中“目标−实际”缺口最大的难度（并列按基础→提高→综合，`random` 或未强制时用 `basic`）；认知层次按考点允许层次取第一个允许层（任务参数给全四层顺序） | 让补题复用整套组卷配额/难度/层次重算：生成管线按目标考点逐题生成、不接受复杂约束，模型一次只产出指定考点与难度的题，重型规则也会与缺口错位，不采用 |
| 补题任务形态 | 复用 `generation_tasks` 表（无新迁移）：`task_type='generate'`、`task_group='generation'`，`params.supplement_exercise_id` 标记补题，`params.exercise_id` 指向现有练习；沿用生成 Worker、质量闸门、去重、SSE/轮询接口与用户自定义生成模型 | 新建 `task_type='supplement'` 与新表/新迁移：需要改 CHECK 约束与 Worker 分支，收益仅是标签区隔，不采用 |
| 补题回填方式 | Worker 沿用 `persist_accepted_question`，`seq = max(seq) + 1` 追加（已有实现天然续编）；完成时按补题标记做“不覆盖练习状态”的收尾：`total_count = 题条数`、追加 `params_snapshot.supplements` 记录 | 另建一张“补题关联表”：无查询需求，写入参数快照即可展示与追溯，不新增表 |
| 进行中补题与提交/放弃的关系 | 存在活动补题任务时：提交整卷与放弃练习返回 `409 EXERCISE_STATE_INVALID` 中文提示；补题在练习被提交/放弃后尝试落题时立即终止（`SUPPLEMENT_EXERCISE_CLOSED`） | 允许提交同时补题追加：提交会遍历全部题条判分，新追加题会被当作空答判错，不采用 |
| 补题生成题可见性 | 生成题仍为 `auto_passed + private`，仅生成者本人可作答，同时进入待公共化审核队列；不自动公开 | 自动公开：违反两级可信题目池基线，不采用 |
| 补题幂等 | 新操作 `exercise.supplement`，`Idempotency-Key` 必填、24 小时；同一用户同键同练习重放返回首次受理响应；同键换练习返回 `409 IDEMPOTENCY_KEY_CONFLICT` | 无幂等：重复点击/网络重试会重复扣减模型成本与重复追加，不采用 |
| 任务组冲突 | 补题与生成/变式共用用户级 `generation` 任务组（同一用户同时最多一个活动任务）；同练习已有活动补题返回 `409 SUPPLEMENT_IN_PROGRESS`，其他活动生成任务返回既有 `409 GENERATION_ACTIVE_SCOPE_EXISTS` | 为补题单独开放并行：模型成本与并发控制口径被打破，不采用 |
| 迁移与依赖 | **不新增迁移、不新增表、不新增依赖** | — |

### 1.3 已确认点

2026-12-24 用户确认（均采用推荐方案）：

- **C1 补题入口**：只放在进行中练习的作答页；组卷预览页缺口区只提示“创建后可在作答页一键补题”，保留“前往智能出题”，不做预览页“创建并补题”双入口。
- **C2 补题规则**：自动补满当前剩余题量缺口（`shortfall = target_count - 当前题条数`，1—29 题）；目标考点按首次组卷报告的配额缺口降序轮转分配槽位；五种客观题型按固定顺序轮流；难度取报告“目标−实际”缺口最大的层次（并列按基础→提高→综合，未强制时 `basic`）；认知层次按考点第一个允许层。
- **C3 手动调整限制**：只能从当前分配考点（含前驱补强考点）内加题；卷内至少保留 1 题（仅剩 1 题禁用“移除”）；达到目标题量后禁用“添加”；课程/范围/策略/总题量任一变化回到自动预览；另提供“恢复自动组卷”按钮。

详细交互与接口见第 4、6 节。

## 2. 总体结构与分层

| 层 | 新增/修改 | 职责 |
|---|---|---|
| 领域层 | 新增 `backend/app/domain/paper_supplement.py`；修改 `app/domain/paper.py` | 补题计划纯函数：缺口计算、考点槽位分配、题型轮转、难度选择；导出 `resolve_allocated_kp_ids`（供候选查询复用分配考点）与 `is_duplicate_candidate`（候选列表排除卷内重复题）；不访问数据库、不依赖框架。 |
| 应用层 | 新增 `workbook_supplement_service.py`、端口与视图加入 `workbook_ports.py`；修改 `workbook_service.py`、`workbook_ports.py` | 预览选择校验用例 `preview_selection`、候选题目页用例 `list_candidates`、补题用例 `supplement`（请求哈希、幂等键、模型/并发配置注入）；`WorkbookService` 保持现有预览/确认不回归。 |
| 基础设施层 | 修改 `workbook_store.py`、`generation_store.py`、`exercise_store.py` | 选择预览与候选分页查询；补题任务创建与幂等落库；生成任务 Worker 侧补题收尾/取消/过期/落题校验；提交与放弃的活动补题守卫；练习详情 `workbook` 信息（目标、缺口、活动/最近补题）。 |
| 接口层 | 修改 `workbooks.py`、`workbook_schemas.py`、`exercises.py`、`exercise_schemas.py`、`errors.py`、`dependencies.py` | 预览请求扩展 `question_ids`；`POST /exercises/candidates`；`POST /exercises/{id}/supplement`；练习详情响应增加 `workbook` 块；新错误码映射；补题服务依赖装配。 |
| 前端 | 修改 `api/workbooks.ts`、`api/generation.ts`、`stores/exercise.ts`、`views/WorkbookView.vue`、`views/ExerciseView.vue`、`styles/base.css`；新增/扩展对应单测与 E2E | 预览手动增删与调序、候选面板与筛选分页、恢复自动组卷；作答页缺口提示、一键补题、进度轮询、取消补题、补题后增量合并题条；1366/375/320 无横向溢出。 |

不新增后端第三方依赖与前端依赖；不新增环境变量（复用 `LLM_MODEL`、任务并发与现有模型设置）。

## 3. 手动调整规则与接口

### 3.1 预览扩展：按所选题目预览

`POST /api/v1/exercises/preview` 请求体新增可选字段：

```json
{
  "subject_id": "uuid",
  "strategy": "mastery_driven",
  "total_count": 15,
  "chapter_ids": ["uuid"],
  "knowledge_point_ids": [],
  "question_ids": ["uuid", "uuid"]
}
```

- 不传或 `null`：维持现有自动选题预览（`build_paper`），行为不变。
- 传入列表：按提交顺序做**选择校验预览**（只读）
  - 请求结构校验：列表长度 `1..30`（`min_length=1`、`max_length=30`），否则 `422 VALIDATION_ERROR`；空列表同。
  - 服务端在只读事务内加载同自动预览的 `load_paper_data`，调用现有 `evaluate_selection`（`selected_question_ids` 按提交顺序）：
    - 超过 `total_count`、重复题、卷内重复/高度相似 → `422 PAPER_SELECTION_INVALID`（沿用现有中文文案）；
    - 题目不属于当前用户候选池、已删除/停用/废弃、跨课程、主考点不在当前分配考点 → `409 PAPER_QUESTION_UNAVAILABLE`，`details.question_ids` 列出问题题；
    - 忽略“近 30 天已答”排除（与确认接口一致；该排除只影响自动选题与候选统计）。
  - 预览条目按提交顺序生成 `seq = 1..n`，字段与自动预览条目一致（含题干、选项、难度、Bloom、主考点、来源，不含答案解析）。
  - 返回结构与自动预览相同：`subject`、`strategy`、`total_count`、`scope`、`items`、`report`；`report` 由 `evaluate_selection` 基于当前数据重算（分配与配额/难度目标不变，`actual`/`actual_count`/`shortfall`/`uncovered_kps`/`difficulty.actual`/`dedup_skipped`/`warnings` 反映所选题目）。
  - 不要求幂等键、不写库、不调用模型。

### 3.2 候选题列表（手动添加面板）

```http
POST /api/v1/exercises/candidates
Content-Type: application/json

{
  "subject_id": "uuid",
  "strategy": "mastery_driven",
  "total_count": 15,
  "chapter_ids": ["uuid"],
  "knowledge_point_ids": [],
  "question_ids": ["uuid"],
  "knowledge_point_id": "uuid",
  "difficulty": "basic",
  "type": "single_choice",
  "keyword": "循环",
  "page": 1,
  "size": 20
}
```

- 需要登录；只读；不要求幂等键；不调用模型。
- 约束字段（除 `question_ids`）与预览一致，范围解析与分配考点计算沿用同一套规则（`mastery_driven` 含前驱补强并入的考点）；`question_ids` 可选，默认 `[]`，长度 `≤ 30`，表示当前卷内已选题目，用于排除与卷内重复的候选。
- 返回题目集：
  - 当前用户可见候选池（共享 `active + public` 与本本人 `auto_passed + private` 的五种客观题，且主考点、章节、课程启用）；
  - 主考点属于当前分配考点（按 `resolve_allocated_kp_ids` 计算；`random` 与 `difficulty_gradient` 为范围内启用考点，`mastery_driven` 额外并入前驱补强考点）；
  - 排除近 30 天（`answer_records.created_at`）已答题目（口径同自动预览候选统计）；
  - 排除 `question_ids` 中已选题目，以及与已选题目“卷内重复”的候选（ID、`normalized_stem_hash` 相同，或双方向量余弦 `≥ 0.85`）；
  - 可选筛选：`knowledge_point_id`（主考点等于该 ID；不在分配考点时自然返回空集）、`difficulty`（三枚举）、`type`（仅五种客观题，其他值 `422 VALIDATION_ERROR`）、`keyword`（去首尾空白后按题干不区分大小写子串匹配，最长 100 字符）、时间段无。
  - 排序（确定性）：分配考点规范顺序 → 难度升序（基础→提高→综合）→ Bloom 升序（记忆→理解→应用→分析）→ `quality_score` 降序且空值靠后 → `created_at` 降序 → `question_id` 升序。
  - 分页：`page ≥ 1` 默认 1，`size` 1—50 默认 20；越界/非法由请求校验返回 `422 VALIDATION_ERROR`；页码超过总页数返回空 `items` 与真实 `total`。
- 成功返回 `200`：

```json
{
  "total": 37,
  "page": 1,
  "size": 20,
  "items": [
    {
      "question_id": "uuid",
      "type": "single_choice",
      "stem": "题干文本",
      "options": [{ "key": "A", "text": "选项文本" }],
      "difficulty": "basic",
      "bloom_level": "understand",
      "knowledge_point_id": "uuid",
      "knowledge_point_code": "loop.for",
      "knowledge_point_name": "for 循环",
      "source": "shared"
    }
  ]
}
```

- 查看候选列表不写库、不暴露答案与解析；错误码 `404 SUBJECT_NOT_FOUND`、`422 PAPER_SCOPE_INVALID`、`422 VALIDATION_ERROR` 与预览一致。

### 3.3 失败与状态约定

| HTTP | code | 场景 |
|---|---|---|
| 404 | `SUBJECT_NOT_FOUND` | 课程不存在或停用（预览与候选） |
| 409 | `PAPER_QUESTION_UNAVAILABLE` | 选择预览中有题目不可用或超出分配考点 |
| 422 | `PAPER_SELECTION_INVALID` | 选择预览重复、高度相似或超过目标题量 |
| 422 | `PAPER_SCOPE_INVALID` | 范围 ID 不存在、停用、跨课程或解析后为空 |
| 422 | `VALIDATION_ERROR` | 请求结构、题型/难度枚举、分页、关键词长度非法，或 `question_ids` 为空/超过 30 项 |

无新增错误码。

## 4. 缺口一键补题

### 4.1 缺口口径

对 `source='workbook'` 的练习：

- `target_count` ＝ `params_snapshot.constraints.total_count`（首次组卷的目标题量，5—30）；
- 当前题条数 `item_count` ＝ `exercise_items` 行数；
- 剩余题量缺口 `shortfall = max(0, target_count - item_count)`。
- 补题入口仅在 `status='ongoing'` 且 `shortfall > 0` 时可用；`source != 'workbook'`、`status != 'ongoing'` 返回 `409 SUPPLEMENT_UNAVAILABLE`；`shortfall == 0` 返回 `409 SUPPLEMENT_NOT_NEEDED`。
- 仅覆盖“题量缺口”。考点覆盖缺口（`uncovered_kps`）与难度偏差（`difficulty.satisfied=false`）仍通过报告提示与“调整条件重新组卷 / 前往智能出题”处理，不在此按钮范围内。

### 4.2 补题计划规则（领域纯函数）

输入（来自练习参数快照与当前题条数）：

- `target_count`、`actual_count`（当前题条数）；
- `kp_allocations`：报告中的分配考点列表（含 `knowledge_point_id`、`kp_code`、`kp_name`、`gap`、顺序）；
- 报告 `difficulty`：`enforced`、`target`、`actual`（可空）。

输出 `SupplementPlan`：

1. `requested_count = target_count - actual_count`；`<= 0` 时抛 `SupplementNotNeeded`（`code='SUPPLEMENT_NOT_NEEDED'`）。
2. **考点槽位**：
   - 取 `gap > 0` 的考点，按 `gap` 降序、同缺口按报告原顺序（规范顺序）排列，得到 `g_1..g_m`；
   - 按轮转分配：第 1 轮依次给每个考点 1 个槽位（不超过其 `gap`），第 2 轮再各加 1 个，直到分配满 `requested_count` 个槽位或所有考点达到各自 `gap`；
   - 若填满 gap 后仍不足 `requested_count`（例如快照缺字段的异常数据），剩余槽位按报告原顺序在所有分配考点间轮转补足；
   - 无任何分配考点时抛 `SupplementUnavailable`（`code='SUPPLEMENT_UNAVAILABLE'`）。
   - `knowledge_point_ids` ＝ 按槽位顺序排列的考点 ID 列表（**允许重复**，每个元素对应一道补题的目标考点，长度 ＝ `requested_count`）；`knowledge_point_counts` 为按首次出现顺序汇总的 `(kp_id, kp_code, kp_name, count)`。
3. **题型轮转**：五种客观题按固定顺序 `single_choice → multiple_choice → judge → fill_blank → code_fill` 循环分配，`question_counts` 仅保留数量 `> 0` 的题型，键和计数之和 ＝ `requested_count`（如补 4 题：单选 1、多选 1、判断 1、填空 1）；`question_type_sequence` 为按槽位顺序排列的题型列表，随任务参数下发以保持槽位与题型一一对应。
4. **难度**：`difficulty.enforced=true` 且存在 `target`/`actual` 时，取 `deficit[d] = max(0, target[d] - actual[d])` 最大的难度，并列按基础→提高→综合；否则取 `basic`。
5. **认知层次**：任务参数 `bloom_levels` 固定为 `["remember","understand","apply","analyze"]`；Worker 对每个目标考点取“在此列表中第一个属于该考点允许层次的层”（与现有 `_build_targets` 逻辑一致），不另写规则。
6. 同一练习按当前剩余缺口多次补题时，仍按首次报告 `kp_allocations` 的缺口排序分配前 `requested_count` 个槽位（不重新计算各考点已补题数）；实现简单、可预期，已在第 10 节风险登记。

### 4.3 补题接口

```http
POST /api/v1/exercises/{exercise_id}/supplement
Idempotency-Key: 16 到 64 位字母数字下划线连字符
```

- 无请求体；需要登录且为练习所有者。
- 成功 `202 Accepted`：

```json
{
  "task_id": "uuid",
  "exercise_id": "uuid",
  "requested_count": 4,
  "status": "pending",
  "queued": false,
  "queue_position": null,
  "knowledge_points": [
    {
      "knowledge_point_id": "uuid",
      "kp_code": "loop.for",
      "kp_name": "for 循环",
      "count": 2
    }
  ],
  "difficulty": "basic",
  "question_counts": { "single_choice": 1, "multiple_choice": 1, "judge": 1, "fill_blank": 1 }
}
```

- 任务进度读取复用现有 `GET /api/v1/generation-tasks/{task_id}`（含 `status`、`progress.target/succeeded/failed`、`error_code/error_message`）与 `GET /api/v1/generation-tasks/{task_id}/stream`（SSE）；前端本模块采用 1.5 秒轮询任务接口，兼容现有“轮询兜底”约定，不新增事件协议。
- 取消补题复用 `DELETE /api/v1/generation-tasks/{task_id}`：补题任务不可取消时沿用既有规则；取消补题**不放弃练习**（见 4.6）。

### 4.4 错误码

| HTTP | code | 场景 |
|---|---|---|
| 400 | `IDEMPOTENCY_KEY_REQUIRED` / `IDEMPOTENCY_KEY_INVALID` | 缺少或非法幂等键（与既有接口同规则） |
| 404 | `EXERCISE_NOT_FOUND` | 练习不存在或不属于当前用户 |
| 409 | `IDEMPOTENCY_KEY_CONFLICT` | 同一幂等键用于不同练习（请求哈希不同） |
| 409 | `SUPPLEMENT_UNAVAILABLE` | 非 `workbook` 来源、非 `ongoing` 状态或参数快照缺少有效组卷报告/分配考点 |
| 409 | `SUPPLEMENT_NOT_NEEDED` | 当前练习已无题量缺口 |
| 409 | `SUPPLEMENT_IN_PROGRESS` | 当前练习已有进行中的补题任务 |
| 409 | `GENERATION_ACTIVE_SCOPE_EXISTS` | 该用户已有其他进行中的生成/变式/补题任务 |
| 409 | `EXERCISE_STATE_INVALID` | 补题进行中尝试提交整卷或放弃练习 |

新增错误码：`SUPPLEMENT_UNAVAILABLE`、`SUPPLEMENT_NOT_NEEDED`、`SUPPLEMENT_IN_PROGRESS`、`SUPPLEMENT_EXERCISE_CLOSED`（后者仅写任务 `error_code`，不作为 HTTP 响应）。

### 4.5 幂等、锁与并发

- 幂等操作名 `exercise.supplement`，有效期 24 小时；请求哈希仅由 `{"exercise_id": "<uuid>"}` 规范化 JSON 的 SHA-256 得到（接口无请求体，同键同练习恒等；同键换练习哈希不同即 `IDEMPOTENCY_KEY_CONFLICT`）。重复提交重放首次受理响应快照，不重复创建任务、不重复计费。
- 创建事务（`SqlAlchemyWorkbookStore.create_supplement`，单事务）顺序：
  1. 取用户级咨询锁 `pg_advisory_xact_lock(sha256(f"{user_id}:generation-task-create"))`——与 `create_task` / 变式 / 推荐任务创建共用同一把锁，避免并发绕过任务组唯一限制；
  2. 锁查询幂等记录 `(user_id, 'exercise.supplement', key)`（`FOR UPDATE`）；未过期且哈希相同 → 返回快照；哈希不同 → `IdempotencyKeyConflict`；
  3. `FOR UPDATE` 锁练习行（id + user_id），不存在 → `ExerciseNotFound`；校验来源/状态；
  4. 查询该练习活动补题任务（`generation_tasks` 中 `task_group='generation'`、status `pending/running`、`params.supplement_exercise_id = 练习 ID`）→ `SupplementInProgress`；再查该用户其他活动 `generation` 组任务 → `GenerationActiveScopeExists`（复用既有异常）；该查询使用普通读、不对任务行加锁，用户级咨询锁已串行化创建流程，避免与 Worker“任务行 → 练习行”的加锁顺序交叉；
  5. 读取当前题条数，解析参数快照报告，调用领域 `build_supplement_plan`；`SUPPLEMENT_NOT_NEEDED` / `SUPPLEMENT_UNAVAILABLE` 在此抛出；
  6. 校验计划涉及的去重后目标考点在课程内仍启用且属于该课程；否则 `SupplementUnavailable`；
  7. 写入 `generation_tasks` 一条（参数见 4.6），`INSERT` 幂等记录（操作名、资源类型 `generation_task`、资源 ID＝任务 ID、响应快照、24 小时过期；过期记录按既有模式重建覆盖），写入审计 `audit_logs`（`action='workbook_supplement_created'`，目标 `generation_task`）；
  8. 计算 `queued/queue_position`（与生成任务同一口径：运行中生成任务数 ≥ `llm_global_task_concurrency` 时排队，位置按 `(created_at, id)` 计数）。
- 唯一索引 `uq_generation_tasks_active_user_group` 继续兜底同一用户同组只允许一个活动任务。
- 与提交/放弃的互斥：提交/放弃事务先 `FOR UPDATE` 锁练习行；补题 Worker 落题前先锁任务行再 `FOR UPDATE` 锁练习行。两者锁顺序不交叉（提交不锁任务行，仅做普通读），不会死锁：
  - 提交/放弃前发现活动补题任务 → `409 EXERCISE_STATE_INVALID`（提示先等待或取消补题）；
  - Worker 落题时发现练习已非 `ongoing`（极端竞态）→ 抛 `SupplementExerciseClosed`，任务以既有中断收尾逻辑结束，不再追加题条，练习保持已提交/已放弃状态。

### 4.6 任务参数与收尾规则

`generation_tasks` 行：

- `task_type='generate'`、`task_group='generation'`、`status='pending'`、`idempotency_key=幂等键`、`model=设置中的生成模型`（Worker 运行时按 `resolve_generation_llm` 解析实际模型并回写，与现有任务一致）；
- `params`：

```json
{
  "subject_id": "uuid",
  "knowledge_point_ids": ["uuid", "uuid", "uuid", "uuid"],
  "primary_knowledge_point_id": "uuid",
  "question_counts": { "single_choice": 1, "multiple_choice": 1, "judge": 1, "fill_blank": 1 },
  "difficulty": "basic",
  "difficulty_mode": "fixed",
  "bloom_levels": ["remember", "understand", "apply", "analyze"],
  "question_type_sequence": ["single_choice", "multiple_choice", "judge", "fill_blank"],
  "exercise_id": "现有练习 ID",
  "supplement_exercise_id": "现有练习 ID"
}
```

- `progress` 初始 `{"stage":"retrieving","target":requested_count,"succeeded":0,"failed":0,"details":[]}`。
- `supplement_exercise_id` 是补题标记；其余键与普通生成任务同构（`_build_targets` 直接可用）；`question_type_sequence` 仅补题任务携带，Worker 校验其与 `question_counts` 一致后按槽位顺序展开题型，普通任务不携带时维持原分组展开逻辑。

`generation_store.py` 中按“是否存在 `supplement_exercise_id`”区分补题任务，改动点：

| 位置 | 普通任务（不变） | 补题任务 |
|---|---|---|
| `load_scope` | 唯一考点按 UUID 排序 | 保留任务 `knowledge_point_ids` 的**给定顺序与重复**（供 `_build_targets` 以 `offset % len` 精确映射每个槽位到目标考点）；校验去重后每个考点存在且属于课程；普通任务的参数已是排序去重列表，行为等价 |
| `persist_accepted_question` | 练习 `preparing` 时置 `ongoing`，追加 `seq=max+1` | 锁练习后若 `status != 'ongoing'` 抛 `SupplementExerciseClosed`；追加 `seq=max+1`；不改练习状态；生成题照常为 `auto_passed + private` 并进入待公共化队列 |
| `finalize_task` | 写任务终态，覆盖练习 `status` 与 `total_count=succeeded` | 写任务终态；不改练习状态；`total_count = 当前题条数`；在 `params_snapshot.supplements` 追加一条记录（新字典整体赋值以触发 JSONB 更新） |
| `cancel_task` | 练习置 `abandoned` | 只将任务置 `cancelled`；不改练习状态；`total_count = 当前题条数`；追加一条 `status='cancelled'` 的补题记录 |
| `expire_stale_tasks` | 按成功数把练习置 `ongoing/abandoned` 并写 `total_count` | 不改练习状态；`total_count = 当前题条数`；追加一条 `partially_succeeded/failed` 补题记录 |
| `_finish_interrupted_task`（Worker） | 既有 | 调用 `finalize_task`，因此自动获得补题收尾规则；`SupplementExerciseClosed` 以 `error_code='SUPPLEMENT_EXERCISE_CLOSED'`、`error_message='练习已结束，补题已停止'` 中断收尾 |

`params_snapshot.supplements` 记录格式：

```json
{
  "task_id": "uuid",
  "requested": 4,
  "succeeded": 3,
  "failed": 1,
  "status": "partially_succeeded",
  "error_message": "成功 3/4 题，其余题目未通过质量校验",
  "finished_at": "2026-12-24T10:00:00+00:00"
}
```

（`error_message` 可为 `null`；状态取值 `succeeded / partially_succeeded / failed / cancelled`。）

- Worker 的 `set_runtime_model`、用量记录、质量闸门、去重、超时与心跳全部沿用，无新增分支。

### 4.7 练习详情 `workbook` 块

`GET /api/v1/exercises/{exercise_id}` 响应增加可选字段（非 `workbook` 来源为 `null`）：

```json
"workbook": {
  "target_count": 15,
  "shortfall": 2,
  "active_supplement": {
    "task_id": "uuid",
    "status": "running",
    "requested": 4,
    "succeeded": 1,
    "failed": 0,
    "error_code": null,
    "error_message": null
  },
  "last_supplement": {
    "task_id": "uuid",
    "status": "partially_succeeded",
    "requested": 4,
    "succeeded": 3,
    "failed": 1,
    "error_code": null,
    "error_message": "成功 3/4 题，其余题目未通过质量校验"
  }
}
```

- `target_count` 取参数快照 `constraints.total_count`（5—30；缺失或非法时回退当前题条数仅用于详情展示；补题创建时缺失或非法直接 `409 SUPPLEMENT_UNAVAILABLE`）；`shortfall = max(0, target_count - item_count)`。
- `active_supplement`：该练习当前 `pending/running` 的补题任务（实时从 `generation_tasks` 读取 `progress.target/succeeded/failed` 与错误信息）；无则 `null`。
- `last_supplement`：`params_snapshot.supplements` 最后一条；无则 `null`。
- 提交后的练习仍返回 `workbook` 块（`active_supplement` 为 `null`），由前端只在 `ongoing` 时展示补题区。
- 详情查询仍为只读、固定查询次数（增加一次活动补题任务查询，按 `user_id + task_group` 索引过滤后在内存匹配）。

## 5. 数据落库汇总

- 不新增表、不新增迁移。
- `generation_tasks`：补题任务行（复用既有列与约束）。
- `idempotency_records`：`operation='exercise.supplement'`、`resource_type='generation_task'`、`resource_id=task_id`、`request_hash=sha256({"exercise_id":...})`、响应快照 24 小时。
- `audit_logs`：`action='workbook_supplement_created'`，`target_type='generation_task'`。
- `exercises`：`updated_at`、`total_count` 随补题收尾更新；`params_snapshot.supplements` 追加记录；`status` 不会被补题任务改变。
- `exercise_items`：补题成功逐题追加，`seq` 从现有最大值 +1 连续递增；`snapshot` 与生成题快照同构（含 `quality_score`、`quality_detail`、`source_model`、`disclaimer`）。
- `questions` / `question_knowledge_points`：由既有 `persist_accepted_question` 写入 `auto_passed + private`，进入待公共化审核队列。
- 补题不写掌握度、归因、错题、复习与推荐数据。

## 6. 前端设计

### 6.1 手动组卷（`WorkbookView.vue`）

- 预览结果区新增操作层：
  - 题目列表每题头部右侧操作按钮：`上移`、`下移`、`移除`（`aria-label` 分别为 `上移第 {seq} 题`、`下移第 {seq} 题`、`移除第 {seq} 题`）；第一题禁用上移、最后一题禁用下移、仅剩 1 题禁用移除；更新中禁用全部操作。
  - 题目列表下方操作条：`添加题目`（打开/收起候选面板）、`恢复自动组卷`（仅 `manuallyAdjusted=true` 时显示）。
  - 实时重算：任一操作将完整 `question_ids` 顺序提交 `previewWorkbook({...lastRequest, question_ids})`；请求期间保留当前列表并在列表上方显示 `role=status` “正在更新组卷预览…”，同时禁用操作与确认按钮；成功替换预览与报告（并保持 `lastRequest` 不变）；失败以 `role=alert` 显示 `ApiError.message` 并保持原预览与顺序。确认按钮使用当前 `preview.items` 顺序，幂等逻辑不变。
- 候选题目面板（`aria-label="添加题目"`，位于预览题目区上方或下方内联展开）：
  - 筛选表单：主考点下拉（选项取自 `preview.report.kp_allocations` 的 `kp_name（kp_code）`，含“全部考点”）、难度下拉（全部/基础/提高/综合）、题型下拉（全部/五种客观题）、关键词输入（`maxlength=100`）；`查询` 按钮提交筛选并回到第 1 页。
  - 候选列表：显示题干摘要、题型/难度/Bloom/来源标签、主考点名称与 `添加` 按钮；`添加` 将题目追加到当前顺序末尾并触发选择预览，成功后刷新候选列表（使用新的已选 `question_ids`、第 1 页）；已到目标题量时禁用所有 `添加` 按钮并提示“已达目标题量 {total_count} 题，如需添加请先移除题目或调整总题量后重新预览”。
  - 分页：`上一页`、`下一页` 与“第 {page}/{pages} 页，共 {total} 题”；无候选显示“当前条件下没有可添加的题目”。
  - 加载/错误：加载中 `role=status` “正在加载候选题目…”，失败 `role=alert` 与“重试”按钮。
  - 筛选或分页请求使用递增序号防串包（只采纳最后一次请求结果）。
- 报告与缺口区沿用自动组卷渲染；仅补一句提示：`shortfall > 0` 时在“前往智能出题”旁说明“创建练习后可在作答页一键补题补齐题量缺口”。
- 条件变化 watch 仍清空预览、手动标记、候选面板与幂等键；`恢复自动组卷` 重新调用不带 `question_ids` 的预览。

### 6.2 作答页缺口与补题（`ExerciseView.vue` + `stores/exercise.ts`）

- `api/generation.ts` 的 `ExerciseDetail` 增加可选 `workbook`（与 4.7 响应一致的类型）；`api/workbooks.ts` 增加 `listWorkbookCandidates`、`createWorkbookSupplement` 及类型。
- Store 新增能力：
  - `mergeDetail(detail)`：用最新详情更新 `detail`，保留已有题目的作答/标记/用时/当前题序，为新增题条补默认空答与时长，并按新题序合并；补题追加不重置当前作答位置与未保存草稿；
  - `startSupplement()`：生成/复用幂等键（同一练习在失败重试时沿用，成功受理后清空），调用 `createWorkbookSupplement`，记录 `activeTaskId` 并开始轮询；失败设置 `supplementError`（`ApiError.message`）并保留幂等键供重试（`SUPPLEMENT_NOT_NEEDED`、`SUPPLEMENT_UNAVAILABLE` 等确定失败时清空键以重新计算）；
  - `pollSupplement()`：每 1.5 秒 `GET /generation-tasks/{task_id}`；`progress.succeeded` 变化或任务进入终态时调用 `GET /exercises/{id}` 并 `mergeDetail`；任务终态后停止轮询并按结果设置 `supplementNotice`（全部成功/部分成功/失败文案）；轮询失败保留提示并允许“刷新”；
  - `cancelSupplement()`：调用 `DELETE /generation-tasks/{task_id}`，成功后停止轮询并刷新详情；
  - `load(id)` 时若 `workbook.active_supplement` 非空，自动恢复轮询（刷新页面或重新进入可接着看进度）；
  - 组件卸载时清理轮询定时器。
- 作答页模板：
  - 当 `store.detail.source === 'workbook'` 且 `status === 'ongoing'` 且存在 `workbook` 信息时，在题目导航上方显示 `section` `.workbook-gap-banner`（`aria-labelledby` 标题“题量缺口与补题”）：
    - 缺口文案：`shortfall > 0` 时“当前练习册目标 {target_count} 题，已有 {item_count} 题，还差 {shortfall} 题。补题将调用模型生成并追加到本卷末尾，生成题仅本人可作答。”
    - 无活动补题且有缺口：主按钮“一键补题（补 {shortfall} 题）”，提交中显示“正在启动补题…”，禁用条件同提交状态；点击前不弹确认（幂等且可取消），或使用 `window.confirm` 说明调用模型生成？——采用直接请求并在按钮旁展示固定说明，不弹窗，减少阻断（与自动组卷确认创建一致）。
    - 有活动补题：显示 `role=status` “正在补题：已生成 {succeeded}/{requested} 题…”与次要按钮“取消补题”（取消中显示“正在取消…”并禁用）；隐藏一键补题按钮。
    - `last_supplement` 状态为 `partially_succeeded / failed / cancelled` 且当前无活动补题时，显示提示（部分成功/失败含 `error_message`；取消显示“上次补题已取消，已生成的题目保留”）。
    - `supplementError` 以 `role=alert` 展示；提供“刷新练习”按钮在轮询异常时重新拉取详情。
  - 存在活动补题时：`提交整卷` 与 `放弃练习` 按钮禁用，并提示“补题进行中，完成或取消补题后可提交 / 放弃”；服务端仍以 `409 EXERCISE_STATE_INVALID` 兜底。
  - 补题成功追加题条后：题目导航与题量显示自动包含新题（`store.items` 来自合并后的详情），用户可继续作答；不自动跳题。
  - 非 `workbook` 来源练习页面无任何变化。
- 样式：`base.css` 新增 `.workbook-gap-banner`、`.workbook-item__actions`、`.workbook-candidate-*` 等少量类，复用现有令牌与卡片；窄屏（375/320）按钮换行、长题干 `overflow-wrap: anywhere`，三档视口无横向溢出；筛选项在窄屏单列堆叠。

## 7. 权限、安全与性能

- 预览选择、候选列表、补题接口均要求登录；课程/考点/题目按当前用户与可见域过滤（共享 `active + public` 与本人 `auto_passed + private`），不接受客户端传入 owner / 其他用户参数。
- 补题只允许操作本人 `workbook` 练习；他⼈练习返回 `404 EXERCISE_NOT_FOUND`（不暴露存在性）。
- 候选列表与手动预览不返回答案、解析、提示；补题生成题在作答前不返回答案（沿用快照机制）。
- 所有查询次数固定：预览选择与候选列表各在单只读事务内固定查询次数，候选筛选/分页在 Python 内完成（单课程数百题规模）；补题创建固定查询次数；作答页轮询仅查任务与练习详情。
- 模型调用受现有平台默认模型保护、自定义模型与用量记录约束；补题任务与普通生成任务同组排队与并发限制。
- 日志只记录任务 ID、题量、状态与耗时，不记录题干/答案/密钥。

## 8. 非目标

- 预览页直接“创建并补题”的双入口、预览页已建练习的恢复编辑（练习创建后题序不可再改，仅可补题）。
- 允许跨出当前分配考点手动加题、手动修改单个题目的考点/难度/Bloom/内容、清空空卷再补题的中间态。
- 一键补题针对考点覆盖缺口（`shortfall=0` 且存在 `uncovered_kps`）或难度偏差；补题后自动重新计算卷内配比并重选题目。
- 补题结果人工审核前自动公开；补题失败自动重试（失败后重新点击按钮即可，沿用新幂等键）。
- 简答题生成/组卷；预置卷缺口补题（预置卷维持“混合追加薄弱题”既有能力）；导出双卷联动补题。
- 数据库迁移、新表、新事件协议、SSE 扩字；配置中心可调补题题型/难度策略。
- AI 学习助手新增补题工具。

## 9. 测试与验收

### 9.1 领域单元测试（纯字面值）

- `build_supplement_plan`：
  - 正常缺口（`target=15, actual=11 → 4`）考点槽位按 gap 降序轮转；多考点不等缺口（如缺口 5/3/2 补 4 → 5 缺口考点 2、3 缺口考点 1、2 缺口考点 1）；部分考点 gap 小于轮转份额；
  - `gap` 全 0 或缺字段回退轮转补足；无分配考点抛 `SupplementUnavailable`；无缺口抛 `SupplementNotNeeded`；
  - 题型轮转 1—29 题的计数与顺序（仅保留 >0，和＝题量）；
  - 难度选择：各难度缺口比较、并列取基础→提高→综合、`enforced=false`/缺目标取 `basic`；
  - 重复调用（基于同一报告快照、剩余缺口递减）得到按排序前缀的槽位；
- `resolve_allocated_kp_ids`：三策略与前驱补强并入、顺序稳定；`is_duplicate_candidate`：ID、哈希、余弦 `0.85` 边界。

### 9.2 后端集成测试（真实测试库）

- 手动预览（`test_workbook_api.py` 扩展或新 `test_workbook_manual_api.py`）：
  - 传入 `question_ids` 打乱顺序 → `seq` 按提交顺序、报告按所选重算；移除题目 → `actual_count` 与 `shortfall`、缺口警告变化；传入全部 ≤ `total_count` 正常；
  - 空列表/超过 30 项 → `422 VALIDATION_ERROR`；超过 `total_count`、重复、哈希重复、余弦相似（构造向量 `≥0.85`）→ `422 PAPER_SELECTION_INVALID`；
  - 他人私有题、停用/删除/废弃题、跨课程题、主考点不在分配考点 → `409 PAPER_QUESTION_UNAVAILABLE` 并列出题目 ID；近 30 天已答题仍可被选择预览与确认；
  - 只读：表计数与无幂等要求；
- 候选列表：
  - 仅分配考点（掌握度策略含前驱补强考点）、排除已选与卷内重复、排除近 30 天已答、共享与本人私有可见域（他人私有不可见）、五种题型中简答题不出现；
  - 四种筛选与关键词大小写不敏感、分页边界（超过总页数空列表 + 真实 total）、排序确定性、非法枚举/分页/关键词长度 → `422 VALIDATION_ERROR`；课程停用 404、范围非法 422；
- 补题创建：
  - 越权/不存在 404；非 workbook / 非 ongoing → `409 SUPPLEMENT_UNAVAILABLE`；无缺口 → `409 SUPPLEMENT_NOT_NEEDED`；参数快照缺报告 → `409 SUPPLEMENT_UNAVAILABLE`；
  - 幂等：缺省/非法键 400；重复提交同键返回首次响应且只创建一条任务；同键换练习冲突 409；过期键重建；
  - 活动补题同练习再次请求 → `409 SUPPLEMENT_IN_PROGRESS`；有活动生成/变式任务 → `409 GENERATION_ACTIVE_SCOPE_EXISTS`；并发同键只创建一条任务；不同键并发仅一个成功；
  - 任务行字段：`task_type=generate`、`task_group=generation`、`params.exercise_id` 与 `supplement_exercise_id` 指向现有练习、`knowledge_point_ids` 按槽位重复、`question_counts` 和＝缺口、`bloom_levels` 四层、`difficulty` 依规则、审计与幂等记录、队列状态；目标考点创建前停用 → `409 SUPPLEMENT_UNAVAILABLE`；不新增练习、不写掌握度；
- Worker 补题链路（`test_generation_worker.py` 扩展，使用确定性假模型）：
  - 执行成功补题任务：新题追加到原练习尾部 `seq` 连续、原题条与草稿不变、练习保持 `ongoing`、`total_count` 更新为总题条数、`params_snapshot.supplements` 追加记录、生成题 `auto_passed + private` 且进入待公共化队列、每个目标考点与槽位一致（按 `knowledge_point_ids` 重复槽位映射）；
  - 部分成功/全部失败：`status=partially_succeeded/failed`、成功题仍追加、练习不放弃、记录含错误文案；`progress` 中的 `succeeded/failed` 一致；
  - 练习在补题启动后被提交/放弃（含 Worker 落题竞态模拟：先提交再落题）→ 任务中断为 `failed`/`partially_succeeded` 且 `error_code='SUPPLEMENT_EXERCISE_CLOSED'`，练习保持已提交、不追加题；
  - 取消补题：任务 `cancelled`、练习保持 `ongoing`、追加记录 `cancelled`、不放弃练习；
  - 过期扫描（`expire_stale_tasks`）：补题任务过期不改练习状态、只更新题数与记录；普通生成任务过期行为不回归；
  - 普通生成/变式任务 `finalize_task` 仍按原逻辑覆盖新练习状态与 `total_count`；
  - 自定义生成模型（`model_settings`）对补题任务生效：`model_source='custom'`、任务 `model` 回写、用量记录一致；
  - `load_scope` 顺序与重复：普通任务排序不变、补题任务重复槽位按给定顺序映射；
- 提交/放弃互斥：活动补题时 `POST /submit`、`POST /abandon`、`POST /draft` 中提交与放弃返回 `409 EXERCISE_STATE_INVALID`；补题终态后恢复正常；
- 练习详情：非 workbook 的 `workbook=null`；workbook 返回目标/缺口/活动/最近补题；补题成功后 `shortfall` 减少、题条增加，历史/结果接口不回归；提交后 `active_supplement=null`；
- 迁移：本模块无迁移，迁移往返测试不受影响。

### 9.3 前端单元测试

- `api/workbooks.test.ts`：新增候选查询/补题请求封装（URL、方法、请求头与 body）。
- `WorkbookView.test.ts` 扩展：
  - 手动上移/下移/移除调用选择预览并更新顺序与报告；仅剩 1 题禁用移除；首尾禁用上移/下移；请求失败保留原预览并显示错误；
  - 打开候选面板加载第一页；筛选/分页发出正确参数；添加题目追加到末尾并刷新候选；达到目标题量禁用添加并提示；候选加载失败重试；
  - 恢复自动组卷调用不带 `question_ids` 的预览并清除手动标记；条件变化清空手动状态与面板；
  - 确认请求使用当前手动顺序；补题提示文案展示。
- `ExerciseView.test.ts` / `exercise store` 测试扩展：
  - workbook 练习展示缺口与一键补题按钮，非 workbook/无缺口不展示；点击发起补题（幂等键请求头、禁用与 loading）、失败提示与重试复用幂等键；
  - 轮询活动补题：进度更新、成功后 `mergeDetail` 合并新题不丢已作答内容、终态文案、取消补题、轮询异常重试/刷新；
  - 补题进行中提交/放弃按钮禁用；`load` 时发现活动补题自动恢复轮询；卸载清理定时器。
- 路由/类型检查回归全部通过。

### 9.4 E2E（Chromium，确定性假模型）

在 `workbook.spec.ts` 扩展或用例新增：

- 准备共享题（5 题可组，目标设 5）进入 `/workbook/new`，预览后执行上移/下移/移除与候选面板添加，校验预览顺序与报告更新；确认创建进入作答页并提交，历史来源“练习册”；
- 缺口补题：准备候选不足的共享题库（例如仅 3 题），目标 5 题预览显示缺口 2 → 确认创建 → 作答页出现缺口提示与“一键补题（补 2 题）” → 点击后等待补题完成 → 题条追加至 5 题且可作答提交（假模型按考点返回合法题）；
- 补题进行中提交按钮禁用；或使用路由拦截模拟活动补题恢复轮询；
- 三档视口（1366/375/320）无横向溢出；`git diff --check` 通过。

### 9.5 全量回归

- 后端：`pytest -q --basetemp=E:/WorkBook_Agent/.local/pytest_full_tmp`（基线 626 项 + 新增）、`ruff check app tests alembic`、`mypy app`；
- 前端：`npm test -- --run`、`npm run type-check`、`npm run build`；
- E2E：`npx playwright test --trace off`（基线 16 项 + 新增）；
- 完成后写 `docs/reviews/2026-12-24-workbook-manual-supplement-review.md`，同步 `README.md` 与 `docs/开发交接文档.md`（将 5.2 的“后续单独推进”改为已实现口径并补充 5.x 节）。

## 10. 风险与已知取舍

| 编号 | 风险/取舍 | 处置 |
|---|---|---|
| S-1 | 多次补题仍按首次报告缺口排序分配槽位，不重算各考点已补题数 | 槽位总数始终等于当前剩余缺口，单次补题目标明确；在设计与交接文档中写明 |
| S-2 | 补题生成题未经人工审核即进入本卷（`auto_passed + private`），存在低质题作答风险 | 沿用统一质量闸门（Schema、去重、自检、评分卡 4.0）+ 作答页注明“生成题仅本人可作答，已进入公共化审核队列”；与既有生成链路一致 |
| S-3 | 补题期间用户无法提交/放弃（409），若模型生成较慢会影响体验 | 作答页实时显示进度并提供“取消补题”；取消后已生成题保留，可立即提交/放弃 |
| S-4 | 补题与提交/放弃存在竞态（题已落库但尚未收尾） | 落题/提交均锁练习行串行化；提交前若任务仍活动即拒绝；极端情况下 Worker 检测练习非 ongoing 立即中断，不污染已提交练习 |
| S-5 | 报告快照在补题后不重写，`difficulty`/配比等报告字段仍是首次值，仅 `shortfall` 按题条数实时计算 | 界面将“当前缺口”与“首次组卷报告”分开呈现；不伪装成重新组卷 |
| S-6 | 候选列表一次加载全部候选题在 Python 内筛选，题量极大时内存增加 | 一期单课程数百题；固定查询次数，后续题量增长时可下推 SQL 筛选，接口契约不变 |
| S-7 | 手动调整每次操作均发一次只读预览请求，网络慢时体验有延迟 | 请求期间禁用操作并显示“正在更新组卷预览…”，失败保留原预览，无数据不一致 |
| S-8 | 手动加题排除了近 30 天已答题，用户可能需要先调整条件重新预览 | 与自动选题候选排除口径一致，避免推荐已练题；已在候选面板空态说明原因 |

## 11. 文档与交付同步

- 设计确认后写实施计划 `docs/superpowers/plans/2026-12-24-workbook-manual-supplement.md`；
- 从 `master` 拉分支 `codex/workbook-manual-supplement`，先写失败测试再实现，全量回归后独立只读审查，写审查记录并 `--ff-only` 合并 `master` 推送；
- 同步 `README.md`（接口清单与功能说明）、`docs/开发交接文档.md`（5.2 范围与新增能力、验证基线与模块表）、当日 `.workbuddy/memory/` 日志；更新必要时补充 `docs/superpowers/specs/2026-12-23-workbook-assembly-design.md` 的“非目标”指向本设计。

## 12. 用户确认记录

2026-12-24 用户确认三项均按推荐方案执行（见 1.3 节）；设计已确认，待用户另行通知后再编写实施计划与编码实现：

| 编号 | 确认点 | 确认结果 |
|---|---|---|
| C1 | 一键补题入口 | 仅作答页（推荐） |
| C2 | 补题生成规则 | 自动补满剩余缺口（推荐） |
| C3 | 手动加题与调整限制 | 按推荐限制（推荐） |
