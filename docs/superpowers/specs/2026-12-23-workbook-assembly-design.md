# 自动组卷设计

日期：2026-12-23

状态：已确认（2026-12-23 用户确认：只做组卷引擎与自动组卷页；先预览再确认创建；候选不足部分成卷并给缺口提示；总题量 5–30、默认 15）

范围：交接文档 5.2 组卷策略，覆盖 FR-09-01 自动组卷、FR-09-02 约束校验与 FR-09-06 降级组卷；不含手动组卷编辑、一键补题回填、预置练习册（FR-26）与导出（FR-09-03 至 05）。

## 1. 目标

学生选择课程范围、总题量与组卷策略后，系统从两层候选题库按确定性规则自动选题，先给出只读预览（题目、配比、考点覆盖与缺口），确认后同步创建 `source=workbook` 的进行中练习并直接开始作答。整个过程只读取题库与学习数据，不调用大模型，秒开且零生成成本。

## 2. 已确认取舍

2026-12-23 与用户确认：

- 本模块范围＝组卷引擎 + 自动组卷页面。薄弱点推荐 `start` 仍维持 `202` 走生成任务，本模块不接入“题库足够时秒开 `200`”。
- 成卷方式采用**先预览再确认创建**：新增只读预览接口，学生确认后才创建练习。
- 题库候选不足时**部分成卷并给出缺口提示**，不拒绝创建（至少 1 题），练习标记 `offline_mode` 并给出缺口与“前往智能出题”入口。
- 总题量 **5–30 题，默认 15 题**，覆盖预置卷 15/20/30 题的需求。

本次设计确定的其余规则：

- 组卷创建的底层资源是练习，接口落在 `POST /api/v1/exercises/preview` 与 `POST /api/v1/exercises`；`/api/v1/workbooks` 留给 5.4 导出模块的导出记录与下载，避免同一路径承载两种语义。
- 不新增表与迁移，复用 `exercises`（`source=workbook`、`offline_mode`）、`exercise_items` 与 `idempotency_records`。
- 候选题型仅限五种客观题；简答题不进入候选池。
- 预览与确认均排除其他学生的私有题；个人候选池仅含本人 `auto_passed + private`。
- 默认难度配比 50/35/15、弱考点基础占比 +10 个百分点、单考点配额上限 40% 等常量先定义在领域层；配置中心接入后以配置值注入，不改变接口契约。
- `offline_mode` 固定表示“题库组卷、未调用生成模型”，因此本模块创建的练习恒为 `true`，界面按 FR-09-06 显示“本次为题库组卷（离线模式）”。
- 随机策略使用显式随机种子：服务端生成并写入 `params_snapshot` 以便复现，单元测试直接传入固定种子；确认接口不重新随机，预览到确认之间不因种子变化。
- 一键补题回填本卷、手动增删与调整顺序、导出、预置卷、推荐 `start` 秒开、历史“再来一组”均不在本模块范围（见第 9 节）。

## 3. 可选方案

### 3.1 成卷方式

- **先预览再确认（采用，已确认）**：`preview` 只读计算并返回题目列表、配额、配比与缺口，不写库；`confirm` 以预览返回的 `question_ids` 为准，服务端重新校验可用性后成卷。学生能看到缺口再决定是否开练，也为后续“手动调整”预留“提交选定题目列表”的契约。
- 同步直接创建：少一步交互，但学生看不到配比与缺口，确认后才发现题目不足，不采用。
- 确认时按条件重跑策略并比对哈希：题库稍有变化即失败，且无法表达后续手动调整，不采用。

### 3.2 确认提交的内容

- **提交 `question_ids` 列表（采用）**：顺序即期望题序，服务端逐题校验资格、重复与数量上限，并基于当前数据重算报告。后续手动组卷只需在此基础上允许增删改序。
- 只提交条件、服务端重跑策略：客户端无法表达调整，预览后随机策略结果也会漂移，不采用。

### 3.3 候选不足

- **部分成卷（采用，已确认）**：按约束尽量多选，至少 1 题；报告列明题量、难度、覆盖缺口与警告，页面提供“前往智能出题”入口。

