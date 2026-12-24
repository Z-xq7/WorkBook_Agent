# 预置练习册设计

日期：2026-12-23

状态：待确认（2026-12-23 用户确认四项方向：核心闭环、复用掌握度引擎、上架强制通过校验、难度配比可配置且模拟卷固定）

范围：交接文档 5.3 与需求 FR-26，覆盖四类预置卷的管理端编排、内容校验、复制改卷、上下架、排序与版本，以及学生书架、详情、纯预置/混合开练、有效性自动替换和开练记录统计。导出（FR-09-03 至 05）与“一键用 AI 补齐缺口”不在本期，后续模块单独推进。

## 1. 目标

管理员在管理端编排四类预置练习册（考点专项、章节综合、题型专练、期末模拟），系统给出题量、考点覆盖、难度配比、卷内重复和题目可用性校验；校验通过后才能上架。学生按课程、卷种、难度筛选并搜索书架，进入预置卷详情后可以直接开始纯预置练习，也可以选择“追加我的薄弱题”按掌握度引擎追加 0—10 道（默认 5 道）个人薄弱题，开练秒开、不调用模型，并记录每次开练与完成统计，历史记录进入既有练习列表且来源显示“预置练习册”。

## 2. 已确认取舍

2026-12-23 与用户确认：

- **本期做核心闭环**：预置卷三表与迁移、管理端编排/校验/复制/上下架/排序/版本/有效性替换、学生书架/详情/纯预置与混合开练/统计；导出与 AI 补齐缺口不在本期。
- **混合追加复用掌握度引擎**：在预置卷考点范围内复用 `mastery_driven` 权重、难度与层次配比、卷内去重；排除预置题和本人近 30 天已答题；预置题保持原序在前，追加题按考点拓扑序在后并标注来源。
- **上架强制通过校验**：草稿可随时保存并返回校验报告；上架必须题量、覆盖、难度配比、去重和题目可用性全部通过，否则返回 `422 PRESET_PAPER_INVALID` 并列出问题。
- **难度配比可配置，模拟卷固定**：默认均为 `50/35/15`；考点专项、章节综合、题型专练允许管理员改成三项非负整数且合计 100 的配比；期末模拟固定 `50/35/15`。书架难度筛选按占比最高档位匹配。

本次设计确定的其余规则：

- 新增迁移 `0011_preset_papers`，创建 `preset_papers`、`preset_paper_items`、`preset_paper_attempts` 三张表；不改既有表结构。
- 预置卷与开练全程不调用大模型，创建练习恒 `offline_mode=true`、`kp_scope_hash=NULL`、`source=preset_paper`；只支持五种客观题。
- 开练接口必须携带 `Idempotency-Key`（操作 `preset_paper.start`，有效期 24 小时）；学生打开详情或开练时自动修复失效题；无可用替换时已上架卷转 `maintenance`（待维护）并自动下架。
- 公开接口列表沿用 `/api/v1/preset-papers`，管理端沿用 `/api/v1/admin/preset-papers`；管理端新增题目候选查询 `GET /api/v1/admin/questions` 供编排选题使用。需求表中学生导出 `POST /api/v1/preset-papers/{id}/export` 留给导出模块，本期不实现。
- 管理员不能直接编辑已上架卷，需先下架再编辑，或使用“复制改卷”生成新草稿；校验修复造成的题目替换和自动下架会写审计日志，并递增版本号。
- 时间统一 UTC 存储、接口返回 ISO 8601；前端本地时区展示；中文文案固定如本设计所列。

## 3. 可选方案

### 3.1 模块边界

- **核心闭环（采用，已确认）**：先把四类预置卷的编排、校验、上架、书架、开练与统计打通；导出交给 FR-09 导出模块复用已落库的预置题和练习快照；AI 补齐缺口另设补题模块。
- 核心 + AI 补齐缺口：需打通生成任务与审核确认回写卷内，范围显著扩大且审核流尚未直接产出“补题确认单”，不采用。
- 先做管理端 + 纯预置：缺 FR-26-03 混合追加，学生端体验不完整，不采用。

### 3.2 混合追加选题

- **复用掌握度引擎（采用，已确认）**：在预置卷考点范围内以 `mastery_driven` 权重、难度与 Bloom 层次配比选追加题，排除预置题、本人近 30 天已答，按 0.85 余弦与题干哈希去重。
- 仅按掌握度权重选：不约束难度层次，与自动组卷口径不一致，不采用。
- 复用引擎但不排除近 30 天已答：可能追加刚做过的题，与自动组卷候选池口径不一致，不采用。

### 3.3 校验门槛

- **草稿可存、上架强校验（采用，已确认）**：保存草稿即返回校验报告与缺口提示；上架必须全部通过。
- 允许带缺口上架：无法保证学生做到的卷满足题量、覆盖与配比，不采用。

### 3.4 难度配比与难度筛选

- **默认 50/35/15，前三类可配，模拟卷固定（采用，已确认）**：管理员可按卷调整整数百分比；书架按占比最高档位筛选（并列时按基础→提高→综合）。
- 全部固定 50/35/15：难度筛选区分度低，不采用。
- 全部可配置：弱化期末模拟固定 50/35/15 的需求口径，不采用。

### 3.5 有效性校验时机

- **打开详情、开练、管理员校验/上架时执行（采用）**：学生打开详情即触发修复，满足 FR-26-05“打开前校验”；无可用替换时自动下架；书架列表不产生写操作。
- 仅管理员手动校验：学生可能做到失效题，不采用。
- 打开只提示不修复：违背“失效题自动替换”，不采用。

### 3.6 重复练习与幂等

- **每次开练生成新练习，`Idempotency-Key` 防重放（采用）**：同一键同请求重放首次响应；不同键代表新一次练习，历史记录不覆盖；同一用户同一预置卷允许多次进行中练习，不设“续练唯一”约束。
- 复用 `uq_exercise_active_scope` 或限制同卷同时只能一个进行中：预置卷 `kp_scope_hash` 为 NULL 且多次练习应允许，不采用。

## 4. 数据模型与迁移

迁移 `backend/alembic/versions/0011_preset_papers.py`，`down_revision = "0010_variant_parent"`。三表均新建；`downgrade` 逆序删除三表。迁移不修改既有表。

### 4.1 `preset_papers`

| 字段 | 类型 | 约束 |
|---|---|---|
| `id` | uuid | 主键 |
| `subject_id` | uuid | 非空，FK `subjects.id`，`fk_preset_papers_subject` |
| `title` | varchar(128) | 非空，服务层去首尾空白后 1—128 字 |
| `kind` | varchar(24) | 非空，CHECK `kind IN ('kp_drill','chapter','type_drill','mock')` |
| `question_type` | varchar(24) | 可空；`type_drill` 必填，限制为五种客观题；其他卷种必须为空 |
| `chapter_id` | uuid | 可空，FK `chapters.id`，`fk_preset_papers_chapter`；仅 `chapter` 必填 |
| `knowledge_point_ids` | jsonb | 非空默认 `[]`；仅 `kp_drill` 保存 1 个 uuid 字符串，其他必须为空 |
| `target_count` | integer | 非空，CHECK `5 <= target_count <= 30` |
| `difficulty_ratio` | jsonb | 非空，`{"basic": int, "intermediate": int, "advanced": int}`，三项 0—100 且合计 100 |
| `est_minutes` | integer | 非空，CHECK `1 <= est_minutes <= 600` |
| `intro` | text | 可空，≤1000 字 |
| `status` | varchar(20) | 非空默认 `draft`，CHECK `status IN ('draft','published','maintenance','offline')` |
| `version` | integer | 非空默认 1，CHECK `version >= 1` |
| `sort_no` | integer | 非空默认 0，CHECK `sort_no >= 0` |
| `last_validated_at` | timestamptz | 可空 |
| `created_at` / `updated_at` | timestamptz | 非空默认 `now()` |

索引：`ix_preset_papers_shelf (subject_id, status, sort_no)`；`ix_preset_papers_subject_kind (subject_id, kind, status)`。`question_type` 的 CHECK 与客观题集合一致（或服务层校验，迁移中加 CHECK `question_type IS NULL OR question_type IN (...)`）。

### 4.2 `preset_paper_items`

| 字段 | 类型 | 约束 |
|---|---|---|
| `id` | uuid | 主键 |
| `paper_id` | uuid | 非空，FK `preset_papers.id` ON DELETE CASCADE，`fk_preset_paper_items_paper` |
| `question_id` | uuid | 非空，FK `questions.id`，`fk_preset_paper_items_question` |
| `question_version` | integer | 非空，CHECK `>= 1`；记录题目被编入卷内时的版本 |
| `seq` | integer | 非空，CHECK `>= 1` |
| `add_way` | varchar(16) | 非空默认 `manual`，CHECK `add_way IN ('manual','ai_fill','replaced')`（`ai_fill` 仅预留给后续补题模块） |
| `created_at` | timestamptz | 非空默认 `now()` |

唯一约束 `uq_preset_paper_item_seq (paper_id, seq)`；索引 `ix_preset_paper_item_question (question_id)`。不建 `(paper_id, question_id)` 唯一约束，允许草稿保存重复题并由校验报告指出。

