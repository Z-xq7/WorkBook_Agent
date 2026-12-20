# 练习作答与客观判分设计

日期：2026-12-15

## 1. 背景与目标

生成体验已经能让学生看到已就绪题目，公共化审核已经能治理共享题，但学生尚不能在页面作答、保存草稿或获得服务端判分。

本阶段完成 Day 11 的完整纵切：

1. 持久化逐题草稿、疑难题标记和耗时；
2. 提供本题库最终六种题型统一作答结构，实际实现单选、多选、判断、填空、代码填空五种客观题处理器；
3. 整卷提交时由服务端使用题目不可变快照判分；
4. 提交使用 `Idempotency-Key`，提交后锁定不可修改；
5. 支持放弃练习、结果回看和本人练习历史；
6. 交付答题页、结果页、历史页及从生成页进入作答的完整路径。

成功标准：生成者可以从已就绪题目开始答一份练习，刷新后恢复草稿，提交后看到正确结果，重复提交不改变数据，其他用户无法读取或操作。

## 2. 范围与非目标

### 2.1 本阶段包含

- 数据库迁移 `0006_exercise_attempts`：`answer_drafts`、`answer_records`；
- 五种客观题领域处理器与注册表；
- 草稿保存、疑难题标记、整卷提交、放弃；
- `GET /api/v1/exercises` 历史列表；
- 扩展 `GET /api/v1/exercises/{id}` 供答题页读取本人草稿和当前状态；
- `POST /api/v1/exercises/{id}/draft`；
- `POST /api/v1/exercises/{id}/submit`；
- `POST /api/v1/exercises/{id}/abandon`；
- `GET /api/v1/exercises/{id}/result`；
- `/exercises/:id` 答题页、`/exercises/:id/result` 结果页、`/history` 历史页；
- 提交幂等、整卷锁定、刷新恢复、越权隔离和浏览器端到端验证。

### 2.2 本阶段不包含

- 分层掌握度更新、错题本、间隔复习与变式；
- 简答题 Embedding/LLM 参考评分与代码执行判分；
- AI 提示、追问、学生题目反馈；
- 草稿冲突合并、多端实时协同；
- 公共题库浏览、组卷、预置卷和导出；
- 审核修改后手动重判；
- 除新作答表之外的配置中心或任务系统。

## 3. 约束与不变量

- 所有练习接口严格按当前用户过滤；他人练习统一返回 `404 EXERCISE_NOT_FOUND`。
- 判分始终使用服务端持久化 `exercise_items.snapshot`，不读取题目当前正文或当前答案。
- 判分分母必须是 `SELECT count(*) FROM exercise_items WHERE exercise_id=...`，绝不使用 `exercises.total_count`。
- 客户端只提交作答内容；不接受客户端给出的对错、得分、标准答案、题目版本或耗时统计得分。
- 提交、结果、草稿、放弃均不可修改 `exercise_items.snapshot`。
- 仅 `exercises.status=ongoing` 可以提交；`preparing` 尚未生成完成、`abandoned` 已放弃、`submitted` 已锁定，均不能开始新的判分。提交后为 `submitted` 且永久锁定。
- 重复提交不能产生第二条 `answer_records`、不能改变正确数、不能覆盖既有答案。
- 允许空答提交：未作答题目按空答判错，但仍进入完整分母与结果。
- 草稿写入只允许当前用户、属于该练习的条目和 `ongoing` 状态；已提交、已放弃、准备中练习拒绝写草稿。
- 页面沿用 `prototype/` 与现有设计 token，不引入新主题、组件库或图表库。

## 4. 方案选择

### 方案 1：完整作答纵切（已选择）

一次完成持久化、五种客观判分器、接口、答题/结果/历史页面。

- 优点：形成真实可验收的“生成 → 作答 → 判分 → 回看”闭环，数据结构按六种题型预留。
- 代价：需要一次迁移并同时验证并发提交、浏览器自动保存和多页状态。
- 选择理由：现有题目已经带不可变快照与练习条目，继续拆开会让用户始终无法真正使用题目。

### 方案 2：只做后端接口与判分

- 优点：核心边界集中、实现量较小。
- 代价：学生没有作答界面，闭环无法演示。
- 未选择理由：不符合“完整可用路径”的阶段交付原则。

### 方案 3：只实现单选题

- 优点：范围最小。
- 代价：多选、判断、填空的提交结构与判断器以后仍要补齐，测试和接口容易返工。
- 未选择理由：题目 Schema 已按最终题型建立，作答契约也应一次稳定。

## 5. 数据库设计

### 5.1 `answer_drafts`

逐题保存当前用户草稿与疑难题标记。