### 3.4 接口落点

- **`POST /api/v1/exercises/preview` 与 `POST /api/v1/exercises`（采用）**：自动组卷的产物是练习会话，与 `/exercises` 资源一致；后续导出模块可沿用 `POST /api/v1/workbooks` 创建异步导出任务，不会冲突。
- 复用 `POST /api/v1/workbooks`：需求接口表把“组卷导出”合并列为 `/workbooks`，但该路径在概要 9.3 里承担异步导出任务；若组卷占用，导出模块必须另起路径或改变响应类型，返工面更大，不采用。该口径差异在本设计确认后同步到 README 与交接文档。

## 4. 组卷规则

实现为纯领域函数，输入不含数据库对象，便于字面值单测。

### 4.1 输入、范围与启用状态

请求约束：

- `subject_id`：必填，必须存在且启用，否则 `404 SUBJECT_NOT_FOUND`。
- `strategy`：`mastery_driven`（默认）| `difficulty_gradient` | `random`。
- `total_count`：整数 5–30，默认 15；越界由请求校验返回 `422 VALIDATION_ERROR`。
- `chapter_ids`、`knowledge_point_ids`：可选，允许只给其中一类或同时给出；重复 ID 去重；各自最多 200 项，超出由请求校验返回 `422 VALIDATION_ERROR`。

范围解析：

- 只考虑课程、章节、考点全部启用的数据。
- 两类范围 ID 都为空：范围为该课程全部启用考点。
- 否则：范围＝所列启用章节下的全部启用考点 ∪ 所列启用考点。任一 ID 不属于该课程、已停用或不存在，或解析后范围为空，返回 `422 PAPER_SCOPE_INVALID`。
- 范围的规范顺序：课程排序值 → 章节排序值、章节编码 → 考点排序值、考点编码 → 考点 ID。

### 4.2 候选池

对当前用户与指定课程，候选题需同时满足：

- `subject_id` 等于请求课程，`is_deleted = false`，题型属于五种客观题（单选、多选、判断、填空、代码填空）；
- 共享池：`status = active AND visibility = public`；个人池：`owner_id = 当前用户 AND status = auto_passed AND visibility = private`；其他学生的 `auto_passed` 题、`generating`、`suspended`、`discarded` 一律不进池；
- 具有唯一主考点，且主考点、所属章节与课程均启用；
- 题型为客观题，题干/选项/答案快照字段完整。

说明：

- 同一道题同时满足共享与个人条件时（本人已公共化的题）只按共享题计一次，来源标签为“共享题库”。
- 每题归属与范围过滤一律按**主考点**判断；多考点题只计入其主考点的配额与覆盖，但作答后仍按题目关联的全部知识点更新掌握度。
- 排除当前用户近 30 天（按 `answer_records.created_at`）已作答的题目；该排除只作用于预览的自动选题与候选池统计，确认接口不因刚刚作答而拒绝已预览的题。
- 题目反馈（FR-16）尚未实现，本模块不排除“已反馈缺陷题”；接入后在此处补一条排除条件。
- 候选池统计（报告中的 `pool`）按分配考点集合统计，排除近 30 天已答后分为 `shared` 与 `personal`，并记录 `excluded_recent`。

### 4.3 前驱补强（仅 `mastery_driven`）

- 读取每个考点（按 `answer_records.created_at` 降序、`exercise_items.seq` 降序、`answer_records.id` 降序）最近一条带归因的作答记录，不限 Bloom 层次。
- 若该记录 `conclusion = prerequisite_weak`，且 `suspect_kp_id` 指向同一课程内启用的考点，则建立“当前考点 → 前驱考点”的补强关系。
- 补强前驱考点若不在所选范围内，也并入本次分配考点集合（标记 `in_scope=false`）；若已在范围内，只提升权重。
- 每个补强前驱考点权重乘以 `1.5`，多个当前考点指向同一前驱时只乘一次。
- 不做传递闭包，只使用已保存的直接前驱归因；`0.40` 在本模块不参与任何计算。
- `difficulty_gradient` 与 `random` 不读取归因、不并入前驱考点、不提升权重。

