# 自动组卷实施计划

日期：2026-12-23

对应设计：`docs/superpowers/specs/2026-12-23-workbook-assembly-design.md`（已确认）

分支：`codex/workbook-assembly`（基线 `master` 05f9581）

约束：仅 `deepseek-flash`（本模块不调用模型）；注释、文案、提交说明中文；不新增表与迁移（`exercises.source=workbook`、`offline_mode`、`exercise_items`、`idempotency_records`、`kp_relations`、`answer_records.attribution` 均已存在）；不触碰 `docs/imports/`；确认接口必须幂等；前端改动需在 1366 / 375 / 320 三档视口无横向溢出；领域层不依赖任何中间件 SDK。

## Task 1: 领域规则与单元测试（先写失败测试）

**文件**

- 新建 `backend/app/domain/paper.py`
- 新建 `backend/tests/unit/test_paper.py`

**内容**

- 常量：题量 5–30、默认 15；默认难度配比基础 50 / 提高 35 / 综合 15；单考点上限 40%；弱考点阈值 0.60、弱考点基础 +10 个百分点；难度偏差判定为实际题数与目标题数完全相等；去重余弦阈值 0.85；初始掌握度 0.30（复用 `MasteryParams`）、饱和阈值 0.80、干预阈值 0.60（复用既有常量，不引入 0.40）。
- 数据类：`PaperStrategy`（`mastery_driven` / `difficulty_gradient` / `random`）、`PaperPointState`（考点/课程/章节与顺序、允许层次、各层掌握度、近 30 天正确/样本数）、`PaperCandidate`（题目 ID、题型、难度、层次、主考点、关联考点编码、规范化题干哈希、向量可选、质量分、创建时间、来源 `shared`/`personal`、近 30 天是否已答）、`PaperConstraints`（目标题量、所选范围考点、范围原始 ID、难度配比默认值）、`PaperItem`（题目、序号、主考点）、`PaperReport` 及子报告、`PaperPlan`（题序条目、报告、随机种子可选）。
- `allocate_kp_quotas(points, *, strategy, total_count, prerequisite_boosted)`：
  - 权重 `mastery_driven` 为 `(1 - overall)^1.5 × (1 + 0.5 × 错误率)`，前驱补强对象再乘 `1.5`；其余策略等权；总权重为 0 时退化为等权。
  - 上限 `max(floor(total×0.40), ceil(total/n))`；带上限最大余数法，余数相同按考点规范顺序；`n` 为分配考点数（含范围外并入的前驱补强考点）。
- `build_paper(...)` 纯函数：
  - `mastery_driven`：目标层次为第一个 `<0.80` 允许层次（全饱和取最后一个），层次偏好目标优先再按 Bloom 顺序其余层次；弱考点（`overall<0.60`）难度比例为基础 +10 个百分点、提高 -10 个百分点，其余 50/35/15；逐考点按难度桶选取（层次偏好 → 质量分降序空值靠后 → 创建时间降序 → 题目 ID），桶不足按难度升序用本考点其余候选补齐到配额；全部考点后总题数不足则按考点规范顺序从剩余候选溢出补题。
  - `difficulty_gradient`：等权考点配额，所有考点 50/35/15，层次偏好为 Bloom 顺序，不读归因、不提升前驱。
  - `random`：等权考点配额，不约束难度与层次，用显式种子做确定性洗牌；先按考点洗牌取至配额，再对剩余候选再次洗牌补题；`difficulty.enforced=false`、`target/satisfied=null`。
  - 所有策略：仅使用 `recently_answered=false` 的候选；卷内去重（同题 ID、同题干哈希、双方向量存在且余弦 `>=0.85`），统计被跳过的不同候选数；溢出补题允许超过配额与上限。
- `order_items(...)`：分配考点按 `kp_relations`（分配考点集合内部边）Kahn 拓扑排序，就绪集合按规范顺序取最小，环时剩余按规范顺序追加；题目按拓扑序号 → 章节顺序 → 考点顺序 → 难度升序 → Bloom 升序 → 题目 ID 排序并编号。
- `evaluate_selection(...)`：确认接口按提交题目列表校验——重复（同 ID/同题干哈希/相似度 `>=0.85`）返回重复记录，按当前数据重算同一报告结构（配额/权重/难度目标/实际覆盖/缺口/警告/池统计/层次替代/去重跳过按本次未选候选与已选重复计）。
- 报告字段与警告文案严格按设计 4.9；`kp_allocations` 权重输出保留 4 位小数，判定使用原值。
- 领域异常：`PaperSelectionInvalid`（重复/相似/超过目标题量）、`PaperScopeInvalid`（由应用层抛出，不在领域内）。