- `exercise_id uuid NOT NULL`，外键练习，`ON DELETE CASCADE`；
- `exercise_item_id uuid PRIMARY KEY`，外键练习条目，`ON DELETE CASCADE`；
- `user_id uuid NOT NULL`，外键用户；
- `answer jsonb NOT NULL DEFAULT '{}'`；
- `marked_for_review boolean NOT NULL DEFAULT false`；
- `duration_ms integer NULL`，非空时不得小于 0；
- `updated_at timestamptz NOT NULL`。

索引：`(user_id, exercise_id, updated_at DESC)`。条目标识全局唯一，因此以 `exercise_item_id` 为主键；写入前仍校验它属于当前用户和练习。

### 5.2 `answer_records`

保存正式提交后的逐题作答，供本阶段结果读取及后续掌握度、错题本复用。

- `id uuid PRIMARY KEY`；
- `user_id uuid NOT NULL`、`question_id uuid NOT NULL`、`exercise_item_id uuid NOT NULL`；
- `answer jsonb NOT NULL`；
- `is_correct boolean NOT NULL`；
- `score numeric(4,3) NOT NULL`，范围 0–1，本阶段客观题为 0 或 1；
- `error_cause varchar(24) NULL`，本阶段不自动推测；
- `difficulty varchar(16) NOT NULL`、`bloom_level varchar(16) NOT NULL`，取自题目快照；
- `attribution jsonb NULL`，后续回填；
- `is_review boolean NOT NULL DEFAULT false`；
- `duration_ms integer NULL`；
- `created_at timestamptz NOT NULL`。

唯一约束 `exercise_item_id` 保证一条练习条目最多一条最终记录；索引 `(user_id, created_at DESC)` 与 `(exercise_item_id)`。答题快照仍只在 `exercise_items.snapshot`，答案记录不复制正文。

迁移降级只删除两张新表，不修改已有题目、练习或 pgvector。

## 6. 作答契约

统一客户端答案结构：

```json
{
  "keys": ["A"],
  "judge_value": null,
  "blanks": ["用户填空"],
  "text": null
}
```

- 单选/多选使用 `keys`，服务端忽略重复并按集合判分；
- 判断使用 `judge_value`；
- 填空/代码填空使用 `blanks`，每一项对应一个空；
- 简答预留 `text`，本阶段不实现其评分；
- 其余位置留空。请求模型拒绝额外字段和超长度值。

空答统一表示为全部为空；用户提交空对象、空数组或省略该题都按空答处理。

## 7. 判分领域

新增纯领域模块 `domain/grading.py`：

```text
GradeResult(score: float, is_correct: bool, normalized_answer: dict)
QuestionTypeHandler.grade(snapshot, submitted_answer, policy) -> GradeResult
```

注册表按 `QuestionType` 分派，主流程不写题型 `if` 链。处理器：

| 题型 | 规则 |
|---|---|
| 单选 | `keys` 集合必须恰好等于标准单个键 |
| 多选 | 顺序无关；默认全对得 1，错选/漏选得 0；接口保留 `multiple_partial_credit=False` 策略参数，配置系统以后开启半分 |
| 判断 | `judge_value` 必须等于快照布尔答案 |
| 填空 | NFKC 归一化、去首尾空白、合并连续空白、大小写不敏感；每空命中该空等价答案集合 |
| 代码填空 | NFKC、去首尾空白、合并连续空白；保持大小写；每空命中等价集合，不执行代码 |
| 简答 | 抛出 `UnsupportedGradingType`，不伪装成已支持 |

任一空未命中即整题 0；空答必为 0。得分固定区间 `[0,1]`，不进行浮点负分或超分。

## 8. 后端用例与接口

### 8.1 练习详情与历史

`GET /api/v1/exercises/{id}` 保留只读题干/选项，并增加：

- 顶层 `status`、`submitted_at`、`item_count`；
- 每项 `draft_answer`、`marked_for_review`、`draft_updated_at`；
- 答题阶段不返回正确答案、解析和错因提示；
- 提交后的详情返回 `submitted=true` 与每项 `is_correct`，仍不返回标准答案；标准答案与解析由结果接口统一返回。

`GET /api/v1/exercises?status=&page=&size=` 返回本人历史：

```json
{
  "items": [
    {
      "id": "uuid",
      "subject": {"id": "uuid", "code": "python", "name": "Python 程序设计"},
      "source": "generation",
      "status": "submitted",
      "item_count": 3,
      "answered_count": 3,
      "correct_count": 2,
      "started_at": "ISO8601",
      "submitted_at": "ISO8601"
    }
  ],
  "total": 1,
  "page": 1,
  "size": 20
}
```

`answered_count` 根据正式记录或非空草稿计算，不能使用 `total_count`。

### 8.2 草稿与标记

`POST /api/v1/exercises/{id}/draft`