### 4.4 考点权重与配额

对所有分配考点 `i`：

- 汇总掌握度 `overall_i`：该考点允许 Bloom 层次的掌握度算术平均，缺失层次按初始值 `0.30` 计，使用未舍入值。
- 近 30 天错误率 `wrong_ratio_i`：该考点近 30 天正式作答中错误数 ÷ 总数；无样本按 `0` 计。
- `mastery_driven` 权重：

```text
w_i = (1 - overall_i) ^ 1.5 × (1 + 0.5 × wrong_ratio_i)
```

  若该考点是前驱补强对象再乘 `1.5`。
- `difficulty_gradient` 与 `random`：所有考点权重均为 `1`（平均分配）。
- 若总权重为 0（理论上仅掌握度全为 1.0 时可能出现），改用等权。

配额（座位数）用带上限的最大余数法：

1. 单考点上限 `cap = max(floor(total_count × 0.40), ceil(total_count ÷ 分配考点数))`，保证 1–2 个考点时仍能分满。
2. `raw_i = total_count × w_i ÷ Σw`，`base_i = min(cap, floor(raw_i))`。
3. 剩余座位逐个分配给 `base_i < cap` 的考点，按 `raw_i - floor(raw_i)` 从大到小；余数相同按考点规范顺序靠前者优先，直到分满 `total_count`。
4. 配额为 0 的考点仍出现在报告中（配额 0、实际以溢出补题计）。

### 4.5 难度配额与层次偏好

- `mastery_driven`：每个考点按 `overall_i < 0.60` 判断弱考点；弱考点基础占比 `+10` 个百分点、提高占比 `-10` 个百分点、综合不变（即基础 60%、提高 25%、综合 15%），非弱考点按默认 50%/35%/15%。该考点配额按调整后的比例用最大余数法分配到三个难度，余数相同按基础→提高→综合。
- `difficulty_gradient`：所有考点按 50%/35%/15% 分配到三个难度，不按掌握度调整。
- `random`：不设难度配额，报告 `difficulty.enforced = false`、`target = null`、`satisfied = null`。
- 目标层次（仅 `mastery_driven`）：取该考点允许层次中第一个掌握度 `< 0.80` 的层次；全部饱和时取最后一个允许层次。选题时优先目标层次，不足时依次使用其余允许层次（按 Bloom 顺序：记忆→理解→应用→分析）；使用了非目标层次要计入 `bloom_substitutions`。
- `difficulty_gradient`：不设目标层次，层次偏好顺序为 Bloom 顺序；`random` 不设层次偏好。

### 4.6 选题流程

候选排序键（未特别说明时一致）：

- `mastery_driven` 与非目标层次桶：`(层次偏好序号, quality_score 降序且空值靠后, created_at 降序, question_id 字符串升序)`。
- `random`：对候选使用显式种子做确定性洗牌，洗牌后取题。

`mastery_driven` / `difficulty_gradient` 步骤：

1. 按分配考点的规范顺序逐个处理考点。
2. 对该考点的三个难度（基础→提高→综合）：在“主考点＝该考点、难度＝该难度、未被近 30 天排除”的候选中按排序键扫描，边选边做卷内去重，选到该难度配额或候选耗尽。
3. 若该考点已选数小于其配额（某难度候选不足或去重后不足），从该考点其余候选按 `(难度升序, 层次偏好序号, quality_score 降序且空值靠后, created_at 降序, id 升序)` 补齐到配额。
4. 全部考点处理完后，若总题数仍小于 `total_count`，对所有分配考点按规范顺序做溢出补题：从各考点尚未入选的候选按与第 3 步相同的排序取题并去重，直到总题数达到 `total_count` 或候选耗尽。溢出补题允许超过单考点配额与上限，报告以实际数为准。

`random` 步骤：

1. 分配考点＝所选范围考点（不含前驱补强），配额同样用等权最大余数法分配。
2. 按考点规范顺序，对该考点的候选（排除近 30 天已答）用同一随机数发生器生成的洗牌顺序取题至配额，边选边去重。
3. 若总题数不足 `total_count`，把所有剩余候选（未排除、未入选）再次洗牌后补题至目标或候选耗尽，边选边去重。

