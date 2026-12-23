# 薄弱点推荐实施计划

日期：2026-12-23

对应设计：`docs/superpowers/specs/2026-12-23-recommendation-design.md`（已确认，混合配比 4/2/2/1/1 共 10 题）

分支：`codex/recommendation`（基线 `master` 3fdfc31）

约束：只用 `deepseek-flash`；注释、文案、提交说明中文；不新增迁移（`masteries`、`answer_records.attribution`、`kp_relations`、`exercises.source=recommendation` 均已存在）；不触碰 `docs/imports/`；写操作必须幂等；前端改动需在 1366 / 375 / 320 三档视口无横向溢出。

## Task 1: 领域规则与单元测试（先写失败测试）

**文件**

- 新建 `backend/app/domain/recommendation.py`
- 新建 `backend/tests/unit/test_recommendation.py`

**内容**

- `RecommendationPath`：`prerequisite` / `current` / `consolidate`，优先级按枚举顺序；TOP 3；窗口 14 天；正确率阈值 0.70；干预阈值 0.60、归因阈值 0.40 读取 `AttributionConclusion` / `MasteryParams` 既有常量；练习配比 4/2/2/1/1 共 10 题。
- 输入 `RecommendationPointState`（考点/课程/章节、顺序、允许层次、各层次掌握度、近 14 天正确/样本数、最近作答时间、各层最新归因快照）与 `StoredAttribution`（conclusion、suspect_kp_id、reason）。
- 纯函数 `recommend(points, *, now, subject_id=None)`：
  - 目标层次 = Bloom 顺序第一个掌握度 `<0.80` 的允许层次，全饱和取最后一个；
  - `overall` = 允许层次均值（缺失按初始 0.30）；
  - 候选 = `overall <0.60` 或近 14 天正确率存在且 `<0.70`；
  - `score = 0.6*(1-overall) + 0.3*recent_error_rate + 0.1*min(days_since_last_practice,30)/30`，无近 14 天作答错误率按 0，无作答天数按 30；
  - 排序 `score` 降序 → `overall` 升序 → 课程/章节/考点顺序 → 考点 ID 升序，取前 3，输出 `score` 四舍五入三位、排序用原值；
  - 三路径适用条件与推荐优先级（前驱薄弱 > 攻当前 > 巩固），前驱不适用时 `scope_kp_id/scope_kp_name/bloom_level` 为 `null`；
  - 理由文案按设计 4.5 固定模板（掌握度两位小数、正确率整数百分比、Bloom 中文名）；前驱路径直接使用归因保存的 reason 原文；
  - 路径范围：前驱路径生成 `suspect_kp_id` 对应考点、目标层次不在其允许层次时取其 Bloom 最靠前允许层次；其余生成当前考点目标层次；三条路径都输出配比与 `count=10`。

**测试**

- 字面值用例覆盖：候选边界（0.60 / 0.70）、目标层次升层与全饱和、打分公式与排序、Top 3 截断、三路径适用性真值表、推荐优先级、前驱停用/不存在降级、无同层归因、固定文案数值、`subject_id` 过滤、配比常量。
- 运行：`python -m pytest tests/unit/test_recommendation.py -q`，先红后绿。

## Task 2: 应用层、存储与接口

**文件**

- 新建 `backend/app/application/recommendation_ports.py`：数据集、存储协议、异常（考点不存在、路径不适用）。
- 新建 `backend/app/application/recommendation_service.py`：查询用例（调用领域函数并输出响应）、创建请求哈希（覆盖 `kp_id`、`path`、题量 10、模型与来源）、模型白名单校验。
- 新建 `backend/app/infrastructure/recommendation_store.py`：
  - 只读批量加载启用课程/章节/考点、用户掌握度、近 14 天每考点作答统计、每考点最近作答时间、每考点每层次最近一条匹配 `current_kp_id`+`bloom_level` 的归因；查询次数固定，不随考点数增长。
  - `create_recommendation_task`：用户级咨询锁 → 幂等记录（`recommendation.create`，24 小时）命中即重放或 409 → 同事务加载数据集并重算推荐、复核 Top 3 与路径适用性 → 用统一 `_prepare_command` 校验考点/层次/题型配比 → 写练习（`source=recommendation`、`total_count=10`）、`generate` 任务（`task_group=generation`）、幂等记录与审计日志；冲突复用任务组与未完成练习校验。