### 4.3 `preset_paper_attempts`

| 字段 | 类型 | 约束 |
|---|---|---|
| `id` | uuid | 主键 |
| `paper_id` | uuid | 非空，FK `preset_papers.id`，`fk_preset_attempt_paper`（不级联删除） |
| `user_id` | uuid | 非空，FK `users.id`，`fk_preset_attempt_user` |
| `exercise_id` | uuid | 非空，FK `exercises.id`，`fk_preset_attempt_exercise`，唯一 `uq_preset_attempt_exercise` |
| `paper_version` | integer | 非空，CHECK `>= 1`；开练完成修复后的卷版本 |
| `mode` | varchar(16) | 非空，CHECK `mode IN ('preset','hybrid')` |
| `append_requested` | integer | 非空，CHECK `0 <= append_requested <= 10` |
| `appended_count` | integer | 非空，CHECK `0 <= appended_count <= 10` |
| `replaced_count` | integer | 非空，CHECK `>= 0` |
| `item_count` | integer | 非空，CHECK `>= 1` |
| `source_counts` | jsonb | 非空，`{"preset": n, "personal_weak": m}` |
| `correct_count` | integer | 可空，CHECK `correct_count >= 0` |
| `correct_rate` | numeric(4,3) | 可空，CHECK `correct_rate >= 0 AND correct_rate <= 1` |
| `duration_ms` | integer | 可空，CHECK `duration_ms >= 0` |
| `finished_at` | timestamptz | 可空 |
| `created_at` | timestamptz | 非空默认 `now()` |

索引：`ix_preset_attempt_user_time (user_id, created_at DESC)`、`ix_preset_attempt_paper_user (paper_id, user_id, created_at DESC)`。

ORM 放在 `backend/app/infrastructure/preset_models.py`（与 `preset_models` 相关的枚举仍由领域层定义，模型只存字符串）。`exercise_items.snapshot` 不新增表字段，预置来源标记写入 JSONB 快照。

## 5. 领域规则

纯规则放在 `backend/app/domain/preset.py`，不访问数据库、不调用模型。复用 `domain/paper.py` 的权重、配额、难度/层次与去重逻辑；`build_paper` 增加可选参数 `existing_candidates: Sequence[PaperCandidate] = ()`（默认空，既有自动组卷行为不变），用于追加题对预置题做去重。

### 5.1 卷种与配置

| 卷种 `kind` | 中文名 | 必填范围字段 | 默认题量 | 默认预估时长 | 难度配比 |
|---|---|---|---|---|---|
| `kp_drill` | 考点专项 | `knowledge_point_ids` 恰好 1 个 | 15 | `target_count × 2` 分钟 | 可配置 |
| `chapter` | 章节综合 | `chapter_id` 恰好 1 个 | 20 | 同上 | 可配置 |
| `type_drill` | 题型专练 | `question_type` 为五种客观题之一 | 15 | 同上 | 可配置 |
| `mock` | 期末模拟 | 无（全课程） | 30 | 同上 | 固定 `50/35/15` |

字段约束：

- `title` 去首尾空白后 1—128 字；`intro` 去首尾空白后为空存 `null`，≤1000 字；`est_minutes` 1—600，创建/更新未给时按 `target_count × 2` 计算；`sort_no` 0—9999。
- `target_count` 创建/更新未给时按卷种默认值，必须为 5—30 的整数。
- `difficulty_ratio` 未给时为 `{"basic":50,"intermediate":35,"advanced":15}`；每项必须为 0—100 的整数且合计 100；`mock` 不是 `50/35/15` 时返回 `422 PRESET_PAPER_SCOPE_INVALID`。
- 范围字段与卷种必须匹配：`kp_drill` 只能有 1 个 `knowledge_point_id` 且 `chapter_id`、`question_type` 为空；`chapter` 必须有 `chapter_id` 且 `knowledge_point_ids`、`question_type` 为空；`type_drill` 必须有 `question_type` 且 `chapter_id` 为空、`knowledge_point_ids` 为空；`mock` 三者都为空。违反返回 `422 PRESET_PAPER_SCOPE_INVALID`。
- `subject_id`、`chapter_id`、`knowledge_point_ids` 必须存在、启用且归属该课程；`type_drill` 的 `question_type` 必须是 `single_choice`、`multiple_choice`、`judge`、`fill_blank`、`code_fill` 之一；否则 `422 PRESET_PAPER_SCOPE_INVALID`。
- 管理员提交的 `items` 按数组顺序对应 `seq = 1..n`，最多 50 项；每项必须指向存在、同课程、五种客观题之一的题目，否则 `422 PRESET_PAPER_ITEM_INVALID` 并在 `details.question_ids` 返回非法 ID。允许草稿保存重复题；保存成功不代表校验通过。
- 主导难度 `dominant_difficulty`：取 `difficulty_ratio` 中数值最大的档位；并列时按基础→提高→综合取先者。用于书架难度筛选和响应；不单独落库（列表查询可在 SQL 中以 JSONB 比较实现，结果一致即可）。

### 5.2 范围解析

- `kp_drill`：范围为该唯一考点；若课程、章节或考点任一停用/不存在，范围失效。
- `chapter`：范围为该章节下全部启用考点，按课程顺序→章节顺序→考点顺序排列；章节无启用考点则范围失效。
- `type_drill` / `mock`：范围为该课程全部启用考点（课程、章节、考点均启用），同样按规范顺序排列。
- 管理端保存/更新/复制遇到范围失效返回 `422 PRESET_PAPER_SCOPE_INVALID`；发布校验未通过（含范围失效，统一以校验报告 `scope_unavailable` 体现）提交修复后返回 `422 PRESET_PAPER_INVALID`（见 6.2）。既有预置卷在详情、开练、管理员校验或发布时发现范围失效：已上架卷转 `maintenance`（待维护）并自动下架；草稿/下架卷保持原状态并在校验报告给出 `scope_unavailable` 问题。`status=maintenance` 的卷不再出现在学生书架和详情，必须由管理员处理后重新发布。

### 5.3 内容校验

校验为纯计算，输入包括卷配置、每道卷内题目的当前元数据（类型、难度、Bloom、主考点、题干哈希、向量、当前状态/可见性/版本/是否删除/所属课程）、解析后的范围考点和范围结构有效性。报告结构：

```json
{
  "passed": true,
  "issues": [
    {"code": "count_mismatch", "message": "固定中文文案", "question_ids": []}
  ],
  "checks": {
    "count": {"passed": true, "actual": 15, "target": 15},
    "coverage": {
      "passed": true,
      "rule": "kp_drill|chapter|type_drill|mock",
      "covered_kp_ids": [],
      "missing_kp_ids": [],
      "hit_count": 0,
      "required_hit_count": 0
    },
    "difficulty": {
      "passed": true,
      "target": {"basic": 50, "intermediate": 35, "advanced": 15},
      "actual": {"basic": 8, "intermediate": 5, "advanced": 2},
      "actual_ratio": {"basic": 0.533, "intermediate": 0.333, "advanced": 0.133},
      "max_deviation": 0.033
    },
    "duplicates": {
      "passed": true,
      "pairs": [
        {"left_question_id": "…", "right_question_id": "…", "reason": "same_question|same_stem|high_similarity"}
      ]
    },
    "availability": {
      "passed": true,
      "issues": [
        {"seq": 1, "question_id": "…", "reason": "missing|deleted|not_shared|version_changed|subject_mismatch|type_unsupported"}
      ]
    },
    "scope": {"passed": true, "reason": "subject_inactive|chapter_inactive|point_inactive|empty_scope"}
  }
}
```

各检查口径：

1. **题量**：`item_count == target_count`。不等时 `count.passed=false`，问题 `code=count_mismatch`，文案 `题量不符：目标 {target} 题，当前 {actual} 题。`
2. **考点覆盖**：
   - `kp_drill`：主考点等于所选考点的题目数 `hit_count` 满足 `hit_count × 5 >= target_count × 4`（即 ≥80%，`required_hit_count = ceil(target_count × 0.8)`）；不满足时问题 `coverage_missing`，文案 `考点覆盖不足：考点专项卷至少 {required} 题须命中考点「{kp_name}」，当前 {hit} 题。`
   - `chapter`：章节下每个启用考点至少被 1 道卷内题目的主考点命中；缺失时 `coverage_missing`，文案 `章节综合卷未覆盖考点：{kp_codes}。`（多个编码用中文顿号连接）。
   - `type_drill`：全部卷内题目 `type == question_type`；不符合的题目数量 >0 时 `coverage_missing`，文案 `题型专练卷存在非「{question_type_label}」题目 {wrong_count} 道。`
   - `mock`：无额外覆盖约束，`coverage.passed=true`。
   - 覆盖判断一律只看题目主考点。
3. **难度配比**：若卷内题数为 0 则 `difficulty.passed=false`；否则对每个难度 `d`，
   `abs(actual_count[d] / item_count - difficulty_ratio[d] / 100) <= 0.10 + 1e-9`。
   任一档超过 0.10（10 个百分点）即不通过，问题 `difficulty_deviation`，文案：
   `难度配比偏差过大：当前基础 {b} 题、提高 {i} 题、综合 {a} 题，目标比例为基础 {rb}%、提高 {ri}%、综合 {ra}%。`
   `actual_ratio` 保留三位小数展示；判定用未舍入值。
