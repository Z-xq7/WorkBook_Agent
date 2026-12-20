# 错题本与间隔复习设计

日期：2026-12-15

## 1. 目标与范围

本阶段完成 Day 13：

- 正式作答错误自动进入本人错题本；
- 错题按考点、错因、时间筛选与搜索，支持收藏和手动移除；
- 默认间隔序列 `[1,3,7,15]` 天；
- 到期复习列表与直接作答；
- 复习答对推进间隔，连续两次答对标记 `mastered` 并移出错题；
- 复习答错重置到第 1 天；
- 失效题（停用/废弃）在错题本显示下架、移出待复习计划，历史快照可看；
- `/wrong` 页面包含错题本与今日复习两个工作区。

不包含错因自动推断、变式题生成、AI 提示/追问、预置卷与学情图表。

### 1.1 已确认规则取舍

严格遵循 FR-07-05：连续两次复习答对即 `mastered`，因此默认流程实际走到第 3 天完成；`[1,3,7,15]` 作为可配置序列保留，未来调整掌握条件后无需改状态机。

手动移除只将 `status` 改为 `removed`，不修改掌握度；之后该题再次在正式练习中答错时可重新激活。

复习中的正式作答遵循现行掌握度规则：更新题目关联的全部知识点。

## 2. 数据模型

### 2.1 `wrong_questions`

- `id uuid PRIMARY KEY`
- `user_id`、`question_id` 外键，非空；
- `last_exercise_item_id`、`last_answer_record_id` 外键，记录最近错误快照与作答；
- `wrong_count int NOT NULL DEFAULT 1`；
- `error_cause varchar(24) NULL`，本阶段可由学生选择标签，默认空；
- `interval_round int NOT NULL DEFAULT 0`；
- `consecutive_correct int NOT NULL DEFAULT 0`；
- `status varchar(16) NOT NULL`：`active | mastered | removed`；
- `is_favorite bool NOT NULL DEFAULT false`；
- `last_wrong_at`、`created_at`、`updated_at`；
- 唯一 `(user_id, question_id)`。

索引 `(user_id,status,last_wrong_at DESC)`、`(user_id,question_id)`。

### 2.2 `review_plans`

- `id uuid PRIMARY KEY`
- `user_id`、`wrong_question_id`（CASCADE）外键；
- `round int NOT NULL`，对应计划间隔序号；
- `due_date date NOT NULL`；
- `status varchar(16) NOT NULL`：`pending | completed | cancelled`；
- `completed_at timestamptz NULL`；
- `answer_record_id uuid NULL`，完成后关联正式作答；
- 唯一 `(wrong_question_id,round)`；
- 部分唯一索引 `(wrong_question_id) WHERE status='pending'` 保证每题最多一个待办；
- 索引 `(user_id,status,due_date)`。

迁移 `0008_wrong_review` 降级只删除两张新表，不修改答案、掌握度或 pgvector。

## 3. 领域规则

`ReviewScheduleParams(intervals=(1,3,7,15), required_consecutive_correct=2)`。

### 3.1 正式练习提交

在现有提交事务对每条错误答案调用错题仓储：

1. 不存在记录时创建 `active`、`wrong_count=1`、`consecutive_correct=0`、`interval_round=0`；
2. 已存在时 `wrong_count += 1`、状态改回 `active`、重置连续正确与轮次；
3. 保存最近错误条目与作答；
4. 取消该题所有 `pending` 计划；
5. 若题目当前仍为 `auto_passed/active`，创建 `round=1`、`due_date=today + intervals[0]` 的新计划；
6. 同一题在提交中出现一次，因此不会重复累加。

答对不自动移除错题，只有复习结果或学生手动操作改变状态。

### 3.2 到期复习

只返回当前用户：

- wrong status=`active`；
- pending plan 的 `due_date <= today`；
- 关联题目当前状态为 `auto_passed` 或 `active`。

按到期日、最近错误时间、计划 ID 稳定排序。

### 3.3 完成一次复习

`POST /api/v1/review/{plan_id}/finish`

要求 `Idempotency-Key`，请求包含 `answer` 与 `duration_ms`。

事务：

1. 锁定 pending 计划并确认 owner 和题目有效；
2. 从该错题最近错误条目复制题目快照，创建 `exercise(source='wrong_review', total_count=1)` 与一个 `exercise_item`；
3. 使用现有题型注册表与标准答案判分；
4. 写 `answer_records(is_review=true)` 并更新关联全部知识点掌握度；
5. 计划置 `completed`、写 `completed_at` 与 `answer_record_id`；
6. 回写错题：
   - 答对：`consecutive_correct += 1`；达到 2 则 `mastered` 并取消未来 pending；否则 `interval_round += 1`，新建下一轮计划，到期日 `today + intervals[round]`；
   - 答错：`wrong_count += 1`、`consecutive_correct=0`、`interval_round=0`，创建第 1 天计划；