种子派生：对规范化 JSON（`user_id`、`subject_id`、`strategy`、`total_count`、去重排序后的 `chapter_ids` 与 `knowledge_point_ids`，键排序、紧凑分隔）取 SHA-256 前 8 字节大端整数再对 `2^31` 取模。同一用户同一请求条件得到相同种子，重复预览结果一致，预览与确认不因种子变化；任一条件变化即改变种子。种子只写入 `params_snapshot.selection_seed`，不随响应返回。

### 4.7 卷内去重

以下任一成立即视为重复，跳过并计入 `dedup_skipped`（按被跳过的不同候选计数）：

- 题目 ID 相同；
- `normalized_stem_hash` 相同；
- 两题的向量均存在且余弦相似度 `≥ 0.85`。

向量缺失时只按前两条判断。确认接口收到重复或高度相似的所选题目时返回 `422 PAPER_SELECTION_INVALID`。

### 4.8 题序

1. 分配考点按前置关系（`kp_relations`，前驱先于后继）做拓扑排序；入度只统计分配考点集合内部的边；就绪集合按考点规范顺序取最小，保证确定性。若数据存在环（正常写入已被环检测阻止），剩余考点按规范顺序追加。
2. 题目按：`考点拓扑序号 → 章节顺序 → 考点顺序 → 难度升序（基础→提高→综合）→ Bloom 升序 → 题目 ID` 排序，依次编号 `seq = 1..n`。前驱补强考点因此自然排在其后继考点之前。

### 4.9 约束校验报告与缺口提示

预览与确认响应携带同一结构的 `report`：

| 字段 | 含义 |
|---|---|
| `strategy` | 策略 |
| `target_count` / `actual_count` / `shortfall` | 目标题量、实际题量、缺口 `max(0, 目标 - 实际)` |
| `offline_mode` | 恒为 `true`，表示题库组卷、未调用生成模型 |
| `kp_allocations` | 分配考点列表：`knowledge_point_id`、`kp_code`、`kp_name`、`in_scope`、`quota`、`actual`、`gap`（`max(0, quota - actual)`）、`weight`（展示保留 4 位小数）、`prerequisite_boosted` |
| `uncovered_kps` | 所选范围内实际题数为 0 的考点（`knowledge_point_id`、`kp_code`、`kp_name`） |
| `difficulty` | `enforced`、`target`（三个难度题数或 `null`）、`actual`（三个难度题数）、`satisfied`（`enforced=false` 时为 `null`，否则各难度实际数是否等于目标数） |
| `bloom_substitutions` | `mastery_driven` 中使用了非目标层次的考点：`knowledge_point_id`、`kp_code`、`kp_name`、`target_level`、`fallback_count` |
| `dedup_skipped` | 因卷内去重被跳过的不同候选数 |
| `pool` | `available`、`shared`、`personal`、`excluded_recent` |
| `warnings` | 中文缺口与偏差提示，按固定顺序生成 |

`warnings` 固定文案：

- 题量缺口：`题量缺口：目标 {target} 题，当前题库只能组出 {actual} 题。`
- 考点未覆盖：`考点覆盖缺口：{n} 个所选考点没有可用题目。`
- 难度偏差（`enforced=true` 且 `satisfied=false`）：`难度配比未达标：{各项实际与目标差异}。`
- 层次替代：`部分考点目标层次题目不足，已用其他层次补足。`
- `random` 策略不生成难度警告，仅在 `difficulty.enforced=false` 中体现。
- 前驱补强、去重跳过等信息通过报告字段展示，不重复写入 `warnings`。

### 4.10 确认校验与报告重算