4. **卷内去重**：对所有 `i < j` 的组合判定重复，任意一条成立即重复：相同 `question_id`；相同 `normalized_stem_hash`；两题向量均存在且余弦相似度 `>= 0.85 - 1e-12`（与自动组卷一致）。每对记录一次 `pairs`，问题 `duplicate_questions` 只产生一条，文案 `卷内存在 {pair_count} 组重复或高度相似题目。`（`details.pairs` 可带配对明细）。
5. **题目可用性**：逐题检查题目存在、`is_deleted=false`、`subject_id` 等于卷课程、`type` 为五种客观题、`status='active'`、`visibility='public'`、`questions.version == item.question_version`、存在 `is_primary=true` 的主考点关联；`type_drill` 还要求 `type == question_type`。每个不满足的题目记入 `availability.issues`，问题 `code=question_unavailable`，文案 `第 {seq} 题不可用：{reason_label}。`；`reason_label` 固定为：不存在→`题目不存在`；已删除→`题目已删除`；非共享可用→`题目未处于共享可用状态`；版本不一致→`题目已修订`；课程不一致→`题目不属于当前课程`；题型不支持→`题型不支持`；缺少主考点→`题目缺少主考点`（按以上顺序取第一个命中原因）。
6. **范围**：范围解析失败时 `scope.passed=false`，问题 `scope_unavailable`，文案 `预置卷范围不可用：{reason_label}。`；`reason_label` 固定为课程停用、章节停用、考点停用、范围为空。
7. `passed = count.passed && coverage.passed && difficulty.passed && duplicates.passed && availability.passed && scope.passed`。`issues` 按 count → coverage → difficulty → duplicates → availability（按 seq 升序）→ scope 顺序输出。前端只依赖 `issues[].message` 与 `passed`，不得依赖 `messages` 顺序以外的隐藏字段。

### 5.4 有效性校验与自动替换

有效性问题与上节“题目可用性/范围”相同。触发入口：学生 `GET /preset-papers/{id}`、学生 `POST /preset-papers/{id}/start`、管理员 `POST /admin/preset-papers/{id}/validate` 与 `POST .../publish`。学生书架列表、管理员列表与管理员详情 GET 不改库。

执行顺序（在事务内对 `preset_papers` 行 `FOR UPDATE`）：

1. 加载卷配置、范围解析结果与卷内全部条目及当前题目元数据。若范围失效（含所属课程/章节/考点停用或为空），不替换题目，标记 `scope_invalid=true`。
2. 范围有效时，按 `seq` 升序逐条处理不可用题目。判定不可用条件同 5.3 第 5 条；对于即将被替换的旧题，以当前题目记录的**主考点**和**难度**作为替换目标（旧题记录仍存在但已停用/删除/修订时，读取其主考点和难度；若旧题没有主考点则视为无可用替换）。
3. 替换候选必须同时满足：
   - 与卷同课程、`is_deleted=false`、`status='active'`、`visibility='public'`；
   - 属于五种客观题；卷种为 `type_drill` 时还要求 `type == paper.question_type`；
   - 主考点等于旧题主考点、难度等于旧题难度；主考点与章节、课程启用；
   - `question_id` 不在当前卷全部条目题目集合中（包含仍未替换的失效题与已选定的替换题）；
   - 与当前卷中所有“有效或已替换”题目不构成 5.3 第 4 条重复（按题目 ID、题干哈希、双向量余弦判定）；
   - 不属于被排除集合，且当前版本可用。
   候选按 `quality_score` 降序且空值靠后、`created_at` 降序、`id` 升序排序，取第一个。候选一次性按目标主考点/难度批量加载并在内存中按上述规则排序，不做逐条查询。
4. 命中候选时更新该条目的 `question_id`、`question_version`（新题当前版本）、`add_way='replaced'`，保持 `seq` 不变；将新题加入“已用/去重”集合；`replaced_count += 1`，记录 `{seq, old_question_id, new_question_id}`。未命中时 `invalid_count += 1`，条目保留原值。
5. 设置 `last_validated_at = now`。若有任何替换或状态变化则 `version += 1`；仅更新时间且无变化时版本不变。
6. 若 `invalid_count > 0` 或 `scope_invalid`：
   - 卷当前为 `published`：状态改为 `maintenance`（待维护，自动下架）；
   - 卷当前为 `draft`、`offline` 或 `maintenance`：状态保持不变，由校验报告提示。
7. 只要发生替换或自动下架，写审计日志 `target_type='preset_paper'`、`action='auto_replace'`、`actor_id=null`，`before` 记录旧条目，`after` 记录替换对、`invalid_count`、`status`、`version`。管理员显式触发时另写 `action='validate'`（含 `actor_id` 与统计）。
8. **事务提交规则**：自动替换、自动下架必须在事务提交后再决定是否抛出业务错误；禁止先修改后直接抛异常导致回滚。学生入口在提交后若卷已非 `published`，返回 `409 PRESET_PAPER_UNAVAILABLE`，文案 `该预置卷存在无法替换的失效题，已自动下架待维护。`；仍为 `published` 时详情响应带本次 `replaced_count`（>0 时前端提示“本卷已更新 N 道题。”），开练响应也带 `replaced_count`。

边界：

- 只有 `published` 卷会在学生打开/开练时触发；`draft`、`offline`、`maintenance` 卷学生不可见。
- 已修订题（`questions.version` 递增）按失效处理，且替换候选排除原题 ID，不会自动选回同一题的新版本。
- 替换不以“学生是否近 30 天答过”为条件；学生近 30 天排除只作用于混合追加的候选池。
- 开练时先修复再选追加题，追加题候选池会排除修复后的最新预置题集合。

### 5.5 混合追加薄弱题

请求 `append_weak_count` 为 0—10 的整数，默认 5；0 表示纯预置。

- 范围与预置卷一致：`kp_drill` 为该考点；`chapter` 为该章节全部启用考点；`type_drill`、`mock` 为课程全部启用考点。
- 复用 `workbook_store.load_paper_data` 加载范围、候选题与学习数据，构造 `PaperRequest(subject_id, strategy=mastery_driven, total_count=append_weak_count, chapter_ids=…, knowledge_point_ids=…)`：`chapter` 传 `chapter_ids=(chapter_id,)`，`kp_drill` 传 `knowledge_point_ids=(kp_id,)`，其余传空。
- 调用 `build_paper` 时传 `prerequisite_links={}`，保证追加题只来自预置卷范围，不因前驱补强并入范围外考点；仍传入范围内的 `kp_relations` 用于题序拓扑排序。`type_drill` 在调用前把候选过滤为 `type == paper.question_type`。
- 预置题对应的候选必须先从候选中移除（排除相同题目 ID）；同时将预置题的候选元数据通过 `existing_candidates` 传给 `build_paper`，使其跳过与预置题题干哈希相同或余弦 `>= 0.85` 的候选。`build_paper` 自身继续排除 `recently_answered=true`（本人近 30 天已答）的候选并做追加题之间的去重。
- 追加题不足时允许少于 `append_weak_count`，不报错；`appended_count = 实际追加题数`。若 `appended_count == 0` 或 `append_weak_count == 0`，`mode='preset'`；否则 `mode='hybrid'`。`append_requested` 始终保存请求值。
- 题序：预置题保持当前 `seq` 顺序占据前 `m` 题；追加题按 `build_paper` 输出的题序（考点拓扑序→章节/考点规范序→难度→Bloom→题目 ID）追加为 `seq = m+1..m+k`。
- 每道题标注 `paper_source`：预置题为 `preset`，追加题为 `personal_weak`；写入 `exercise_items.snapshot.paper_source` 与 `params_snapshot.item_sources`。来源统计写入 `params_snapshot.source_counts` 与 `preset_paper_attempts.source_counts`。
- 追加题候选池沿用自动组卷两层池：共享 `active+public` 与非本人外不可见的本人 `auto_passed+private`；不调用模型。

### 5.6 开练落库与快照

`POST /api/v1/preset-papers/{id}/start` 流程：

1. 请求校验：`Idempotency-Key` 必填，16—64 位 `[A-Za-z0-9_-]`；`append_weak_count` 0—10 默认 5；其余由请求 Schema 做 422 `VALIDATION_ERROR`。
2. 事务内计算咨询锁（`pg_advisory_xact_lock`，key 为 `sha256(f"{user_id}:preset_paper.start:{idempotency_key}")` 前 8 字节有符号大端整数），再对 `preset_papers` 行 `FOR UPDATE` 并查询 `idempotency_records`（同用户、`operation='preset_paper.start'`、key）加行锁：
   - 存在且 `expires_at > now` 且 `request_hash` 相同：重放 `response_snapshot`，返回 201 原响应对象；`request_hash` 不同返回 `409 IDEMPOTENCY_KEY_CONFLICT`；
   - 存在但已过期：按新请求继续，成功后覆盖该记录并刷新 `created_at`/`expires_at`/`response_snapshot`；
   - 不存在：新建记录，`resource_type='exercise'`、`resource_id=exercise_id`、TTL 24 小时。
   - 请求哈希：对 `{"paper_id": 小写 UUID, "append_weak_count": n}` 的规范化 JSON（键排序、紧凑分隔、`ensure_ascii=false`）做 SHA-256。