7. 写幂等记录，返回判分、掌握度变化、下一到期日或 `mastered` 状态。

幂等重放直接返回首次结果，不重复创建练习、答案、掌握度历史或计划。计划已 completed/cancelled 且没有对应幂等记录返回 `409 REVIEW_PLAN_NOT_AVAILABLE`。

### 3.4 手动操作

- `PUT /wrong-questions/{id}/remove`：active/mastered -> removed，仅改错题状态并取消 pending 计划；不改掌握度；removed 幂等返回。
- `PUT /wrong-questions/{id}/favorite`：body `{favorite: boolean}`，不改学习数据。
- `PATCH /wrong-questions/{id}`：允许修改 `error_cause` 为四个枚举值或 null，不影响掌握度。

## 4. 失效题处置

管理员停用或废弃题目时，在同一审核事务中把该题所有用户的 pending 复习计划置 `cancelled`，不删除错题记录。

错题列表仍返回该记录，附 `question_available=false` 与最近错误快照；不能进入今日复习和提交复习。手动移除仍可用。

## 5. 查询接口

### 5.1 错题列表

`GET /api/v1/wrong-questions?status=active&knowledge_point_id=&error_cause=&from=&to=&search=&favorite=&page=&size=`

只返回当前用户，默认 `status=active`。响应含错题 ID、题目 ID、题干摘要、选项、最近错误答案、正确答案、解析、关联知识点、错误次数、连续正确、轮次、状态、收藏、题目是否可用和时间。列表通过批量查询最多固定次数加载关联，不做逐题 N+1。

### 5.2 今日复习

`GET /api/v1/review/today`

返回到期计划、题目快照、选项、关联知识点、当前轮次和到期日；不返回标准答案，避免提前泄露。

## 6. 前端

`/wrong` 页面两个标签：

- “错题本”：筛选/搜索、收藏、修改错因、手动移除；失效题置灰并显示“题目已下架”，仍可展开最近快照。
- “今日复习”：题卡逐题作答，提交后显示对错、解析、掌握度变化与下次复习日期；全部完成显示空状态。

采用现有浅灰页面、白色卡片、`#4f46e5` 主色和真实单选/复选控件；375/320px 单列无溢出，错误与保存状态使用 `aria-live`。顶栏增加“错题复习”，首页提供入口。

## 7. 模块边界

- `domain/review_schedule.py`：间隔推进、重置、是否掌握、下一到期日纯规则；
- `application/wrong_review_ports.py`、`wrong_review_service.py`；
- `infrastructure/wrong_review_store.py`：错题/计划查询与事务写入；
- 练习提交事务调用错题记录方法；审核停用/废弃事务调用计划取消；
- 复用现有判分、题目快照、答案记录、掌握度写入和幂等记录。

## 8. 错误与并发

- 非本人错题/计划统一 404；
- `REVIEW_PLAN_NOT_AVAILABLE`：计划已取消/完成或非 pending；
- `EXERCISE_INVALID_ANSWER`、`UNSUPPORTED_GRADING_TYPE` 复用；
- `IDEMPOTENCY_KEY_REQUIRED/INVALID/CONFLICT` 复用；
- 计划行锁与幂等唯一键确保并发完成只写一次；
- 提交失败整事务回滚，包括错题、复习计划、练习与掌握度。

## 9. 测试与验收

- 纯规则：首次 1 天、答对推进 3 天、连续两次答对 mastered、答错重置、可配置最长序列；
- PostgreSQL：错误自动入本/重复错误累加/答对不自动移除/手动移除不改掌握度/再错激活；
- 复习完成：正确推进、错误重置、幂等重放、并发单胜者、计划失效、题目下架取消待办；
- 掌握度：复习正式作答更新全部关联知识点；
- 查询：筛选分页、收藏、错因、搜索、失效题、用户隔离、无 N+1；
- 前端组件与 Chromium：提交错题 → 错题本出现 → 手动移除/再错 → 到期今日复习（测试可通过注入日期）→ 答对推进 → 第二次答对移出；
- 全量后端、静态、前端单测/构建/E2E、截图与安全扫描；
- 迁移升级、降级、再升级并保留已有数据与 pgvector。

## 10. 交付

迁移 `0008_wrong_review`、领域/仓储/API、提交与审核集成、`/wrong` 页面、README 和中文审查报告；分任务提交并合并 master。