- 确认请求中的 `question_ids` 数量必须为 `1..total_count`，不得重复；空列表或超过 30 项按请求结构校验返回 `422 VALIDATION_ERROR`，超过 `total_count` 返回 `422 PAPER_SELECTION_INVALID`。
- 每道题必须属于当前用户在当前课程下的可组卷候选池（共享题或本人私有题），且主考点在当前条件下解析出的分配考点集合内（`mastery_driven` 含前驱补强考点，其余策略为范围内考点）；题目被删除、停用、废弃、转为他人私有、转为其他课程或超出分配考点时，整体返回 `409 PAPER_QUESTION_UNAVAILABLE`，`details.question_ids` 列出问题题目。
- 确认时忽略“近 30 天已作答”的排除（该规则只影响预览的自动选题与候选统计）。
- 确认按当前数据重算同一结构的报告：分配考点、配额、权重、难度目标均按第 4.4–4.5 节用当前掌握度、30 天错误率、归因与范围重算；实际题数、覆盖、难度实际值、去重跳过数按本次提交题目计算。提交题目之间若存在重复或余弦相似度 `≥ 0.85`（同 4.7），返回 `422 PAPER_SELECTION_INVALID`。

## 5. 接口设计

### 5.1 只读预览

```http
POST /api/v1/exercises/preview
Content-Type: application/json

{
  "subject_id": "uuid",
  "strategy": "mastery_driven",
  "total_count": 15,
  "chapter_ids": ["uuid"],
  "knowledge_point_ids": []
}
```

- 需要登录；不要求幂等键；不写数据库、不调用模型、不修改掌握度与归因。
- 成功返回 `200`：

```json
{
  "subject": { "id": "uuid", "code": "python", "name": "Python 程序设计" },
  "strategy": "mastery_driven",
  "total_count": 15,
  "scope": {
    "chapter_ids": ["uuid"],
    "knowledge_point_ids": [],
    "knowledge_point_count": 6
  },
  "items": [
    {
      "question_id": "uuid",
      "seq": 1,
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
  ],
  "report": { "...": "见 4.9" }
}
```

- 预览题目不含答案、解析与提示；候选为空时返回 `200`、`items=[]` 与完整缺口报告，由前端展示空态。
- 范围 ID 去重后回显在 `scope`（按输入规范排序或去重结果，不改变解析语义）。

### 5.2 确认创建练习

```http
POST /api/v1/exercises
Idempotency-Key: 16 到 64 位字母数字下划线连字符
Content-Type: application/json

{
  "subject_id": "uuid",
  "strategy": "mastery_driven",
  "total_count": 15,
  "chapter_ids": ["uuid"],
  "knowledge_point_ids": [],
  "question_ids": ["uuid", "uuid"]
}
```

- 成功返回 `201`：

```json
{
  "exercise_id": "uuid",
  "source": "workbook",
  "total_count": 13,
  "item_count": 13,
  "offline_mode": true,
  "report": { "...": "按 4.10 重算" }
}
```

- 创建后练习 `status=ongoing`，立即出现在练习记录中，可直接进入现有作答页；提交后判分、掌握度、错题与归因全部沿用既有链路。

### 5.3 错误码

| HTTP | code | 场景 |
|---|---|---|
| 400 | `IDEMPOTENCY_KEY_REQUIRED` / `IDEMPOTENCY_KEY_INVALID` | 确认接口缺少或非法幂等键（16–64 位 `[A-Za-z0-9_-]`） |
| 404 | `SUBJECT_NOT_FOUND` | 课程不存在或已停用 |
| 409 | `IDEMPOTENCY_KEY_CONFLICT` | 相同幂等键提交了不同请求内容 |
| 409 | `PAPER_QUESTION_UNAVAILABLE` | 所选题目已不可用、超出当前组卷范围或不再属于当前用户可用的候选池 |
| 422 | `PAPER_SCOPE_INVALID` | 范围 ID 不存在、停用、跨课程或解析后为空 |
| 422 | `PAPER_SELECTION_INVALID` | 所选题目重复、高度相似或超过目标题量 |
| 422 | `VALIDATION_ERROR` | 请求结构、策略枚举、题量 5–30 或空题目列表不合法 |

### 5.4 幂等与事务