3. 初始化/事务内加载卷与条目，执行 5.4 的有效性校验修复。若修复后卷不是 `published` 或范围失效：不创建练习、不写幂等记录，提交修复后返回 `409 PRESET_PAPER_UNAVAILABLE`；若卷原本不存在或从未上架返回 `404 PRESET_PAPER_NOT_FOUND`。
4. 有效状态为 `published` 时：
   - 预置题按当前 `seq` 顺序生成快照；`append_weak_count > 0` 时按 5.5 计算追加题并生成快照；合并后的条目数为 `m`。
   - 创建 `ExerciseRecord`：`source='preset_paper'`、`status='ongoing'`、`total_count=m`、`kp_scope_hash=NULL`、`offline_mode=true`、`started_at=now`、`submitted_at=NULL`、`correct_count=NULL`、`params_snapshot` 见下。
   - 先 `add(ExerciseRecord)` 并 `await session.flush()`，再逐题 `add_all(ExerciseItemRecord)`（`seq=1..m`，`answer/is_correct/error_cause/duration_ms` 为 NULL；先 flush 练习再插条目，避免复合外键顺序问题）。
   - 创建 `PresetPaperAttemptRecord`：`paper_id`、`user_id`、`exercise_id`、`paper_version=当前卷版本（含本次修复后的版本）`、`mode`、`append_requested`、`appended_count`、`replaced_count`、`item_count=m`、`source_counts`、其余评分字段 NULL、`created_at=now`。
   - 写 `idempotency_records`（或覆盖过期记录），`response_snapshot` 为下列响应体。
5. `params_snapshot` 固定字段：

```json
{
  "source": "preset_paper",
  "paper_id": "uuid",
  "paper_title": "标题",
  "paper_kind": "kp_drill",
  "paper_version": 3,
  "mode": "preset",
  "append_requested": 5,
  "appended_count": 0,
  "replaced_count": 0,
  "item_sources": [
    {"seq": 1, "question_id": "uuid", "source": "preset"}
  ],
  "source_counts": {"preset": 15, "personal_weak": 0},
  "generated_at": "2026-12-23T12:00:00+00:00"
}
```

6. `exercise_items.snapshot` 与自动组卷组卷题同构，包含 `type`、`stem`、`options`、`answer`、`analysis`、`error_cause_hint`、`difficulty`、`bloom_level`、`self_assessed_difficulty`、`knowledge_point_codes`（主考点编码在首）、`primary_knowledge_point_code`、`subject_code`、`quality_score`、`quality_detail`、`source_model`、`disclaimer`（缺失默认 `AI 生成，仅供练习参考`），预置卷额外包含 `paper_source`（`preset` 或 `personal_weak`）。既有作答、判分、掌握度与结果链路直接读取这些字段，不改判分逻辑。
7. 开练成功响应 201：

```json
{
  "exercise_id": "uuid",
  "source": "preset_paper",
  "mode": "hybrid",
  "item_count": 20,
  "append_requested": 5,
  "appended_count": 5,
  "replaced_count": 1,
  "offline_mode": true
}
```

不返回答案与解析；成功不改变卷状态；`mode='hybrid'` 时前 `m` 题为预置题、其后为追加题。

### 5.7 开练记录与提交回写

- `SqlAlchemyExerciseStore.submit` 在练习提交事务末尾按 `exercise_id` 查询 `preset_paper_attempts`（若存在）：写 `correct_count=correct`、`correct_rate=attempt_correct_rate(correct, len(items))`（`Decimal` 相除后按 `ROUND_HALF_UP` 四舍五入到三位小数，保持 0—1；如 `1/16 → 0.063`）、`duration_ms=max(0, int((now - exercise.started_at).total_seconds() * 1000))`、`finished_at=now`。练习提交成功与 attempt 回写同事务；非预置卷无记录时直接跳过。放弃练习不回写，attempt 仍保持未完成，书架通过关联练习状态显示“已放弃”。
- 学生书架与详情展示按当前用户聚合：
  - `attempt_count`：该用户对该卷的全部 attempt 数。
  - `completed`：存在任一关联 `exercises.status='submitted'` 的 attempt。
  - `latest_attempt`：按 `preset_papers_attempts.created_at` 降序、`id` 降序取第一条（含 `exercise_id`、`mode`、关联练习状态、`correct_count`、`correct_rate`、`submitted_at`、`created_at`）。
  - `latest_score`：按 `finished_at` 降序且非空、`created_at` 降序、`id` 降序取第一条已提交 attempt，返回 `{correct_count, item_count, correct_rate, submitted_at}`；无则 `null`。
  - `active_exercise_id`：按 `created_at` 降序、`id` 降序取第一条关联练习状态为 `ongoing` 的 `exercise_id`；无则 `null`。
- 书架卡片/详情返回上述字段；列表固定 3 次查询（计数、当前页卷、当前用户在这些卷上的 attempt 关联练习状态），避免 N+1。详情为避免 N+1 批量加载范围、条目、当前题目元数据与进度；仅发生失效修复时追加一次批量候选查询。

## 6. HTTP 接口与错误

### 6.1 学生端（均需登录）

路由器 `backend/app/interfaces/http/preset_papers.py`，`prefix="/preset-papers"`，`tags=["预置练习册"]`。

#### `GET /api/v1/preset-papers`

