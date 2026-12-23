# 薄弱点推荐设计

日期：2026-12-23

状态：已确认（2026-12-23 修订：对齐多题型生成口径，删除 10 题单卡特例；用户确认采用混合配比 4/2/2/1/1）

> 修订说明：多题型生成已补齐并合并到 `master`——普通 `/generation-tasks` 已支持五种客观题、单题型 1–20、总量 5–20。原设计中「普通接口仍保持 1–5 题、仅为推荐入口开放 10 题」的单卡特例不再成立，本次删除该特例：推荐一键生成 10 题直接复用统一生成口径与 `question_counts`，不再为推荐设专属题量或创建分支。路径判定、理由文案、三条路径、幂等与并发设计保持不变。

## 1. 目标

在分层掌握度、知识图谱与已保存的前序归因之上，确定性计算每名学生的 Top 3 薄弱考点，为每个考点展示“补前驱、攻当前、巩固”三条路径及可解释理由，并支持对任一可用路径一键生成 10 题专项练习。

推荐本身不调用大模型，不修改掌握度、归因、错题或复习计划；生成题目仍复用现有 DeepSeek Flash 生成任务、质量闸门与任务组。

## 2. 已确认取舍

2026-12-23 与用户确认：

- 每个薄弱考点**展示三条路径**，按规则标出一条推荐路径；不适用路径置灰并说明原因，满足验收 A-16“Top 3 × 3 路径且每条带可解释理由”。
- 一键生成 **10 题**：直接复用普通生成任务口径（五种客观题、单题型 1–20、总量 5–20），10 题落在合法区间内，不再保留“仅推荐入口开放 10 题”的专属校验或专属限额；默认整任务超时保留由 90 秒调整为 180 秒，覆盖真实模型耗时（真实冒烟 15 题混合题约 47.6 秒）。
- “候选池足够时直接组卷”**留给 5.2 组卷模块**；本期 `start` 统一复用生成任务并返回 202，后续再接入 200 直接组卷分支。

本次修订另确定：

- 推荐一键生成 10 题的默认题型配比：单选 4、多选 2、判断 2、填空 1、代码填空 1（合计 10，落在五种客观题与 5–20 总量内）；三条路径复用同一配比，题型只由统一生成校验判断，推荐模块不额外放行或禁用题型。**用户已确认采用该混合配比**。
- 路径判定以 `0.60` 为干预口径：没有前驱薄弱归因时，目标层次或汇总掌握度低于 `0.60` 走“攻当前”，达到 `0.60` 但因近期正确率进入候选的走“巩固”。`0.40` 只在已保存的 `attribution` 里用于前驱比较，推荐模块不重新用 `0.40` 判断当前考点。
- 不新增表、不新增迁移。推荐结果在读取时按当前数据实时计算，不落库。

## 3. 可选方案

### 3.1 计算时机

- **读取时确定性计算（采用）**：每次 `GET /recommendations` 读取掌握度、近 14 天作答统计与已保存归因，纯函数计算并按稳定规则排序。推荐随最新学习数据变化，不需要缓存失效逻辑。
- 落库推荐表：需要定时任务与失效策略，数据滞后且增加表结构，不采用。

### 3.2 一键生成入口

- **复用统一生成口径（采用）**：`start` 按普通生成任务同一数据结构提交：`question_counts`（默认 4/2/2/1/1 共 10 题）、`knowledge_point_ids`（仅生成考点）、`bloom_levels`（解析后的层次）、`difficulty=None`；仓储层新增 `create_recommendation_task` 只承载 `source="recommendation"` 与推荐上下文，题量与题型校验直接复用统一规则（五种客观题、单题型 1–20、总量 5–20），不为推荐设置专属题量分支。
- 保留原「推荐专属 10 题、普通生成 1–5 题」单卡特例：多题型生成合并后普通生成已支持 5–20，该特例不仅多余，还会造成两条题量口径与两套测试，删除。
- 推荐入口允许用户自定义题型与数量：偏离“一键生成 10 题”的定位且需要新增表单交互，本期不采用；用户仍可在普通生成页自主选择题型与题量。
- 推荐只生成 1—5 题：与 FR-19-03“10 题”不一致，不采用。

### 3.3 路径展示

- **三条都展示并标注推荐（采用）**：满足需求与验收口径，学生可自行选择备选路径。
- 只返回判定出的一条：更简单，但不满足“Top 3 × 3 路径”的验收表述，不采用。

## 4. 判定规则