- 确认接口必须携带 `Idempotency-Key`，操作名 `workbook.create`，有效期 24 小时。
- 请求哈希为以下 JSON 规范化（键排序、紧凑分隔）后的 SHA-256：课程、策略、总题量、去重排序后的章节 ID 与考点 ID、按提交顺序的题目 ID。
- 同一用户同一幂等键：请求哈希相同直接返回首次响应快照（不新增练习）；哈希不同返回 `409 IDEMPOTENCY_KEY_CONFLICT`；已过期记录按新请求重建并覆盖记录。
- 成卷事务内先取由“用户 ID + 操作名 + 幂等键”派生的咨询锁，再读取/校验幂等记录；随后校验范围、候选池与题目资格，写入练习、逐题条目、幂等记录与参数快照，统一提交。并发的相同键只会创建一份练习。
- 预览在独立只读事务中完成，固定查询次数（课程/章节/考点、候选题、候选题考点编码、近 30 天已答题目、掌握度、近 30 天作答统计、最近归因、考点关系），不随考点数增加逐考点查询。

## 6. 数据落库

不新增表与迁移，复用现有结构：

- `exercises`：`source='workbook'`、`status='ongoing'`、`total_count=实际题数`、`kp_scope_hash=NULL`、`offline_mode=true`、`started_at=now`。`kp_scope_hash` 保持为空，表示题目已确定，不参与生成/推荐的“同范围未完成练习”唯一约束，学生可以同时保留多份组卷练习。
- `exercise_items`：每题一行，`seq` 按提交的 `question_ids` 顺序编号（正常预览→确认流程即 4.8 节顺序；3.2 节约定提交顺序即期望题序）；`snapshot` 与生成题快照同构：题目 Schema 字段（`type`、`stem`、`options`、`answer`、`analysis`、`error_cause_hint`、`difficulty`、`bloom_level`、`self_assessed_difficulty`、`knowledge_point_codes`、`primary_knowledge_point_code`）加 `quality_score`、`quality_detail`、`source_model`、`subject_code`、`disclaimer`（缺失时用“AI 生成，仅供练习参考”）。快照在成卷时复制，后续题目被修改或停用不影响已建练习。
- `exercises.params_snapshot`：

```json
{
  "source": "workbook",
  "strategy": "mastery_driven",
  "constraints": {
    "subject_id": "uuid",
    "total_count": 15,
    "chapter_ids": ["uuid"],
    "knowledge_point_ids": []
  },
  "report": { "...": "同响应中的报告" },
  "selection_seed": 123456789,
  "generated_at": "2026-12-23T09:00:00+00:00"
}
```

  `selection_seed` 仅 `random` 策略写入，其余策略为 `null`；用于复现同一次随机选题。
- `idempotency_records`：`operation='workbook.create'`、`resource_type='exercise'`、`resource_id=练习 ID`，`response_snapshot` 保存完整响应，供重放返回。

## 7. 前端设计

### 7.1 入口与路由

- 新增页面 `/workbook/new`（名称 `workbook-new`），组件 `WorkbookView.vue`，需要登录。
- 顶部主导航在“智能出题”后新增“自动组卷”；学生首页入口区新增“自动组卷”卡片（说明：从题库按策略选题，秒开练习）。历史页 `source=workbook` 已显示“练习册”，沿用。
- 新增 `src/api/workbooks.ts`：`PaperStrategy`、`previewWorkbook`、`createWorkbookExercise` 及与第 5 节一致的请求/响应类型；不引入新依赖。

### 7.2 页面结构与状态

