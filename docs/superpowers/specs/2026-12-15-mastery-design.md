# 分层掌握度设计

日期：2026-12-15

## 1. 目标

在学生完成客观题整卷提交后，按“该题关联的全部知识点 × 题目 Bloom 层次”更新掌握度，保存更新前后值、公式参数快照和历史，并提供学生掌握度总览与考点历史页面。

本阶段交付：

- `masteries` 与 `mastery_history` 持久化；
- 可独立测试、可回放的纯 BKT 简化算法和滑窗辅助值；
- 多焦点题的每个关联知识点都参与更新，一次作答会有多条掌握度变化；
- 提交事务内的原子掌握度更新；
- 掌握度总览、历史 API 与 `/mastery` 页面；
- 提交结果中返回本次掌握度变化。

## 2. 范围与边界

不包含错题本、间隔复习、前序归因结果、薄弱点推荐排序、管理端批量重算任务、人工赋值与配置中心页面。本阶段只提供阈值常量与快照，供后续模块直接使用。

## 3. 核心不变量

- 每道题按 `question_kp` 中该题关联的全部知识点和 `answer_records.bloom_level` 更新多个目标单元；主考点标记只保留题目语义，不缩小掌握度更新范围。
- 同一 `(answer_record_id, knowledge_point_id, bloom_level)` 最多产生一条 `mastery_history`，练习幂等重放不会重复更新。
- `answer_records`、`masteries`、`mastery_history` 与练习终态在同一数据库事务中提交；任一失败整次提交回滚。
- 掌握度只能由作答记录更新，不提供学生或管理员直接改值接口。
- 单元位置由 `(user_id, knowledge_point_id, bloom_level)` 唯一确定，BKT 值限定 `[0.05, 0.95]`，滑窗正确率限定 `[0,1]`。
- 0.8 仅表示层次饱和；0.6 仅表示推荐候选项；0.4 仅表示归因候选，不混作“掌握/未掌握”二元判定。

## 4. 算法

### 4.1 参数

`MasteryParams` 默认值：

- 初值 `p_init=0.30`
- 学习增益 `p_transit=0.15`
- 失误率 `p_slip=0.10`
- 猜测率：单选 `0.25`、多选 `0.10`、判断 `0.50`、填空/代码填空 `0.05`
- 难度权重：基础 `0.8`、提高 `1.0`、进阶 `1.2`
- 滑窗 `window_n=5`、衰减 `window_decay=0.85`
- 饱和阈值 `0.80`、推荐候选阈值 `0.60`、归因候选阈值 `0.40`
- 值边界 `[0.05, 0.95]`

参数随每次历史写入 `params_snapshot`，以后调整默认值不影响历史回放解释。

### 4.2 观测更新

当前值 `p` 为已有掌握度，首次作答从 `0.30` 开始。

答对：

```text
p_obs = p * (1 - slip) / [p * (1 - slip) + (1 - p) * guess]
p_new = p_obs + (1 - p_obs) * transit * difficulty_weight
```

答错：

```text
p_obs = p * slip / [p * slip + (1 - p) * (1 - guess)]
p_new = p_obs
```

最后截断到 `[0.05, 0.95]`。任何分母必须由合法参数保证大于 0。

### 4.3 滑窗

更新后读取该用户、目标知识点、Bloom 层最近 `window_n` 条正式作答记录（通过 `question_kp` 关联该知识点的全部题目，包含本次，按 `created_at DESC,id DESC`），按最新项 `i=0` 计算：

```text
window_rate = Σ(decay^i * correct_i) / Σ(decay^i)
```

滑窗只用于展示与后续连续掌握判断，不参与 BKT 主值更新。

### 4.4 并发

`masteries` 带 `version`。更新按当前版本执行条件 UPDATE：

```text
UPDATE masteries SET value=..., window_rate=..., version=version+1
WHERE id=... AND version=:current_version
```