Query：`subject_id` 可选 UUID；`kind` 可选卷种；`difficulty` 可选 `basic|intermediate|advanced`（按 `dominant_difficulty` 匹配）；`search` 可选 ≤64 字（对标题、简介不区分大小写模糊搜索，`%`、`_`、`\` 转义）；`page` 默认 1 且 ≥1；`size` 默认 12 且 1—50。仅返回 `status='published'` 且所属课程启用的卷，按课程 `sort_order` → 课程编码 → `sort_no` → `created_at` 降序 → `id` 排序。响应：

```json
{
  "items": [{
    "id": "uuid", "subject": {"id": "uuid", "code": "python", "name": "Python 程序设计"},
    "title": "循环结构专项", "kind": "kp_drill", "intro": "…",
    "target_count": 15, "est_minutes": 30,
    "difficulty_ratio": {"basic": 50, "intermediate": 35, "advanced": 15},
    "dominant_difficulty": "basic", "sort_no": 0,
    "attempt_count": 0, "completed": false,
    "latest_attempt": null, "latest_score": null, "active_exercise_id": null
  }],
  "total": 1, "page": 1, "size": 12
}
```

#### `GET /api/v1/preset-papers/{id}`

触发 5.4 有效性修复。响应 200：卷卡片字段 + `items`（按 seq：`seq`、`question_id`、`type`、`stem`、`options`、`difficulty`、`bloom_level`、`knowledge_point_code`、`knowledge_point_name`，不含 `answer`/`analysis`/`error_cause_hint`）+ `scope`（`chapter`: `{id, code, name} | null`、`knowledge_points`: `[{id, code, name}]`，均为当前范围解析结果）+ `replaced_count`（本次打开修复替换数）+ `last_validated_at`。`status` 非 `published` 或不存在返回 `404 PRESET_PAPER_NOT_FOUND`；修复后转 `maintenance` 返回 `409 PRESET_PAPER_UNAVAILABLE`。管理员/其他学生不可见草稿、下架、待维护卷。

#### `POST /api/v1/preset-papers/{id}/start`

Header：`Idempotency-Key`（必填，16—64 位 `[A-Za-z0-9_-]`）。Body：

```json
{"append_weak_count": 5}
```

`append_weak_count` 为 0—10 整数，默认 5。响应 201 见 5.6 第 7 条。错误：`400 IDEMPOTENCY_KEY_REQUIRED` / `IDEMPOTENCY_KEY_INVALID`；`404 PRESET_PAPER_NOT_FOUND`（不存在或未上架）；`409 IDEMPOTENCY_KEY_CONFLICT`；`409 PRESET_PAPER_UNAVAILABLE`（修复后下架/范围失效）；`422 PRESET_PAPER_INVALID` 不适用于正常路径，`422 VALIDATION_ERROR` 参数越界。请求哈希同 5.6。

### 6.2 管理端（均需管理员，`require_admin`）

路由器 `admin_router`，`prefix="/admin/preset-papers"`，`tags=["预置练习册管理"]`；题目候选另设 `GET /api/v1/admin/questions`。

#### `GET /api/v1/admin/preset-papers`

Query：`subject_id`、`kind`、`status`、`search`（≤64）、`page`（默认 1）、`size`（默认 20，1—50）。返回所有状态，按课程顺序→`sort_no`→`updated_at` 降序→`id` 排序：

```json
{"items": [{
  "id": "uuid", "subject": {"id": "uuid", "code": "python", "name": "Python 程序设计"},
  "title": "循环结构专项", "kind": "kp_drill", "question_type": null,
  "target_count": 15, "item_count": 15,
  "difficulty_ratio": {"basic": 50, "intermediate": 35, "advanced": 15},
  "status": "draft", "version": 1, "sort_no": 0,
  "est_minutes": 30, "last_validated_at": null, "updated_at": "…"
}], "total": 1, "page": 1, "size": 20}
```

#### `POST /api/v1/admin/preset-papers`

创建草稿，无 `expected_version`。Body 字段：`title`（必填，去空白 1—128）、`subject_id`（必填）、`kind`（必填）、`intro`（可选 ≤1000）、`target_count`（可选，默认按卷种，5—30）、`question_type`（`type_drill` 必填，其他为 null/不传）、`chapter_id`（`chapter` 必填，其他不传）、`knowledge_point_ids`（`kp_drill` 必须 1 个 UUID，其他不传/空数组）、`difficulty_ratio`（可选，默认 50/35/15，三项整数 0—100 合计 100）、`est_minutes`（可选，默认 `target_count × 2`，1—600）、`sort_no`（可选，默认 0，0—9999）、`items`（可选数组，默认 `[]`，≤50 项，每项 `{"question_id": uuid}`，按顺序编 `seq`）。成功 201 返回管理员详情（含 `validation` 与 `validity: {"replaced_count":0,"invalid_count":…}`）；不要求校验通过。错误见 6.4。

#### `GET /api/v1/admin/preset-papers/{id}`

只读，不修复。返回管理员详情：全部配置字段、`chapter` 与 `knowledge_points` 范围对象、`items`（按 seq，含 `question_id`、`question_version`、`add_way`、题目当前 `type/stem/options/difficulty/bloom_level/primary_knowledge_point{id,code,name}`、当前 `status/visibility/current_version`、`unavailable_reason`（可空））、`validation`（当前状态下只读计算）、`validity: {"replaced_count":0,"invalid_count":报告中的不可用题数}`、`created_at`、`updated_at`。不存在 `404 PRESET_PAPER_NOT_FOUND`。

#### `PUT /api/v1/admin/preset-papers/{id}`

完整替换。Body 字段集合与创建一致（与当前卷种无关的范围字段传空或省略），但 `title`、`subject_id`、`kind`、`items` 必填（`items` 可为空数组），另加 `expected_version`（必填整数 ≥1）。仅 `draft`、`offline`、`maintenance` 可编辑；`published` 返回 `409 PRESET_PAPER_STATE_INVALID`（文案“已上架预置卷请先下架或复制改卷”）。`expected_version != 当前 version` 返回 `409 PRESET_PAPER_VERSION_CONFLICT`。更新内容并按 5.1 保存条目：新加入的 `question_id` 记录当前题目版本与 `add_way='manual'`；原卷中已存在且本次仍相同的 `question_id` 保留原 `question_version` 与 `add_way`（若原卷有重复 ID，按原顺序匹配已用旧条目的第一个剩余项；匹配不到的按新题处理）。成功版本 +1，返回管理员详情与校验报告。

#### `DELETE /api/v1/admin/preset-papers/{id}`

仅 `draft`、`offline`、`maintenance` 且无 `preset_paper_attempts` 记录可删；`published` 或已有 attempt 返回 `409 PRESET_PAPER_IN_USE`。成功级联删条目并写审计 204。

#### `POST /api/v1/admin/preset-papers/{id}/copy`

Body 可选 `{"title": "新标题"}`；未给时默认为原题名追加 `（副本）`，超过 128 字时截断原题名到 124 字再拼接。复制当前配置与条目（保留 `question_version` 与 `add_way`），新卷 `status='draft'`、`version=1`、`sort_no=0`、`last_validated_at=null`、新 ID；写审计 `copy`，成功 201 返回新管理员详情。已下架/待维护/已上架/草稿都可复制。

#### `POST /api/v1/admin/preset-papers/{id}/publish`

Body `{"expected_version": int}`。只允许 `draft`、`offline`、`maintenance`；`published` 返回 `409 PRESET_PAPER_STATE_INVALID`。先按版本锁检查 `expected_version`（不符 `409 PRESET_PAPER_VERSION_CONFLICT`），再执行 5.4 修复；若卷范围或条目仍需修复/未通过 5.3 校验，提交修复后返回 `422 PRESET_PAPER_INVALID`，`details.issues` 为校验问题数组，不改变 `published` 状态；通过则 `status='published'`、`version += 1`、写审计 `publish`，返回管理员详情与校验报告。`published` 的卷必须全部检查通过。

#### `POST /api/v1/admin/preset-papers/{id}/offline`

Body `{"expected_version": int}`。仅 `published` 可下架为目标 `offline`，`version += 1`，写审计 `offline`，返回管理员详情；其他状态返回 `409 PRESET_PAPER_STATE_INVALID`。已下架卷重复下架视为状态非法而非幂等成功。

#### `POST /api/v1/admin/preset-papers/{id}/validate`

无 Body（可选 `expected_version` 不要求）。执行 5.4 修复（已上架卷无可用替换时自动转 `maintenance`），然后按 5.3 计算校验报告并写审计 `validate`（actor 为管理员）；成功 200 返回管理员详情（条目为修复后结果）+ `replaced_count`、`invalid_count`。范围失效或仍有不可用题不报错，通过 `validation` 与 `status` 体现；但校验通过不代表自动发布。

#### `GET /api/v1/admin/questions`

管理员编排选题用。Query：`subject_id` 必填 UUID；`knowledge_point_id` 可选（按任一行程主/从考点匹配，`question_kp` 存在即可）；`question_type` 可选（仅五种客观题之一，其他值返回 `422 VALIDATION_ERROR`）；`difficulty` 可选；`search` 可选 ≤64 字（题干模糊搜索转义）；`page` 默认 1；`size` 默认 20、1—50。仅返回该课程、`is_deleted=false`、`status='active'`、`visibility='public'`、五种客观题，且主考点、章节、课程均启用的题目；按 `quality_score` 降序空值靠后、`created_at` 降序、`id` 升序；`knowledge_point_id` 筛选用 `question_kp` 任意关联匹配（不限于主考点）。响应 `{items, total, page, size}`，item 含 `question_id`、`type`、`stem`、`options`、`answer`、`analysis`、`error_cause_hint`、`difficulty`、`bloom_level`、`primary_knowledge_point{id,code,name}`、`version`、`quality_score`、`created_at`。不返回学生私有 `auto_passed` 题。

### 6.3 复用与影响面

- `errors.py` 注册以下映射：`PresetPaperNotFound`→404 `PRESET_PAPER_NOT_FOUND`；`PresetPaperUnavailable`→409 `PRESET_PAPER_UNAVAILABLE`；`PresetPaperVersionConflict`→409 `PRESET_PAPER_VERSION_CONFLICT`；`PresetPaperStateInvalid`→409 `PRESET_PAPER_STATE_INVALID`；`PresetPaperInUse`→409 `PRESET_PAPER_IN_USE`；`PresetPaperScopeInvalid`→422 `PRESET_PAPER_SCOPE_INVALID`；`PresetPaperItemInvalid`→422 `PRESET_PAPER_ITEM_INVALID`（`details.question_ids`）；`PresetPaperInvalid`→422 `PRESET_PAPER_INVALID`（`details.issues`）。
- `workbook_store.py` 抽出题目元数据与快照构造到共享模块（如 `backend/app/infrastructure/exercise_snapshot.py`），供自动组卷与预置卷共用，保持 `exercise_items.snapshot` 字段完全一致（预置卷额外 `paper_source`）；自动组卷行为与既有测试不变。
- `ExerciseItemView`/`exercise_schemas.py` 增加可选 `paper_source: str | None = None`，`exercise_store._map_item` 从快照读取 `paper_source`（无则 null）；前端 `ExerciseDetail` 类型同步可选字段，作答页在存在时显示标签“预置题”或“个人薄弱题”。
- `SqlAlchemyExerciseStore.submit` 末尾回写 `preset_paper_attempts`（同事务，按 `exercise_id`，无记录跳过）；`abandon` 不回写。
- `dependencies.py` 增加 `get_preset_paper_service`，每请求会话；`app.py` 注册两个 router（学生 router 与 admin router；`/admin/questions` 加到管理端 router 或独立 router，路径不与既有 `/admin/knowledge`、`/admin/review` 冲突）。
- `PresetPaperAttemptRecord` 不参与掌握度/错题/归因计算，只做预置卷统计与历史展示。

### 6.4 错误码汇总

| 状态 | 错误码 | 触发条件 |
|---|---|---|
| 400 | `IDEMPOTENCY_KEY_REQUIRED` / `IDEMPOTENCY_KEY_INVALID` | 开练缺少或格式非法 `Idempotency-Key` |
| 401 | 既有认证错误码 | 未登录/令牌失效 |
| 403 | `ADMIN_REQUIRED` | 非管理员访问 `/admin/*` |
| 404 | `PRESET_PAPER_NOT_FOUND` | 卷不存在；学生访问未上架/下架/待维护卷 |
| 409 | `IDEMPOTENCY_KEY_CONFLICT` | 同键不同请求 |
| 409 | `PRESET_PAPER_UNAVAILABLE` | 学生打开或开练时修复后已下架/范围失效/状态不再是已上架 |
| 409 | `PRESET_PAPER_VERSION_CONFLICT` | 管理员 `expected_version` 与当前版本不符 |
| 409 | `PRESET_PAPER_STATE_INVALID` | 编辑已上架卷；发布已上架卷；下架非已上架卷等非法状态迁移 |
| 409 | `PRESET_PAPER_IN_USE` | 删除已上架卷或已有 attempt 的卷 |
| 422 | `PRESET_PAPER_SCOPE_INVALID` | 保存/更新/复制时范围字段/卷种不匹配、课程/章节/考点停用或不属于课程、题型非法、模拟卷配比非固定值 |
| 422 | `PRESET_PAPER_ITEM_INVALID` | 条目指向不存在/跨课程/非客观题题目（`details.question_ids`） |
| 422 | `PRESET_PAPER_INVALID` | 发布校验未通过（`details.issues`） |
| 422 | `VALIDATION_ERROR` | 请求 Schema 校验失败（越界、缺字段、多余字段等） |

中文错误文案固定为对应异常定义中的 message；`ApiError` 沿用既有 `{code, message, trace_id, details?}` 结构。

## 7. 前端设计

### 7.1 路由与入口

- 学生路由（需登录）：`/preset-papers`（`name:"preset-papers"`，书架 `PresetShelfView.vue`）；`/preset-papers/:id`（`name:"preset-paper-detail"`，详情 `PresetPaperDetailView.vue`）。
- 管理路由（`meta.roles:["admin"]`）：`/admin/preset-papers`（`name:"admin-preset-papers"`，列表 `PresetManagementView.vue`）；`/admin/preset-papers/new`（`name:"admin-preset-paper-new"`，编排 `PresetPaperEditorView.vue`）；`/admin/preset-papers/:id`（`name:"admin-preset-paper-edit"`，同一编排组件编辑）。
- `AppShell.vue` 导航：学生可见在“自动组卷”后新增“预置练习册”链接；管理员可见在“题目审核”后新增“预置卷管理”链接。`StudentHomeView.vue` 在“自动组卷”卡片后新增预置书架入口卡片（标签“预置练习册”，标题“从成套预置卷开始，秒开练习”，按钮“进入预置书架”）；`AdminHomeView.vue` 增加预置卷管理入口卡片（“编排四类预置练习卷，校验后上架”）。
- 新增 `frontend/src/api/presetPapers.ts`：类型 `PresetKind`、`PresetStatus`、`PresetDifficulty`、`PresetPaperSummary`、`PresetPaperDetail`、`PresetPaperItemPreview`、`PresetValidationReport`、`PresetPaperAdminSummary`、`PresetPaperAdminDetail`、`PresetPaperSaveRequest`、`PresetPaperStartResult`、`AdminQuestionCandidate` 等，及 `listPresetPapers`、`getPresetPaper`、`startPresetPaper`、`listAdminPresetPapers`、`getAdminPresetPaper`、`createAdminPresetPaper`、`updateAdminPresetPaper`、`deleteAdminPresetPaper`、`copyAdminPresetPaper`、`publishAdminPresetPaper`、`offlineAdminPresetPaper`、`validateAdminPresetPaper`、`listAdminQuestions`；请求统一走 `apiClient.request`。
- 标签常量：卷种 `kp_drill` 考点专项、`chapter` 章节综合、`type_drill` 题型专练、`mock` 期末模拟；状态 `draft` 草稿、`published` 已上架、`maintenance` 待维护、`offline` 已下架；难度 `basic` 基础、`intermediate` 提高、`advanced` 综合；来源 `preset` 预置题、`personal_weak` 个人薄弱题。

### 7.2 学生书架 `/preset-papers`

- 标题区 `.section-label`“预置练习册”、`h1`“预置练习册书架”、说明“成套预置、秒开不调用模型；可按需追加我的薄弱题。”。
- 筛选条：课程（来自 `listTree()` 的启用课程，含“全部课程”）、卷种、难度、搜索输入（label“搜索预置卷”，占位“输入标题关键词”）；改变条件后回到第 1 页重新加载（搜索输入使用表单提交或防抖，不重复请求）。加载中 `role="status"`“正在加载预置练习册…”，失败 `role="alert"` 展示 `ApiError.message` 与“重新加载”按钮；无课程/无结果给出空态文案“当前条件下暂无可练预置卷。”，并可跳转 `/workbook/new`。
- 卡片网格：`<article class="preset-card">` 展示卷种标签、标题（链接到详情）、课程、简介（若有）、`共 {target_count} 题 · 预计 {est_minutes} 分钟`、难度配比文案 `基础 {b}% / 提高 {i}% / 综合 {a}%`、进度文案：未开始→“尚未练习”；有进行中→“进行中”；有已完成→“已完成 · 最近成绩 {correct}/{item_count}（{rate}%）”；`latest_score` 无则不显示成绩；无进行中且未完成但 `latest_attempt.exercise_status='abandoned'`→“已放弃”；按钮/链接“查看详情”（`RouterLink`），若有 `active_exercise_id` 显示“继续作答”链接到 `/exercises/{id}`。
- 分页与既有历史页风格一致（`total > size` 显示上一页/下一页）。

### 7.3 学生详情 `/preset-papers/:id`

- 加载详情（必要时后端自动修复）：标题区 `.section-label` 卷种标签、`h1` 标题、课程名、简介；失败 `role="alert"` 与“返回预置书架”/“重试”；`404`/`409 UNAVAILABLE` 显示对应 message。
- 信息区：题量、预估时长、难度配比（三项百分比）、范围（`chapter` 显示章节名，`knowledge_points` 显示考点编码+名称标签，最多全部列出）、进度与最近成绩（同书架口径）；若 `active_exercise_id` 显示提示条“你有一次进行中的练习。”与链接“继续作答”。
- 修复提示：`replaced_count > 0` 时显示 `role="status"` 提示“本卷已更新 {n} 道题。”；提示“本卷为预置题库卷，开练不调用模型，秒开且无生成成本。”。
- 设置练习条件区域：复选框“追加我的薄弱题”（默认勾选），勾选时显示数字输入框“追加题量”（label 关联，`min=0`、`max=10`、默认 5，步长 1；未勾选视为 0）；输入非法（非整数/越界）时禁用开始按钮并给出行内提示“追加题量须为 0 到 10 的整数。”；纯预置时按钮文案“开始练习”，追加时“开始练习（预置 + {n} 道薄弱题）”；提交中“正在创建…”，禁用重复点击。
- 预览题目列表：`ol` `aria-label="预置卷题目列表"`，逐题序号、题型中文、题干、难度、Bloom 中文、主考点编码；不渲染答案/解析。空状态（草稿发布后理论上无）显示“本卷暂无题目。”并禁用开始按钮。
- 开练：生成 16—64 位幂等键（`crypto.randomUUID().replaceAll("-","")`，回退 `Date.now().toString(36)`+随机后缀补齐 16 位）；条件变化时换新键；点击调用 `startPresetPaper(id, count, key)`；失败 `role="alert"` 显示 `ApiError.message`；`PRESET_PAPER_UNAVAILABLE` 时清空旧键并重新加载详情（展示下架/维护提示），其余失败保留同键供重试；成功 `router.push(\`/exercises/${created.exercise_id}\`)`。开练返回 `replaced_count > 0` 时也可在跳转前短暂/不阻断提示（详情已提示，不要求阻塞跳转）。

### 7.4 管理员列表 `/admin/preset-papers`

- 标题区 `.section-label`“管理空间”、`h1`“预置练习册管理”、说明“编排四类预置卷，校验通过后上架；已上架卷不可直接编辑。”；按钮“新建预置卷”跳 `/admin/preset-papers/new`。
- 筛选：课程、卷种、状态、搜索；加载/失败/空态同既有管理页；卡片列表（窄屏单列，宽屏表格或卡片网格，避免横向溢出）：标题、课程、卷种、状态标签、`题量 target_count`、`预估时长`、`版本 v{version}`、`排序 {sort_no}`、最近校验时间（`last_validated_at` 本地化或“尚未校验”）。
- 每项操作按钮（按状态显隐，均有可访问名称）：
  - “编辑”：`status !== "published"` 时可用，跳 `/admin/preset-papers/{id}`；“已上架”不显示编辑按钮。
  - “复制改卷”：调用 `copyAdminPresetPaper(id)` 成功后跳转新卷编辑页。
  - “校验”：调用 `validateAdminPresetPaper(id)`，成功后局部/整体刷新并展示提示 `role="status"`：`已更新 {replaced_count} 道题，仍有 {invalid_count} 道不可用题。` 或 `校验完成，全部通过。` / `校验完成，发现 {n} 个问题。`；若状态变 `maintenance` 列表刷新显示待维护。
  - “上架”：仅 `draft/offline/maintenance` 显示；调用 `publishAdminPresetPaper(id, version)`；成功后提示“已上架”；失败 422 `PRESET_PAPER_INVALID` 在 `role="alert"` 展示问题列表（`details.issues[].message` 或 `ApiError.message`），409 版本冲突提示并刷新列表。
  - “下架”：仅 `published` 显示；调用 `offlineAdminPresetPaper(id, version)`。
  - “删除”：仅 `draft/offline/maintenance` 显示；`window.confirm("确定删除这份预置卷吗？删除后不可恢复。")` 后调用删除；`409 PRESET_PAPER_IN_USE` 在 `role="alert"` 提示。
- 所有操作进行中禁用对应按钮并显示“处理中…”；成功后重新加载列表；页面整体错误 `role="alert"`。

### 7.5 管理员编排 `/admin/preset-papers/new` 与 `/admin/preset-papers/:id`

- 页面结构：标题区（新建“新建预置卷”/编辑“编辑预置卷”+ 卷标题）；返回列表链接；若编辑时卷状态为 `published` 显示只读提示与“复制改卷”入口（列表中已限制编辑，路由直达时也应提示并禁用保存）。
- 元数据表单（所有字段有 `<label for>`，中文标签）：
  - 标题（必填 1—128）、课程（启用课程下拉，来自 `listTree()`）、卷种（四选）、简介（textarea ≤1000）、题量（number 5—30，卷种变化时若用户未手动改过题量则填入该卷种默认值 15/20/15/30）、预估时长（number 1—600，默认题量×2）、排序值（number 0—9999）。
  - 按卷种条件显示：`kp_drill`→考点下拉（启用考点，按章节分组）；`chapter`→章节下拉（启用章节）；`type_drill`→题型下拉（单选/多选/判断/填空/代码填空）；`mock`→显示固定配比说明“期末模拟固定基础 50%、提高 35%、综合 15%”。切换课程时清空章节与考点选择；切换卷种时清空不再适用的章节、考点、题型选择。
  - 难度配比三输入框（基础/提高/综合百分比，0—100 整数，合计 100）；`mock` 时禁用并固定 50/35/15；非法合计时行内提示“三项配比须为非负整数且合计 100%。”并禁用保存。
- 题目编排区：
  - 候选题目筛选：考点（可选，当前课程启用考点）、题型（可选，含卷种限定题型）、难度（可选）、题干搜索（label“搜索题目”）；调用 `listAdminQuestions`，分页展示候选（题干、题型、难度、Bloom、主考点、质量分），加载/失败/空态；每项按钮“加入”（已在卷内时显示“已加入”并禁用）。
  - 已选题目列表：按当前顺序显示序号、题干、题型、难度、主考点、`add_way` 标签（手工/校验替换/待补题）；每项“上移”“下移”“移除”按钮（首项禁上移、末项禁下移，键盘可操作）；重新排序只更新本地列表，保存时按当前顺序提交。超过 50 题禁止加入并提示。
  - 页面提示草稿保存成功后的 `validation` 报告：显示通过/未通过、五类检查摘要、`issues` 逐条文案、题量实际/目标、覆盖率命中、难度实际/目标、重复对、不可用题序号。保存草稿成功 `role="status"`“草稿已保存。”并更新 `validation`；校验问题用 `role="alert"` 或带标题的问题列表展示（不阻断草稿保存）。
- 保存：新建调用 `createAdminPresetPaper(payload)`，返回后 `router.replace(\`/admin/preset-papers/${id}\`)` 并保留展示返回的校验报告；编辑调用 `updateAdminPresetPaper(id, {...payload, expected_version})`，成功后用响应更新表单与报告；版本冲突 `409 PRESET_PAPER_VERSION_CONFLICT` 显示“该预置卷已被更新，请刷新后再编辑。”并提供重新加载按钮；`422 PRESET_PAPER_SCOPE_INVALID`/`PRESET_PAPER_ITEM_INVALID` 显示错误信息（`details.question_ids` 可列出）。
  - 保存按钮文案“保存草稿”/“正在保存…”；校验按钮（编辑已有卷时）“校验并更新”，调用 `validateAdminPresetPaper(id)` 后用响应刷新条目顺序/元数据与校验报告（替换后的题目 ID 与版本来自服务端，需更新本地已选列表）；若本地存在未保存改动，先 `window.confirm` 提示“当前有未保存的改动，校验并更新会用服务端结果覆盖本地内容，是否继续？”再执行。新建未保存时只提示“保存草稿后由系统校验。”，不提供未持久化校验接口。
- 布局三档视口（1366 / 375 / 320）不横向溢出；表单字段在窄屏单列，已选题目操作按钮可换行，长题干自动换行。

### 7.6 作答页来源标签

- `ExerciseView.vue` 题卡头部（`current.seq` 附近）在 `current.paper_source` 存在时显示小标签“预置题”或“个人薄弱题”；其他来源不显示。`ExerciseDetail` 类型与 store 映射补齐可选 `paper_source`，既有非预置卷响应为 `null` 时不影响显示与测试。

### 7.7 样式

- 新增样式追加到 `frontend/src/styles/base.css`（放在现有 `@media (prefers-reduced-motion: reduce)` 之前）：`.preset-shelf`、`.preset-filters`、`.preset-card-grid`、`.preset-card`、`.preset-card__meta`、`.preset-progress`、`.preset-detail`、`.preset-detail__meta`、`.preset-conditions`、`.preset-items`、`.preset-item`、`.preset-validation`、`.preset-admin-list`、`.preset-admin-card`、`.preset-editor`、`.preset-editor__layout`、`.preset-candidates`、`.preset-item-actions`、`.preset-issue-list` 等；复用既有 CSS 变量、卡片/按钮/标签风格；`@media (max-width: 960px)` 与 `@media (max-width: 680px)` 单列/换行；确保 320px 无横向滚动、按钮文本不溢出。新增页面在 1366/375/320 三档视口验证。

## 8. 测试与验收

### 8.1 后端单元测试（`backend/tests/unit/test_preset.py`）

- 卷种配置校验：四种卷种的字段组合合法/非法；`target_count`、`est_minutes`、`sort_no` 边界；配比 0—100 且合计 100；模拟卷固定 50/35/15；`dominant_difficulty` 含并列规则。
- 校验报告：题量不符；考点专项 80% 边界（12/15 通过、11/15 不通过，且按 `target_count` 计算）；章节综合全部启用考点覆盖/缺失名单；题型专练混入其他题型；难度偏差恰好 0.10 通过、>0.10 不通过；重复检测相同 ID / 同哈希 / 余弦 0.85 与 0.8499 边界；可用性原因（删除/停用/非共享/版本变更/跨课程/题型不支持）；范围失效；`issues` 顺序与固定中文文案。
- 自动替换选择：候选按 `quality_score` 降序空值靠后、`created_at` 降序、`id` 升序取第一；排除当前卷所有题目（含失效题与已选替换题）；与有效题/已替换题的哈希及余弦去重；同主考点+同难度硬约束；无候选返回未替换；多条失效题按 `seq` 顺序依次替换且不选到前面已选的新题。
- 混合追加规则参数：`append_weak_count` 0/5/10/越界；`mode` 在追加数为 0 时为 `preset`；`existing_candidates` 去重在 `build_paper` 中的边界（默认空参不改变既有自动组卷结果）。
- 快照构造：预置题与追加题 `paper_source` 正确；`params_snapshot` 字段；`source_counts`。

### 8.2 后端集成测试（`backend/tests/integration/test_preset_paper_api.py`）

- 管理端 CRUD 与校验/上架：
  - 创建草稿（含条目与不含条目）、返回校验报告；`422 PRESET_PAPER_SCOPE_INVALID`（字段与卷种不匹配/章节停用/跨课程考点/模拟卷改配比/非法题型）；`422 PRESET_PAPER_ITEM_INVALID`（不存在/跨课程/非客观题）。
  - `PUT` 版本冲突 409、成功版本 +1、保留旧条目 `question_version`、新题记录当前版本；编辑已上架卷 409。
  - 上架强制校验：题量不足、覆盖不足、配比偏差、重复、题目停用分别返回 422 `PRESET_PAPER_INVALID` 且 `details.issues` 含对应问题；全部通过后 200 `status=published`。
  - 复制改卷生成 draft v1；排序字段生效；下架/重新上架；删除草稿/下架无 attempt 成功、已上架或有 attempt 409；审计日志按操作写入（create/update/copy/publish/offline/delete/validate/auto_replace）。
- 学生书架与详情：
  - 仅返回已上架且课程启用卷；按课程/卷种/主导难度/搜索（含 `%`、`_` 字面量转义）筛选；分页；按 `sort_no` 排序；草稿/待维护/下架不可见；非管理员访问 `/admin/*` 403。
  - 卡片进度：无 attempt、进行中、已提交的 `attempt_count/completed/latest_attempt/latest_score/active_exercise_id`；详情字段、条目不含答案/解析/错因提示；`404` 未上架/不存在。
- 开练与作答链：
  - 纯预置开练：校验 `Idempotency-Key` 必填/格式/冲突/过期重建/同键重放返回同 `exercise_id`（201）；落库 `exercises(source='preset_paper', offline_mode=true, kp_scope_hash NULL, status='ongoing')`、`exercise_items` 数量与顺序、`snapshot.paper_source='preset'`、`preset_paper_attempts(mode='preset', source_counts)`；不调用模型（测试中 fake provider 不被调用）。
  - 同一用户同卷不同键可创建多个进行中练习，各自 attempt 存在；提交练习后判分走既有链路，`attempts.correct_count/correct_rate/finished_at/duration_ms` 回写；历史接口来源 `preset_paper`；练习详情返回 `paper_source`；结果页正常。
  - 混合开练：预置题保持原序，追加题来自预置卷范围且按 mastery_driven 权重/难度层次，排除预置题、近 30 天已答，与预置题哈希/余弦去重，`paper_source='personal_weak'`，`mode='hybrid'`，`appended_count`/`source_counts` 正确；候选不足部分追加；`append_weak_count=0` 纯预置；`append_weak_count` 越界 422。
  - 并发同键只创建一个练习（可复用 workbook 并发测试方式）。
- 有效性修复：
  - 停用/删除/修订卷内题后学生打开详情：自动替换为同主考点同难度、共享可用、未在卷内、无重复的候选，`replaced_count` 与版本、`last_validated_at`、条目 `add_way='replaced'` 更新，返回 200；无可用替换时状态转 `maintenance`、自动下架，详情返回 409 `PRESET_PAPER_UNAVAILABLE` 且学生书架不再返回该卷；重复相似题不被选作替换；开练时同样修复并落库。
  - 管理员 `validate` 修复并返回报告；草稿无替换不自动改状态；`publish` 修复后仍不通过返回 422；已修订题不会选回原题新版本。
  - 修复后事务提交：验证下架/替换在返回错误后仍持久化（新会话读取状态为 maintenance）。
- 候选题目查询 `GET /api/v1/admin/questions`：仅 active+public 同课程启用主考点/章节客观题；可按考点（任意关联）、题型、难度、题干搜索筛选；排除私有 `auto_passed`、停用、停用考点、删除题；分页排序符合规则。
- 查询次数：书架列表固定 3 次查询；详情无修复与修复路径无 N+1（可用 SQL 计数断言，若实现引入额外合理查询需同步调整并在设计/测试说明）。

### 8.3 前端单元测试（Vitest）

- `frontend/src/api/presetPapers.test.ts`：请求方式、查询字符串构造、start 带 `Idempotency-Key` 与 body、管理员各方法路径与版本参数。
- `frontend/src/views/PresetShelfView.test.ts`：加载/失败重试/空态；筛选条件查询参数；卡片元数据、进度、最近成绩、继续作答链接；分页。
- `frontend/src/views/PresetPaperDetailView.test.ts`：加载、详情字段、范围标签、题目预览、`replaced_count` 提示；追加开关默认 5、0—10 边界与非法输入禁用；开始请求体、幂等键生成/条件变化换键/失败复用键/`PRESET_PAPER_UNAVAILABLE` 重载；成功跳转 `/exercises/:id`；进行中提示。
- `frontend/src/views/PresetManagementView.test.ts`：筛选/加载/错误；状态操作显隐；校验、上架（成功/422 问题列表/409 刷新）、下架、复制跳转、删除确认与 409 提示。
- `frontend/src/views/PresetPaperEditorView.test.ts`：卷种切换条件字段与默认题量；配比校验与模拟卷固定；候选题搜索与加入/禁用重复；上移下移移除；保存新建/更新传参（`expected_version`、`items` 顺序）；校验报告渲染；校验并更新刷新条目；版本冲突提示与重新加载；已上架只读。
- `frontend/src/router/index.test.ts`：新增学生路由需登录、管理路由需管理员角色与未登录跳转；`AppShell`/首页入口如需单独测试则补充。
- `frontend/src/views/ExerciseView.test.ts`：`paper_source` 存在时显示“预置题”/“个人薄弱题”，缺失不显示。

### 8.4 浏览器端到端（`frontend/e2e/preset-paper.spec.ts`）

- 准备：测试数据库；管理员登录；创建唯一课程/章节/考点；用确定性假 LLM 创建一个生成任务生成 10 道共享题（例如 10 道单选、基础难度；发布所有题为 `active+public`）。可复用现有 E2E 的 `createStudentAccount`、`loginAdmin`、登录与发布辅助函数；任务完成后按需空提交结束进行中练习，避免同范围活动练习约束。
- 管理端流程：进入 `/admin/preset-papers` → 新建预置卷：填写标题、课程、卷种“题型专练”、题型单选、题量 5、难度配比 `100/0/0`（测试自定义配比）→ 搜索并加入 5 道题 → 保存草稿 → 校验报告显示通过（题量 5、题型一致、配比 100/0/0、无重复）→ 返回列表 → 上架成功卡片显示“已上架”。
- 学生流程：新建学生登录 → 首页“预置练习册”入口 → 书架看到课程筛选、卷种/难度筛选、卡片题量/预估时长/已上架 → 点击详情看到卷信息与 5 道题且不含答案 → 追加开关默认 5，开始按钮发送 `POST /api/v1/preset-papers/{id}/start` 带 16—64 位 `Idempotency-Key` 与 `append_weak_count: 5` → 进入 `/exercises/{id}`，题卡显示来源标签（前 5 题“预置题”，追加题“个人薄弱题”），共 10 题 → 逐题选择首个选项并提交 → 结果页正确率与总分显示、练习历史来源“预置练习册”；再返回书架看到已完成与最近成绩。若追加题池不足则断言相应数量与 `mode`。
- 可访问性与布局：书架、详情、管理列表与编排页在 1366 / 375 / 320 视口检查无横向溢出（`scrollWidth <= clientWidth`）、关键按钮可键盘操作、标签/错误提示 `role=status`/`alert` 可见。

### 8.5 全量回归与完成定义

- 后端：`pytest -q` 全量通过；`ruff check app tests alembic` 通过；`mypy app` 通过（`strict=true`，源文件数随新增模块更新）。
- 前端：`npm run type-check`、`npm run build` 通过；`npm test -- --run` 全量通过。
- E2E：`npx playwright test --trace off` 全量通过（沙箱环境注意 trace 关闭）。
- 迁移：`alembic upgrade head` 与 `alembic downgrade -1` 在测试库可往返（或验证 `downgrade` 仅删除三张新表、不影响既有表）。
- 审查：独立只读审查分支差异并处理发现；记录 `docs/reviews/2026-12-23-preset-papers-review.md`；同步 README、交接文档（模块表、剩余路线、验证基线）与工作区日志。

## 9. 非目标与风险

### 9.1 明确不在本期

- Word/PDF 双卷导出（FR-09-03 至 05，含异步导出任务、下载鉴权、历史导出记录、Anki/Markdown）。
- “一键用 AI 补齐缺口”及缺口确认回写卷内（FR-26-04 后半），需要与生成/审核链路联合设计；本期管理员从现有共享题库手动补齐，保存/校验报告给出缺口提示。
- 学生端“导出”按钮与路由（需求中的 `POST /api/v1/preset-papers/{id}/export` 由导出模块实现；本期不返回占位成功）。
- 简答题及其他主观题型；预置题与追加题均只支持五种客观题。
- 手动调整既有自动组卷练习、自动组卷缺口补题回填（属 FR-09 后续模块）。
- 配置中心接入；`append_weak_count` 上限、默认配比与预估时长系数、校验阈值等先固定在领域常量，后续配置中心接入时注入而不改接口。
- 预置卷编辑题目内容本身（使用既有题目审核/维护能力）；预置卷只引用题目 ID 与版本。

### 9.2 风险与应对

- **GET 详情触发自动修复写库**：这是实现 FR-26-05 的必要行为；通过行锁、单事务、提交后再抛错、审计日志与版本递增保证可追踪；若未来引入缓存需同时考虑修复后的版本变化。
- **管理员与自动修复并发**：管理员编辑/发布使用 `expected_version` + 行锁；自动修复递增版本使过期编辑返回 409，避免静默覆盖。
- **题目版本变更导致卷内题大面积失效**：修复一次批量替换；无可用替换时自动下架待维护；后台提供“校验并更新”按钮和问题清单，运营可提前处理。
- **混合追加重复或越界**：复用自动组卷去重/候选过滤并在设计上强制 `prerequisite_links={}`；单测覆盖预置题哈希/余弦去重、近 30 天排除与范围外考点不追加；`type_drill` 追加题型与卷种一致。
- **E2E 数据依赖与耗时**：使用确定性假 LLM、单次生成 10 题，自定义 `100/0/0` 配比降低题量门槛；E2E 仅依赖本模块 API 与既有管理员生成/审核接口，不依赖真实模型。
- **查询复杂度**：书架列表固定 3 次查询、详情批量加载；替换候选一次批量查询；题目表和 `question_kp` 已有索引满足本模块规模。
- **历史数据与删除**：预置卷 attempt 引用卷与练习，删除限制已有 attempt 的卷，避免丢失练习历史；练习条目快照与卷内当前题解耦，题目后续变更不影响已提交练习。
- **文案与规范**：页面标题、按钮、错误提示使用固定中文，避免同功能多套说法；不泄露答案给未提交学生；所有写接口幂等或带版本校验。