实现为 `domain/recommendation.py` 纯函数；输入不含数据库对象，便于字面值单测。

### 4.1 数据输入

对当前用户与启用课程（课程、章节、考点均为启用状态）中的每个考点：

- 允许的 Bloom 层次集合（按枚举顺序：记忆 `remember`、理解 `understand`、应用 `apply`、分析 `analyze`）；
- 各层次掌握度（缺失按初始值 `0.30` 计）；
- 该考点**最近 14 天**正式作答次数与正确率；正式作答指该用户的全部 `answer_records`（含复习），通过 `question_kp` 关联到考点。无样本时最近正确率为 `null`、样本数为 0；
- 该考点最近一次作答时间（不限 14 天），无作答按距今 30 天计；
- 该考点目标层次上**最近一条**带归因的作答记录中的 `attribution`（`current_kp_id` 与 `bloom_level` 同时匹配）。只读取，不重算、不修改。

“最近”统一按 `answer_records.created_at` 降序、`exercise_items.seq` 降序、`answer_records.id` 降序判定，保证同一次提交内多题共用时间戳时顺序稳定；最近 14 天窗口与最近一次作答时间使用同一排序口径。

### 4.2 目标层次与汇总掌握度

- 目标层次：按 Bloom 顺序取该考点**第一个未饱和**（掌握度 `< 0.80`）的允许层次；全部允许层次均饱和时取最后一个允许层次。
- 汇总掌握度 `overall`：该考点全部允许层次的掌握度算术平均，缺失层次按 `0.30` 计（与现有掌握度概览一致）。
- 目标层次掌握度 `mastery`：目标层次当前值，缺失按 `0.30` 计。

### 4.3 候选与打分

候选条件（满足其一）：

- `overall < 0.60`；
- 最近 14 天正确率存在且 `< 0.70`。

打分：

```text
score = 0.6 × (1 - overall)
      + 0.3 × recent_error_rate
      + 0.1 × min(days_since_last_practice, 30) / 30
```

- `recent_error_rate = 1 - recent_accuracy`；最近 14 天无作答按 `0` 计。
- 排序：`score` 降序 → `overall` 升序 → 课程顺序 → 章节顺序 → 考点顺序 → 考点 ID 升序；取前 3 个。
- 输出 `score` 保留三位小数，用于展示；排序使用未舍入原值。

### 4.4 路径判定

三条路径常量：`prerequisite`（补前驱）、`current`（攻当前）、`consolidate`（巩固）。

| 路径 | 适用条件（applicable） | 推荐优先级 |
|---|---|---|
| `prerequisite` | 目标层次最近一条归因的 `conclusion == "prerequisite_weak"`，且 `suspect_kp_id` 对应考点仍启用（课程、章节、考点均启用）并属于同一课程 | 最高 |
| `current` | 目标层次掌握度 `< 0.60` 或 `overall < 0.60` | 次之 |
| `consolidate` | 目标层次掌握度 `>= 0.60` 且最近 14 天正确率存在且 `< 0.70` | 最低 |

- 推荐路径取“适用路径中优先级最高者”，同一考点恰好标一条 `recommended=true`；候选集合内至少一条路径适用（由候选条件保证）。
- `prerequisite` 适用时仍可同时适用 `current`，但不改变推荐标记：归因判定前驱薄弱时优先推荐补前驱。
- 前驱是否有效只要求它在本次加载的启用考点集合内（课程、章节、考点均启用），不要求它自己满足候选条件或进入 Top 3；失效（停用、章节或课程停用、找不到）时 `prerequisite` 不适用并给出对应文案。
- 归因为 `self_weak`、`not_triggered`、`insufficient_data` 或没有同层归因时，`prerequisite` 不适用。

### 4.5 理由文案

全部由服务端固定模板与已量化数值生成，中文 Bloom 名称固定为记忆、理解、应用、分析；掌握度用两位小数，正确率用整数百分比。