零行受影响时重新读取并最多重试 3 次。首次记录使用唯一三元组插入；唯一冲突后回读并按版本更新。三次后仍冲突则提交事务失败，保证不丢失本次作答。

## 5. 数据库迁移 `0007_mastery`

### 5.1 `masteries`

- `id uuid PRIMARY KEY`
- `user_id`、`knowledge_point_id` 外键，非空
- `bloom_level varchar(16)`，只允许四层
- `value numeric(4,3)`，0–1
- `window_rate numeric(4,3) NULL`，0–1
- `version integer NOT NULL DEFAULT 1`
- `updated_at timestamptz NOT NULL`
- 唯一 `(user_id, knowledge_point_id, bloom_level)`
- 索引 `(user_id, updated_at DESC)`、`(knowledge_point_id)`

### 5.2 `mastery_history`

- `id uuid PRIMARY KEY`
- `user_id`、`knowledge_point_id`、`answer_record_id` 外键，非空
- `bloom_level varchar(16)`
- `before_value numeric(4,3)`、`after_value numeric(4,3)`
- `window_rate numeric(4,3)`
- `params_snapshot jsonb NOT NULL`
- `created_at timestamptz NOT NULL`
- 唯一 `(answer_record_id, knowledge_point_id, bloom_level)`，索引 `(user_id,knowledge_point_id,bloom_level,created_at DESC)`

降级只删除两张掌握度表，不修改 `answer_records`、题目或 pgvector。迁移前已存在的历史答案不回填；后续新增提交原子更新，未来管理端重算可从历史记录完整回放。

## 6. 提交集成

在 `exercise_store.submit` 的现有事务内：

1. 写入每条 `answer_records` 并 `flush` 获得标识；
2. 按 `question_kp` 读取该题关联的全部知识点及 Bloom 层次；
3. 按知识点稳定顺序，对每个关联知识点调用 `SqlAlchemyMasteryStore.apply_answer(record, kp_id, question_type)`；
4. 分别更新 BKT 值、滑窗和版本，为每个关联知识点写一条 `mastery_history`；
5. 所有题完成后写练习终态与幂等记录。

同一份练习中同一考点/层次的连续题目按 `seq` 串行更新；整卷中第一次更新读取初值，第二次读取第一条更新后的值。

`ExerciseResultView` 增加 `mastery_changes`：每题按关联知识点产生多条，包含知识点 ID/编号/名称、Bloom 层、更新前后值。幂等重放从 `mastery_history` 关联原 `answer_records` 返回相同变化，不再次计算。

## 7. 接口

### 7.1 掌握度总览

`GET /api/v1/mastery`

只读取当前用户。返回启用课程下所有启用考点，按课程、章节、考点顺序：

```json
{
  "subjects": [
    {
      "id": "uuid",
      "code": "python",
      "name": "Python 程序设计",
      "knowledge_points": [
        {
          "id": "uuid",
          "code": "loops.break",
          "name": "break 语句",
          "overall": 0.3,
          "answered_count": 0,
          "is_recommendation_candidate": true,
          "levels": [
            {
              "bloom_level": "understand",
              "value": 0.3,
              "window_rate": null,
              "version": 0,
              "is_saturated": false,
              "is_attribution_candidate": true,
              "answered_count": 0,
              "updated_at": null
            }
          ]
        }
      ]
    }
  ]
}
```

未作答层次返回初值 0.30、版本 0、无更新时间；考点 `overall` 是允许层次等权平均。`answered_count` 按正式 `answer_records` 通过全部关联知识点与 Bloom 计数，同一作答会计入其关联的每个考点；草稿与放弃练习不计入。

### 7.2 考点历史

`GET /api/v1/mastery/{knowledge_point_id}/history?page=1&size=20`

仅当前用户，按 `created_at DESC,id DESC` 返回：