**测试**

- 字面值覆盖：权重公式与前驱 ×1.5、1/2/3/5 个考点的上限最大余数配额、弱考点难度 +10 调整、难度目标与实际满足判定、目标层次偏好与层次替代统计、桶不足补齐、溢出补题、前驱范围外并入考点及拓扑排序在题序中的体现、哈希与余弦 0.85 边界、随机种子确定性、三种策略差异、随机策略不约束难度、空候选报告、报告固定警告文案、确认选择重复/相似/超量拒绝、未选候选去重计数。
- 运行：`../.venv/Scripts/python.exe -m pytest tests/unit/test_paper.py -q`，先红后绿。

## Task 2: 应用层、存储与接口

**文件**

- 新建 `backend/app/application/workbook_ports.py`：视图 DTO（预览/创建响应、报告 DTO、条目）、存储协议、异常（`SubjectNotFound` 404 `SUBJECT_NOT_FOUND`、`PaperScopeInvalid` 422、`PaperQuestionUnavailable` 409、`PaperSelectionInvalid` 422、`WorkbookCreateConflict` 复用幂等冲突等）。
- 新建 `backend/app/application/workbook_service.py`：请求哈希（课程、策略、总题量、排序去重后的范围 ID、按提交顺序的题目 ID）、幂等键格式校验（复用既有 16–64 位规则）、调用存储；`preview` 与 `create` 用例。
- 新建 `backend/app/infrastructure/workbook_store.py`：
  - `load_paper_data`：固定查询批量加载启用课程/章节/考点、候选题（共享 `active+public` 与本人 `auto_passed+private`，排除软删除、非五种客观题、主考点非启用）、题目考点编码、近 30 天已答题目 ID、掌握度、近 30 天每考点正确/样本数、每考点最近一条带归因作答、考点前置关系；不产生逐考点/逐题查询。
  - `preview`：只读事务内构建 `PaperData` 并调用领域 `build_paper`，返回预览 DTO；不写表。
  - `create`：事务内按 `sha256(user:workbook.create:key)` 取咨询锁 → 查幂等记录（同键同哈希重放 `response_snapshot`；不同哈希 409；过期重建）→ 校验范围、候选题与所选题目资格（主考点在当前分配考点集合内、允许忽略近 30 天排除）→ `evaluate_selection` 重算报告 → 写 `exercises`（`source=workbook`、`status=ongoing`、`total_count=实际数`、`kp_scope_hash=NULL`、`offline_mode=true`）、逐题 `exercise_items`（`seq` 按领域顺序，快照含题目全字段、考点编码、主考点编码、质量信息与免责声明）、`idempotency_records`（操作 `workbook.create`、24 小时、响应快照）。
  - 快照构造：`type`、`stem`、`options`、`answer`、`analysis`、`error_cause_hint`、`difficulty`、`bloom_level`、`self_assessed_difficulty`、`knowledge_point_codes`、`primary_knowledge_point_code`、`subject_code`、`quality_score`、`quality_detail`、`source_model`、`disclaimer`。
- 新建 `backend/app/interfaces/http/workbooks.py` 与 `workbook_schemas.py`：
  - `POST /api/v1/exercises/preview`（登录，严格请求体，默认策略 `mastery_driven`、题量 15）；`POST /api/v1/exercises`（登录，必须 `Idempotency-Key` 16–64 位，严格请求体 + `question_ids` 1..30，201）。
  - 响应与错误码按设计第 5 节；错误明细 `details.question_ids`。
- 修改 `app/interfaces/http/dependencies.py`、`app.py`、`errors.py` 注册依赖、路由与异常映射。

**测试**