```json
{
  "item_id": "uuid",
  "answer": {"keys": ["A"], "judge_value": null, "blanks": [], "text": null},
  "marked_for_review": true,
  "duration_ms": 12000
}
```

同一用户同一条目按主键 upsert，返回 `saved_at`。请求事务锁定练习并验证 owner、`ongoing` 和条目归属；标记改变也立即保存。草稿写入不判分、不更新 `correct_count`。

### 8.3 整卷提交

`POST /api/v1/exercises/{id}/submit`

请求头必须有符合既有规则的 `Idempotency-Key`。

```json
{
  "answers": [
    {
      "item_id": "uuid",
      "answer": {"keys": ["A"], "judge_value": null, "blanks": [], "text": null},
      "duration_ms": 12000
    }
  ]
}
```

规则：

- item 不得重复、不得属于其他练习；answers 最多等于该练习实际条目数；
- 请求中缺失的条目使用该用户已保存草稿，没有草稿则按空答；
- 先校验幂等记录；提交事务使用练习行锁，因此并发提交只能有一个执行判分；
- 请求摘要按 `item_id` 排序后规范化；选项键排序，填空顺序保持语义，避免相同答案因列表顺序不同误报冲突；
- 判分逐项读取不可变快照并调用注册表；
- 在单事务内创建全部 `answer_records`、更新 `exercise_items.answer/is_correct/duration_ms`、设置 `status=submitted`、`submitted_at`、`correct_count`、写 `idempotency_records(operation='exercise.submit')`；
- 总题量是实际条目数；如果因并发新增条目导致题量与页面不同，以提交事务内锁定后实际条目为准；
- 已提交且相同键相同请求返回原响应；相同键不同摘要返回 `409 IDEMPOTENCY_KEY_CONFLICT`；不同键重复提交直接按已有答案记录返回结果，不改变任何数据；
- 已放弃练习返回 `409 EXERCISE_STATE_INVALID`。

返回结果结构即 `8.5` 的完整结果。

### 8.4 放弃练习

`POST /api/v1/exercises/{id}/abandon`

仅所有者且 `preparing/ongoing` 可放弃，更新为 `abandoned`、清空 `submitted_at/correct_count`，不创建答案记录、不计分。已提交返回 `409 EXERCISE_STATE_INVALID`，重复放弃返回当前 `abandoned` 结果。

### 8.5 结果

`GET /api/v1/exercises/{id}/result`

仅所有者且已提交可读；未提交返回 `409 EXERCISE_NOT_SUBMITTED`。响应：

```json
{
  "exercise_id": "uuid",
  "subject": {"id": "uuid", "code": "python", "name": "Python 程序设计"},
  "correct_count": 2,
  "total": 3,
  "started_at": "ISO8601",
  "submitted_at": "ISO8601",
  "items": [
    {
      "item_id": "uuid",
      "seq": 1,
      "type": "single_choice",
      "stem": "题干快照",
      "options": [{"key": "A", "text": "选项快照"}],
      "submitted_answer": {"keys": ["A"]},
      "is_correct": true,
      "score": 1.0,
      "correct_answer": {"correct_keys": ["A"]},
      "analysis": "快照解析",
      "error_cause_hint": "快照错因提示",
      "duration_ms": 12000
    }
  ]
}
```

`total` 明确来自实际条目数；结果页面禁止重新用 `total_count` 计算百分比。

## 9. 后端模块边界

- `domain/grading.py`：作答值对象、处理器协议、五种注册处理器和注册表；
- `application/exercise_ports.py`：草稿/提交/放弃/结果/历史命令与视图、稳定异常；
- `application/exercise_service.py`：编排草稿、幂等键哈希、提交与结果；
- `infrastructure/exercise_store.py`：练习行锁、草稿 upsert、快照读取、记录与最终状态原子写入；
- `interfaces/http/exercise_schemas.py`、`exercises.py`：请求响应与错误映射；
- 复用现有 `idempotency_records`、用户鉴权和会话工厂，不建立单独提交表。

## 10. 前端设计

### 10.1 答题页 `/exercises/:id`

```text
练习作答                         已保存 14:32
1 / 3                [标记疑难]  [上一题] [下一题]

循环结构 · 单选题 · 基础
题干内容……
○ A 选项甲
● B 选项乙
○ C 选项丙
○ D 选项丁

[保存草稿]                       [提交整卷]
```