| 路径 | 情形 | 文案 |
|---|---|---|
| `prerequisite` | 适用 | 直接使用该归因记录保存的 `reason` 原文（消费 `answer_records.attribution`） |
| `prerequisite` | 不适用，无同层归因或结论非前驱薄弱 | `暂未发现同层前驱归因证据，不需要先补前驱。` |
| `prerequisite` | 不适用，归因为前驱薄弱但前驱已停用或不存在 | `原归因前驱已停用或不存在，暂时不能补前驱。` |
| `current` | 适用，目标层次 `< 0.60` | `「{考点}」{层次}层掌握度 {mastery:.2f}，低于 0.60 干预阈值，建议集中攻当前考点。` |
| `current` | 适用，目标层次 `>= 0.60` 但 `overall < 0.60` | `「{考点}」汇总掌握度 {overall:.2f}，低于 0.60 干预阈值，建议集中攻当前考点。` |
| `current` | 不适用 | `「{考点}」{层次}层掌握度 {mastery:.2f}，不低于 0.60 干预阈值，无需集中攻当前考点。` |
| `consolidate` | 适用 | `「{考点}」{层次}层掌握度 {mastery:.2f} 已不低于 0.60，但近 14 天正确率仅 {accuracy:.0%}（{count} 次作答），建议巩固。` |
| `consolidate` | 不适用，目标层次 `< 0.60` | `「{考点}」{层次}层掌握度 {mastery:.2f} 低于 0.60，应先补强再巩固。` |
| `consolidate` | 不适用，近 14 天无作答 | `「{考点}」近 14 天没有作答记录，暂不建议巩固。` |
| `consolidate` | 不适用，正确率 `>= 70%` | `「{考点}」近 14 天正确率 {accuracy:.0%}，不低于 70%，暂无巩固必要。` |

考点顶层 `reason` 等于被标为推荐路径的理由。

### 4.6 各路径的生成范围

| 路径 | 生成考点 | 生成层次 | 题型配比 | 题量 |
|---|---|---|---|---|
| `prerequisite` | 归因中的 `suspect_kp_id` 对应考点 | 前驱允许该目标层次时用目标层次，否则取前驱允许层次中 Bloom 顺序最靠前的一层 | 单选 4、多选 2、判断 2、填空 1、代码填空 1 | 10 |
| `current` | 当前考点 | 目标层次 | 单选 4、多选 2、判断 2、填空 1、代码填空 1 | 10 |
| `consolidate` | 当前考点 | 目标层次 | 单选 4、多选 2、判断 2、填空 1、代码填空 1 | 10 |

难度使用现有“自动”口径（`difficulty=None`，创建任务时落到主考点参考难度）。`question_counts` 按固定顺序 `single_choice → multiple_choice → judge → fill_blank → code_fill` 保存与展开；生成题仍逐题经过现有自动校验，单题失败按统一口径部分成功收口。

## 5. 接口契约

### 5.1 查询推荐

`GET /api/v1/recommendations`，登录即可（学生与管理员同现有掌握度接口）。

可选查询参数 `subject_id`：传入时只在该启用课程内计算；不传时跨全部启用课程合并排序。

响应：

```json
{
  "generated_at": "2026-12-23T04:00:00+00:00",
  "items": [
    {
      "kp_id": "uuid",
      "kp_code": "loops.for",
      "kp_name": "for 循环",
      "subject_id": "uuid",
      "subject_name": "Python 程序设计",
      "chapter_id": "uuid",
      "chapter_name": "循环结构",
      "bloom_level": "understand",
      "mastery": 0.28,
      "overall": 0.31,
      "recent_accuracy": 0.4,
      "recent_sample_count": 5,
      "score": 0.612,
      "recommended_path": "prerequisite",
      "reason": "当前考点掌握度为 28%，前驱「循环基础」仅 25%，建议先补前驱。",
      "paths": [
        {
          "path": "prerequisite",
          "applicable": true,
          "recommended": true,
          "reason": "当前考点掌握度为 28%，前驱「循环基础」仅 25%，建议先补前驱。",
          "scope_kp_id": "uuid",
          "scope_kp_name": "循环基础",
          "bloom_level": "understand",
          "count": 10
        },
        {
          "path": "current",
          "applicable": true,
          "recommended": false,
          "reason": "「for 循环」理解层掌握度 0.28，低于 0.60 干预阈值，建议集中攻当前考点。",
          "scope_kp_id": "uuid",
          "scope_kp_name": "for 循环",
          "bloom_level": "understand",
          "count": 10
        },
        {
          "path": "consolidate",
          "applicable": false,
          "recommended": false,
          "reason": "「for 循环」理解层掌握度 0.28 低于 0.60，应先补强再巩固。",
          "scope_kp_id": "uuid",
          "scope_kp_name": "for 循环",
          "bloom_level": "understand",
          "count": 10
        }
      ]
    }
  ]
}
```

- 不适用路径仍返回，`applicable=false`；`prerequisite` 不适用时 `scope_kp_id`、`scope_kp_name`、`bloom_level` 为 `null`。
- 无候选时 `items` 为空数组，不报错。