- `id`、`bloom_level`、`before_value`、`after_value`、`window_rate`、`params_snapshot`、`created_at`；
- 关联题目 ID、题干摘要（来自作答练习快照可只显示关联题目 ID，避免跨时间拼接当前题文）；
- `is_positive`（`after_value >= before_value`）。

非本人数据不暴露，考点不存在返回 `404 KNOWLEDGE_POINT_NOT_FOUND`；无历史返回空列表。

## 8. 模块边界

- `domain/mastery.py`：参数、常量、纯 BKT 更新、置信度范围、滑窗计算；
- `application/mastery_ports.py`、`mastery_service.py`：总览/历史视图与端口；
- `infrastructure/mastery_store.py`：事务内更新、版本重试、总览与历史聚合；
- `exercise_store.py` 仅在提交事务内调用掌握度写入，不复制公式；
- `interfaces/http/mastery.py` 与 schemas：登录用户只读接口；
- 复用 `answer_records`、`question_kp`、知识树与现有鉴权。

## 9. 前端

### 9.1 `/mastery` 掌握度总览

- 顶栏为学生与管理员提供“掌握度”入口；页面按课程/章节分组的考点卡。
- 每个考点展示综合值、已作答次数、四个 Bloom 层水平条与数值；未作答层显示“尚未作答 · 初值 30%”。
- 图例明确：80% 饱和、60% 推荐候选、40% 归因候选；不显示“已掌握/未掌握”的二元文案。
- 支持课程筛选与“仅看推荐候选”；数值变化用中性主色，不制造红绿成绩评价。
- 无图表库，使用原生进度条与现有卡片 token。

### 9.2 历史

- 点击考点打开右侧历史抽屉，显示更新时间、层次、`before → after`、滑窗正确率与变化方向。
- 历史分页；无历史展示解释与“去生成练习”入口。
- 375px/320px 抽屉全屏、无横向溢出、按钮触控≥44px。

### 9.3 结果页变化摘要

`/exercises/:id/result` 顶部增加“本次掌握度变化”，逐条显示 `考点 · 层次  before → after`；无变化时不显示。

## 10. 错误与降级

- 非登录用户 401；
- 历史考点不存在 404；
- 题目关联知识点映射为空或参数非法属于数据完整性错误，回滚整次提交，不写入部分答案；
- 掌握度并发版本冲突最多重试 3 次，仍失败则整次提交失败并能安全幂等重试；
- 页面总览失败显示可重试错误，不展示旧用户数据。

## 11. 测试与验收

### 11.1 领域与数据库

- 正确/错误单步手算值与边界测试；
- 各题型 guess、三档难度权重、多题连续手算；
- 滑窗最近 5 条、衰减顺序、空历史；
- 0.8、0.6、0.4 阈值边界；
- 多关联考点的每个知识点都更新；同一卷同 kp/层连续两次串行更新；
- 提交事务成功同时写答案、掌握度和历史；任何步失败整体回滚；
- 幂等/并发提交不重复历史，版本冲突重试成功，三次冲突报可控错误；
- 总览未作答初值、已答过滤、overall 等权、历史排序分页与用户隔离；
- 迁移升级、约束、索引、降级再升级，保留已有作答记录。

### 11.2 前端与浏览器

- 总览初值、作答后值、阈值标记、课程筛选、推荐候选过滤；
- 历史抽屉分页与前后值；
- 结果页掌握度变化；
- Chromium 真实流程：“生成两题同考点/层次 → 提交一题对一题错 → 查看掌握度值、滑窗与两条历史 → 结果页显示两次变化 → 刷新状态保持”；
- 1366/375 截图、320px 溢出、键盘与触控；
- 后端全量 pytest、Ruff、mypy；前端全量单测、类型检查、构建和全部 E2E。

## 12. 交付

- `0007_mastery`、纯算法、提交事务集成、总览/历史 API；
- `/mastery` 页面与结果页变化摘要；
- README、中文审查报告、完整回归并快进合并 `master`。