- 标题区：`section-label` “练习册生成”、`h1` “自动组卷”、说明“从题库按策略选题，秒开且不调用模型；先预览组卷结果，再确认开始作答。”
- 知识树加载：进入页面调用既有 `listTree()` 获取启用课程、章节与考点；加载中显示 `role=status` 文案，失败显示 `role=alert` 与“重新加载”按钮。
- 组卷表单（`fieldset`/`label` 完整关联）：
  - 课程选择（默认第一门启用课程）。
  - 范围：`全课程` / `按章节` / `按考点` 三选一；按章节列出所选课程中含启用考点的启用章节复选（无启用考点的章节不展示，避免必然 422）；按考点按章节分组列出启用考点复选；对应模式至少选 1 项。
  - 策略：三选一卡片，显示中文名称与一句说明：
    - `mastery_driven` 掌握度驱动：“薄弱考点优先分配题量，结合难度梯度、认知层次与前驱补强（推荐）”
    - `difficulty_gradient` 难度梯度：“忽略掌握度，按基础 50%、提高 35%、综合 15% 配比选题”
    - `random` 随机组卷：“在所选考点范围内随机抽题，不约束难度配比”
  - 总题量：数字输入 5–30，默认 15；非整数或越界时禁用提交并提示。
  - 提交按钮“预览组卷”；提交中显示“正在组卷…”并禁用。任一表单条件变化时清空上一次预览与确认错误。
- 预览结果区（有预览时显示）：
  - 概要条：策略中文名；“可组 {actual}/{target} 题”；固定离线提示“本次为题库组卷（离线模式）”；题库统计“题库可用 {available} 题（共享 {shared}、我的私有 {personal}），已排除近 30 天已答 {excluded_recent} 题”。
  - 约束校验四块：题量（实际/目标/缺口）、难度配比（实际与目标；`enforced=false` 时显示“随机策略不约束难度配比”；`satisfied` 显示“达标/有偏差”）、考点覆盖（已覆盖/范围内考点数，列出 `uncovered_kps` 名称与编码）、卷内去重（“已跳过重复候选 {n} 题”或“卷内无重复”）。
  - 前驱补强提示：列出 `prerequisite_boosted` 考点，标注是否来自范围外并入（“已并入前驱考点：…”）。
  - 层次替代提示：列出 `bloom_substitutions`（“「考点」目标层次题量不足，已用其他层次补足 N 题”）。
  - 缺口提示：逐条展示 `warnings`；存在题量缺口或未覆盖考点时显示“前往智能出题”链接（`RouterLink to="/generate"`）。
  - 题目预览列表：按 `seq` 依次展示题号、题型中文标签、难度中文标签、Bloom 中文标签、主考点名称、来源标签（共享题库/个人题库）与题干；不展示答案与解析，不提供手动调整。
  - 空态：`items` 为空时显示“当前条件下暂无可组题目”，提供“前往智能出题”入口，确认按钮禁用。
  - 确认区：主按钮“确认创建并开始作答”（可附实际题量）；提交中禁用全部确认与预览按钮并显示“正在创建…”；确认失败在页面提示区以 `role=alert` 显示 `ApiError.message`：错误码为 `PAPER_QUESTION_UNAVAILABLE` 时清空预览与幂等键并提示重新预览（原题已不可用）；其他失败保留预览与已生成的幂等键，重试沿用同一键；重新预览生成新的幂等键。
  - 确认成功：`router.push({ path: \`/exercises/${created.exercise_id}\` })` 进入现有作答页；不新增作答页逻辑。

### 7.3 无障碍与响应式

- 表单控件均有 `label`/`legend`；加载用 `role=status`，错误用 `role=alert`；预览列表使用 `aria-label="组卷题目预览"`；报告分区使用标题层级。
- 样式沿用 `base.css` 令牌与既有类（`.kb-card`、`.section-label`、`.form-notice`、`.tag`、`.primary-action`、`.secondary-action` 等），新增组卷样式使用单列 `minmax(0, 1fr)` 网格与 `min-width: 0`，长题干 `overflow-wrap: anywhere`，标签可换行；1366、375、320 三档视口无横向溢出。

## 8. 权限、性能与边界

- 所有接口要求登录；候选池在 SQL 层强制共享/本人可见域，不接受客户端传入 owner 条件。
- 预览只读、零模型调用、零费用；确认只写练习、条目、幂等记录与参数快照，不写掌握度、归因、错题、复习与题库。
- 查询次数固定，不产生按考点或题目循环的数据库访问；成卷在 Python 内完成分配、去重与排序，规模按单课程 30–40 考点、数百题设计。
- 题目快照复制后与题库解耦，题目后续停用、废弃或修订不影响已开始练习与历史结果。

