# 错题本与间隔复习实施计划

> **给自动化执行者：** 使用 `superpowers:subagent-driven-development` 或 `superpowers:executing-plans`，步骤用 `- [ ]` 跟踪。

**目标：** 交付“正式答错自动入错题本 → 到期复习 → 答对推进/答错重置 → 连续两次答对移出”的完整学习闭环。

**架构：** 纯领域调度器决定间隔与状态；`0008` 新增错题和复习计划表；提交与复习在既有事务中同时写答案、掌握度和错题计划；Vue 页面提供错题管理与今日复习。

**技术栈：** Python、FastAPI、SQLAlchemy Async、Alembic、PostgreSQL、Vue 3、Pinia、Vitest、Playwright。

**设计：** `docs/superpowers/specs/2026-12-15-wrong-review-design.md`

## 全局约束

- Native 开发；仅新增 `0008_wrong_review`，降级不删除既有答案、掌握度与 pgvector。
- 注释、文档和用户文案使用汉字。
- 默认间隔 `[1,3,7,15]`；连续两次复习答对即 `mastered`，流程实际使用第 1、3 天。
- 普通练习答对不自动移除错题；手动移除只改状态，不改掌握度。
- 复习作答是正式 `answer_records(is_review=true)`，按当前规则更新全部关联知识点掌握度。
- 错题、计划、答案、练习、掌握度同事务提交；幂等与行锁防止重复。
- 失效题保留错题快照与解析，但取消 pending 计划并禁止继续复习。
- 页面沿用现有卡片、标签、表单和主色体系，不新增图表库。

## 审查重点

1. **调度边界**：首次 1 天、答对推进第 3 天、连续两次 mastered、答错重置、配置扩展不越界。
2. **事务与幂等**：正式提交错误与复习完成在同事务写答案/掌握度/错题/计划；并发只完成一次。
3. **状态重入**：重复答错累加重置；manual removed 不变掌握度；之后答错重新激活；普通答对不移除。
4. **失效题与隔离**：暂停/废弃取消待办但保留快照；跨用户错题、计划、复习均 404。
5. **统计与页面**：筛选分页、收藏错因、无 N+1、页面只显示本人数据且不提前泄露复习标准答案。

---

### Task 1：间隔复习纯规则

**文件：** `backend/app/domain/review_schedule.py`、`backend/tests/unit/test_review_schedule.py`

**接口：** `ReviewScheduleParams(intervals=(1,3,7,15),required_consecutive_correct=2)`；`WrongQuestionState`；`ReviewOutcome`；`first_plan_date(today)`、`apply_review_outcome(state,is_correct,today,params) -> ReviewOutcome`。

- [ ] 写失败测试：首次第1天；第1次答对进3天；第2次连续答对 mastered；答错重置第1天；自定义长序列不越界；状态与日期纯函数。
- [ ] 红灯运行。
- [ ] 实现纯状态机，不访问数据库。
- [ ] 单测、Ruff、mypy 后提交 `feat: add spaced review scheduler`。

---

### Task 2：错题与复习数据库迁移

**文件：** `0008_wrong_review.py`、`infrastructure/wrong_review_models.py`、`alembic/env.py`、`tests/integration/test_wrong_review_migration.py`

**接口：** `WrongQuestionRecord`、`ReviewPlanRecord`，按设计第 2 节字段、唯一键、部分唯一 pending 索引和查询索引。

- [ ] 写失败迁移往返测试，验证唯一键、pending 唯一、FK、降级后既有数据与 pgvector 保留。
- [ ] 红灯。
- [ ] 实现模型与迁移。
- [ ] 迁移测试、Ruff、mypy 后提交 `feat: persist wrong questions and review plans`。

---

### Task 3：错题查询、手动操作与失效题处置

**文件：** `application/wrong_review_ports.py`、`infrastructure/wrong_review_store.py`、`infrastructure/review_store.py`、`tests/integration/test_wrong_review_store.py`

**接口：**

- `list_wrong_questions(user_id,status,kp_id,error_cause,from_date,to_date,search,favorite,page,size)`；
- `today_reviews(user_id,today)`；
- `set_favorite`、`set_error_cause`、`remove_wrong_question`；
- `cancel_plans_for_question(question_id)` 在审核停用/废弃事务中调用。

- [ ] 写失败测试：筛选/分页/收藏/错因/搜索/排序；列表固定次数批量查询；手动移除不改掌握度并取消计划；停用/废弃取消 pending、保留错题快照；用户隔离。
- [ ] 红灯。
- [ ] 实现查询与状态写入，复用当前 session 事务。
- [ ] 定向测试、Ruff、mypy 后提交 `feat: manage wrong questions and unavailable items`。