### 5.2 一键生成专项练习

`POST /api/v1/recommendations/{kp_id}/start`

- 必须携带 `Idempotency-Key`，格式与现有生成/变式一致（16—64 位字母、数字、下划线或连字符）；缺失 400 `IDEMPOTENCY_KEY_REQUIRED`，格式错误 400 `IDEMPOTENCY_KEY_INVALID`。
- 请求体 `{"path": "prerequisite" | "current" | "consolidate"}`，拒绝多余字段。
- 成功返回 202，响应体沿用 `GenerationTaskCreatedResponse`：`task_id`、`exercise_id`、`status`、`queued`、`queue_position`。
- 错误：
  - 考点不存在、已停用或所属课程停用：404 `KNOWLEDGE_POINT_NOT_FOUND`；
  - 路径在当前数据下不适用（含启用考点不在当前推荐 Top 3，或跨用户请求时按请求者学情复核不适用）：409 `RECOMMENDATION_PATH_UNAVAILABLE`；
  - 同一用户已有进行中的生成、变式或推荐任务，或同一范围有未完成练习：409 `GENERATION_ACTIVE_SCOPE_EXISTS`；
  - 相同幂等键不同请求：409 `IDEMPOTENCY_KEY_CONFLICT`。

任务与练习落地：

- `generation_tasks.task_type = "generate"`，`task_group = "generation"`，复用 Worker、SSE、取消、用量与结果结构；
- 任务 `params` 采用普通生成同一结构：`subject_id`、`knowledge_point_ids`（仅生成考点）、`question_counts`（4/2/2/1/1）、`difficulty=None`、`bloom_levels=[解析后的层次]`，并追加 `recommendation_context`：`target_kp_id`（被推荐的考点）、`path`、`scope_kp_id`；`question_counts` 走统一校验，不新增推荐专属题量限制；
- 练习 `source = "recommendation"`，`status = "preparing"`，`total_count = 10`，`kp_scope_hash` 按生成考点集合（仅一个考点）写入，参与同范围未完成练习校验；
- 幂等操作名 `recommendation.create`，有效期 24 小时；请求哈希只覆盖请求方可控的入参：`kp_id`、`path`、题量 10、模型与来源，不包含服务端解析出的生成考点与层次。幂等重放直接返回首次创建的任务，不重新校验当前路径是否仍适用；生成范围以首次任务保存的 `recommendation_context` 为准。

## 6. 模块边界

后端新增：

- `app/domain/recommendation.py`：路径枚举、候选与打分、目标层次、三路径判定、固定文案模板、范围解析；
- `app/application/recommendation_ports.py`：数据集、考点指标、存储协议与异常；
- `app/application/recommendation_service.py`：查询用例、请求哈希与创建编排；
- `app/infrastructure/recommendation_store.py`：批量读取启用考点、掌握度、近 14 天统计、最近作答时间与最新归因；创建事务内复核路径、幂等与任务组限制；
- `app/interfaces/http/recommendations.py`、`recommendation_schemas.py`：路由与 Pydantic 模型（`extra="forbid"`）。

后端改动：

- `app/infrastructure/generation_store.py`：增加 `create_recommendation_task`，复用既有 `_begin_task_creation`、`_ensure_generation_task_group_available`、`_create_task_records` 与统一 `_prepare_command` 题型题量校验（五种客观题、单题型 1–20、总量 5–20）；不保留推荐专属 10 题放行分支，也不改普通生成校验；
- `app/interfaces/http/app.py`、`dependencies.py`、`errors.py`：注册路由、依赖与新异常映射；
- `app/core/config.py`、`.env.example`：`LLM_TASK_TIMEOUT_SECONDS` 默认 90 → 180。

前端新增：

- `src/api/recommendations.ts`：强类型接口；
- `src/views/RecommendationView.vue`：薄弱点推荐页（路径展示、理由、一键生成、加载/空/失败状态）。

前端改动：

- `src/router/index.ts`：新增 `/recommendations`；
- `src/components/AppShell.vue`：顶栏增加“薄弱点推荐”；
- `src/views/StudentHomeView.vue`：学习首页增加推荐入口卡片；
- `src/styles/base.css`：沿用现有令牌与类，仅补推荐页所需布局类。

不新增数据库迁移。历史练习来源已支持 `recommendation`。

## 7. 页面与交互