## 9. 非目标

- 手动增删题目、调整顺序与实时预览：已由 `docs/superpowers/specs/2026-12-24-workbook-manual-supplement-design.md` 实现（复用本模块的预览/确认契约，预览扩展 `question_ids`）。
- 缺口一键补题并把生成题回填当前卷：已由同一设计实现（`POST /api/v1/exercises/{ID}/supplement`，复用 `generation_tasks` 的补题标记与 Worker 追加）。
- 预置练习册编排、开练与混合组卷（FR-26，后续 5.3）。
- 题目卷/答案卷导出、`workbooks` 与 `workbook_files` 表（FR-09-03 至 05，后续 5.4）。
- 薄弱点推荐 `start` 的题库直接组卷 `200` 分支（后续接入本引擎）。
- 练习历史“再来一组”（后续利用 `params_snapshot` 预填条件）。
- 题目反馈缺陷题排除（FR-16 实现后接入）。
- 配置中心管理界面与可配置比例（当前为领域常量，接口不暴露比例字段）。
- 简答题组卷。

## 10. 测试与验收

- 领域单测（字面值）：权重公式与前驱 ×1.5、带上限最大余数配额（含 1/2/3/5 个考点与 40% 上限）、弱考点难度 +10 调整、最大余数难度配额、层次偏好与替代统计、考点内补齐与溢出补题、前驱范围外并入与拓扑排序、卷内去重（哈希与余弦 0.85 边界）、随机种子确定性与不等权、三种策略差异、报告字段与固定警告文案、确认选择校验（重复/相似/超量）。
- 后端集成（真实测试库）：预览只读（表计数不变、无幂等）、范围过滤与非法范围 422、课程停用 404、共享/个人候选池可见域（他人私有、停用、废弃、简答题不进池，本人私有可进）、近 30 天已答排除仅影响预览、前驱补强并入与题序、随机种子写入参数快照；确认创建 `source=workbook`、`offline_mode=true`、`kp_scope_hash` 为空、条目快照可由现有作答页读取并可提交判分、历史来源为“练习册”；幂等重放与冲突、缺省/非法键、题目不可用 409、重复/超量 422；并发同键只创建一份练习；结果报告与预览一致（题库未变化时）。
- 前端：接口封装单测；`WorkbookView` 单测覆盖知识树加载/失败重试、表单校验、预览请求与报告/警告/离线提示/空态渲染、确认调用参数与幂等键（失败重试复用、重新预览更新）、确认成功跳转、错误提示与无障碍角色；路由测试覆盖 `/workbook/new` 登录访问。
- Chromium E2E：构造可组卷的共享题库数据，学生进入“自动组卷”，选择范围、策略与题量预览，确认离线提示与报告，确认创建后进入作答页并提交，历史来源显示“练习册”，检查 1366/375/320 无横向溢出。
- 全量后端 `pytest -q`、`ruff check app tests alembic`、`mypy app`；前端 `npm test -- --run`、`npm run type-check`、`npm run build`；Playwright 全量回归。

## 11. 风险与已知取舍

- 自动组卷恒为 `offline_mode=true`（未调用模型）；与“LLM 不可用时降级”的最终展示效果一致，但即使用户在线也显示“本次为题库组卷（离线模式）”，这是 FR-09-06 要求的固定文案，需在实现与答辩说明中保持一致。
- 确认时按提交题目重算报告，若预览到确认之间掌握度发生变化，报告中的配额/权重可能与预览不同（题目集合与题序不变）；属于可接受的口径，报告中以确认时数据为准。
- 预览后题库变化导致部分题目不可用时的处理是 `409 PAPER_QUESTION_UNAVAILABLE`，前端提示重新预览，不自动替换题目，避免静默改变学生已看过的卷面。
- 本模块当时不含一键补题回填与手动调整；后续已由 `docs/superpowers/specs/2026-12-24-workbook-manual-supplement-design.md` 实现并验收。
- E2E 需要至少 5 道可用的共享或本人私有客观题；测试通过既有生成/审核链路或测试库准备数据，具体在实施计划中确定。