- 新建 `backend/app/interfaces/http/recommendations.py` 与 `recommendation_schemas.py`：`GET /api/v1/recommendations?subject_id=`、`POST /api/v1/recommendations/{kp_id}/start`（严格请求体、Idempotency-Key 16—64 校验、202 复用 `GenerationTaskCreatedResponse`）。
- 修改 `app/interfaces/http/dependencies.py`、`app.py`、`errors.py` 注册依赖/路由/异常映射（404 `KNOWLEDGE_POINT_NOT_FOUND`、409 `RECOMMENDATION_PATH_UNAVAILABLE`）。

**测试**

- 新建 `backend/tests/integration/test_recommendation_api.py`：多考点查询与统计、最新归因取同层且校验 current_kp_id、查询次数固定、start 创建 10 题混合配比任务与 recommendation 练习、幂等重放（数据变化后仍返回首次任务）、同键不同请求 409、路径不适用 409、跨用户/停用考点 404、任务组及同范围练习冲突 409、统一校验拒绝非法配比（无推荐专属分支）。
- 运行：`python -m pytest tests/integration/test_recommendation_api.py -q`。

## Task 3: 前端接口与页面

**文件**

- 新建 `frontend/src/api/recommendations.ts`：强类型路径/条目/响应与 `getRecommendations(subjectId?)`、`startRecommendation(kpId, path, idempotencyKey)`。
- 新建 `frontend/src/views/RecommendationView.vue`：加载中 `role=status`、失败 `role=alert` 可重试、空态引导；Top 3 卡片（排名、考点、课程/章节、目标层次中文名、掌握度/汇总掌握度/近 14 天正确率与样本数、推荐路径与理由）；三路径纵向展示（中文名、理由、推荐/可用/不适用标签，不适用按钮禁用并说明原因，可用按钮“生成 10 道专项练习”及配比提示）；按“考点+路径”复用/切换幂等键，提交中禁用，成功后跳 `/generate?task=...`，失败在卡片附近 `role=alert` 展示服务端中文消息。
- 修改 `frontend/src/router/index.ts`（`/recommendations`）、`src/components/AppShell.vue`（导航“薄弱点推荐”）、`src/views/StudentHomeView.vue`（学习首页推荐入口卡片）、`src/styles/base.css`（推荐页与入口所需样式、三档视口不溢出）。

**测试**

- 新建 `frontend/src/views/RecommendationView.test.ts`、`src/api/recommendations.test.ts`；更新 `src/router/index.test.ts`。
- 运行：`npm test -- --run`、`npm run type-check`、`npm run build`。

## Task 4: 端到端覆盖

**文件**

- 新建 `frontend/e2e/recommendation.spec.ts`。

**场景**

- 创建独立学生与课程/考点，构造前驱薄弱（含有效前驱归因）、当前薄弱、巩固（掌握度达标但近 14 天正确率低）与不可推荐考点；验证 Top 3 排序、三路径理由与禁用态；点击生成后跳转 `/generate?task=...` 并出现 5 种题型共 10 题；历史页来源显示“薄弱点推荐”；1366/375/320 无横向溢出。
- 运行：`npx playwright test e2e/recommendation.spec.ts`。

## Task 5: 全量回归、独立审查与合并

1. 后端全量 `pytest -q`、`ruff check app tests alembic`、`mypy app`；前端 `npm test -- --run`、`npm run type-check`、`npm run build`；`npx playwright test` 全量。
2. 派独立审阅者只读审查分支差异与设计一致性，处理发现并重跑相关回归。
3. 写 `docs/reviews/2026-12-23-recommendation-review.md`，同步需要更新的现状文档。
4. `git diff --check`、确认无密钥/`.local/` 被跟踪，`git merge --ff-only codex/recommendation` 到 `master` 并推送，追加工作区日志。