- 标题区：栏目“学情分析”，标题“薄弱点推荐”，说明“按掌握度、近 14 天正确率与已保存的前序归因，给出最值得先练的 3 个考点。”
- 状态：加载中用 `role="status"`；失败用 `role="alert"` 并提供重试；空列表显示引导文案，不伪造数据。
- 每个推荐考点一张卡片，展示排名、考点名称、课程与章节、目标层次中文名、掌握度、汇总掌握度、近 14 天正确率与样本数、推荐路径标签与推荐理由。
- 卡片内三条路径纵向排列：路径中文名、理由、状态标签；推荐路径高亮；不适用路径按钮禁用并说明原因；可用路径按钮文案“生成 10 道专项练习”，按钮下方辅助文案说明“含单选 4、多选 2、判断 2、填空 1、代码填空 1”。
- 点击生成：按“考点 + 路径”生成并保存幂等键；同一组合失败重试沿用原键，切换路径才换新键；提交中禁用按钮并显示“正在创建…”；成功后跳转 `/generate?task={task_id}`，复用现有 SSE 进度与题目展示。
- 失败在卡片附近用 `role="alert"` 展示服务端中文消息；保留当前页面数据。
- 375px 与 320px 下卡片与按钮改为单列，无横向溢出，焦点可见。

## 8. 并发与一致性

- 查询接口只读，不写任何表。
- 创建接口在单一事务内完成：先获取用户级 `pg_advisory_xact_lock`（与普通生成、变式共用 `{user_id}:generation-task-create` 锁键）→ 查幂等记录，命中且请求哈希一致直接返回首次结果（即使当前推荐数据已变化）→ 未命中则在同一事务内读取数据集、按纯规则复核 `kp_id` 与 `path` 适用性 → 检查生成任务组与同范围未完成练习 → 写练习、任务、幂等记录与审计日志。任一步失败整体回滚。
- 相同幂等键并发请求由咨询锁串行，只会创建一个任务；不同键但任务组已有进行中任务时返回 409。
- 推荐读取不修改 `masteries`、`mastery_history`、`answer_records`、`wrong_questions` 或复习计划。

## 9. 非目标

- 首页“今日待办”聚合（FR-19-01）、连续打卡天数与累计完成题量（FR-19-04），留待最简学情模块；
- 候选池足够时直接组卷（5.2 组卷模块，届时在 `start` 内接入 200 返回 `exercise_id`）；
- 推荐曝光/点击率埋点表与统计；
- 管理员端推荐视图；
- 用大模型生成推荐理由；
- 修改归因规则、掌握度算法或引入新迁移。

## 10. 测试与验收

- 领域单测（字面值）：候选条件边界、0.60 阈值、打分公式与排序、Top 3 截断、目标层次升层与全饱和、三路径适用性真值表、推荐优先级、前驱停用降级、无同层归因、固定文案数值、生成范围解析。
- 后端集成（真实测试库）：多考点查询与最近 14 天统计、最新归因只取同层、查询次数不随考点数增长；`start` 成功创建混合题型配比 10 题 `recommendation` 练习与 `generate` 任务（校验 `question_counts` 4/2/2/1/1、`total_count=10`、`source=recommendation`）、返回 202；幂等重放返回首次结果（含数据变化后重放）；同键不同请求 409；路径不适用 409；停用或不存在考点 404；跨用户对启用考点发起 `start` 按请求者学情复核，不适用时返回 409（启用考点全局共享，不按资源归属返回 404）；与进行中生成任务及同范围未完成练习冲突 409；普通 `/generation-tasks` 与推荐 `start` 均复用同一题量题型校验（例如总量 21、非法题型 `short_answer` 被拒绝），确认不存在推荐专属题量分支。
- 前端：接口类型与幂等键复用单测；页面加载、错误、空状态、三路径展示与禁用、点击生成跳转、失败提示单测（含角色与可访问标签）。
- Chromium E2E：真实后端与测试库，构造前驱薄弱与当前薄弱数据，验证 Top 3 排序、三路径理由与禁用态、一键生成后跳转进度页并出现题目、历史来源显示“薄弱点推荐”，并检查 375/320 无横向溢出。
- 全量后端 `pytest`、Ruff、mypy，前端 Vitest、类型检查、生产构建与 Chromium E2E。

## 11. 交付顺序

1. 提交本设计；
2. 编写实施计划；
3. 完成领域规则与单测；
4. 完成存储、服务、接口、生成任务接入与集成测试；
5. 完成前端接口、页面、导航与单测；
6. 浏览器闭环、全量验证、中文审查记录；
7. 合并 `master` 并推送，更新 `README.md` 与工作区记忆。