---

### Task 4：正式提交自动入本与复习完成事务

**文件：** 修改 `infrastructure/exercise_store.py`、`wrong_review_store.py`、`application/wrong_review_ports.py`；新建 `tests/integration/test_wrong_review_submission.py`

**接口：**

- `WrongReviewStore.record_wrong_answer(answer_record,exercise_item,today)`：正式答错 upsert 错题、取消旧 pending、创建第 1 天计划。
- `WrongReviewStore.finish_review(plan_id,user_id,answer,duration,idempotency_key,request_hash,today)`：创建 `wrong_review` 练习/条目与快照、判分、答案记录、全部关联知识点掌握度、计划完成、错题推进/重置与幂等记录。

- [ ] 写失败事务测试：首错创建；再错累加并重置；普通答对不移除；复习答对两次 mastered；答错重置；重复同键回放；并发计划只完成一次；提交/复习任一步失败整体回滚；复习掌握度更新全部关联知识点。
- [ ] 红灯。
- [ ] 实现事务集成；复用判分与 `SqlAlchemyMasteryStore`，不复制公式；答案写入与错题更新原子化。
- [ ] 定向测试、现有作答/掌握度回归、Ruff、mypy 后提交 `feat: process wrong answers and review outcomes`。

---

### Task 5：错题与今日复习 API

**文件：** `interfaces/http/wrong_review.py`、`wrong_review_schemas.py`、`dependencies.py`、`app.py`、`errors.py`；`tests/integration/test_wrong_review_api.py`

**接口：**

- `GET /api/v1/wrong-questions`
- `PUT /api/v1/wrong-questions/{id}/remove`
- `PUT /api/v1/wrong-questions/{id}/favorite`
- `PATCH /api/v1/wrong-questions/{id}`
- `GET /api/v1/review/today`
- `POST /api/v1/review/{plan_id}/finish`（要求 Idempotency-Key）

- [ ] 写失败 API 测试：owner 隔离 404、筛选分页、收藏/移除/错因、今日不含标准答案、复习提交返回判分/掌握度变化/下次日期、幂等头校验、失效题不可复习。
- [ ] 红灯。
- [ ] 实现路由、严格请求模型、稳定错误映射与安全响应白名单。
- [ ] API测试、Ruff、mypy 后提交 `feat: expose wrong question and review api`。

---

### Task 6：前端错题本与今日复习

**文件：** `api/wrongReview.ts`、`stores/wrongReview.ts`、`views/WrongReviewView.vue`、`components/wrong-review/ReviewQuestionCard.vue`、路由/导航/样式与测试。

**接口：**

- `/wrong` 两个标签：错题本、今日复习；
- API 类型与调用；仓库筛选、分页、收藏、移除、错因、提交复习；
- 真实 radio/checkbox 按题型渲染，今日复习从不返回标准答案。

- [ ] 写失败 API/仓库/组件测试：筛选、分页、收藏与移除、失效题下架标记、复习作答提交、结果与下次日期、错误处理、旧请求丢弃。
- [ ] 红灯。
- [ ] 实现页面；错题本显示题干摘要、考点、错误次数、状态、时间与下架标记；今日复习显示题目并提交后展示对错/解析/掌握度变化/下次日期；移动端单列无溢出。
- [ ] 全量前端单测、类型、构建后提交 `feat: add wrong question and review workspace`。

---

### Task 7：浏览器闭环、文档、审查与合并

**文件：** `frontend/e2e/wrong-review.spec.ts`、`README.md`、`docs/reviews/2026-12-15-wrong-review-review.md`

- [ ] E2E 使用假 LLM 生成并提交错题，确认自动进入 `/wrong`；验证收藏与手动移除；为使到期可控，用测试辅助 API/数据库种子或可控 Clock 创建到期计划，浏览器完成第 1 次答对并看到下次日期，再完成第 2 次答对并看到移出错题。
- [ ] README 记录 0008、调度规则、API、手动移除不改掌握度、失效题处置和变式不在范围。
- [ ] 后端 pytest/Ruff/mypy、前端单测/类型/构建/全量 E2E；截图 1366/375、320 溢出、自审并发与事务，Important 先补失败测试再修。
- [ ] 中文审查报告，提交后推送、master ff-only 合并并推送，保持干净和 `docs/imports/` 不动。

## 自审记录

- 设计覆盖：调度、迁移、自动入本、复习事务、失效题、API、页面与闭环均有任务。
- 类型一致：调度输出驱动错题状态与 review_plans；复习复用判分/掌握度/幂等契约。
- 风险覆盖：五个审查重点均由纯规则、PostgreSQL、API、组件或 E2E 验证。