- 新建 `backend/tests/integration/test_workbook_api.py`（真实测试库，复用既有夹具风格）：
  - 预览只读（前后表计数一致）、返回题序/报告/池统计/离线模式；空候选返回 `items=[]` 与缺口报告。
  - 范围过滤（章节/考点/并集）、非法范围 422、课程停用 404；共享/个人候选池可见域（他生私有、停用、废弃、`generating`、简答题不进池；本人私有可进；同题共享标签优先）。
  - 近 30 天已答仅影响预览选题与 `excluded_recent`，确认仍可接受预览题目。
  - 掌握度/错误率/前驱归因驱动配额与题序、前驱范围外并入、弱考点难度调整、层次替代、随机种子写入 `params_snapshot` 且报告一致。
  - 确认创建：201、`source=workbook`、`offline_mode=true`、`kp_scope_hash IS NULL`、`total_count` 与条目数一致、条目快照可被现有练习详情与提交判分读取（提交后判分/掌握度/错题/历史来源正常）；练习列表出现且来源 `workbook`。
  - 幂等：同键同请求重放返回首次响应且仅一份练习；同键不同请求 409；缺省/短键/非法字符 400；并发同键只建一份；过期记录重建。
  - 不可用题目 409（删除/停用/他人私有/范围外/主考点不属于分配考点）、重复/相似/超量 422、空列表 422。
  - 查询次数不随考点数显著增长（如沿用计数断言）。
- 运行：`../.venv/Scripts/python.exe -m pytest tests/integration/test_workbook_api.py -q`。

## Task 3: 前端接口与页面

**文件**

- 新建 `frontend/src/api/workbooks.ts`：`PaperStrategy`、`PaperPreviewRequest`、`PaperPreview`、`PaperReport`、`WorkbookCreated` 与 `previewWorkbook(payload)`、`createWorkbookExercise(payload, idempotencyKey)`。
- 新建 `frontend/src/views/WorkbookView.vue`：标题区、知识树加载/失败重试、表单（课程、范围三模式、策略三选一带说明、题量 5–30 默认 15、预览按钮）；任一条件变化清空上次预览与错误；预览不通过/缺口展示概要、离线提示、池统计、四块约束校验、前驱补强、层次替代、警告、题目预览列表、空态与“前往智能出题”；确认按钮（空列表禁用、提交禁用、文案“正在创建…”）、失败 `role=alert` 展示 `ApiError.message`（`PAPER_QUESTION_UNAVAILABLE` 清空预览与幂等键，其他错误保留并复用键）、成功后 `router.push('/exercises/{id}')`；幂等键在预览成功时生成、重新预览更换。
- 修改 `frontend/src/router/index.ts`（`/workbook/new`，名称 `workbook-new`，需登录）、`src/components/AppShell.vue`（“自动组卷”）、`src/views/StudentHomeView.vue`（首页入口卡片）、`frontend/src/styles/base.css`（组卷页与入口样式、三档视口无横向溢出）。

**测试**

- 新建 `frontend/src/api/workbooks.test.ts`、`frontend/src/views/WorkbookView.test.ts`；更新 `frontend/src/router/index.test.ts` 与学生首页相关测试（如受影响）。
- 运行：`npm test -- --run`、`npm run type-check`、`npm run build`。

## Task 4: 端到端覆盖

**文件**

- 新建 `frontend/e2e/workbook.spec.ts`。

**场景**

- 用测试库/既有生成审核链路准备 ≥5 道当前课程 `active+public` 客观题（含多难度/多考点），学生登录进入自动组卷页，选范围、策略与题量，预览并断言离线提示、约束报告与题目列表；确认创建后跳转作答页并提交，历史页来源显示“练习册”；1366/375/320 无横向溢出。
- 运行：`npx playwright test e2e/workbook.spec.ts --trace off`；全量 Playwright 同前（本机沙箱删除配额）。

## Task 5: 全量回归、独立审查与合并

1. 后端全量 `pytest -q`、`ruff check app tests alembic`、`mypy app`；前端 `npm test -- --run`、`npm run type-check`、`npm run build`；`npx playwright test --trace off` 全量。
2. 派独立审阅者只读审查分支差异与设计一致性，处理发现并重跑相关回归；P1 修复须补测。
3. 写 `docs/reviews/2026-12-23-workbook-assembly-review.md`；同步 README 与交接文档中的已完成模块/接口/口径；更新工作区日志。
4. `git diff --check`、确认无密钥/`.local/` 被跟踪，`git merge --ff-only codex/workbook-assembly` 到 `master` 并推送，保持工作区干净（仅 `docs/imports/` 未跟踪）。