- 题号导航展示已答、未答、疑难题标记；正式提交通知后锁定。
- 单选/多选/判断渲染选项控件，填空/代码填空按快照空数渲染文本输入；客户端不计算对错。
- 每次选择或输入后 500ms 自动调用草稿接口，连续修改重置计时器；切换题目前立即保存上一题。
- “标记疑难”独立立即保存；保存状态明确显示“正在保存 / 已保存 / 保存失败，可重试”。
- 刷新恢复服务端草稿、标记与耗时；页面卸载清理计时器。
- “提交整卷”先统计未答项并确认，允许空答提交；提交中禁用控制。
- 提交幂等键在首次提交生成，网络结果未知时保留，确认成功或明确开始新练习后更换；页面刷新后若练习已提交，直接进入结果页，不重新发送提交。
- 放弃练习二次确认，成功后返回历史。
- 服务端返回非本人或不存在统一显示不存在，不暴露 ID 归属。
- 简答题若意外出现只显示“本阶段暂不支持在线评分”，不提供伪造分数。

### 10.2 结果页 `/exercises/:id/result`

- 顶部展示 `correct_count / total`、开始与提交时间、本卷题量。
- 逐题卡片展示快照题干、选项、学生答案、标准答案、对错、得分、解析、错因提示与耗时。
- 正确/错误使用现有绿色/红色语义 token；不引入图表库。
- 不包含掌握度变化、错题本按钮或 AI 追问。

### 10.3 历史页 `/history`

- 顶栏为学生增加“练习记录”；生成完成题目卡增加“开始作答”链接。
- 列表显示课程、来源、状态、已答/题量、正确题数与时间。
- `ongoing` 进入答题页，`submitted` 进入结果页，`abandoned/preparing` 标明不可继续。
- 支持状态筛选与分页；移动端转卡片，无横向溢出。

### 10.4 视觉与可访问性

- 延续 `prototype/exercise.html`、`result.html` 的布局意图和现有白底/浅灰/`#4f46e5`/白卡片体系。
- 所有选项使用真实单选框/复选框并有字段集说明；题号导航按钮有当前状态文本。
- 保存状态和提交结果使用 `aria-live`，错误使用 `role="alert"`。
- 375px/320px 单列；固定提交栏不遮挡内容；触控目标不少于 44px。

## 11. 错误与并发

- `EXERCISE_NOT_FOUND`：不存在、非本人；
- `EXERCISE_STATE_INVALID`：已提交/已放弃不能写草稿或放弃，放弃后不能提交；
- `EXERCISE_NOT_SUBMITTED`：尚无结果；
- `EXERCISE_INVALID_ANSWER`：答案结构、条目归属或重复项非法，422；
- `UNSUPPORTED_GRADING_TYPE`：简答题等没有可用客观处理器，422；
- `IDEMPOTENCY_KEY_REQUIRED/INVALID/CONFLICT`：提交请求头错误；
- 并发提交使用练习行锁；先提交者写正式结果，后提交者读取锁定后的已提交状态返回同一结果或幂等冲突。

## 12. 测试与验收

### 12.1 领域与持久化

- 五种处理器矩阵：正确、错误、空答、多选漏选/错选/顺序、判断、全角/半角、大小写、多空等价、代码空白与大小写；
- 注册表遇到简答抛出不支持；
- 迁移升级、约束、唯一索引、降级再升级，保留已有练习和 pgvector；
- 草稿 upsert、标记、耗时校验、越权、已提交/已放弃拒绝写入；
- 提交分母与实际条目数一致；即使人为把 `total_count` 改成更大值，成绩仍按条目数计算；
- 缺失提交项回落到草稿或空答；请求项不得跨练习/重复；
- 成功提交在单事务写答案记录、更新条目与练习并写幂等记录；
- 重复/并发提交不产生重复记录、不改变正确数、不覆盖答案；
- 放弃不产生答案记录；结果接口只对所有者且已提交开放；
- 历史计数来自真实条目与草稿/记录；题目审核修改后结果仍读原快照。

### 12.2 前端与浏览器

- API 类型/序列化、仓库幂等键、草稿防抖、刷新恢复、未答确认；
- 组件按单选/多选/判断/填空/代码填空渲染，提交体结构正确；
- 历史状态与分页、结果分数按服务端 total 显示；
- Chromium 真实流程：“生成 2 题 → 开始作答 → 选项与标记自动保存 → 刷新恢复 → 空答确认 → 整卷提交 → 结果详情 → 历史可见 → 提交后不可修改”；
- 重复提交由后端集成与浏览器刷新结果验证；
- 1366px/375px 截图、320px 无横向溢出、键盘焦点与触控；
- 后端全量 pytest、Ruff、mypy；前端全量单测、类型检查、构建和全部 E2E 回归。

## 13. 交付

- `0006_exercise_attempts` 迁移、五种判分处理器与完整后端测试；
- 答题、结果、历史页面及从生成页进入作答的入口；
- README 与中文审查报告；
- 分任务提交并快进合并 `master`，未实现范围不写入完成说明。
