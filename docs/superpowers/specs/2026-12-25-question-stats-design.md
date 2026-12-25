# 题库质量统计页设计（FR-14-04）

日期：2026-12-25

状态：已确认（2026-12-25 用户确认四项方向并确认按本设计进入实施；独立审查 4 项低优先级问题已修复并同步本设计）

依据：`docs/需求规格说明书.md`（FR-14-04）、`docs/开发交接文档.md`（5.8、5.9）、`docs/superpowers/specs/2026-12-25-question-feedback-design.md`、`docs/UI视觉规范.md`。

## 1. 目标与已确认决策

为管理员提供只读的题库质量统计视图：按课程汇总有效题库规模、难度与来源分布、题目状态分布、各考点题目数与反馈集中题目 Top 10，用于观察题目质量与反馈治理热点；本模块不调用模型、不写入任何数据、不新增数据库迁移。

### 1.1 已确认决策

| 编号 | 决策 | 说明 |
|---|---|---|
| C1 | 单课程切换 | 页面顶部课程下拉框，默认选中第一门启用课程（无启用课程时取第一门）；全部指标按所选课程统计 |
| C2 | 有效题库口径 | 有效题库 = `is_deleted = false` 且 `status IN ('auto_passed','active','suspended')`；`generating` 与 `discarded` 不计入有效题库的分布与考点题目数；另外单独展示五态数量便于对照 |
| C3 | 反馈集中题目全量 Top 10 | 有效题库中累计反馈数（不区分反馈状态）降序取前 10 题；同数按最近反馈时间降序，仍相同按题目 ID 升序 |
| C4 | 原生 SVG/CSS 图表 | 使用 HTML/CSS 进度条与占比条绘制分布，不引入 ECharts 等新依赖，天然适配 1366/375/320 三档视口 |

### 1.2 非目标

- 不做时间维度趋势（新增题目趋势、反馈趋势）、导出统计报表；
- 不做“AI 生成 vs 人工录入”以外的模型明细统计（模型维度已有审核队列筛选）；
- 不修改题目审核、题目反馈、知识体系的既有接口与行为；
- 不允许学生访问；不提供未登录访问；
- 不做按章节/题型/难度二次筛选的统计钻取，也不做统计页到具体题目的深链接；
- 不新增缓存、定时任务或统计汇总表；每次请求实时聚合，数据立即反映审核与反馈的最新状态；
- 不展示金额、余额、免费、付费等文案。

## 2. 统计口径

以下所有口径均限于 `subject_id = 课程` 且 `questions.is_deleted = false` 的题目。

### 2.1 题目集合分层

| 集合 | 条件 | 用途 |
|---|---|---|
| 全部未删除题目 | `is_deleted = false` | 状态分布、状态总数 |
| 有效题库 | `is_deleted = false AND status IN ('auto_passed','active','suspended')` | 有效题目总数、难度分布、来源分布、考点题目数、反馈集中题目候选池 |
| 待公共化 | `status = 'auto_passed' AND visibility = 'private'`（自身必为未删除） | 概览“待公共化” |
| 复核池积压 | `status = 'suspended'` 或（`status <> 'discarded'` 且存在 `status = 'pending'` 的反馈） | 概览“复核池积压”，与审核接口 `queue=revision` 在相同课程筛选下的口径一致 |

### 2.2 指标定义

| 指标 | 字段 | 定义 |
|---|---|---|
| 有效题目总数 | `overview.pool_total` | 有效题库题目数 |
| 待公共化数量 | `overview.pending_public` | `auto_passed + private` 题目数 |
| 复核池积压 | `overview.revision_backlog` | 满足复核池条件的题目数（按题目去重） |
| 待处理反馈 | `overview.pending_feedback` | 本课程未删除且状态不为 `discarded` 的题目上 `status = 'pending'` 的反馈记录数 |
| 状态分布 | `status_distribution[]` | 全部未删除题目按 `status` 分组计数，固定顺序 `generating`、`auto_passed`、`active`、`suspended`、`discarded`，缺失补 0 |
| 难度分布 | `difficulty_distribution[]` | 有效题库按 `difficulty` 分组计数，固定顺序 `basic`、`intermediate`、`advanced`，缺失补 0 |
| 来源分布 | `source_distribution[]` | 有效题库按 `source` 分组计数，固定顺序 `ai`、`human`、`import`，缺失补 0 |
| 各考点题目数 | `knowledge_points[]` | 本课程全部考点（含停用考点）；`count` 为通过 `question_kp` 关联到该考点的有效题目数，不区分主考点与关联考点，同一题关联多个考点时在每个考点各计 1 次；无关联题目的考点计 0；排序为 `chapters.sort_order`、`chapters.code`、`knowledge_points.sort_order`、`knowledge_points.code` 升序 |
| 反馈集中题目 | `feedback_top[]` | 有效题库中累计反馈数 ≥ 1 的题目；`feedback_count` 为该题全部反馈数（不区分状态），`pending_feedback_count` 为待处理反馈数，`top_feedback_type` 为反馈类型中计数最多的一类（并列时按固定类型顺序取靠前者），`latest_feedback_at` 为最近一条反馈时间；排序 `feedback_count` 降序、`latest_feedback_at` 降序、`question_id` 升序；最多 10 条 |
| 题干预览 | `feedback_top[].stem_preview` | 去除首尾空白后的 `questions.stem`；超过 80 个字符截取前 80 个字符并追加 `…` |

- 反馈集中题目的反馈类型顺序沿用 `FeedbackType` 枚举声明顺序：`wrong_answer`、`ambiguous_stem`、`out_of_scope`、`duplicate`、`difficulty_mismatch`、`wrong_knowledge_point`、`other`。
- 百分比不随接口返回，由前端按对应分母计算并四舍五入为整数百分比（分母为 0 时显示 0%）。

### 2.3 中文标签

| 维度 | 取值 | 标签 |
|---|---|---|
| 难度 | `basic` / `intermediate` / `advanced` | 基础 / 提高 / 进阶 |
| 来源 | `ai` / `human` / `import` | AI 生成 / 人工录入 / 导入 |
| 状态 | `generating` / `auto_passed` / `active` / `suspended` / `discarded` | 生成中 / 待公共化 / 公共可用 / 已停用 / 已废弃 |

反馈类型标签复用 `domain/question_feedback.py` 中的 `feedback_type_label`。

## 3. 接口契约

### 3.1 请求

`GET /api/v1/admin/question-stats?subject_id=<UUID>`

- 需要管理员登录（`require_admin`）；
- `subject_id` 必填，合法 UUID；课程不存在返回 `404 SUBJECT_NOT_FOUND`（“课程不存在”）；停用课程仍可查看统计；
- 只读，不写审计日志，不调用模型，不写用量；响应默认 `Cache-Control: no-store`（既有中间件统一设置）。

### 3.2 错误码

| 场景 | HTTP | code | message |
|---|---|---|---|
| 未登录或令牌无效 | 401 | 既有认证错误码 | 既有文案 |
| 学生访问 | 403 | 既有角色错误码 | 既有文案 |
| 缺少 `subject_id` 或不是合法 UUID | 422 | 既有请求校验错误 | 既有文案 |
| 课程不存在 | 404 | `SUBJECT_NOT_FOUND` | 课程不存在 |

### 3.3 响应（200）

```json
{
  "subject": {
    "id": "uuid",
    "code": "python-basics",
    "name": "Python 程序设计",
    "is_active": true
  },
  "overview": {
    "pool_total": 12,
    "pending_public": 3,
    "revision_backlog": 2,
    "pending_feedback": 4
  },
  "status_distribution": [
    { "status": "generating", "label": "生成中", "count": 1 },
    { "status": "auto_passed", "label": "待公共化", "count": 3 },
    { "status": "active", "label": "公共可用", "count": 7 },
    { "status": "suspended", "label": "已停用", "count": 2 },
    { "status": "discarded", "label": "已废弃", "count": 4 }
  ],
  "difficulty_distribution": [
    { "difficulty": "basic", "label": "基础", "count": 6 },
    { "difficulty": "intermediate", "label": "提高", "count": 4 },
    { "difficulty": "advanced", "label": "进阶", "count": 2 }
  ],
  "source_distribution": [
    { "source": "ai", "label": "AI 生成", "count": 12 },
    { "source": "human", "label": "人工录入", "count": 0 },
    { "source": "import", "label": "导入", "count": 0 }
  ],
  "knowledge_points": [
    {
      "id": "uuid",
      "code": "loops.for",
      "name": "for 循环",
      "chapter_id": "uuid",
      "chapter_name": "循环结构",
      "is_active": true,
      "count": 5
    }
  ],
  "feedback_top": [
    {
      "question_id": "uuid",
      "stem_preview": "以下关于 for 循环的说法……",
      "type": "single_choice",
      "type_label": "单选题",
      "status": "active",
      "status_label": "公共可用",
      "visibility": "public",
      "feedback_count": 3,
      "pending_feedback_count": 1,
      "top_feedback_type": "wrong_answer",
      "top_feedback_type_label": "答案错误",
      "latest_feedback_at": "2026-12-25T09:30:00Z"
    }
  ]
}
```

- 所有数组字段始终返回；无数据时返回空数组（状态/难度/来源分布即使全为 0 也返回零值项）。
- `feedback_top` 为空数组时前端显示空状态文案。

## 4. 分层设计

### 4.1 领域层 `app/domain/question_stats.py`

- `POOL_STATUSES`：`(QuestionStatus.AUTO_PASSED, QuestionStatus.ACTIVE, QuestionStatus.SUSPENDED)`；
- `STATUS_ORDER`、`DIFFICULTY_ORDER`、`SOURCE_ORDER` 固定顺序；
- `QUESTION_STATUS_LABELS`、`DIFFICULTY_LABELS`、`SOURCE_LABELS` 中文标签；
- `FEEDBACK_TOP_LIMIT = 10`、`STEM_PREVIEW_LENGTH = 80`；
- `preview_stem(stem: str) -> str`；
- `pick_top_feedback_type(counts: Mapping[str, int]) -> str | None`：按“计数降序、反馈类型声明顺序升序”取第一项，空映射返回 `None`。

### 4.2 应用层 `app/application/question_stats_ports.py`、`question_stats_service.py`

- 视图数据类：`QuestionStatsSubjectView`、`QuestionStatsOverview`、`QuestionStatusCountView`、`QuestionDifficultyCountView`、`QuestionSourceCountView`、`KnowledgePointCountView`、`FeedbackHotQuestionView`、`QuestionStatsView`；
- 异常 `QuestionStatsSubjectNotFound`（`code = "SUBJECT_NOT_FOUND"`，默认文案“课程不存在”）；
- `QuestionStatsStore` 协议：`async def stats_for_subject(subject_id: UUID) -> QuestionStatsView`；
- `QuestionStatsService`：薄封装，调用存储并返回视图。

### 4.3 基础设施层 `app/infrastructure/question_stats_store.py`

`SqlAlchemyQuestionStatsStore(session)` 只读查询（无事务写入、无 `begin()` 提交）：

1. 查询 `subjects` 取课程与启用状态，不存在抛 `QuestionStatsSubjectNotFound`；
2. 聚合查询：
   - 全部未删除题目的状态计数；
   - 概览四项：`pool_total`（由状态计数求和）、`pending_public`、`revision_backlog`（本地实现与审核复核池一致的 `suspended OR (非 discarded AND EXISTS pending feedback)` 条件）、`pending_feedback`；
   - 有效题库难度计数、来源计数（缺失补 0）；
   - 考点列表左连接有效题目关联计数，按章节与考点排序规则排序；
   - 反馈集中题目：按题目聚合全部反馈与待处理反馈计数、最近反馈时间，按有效题库过滤后排序取前 10；再批量查询这些题目的反馈类型计数，用 `pick_top_feedback_type` 选出主要类型；
3. 组装带中文标签的视图对象；题干按 `preview_stem` 截断。

所有聚合查询均为参数化 SQL，不在 Python 中加载全量题目行。

### 4.4 接口层 `app/interfaces/http/question_stats.py`、`question_stats_schemas.py`

- `router = APIRouter(prefix="/admin", tags=["题库统计"])`；
- `GET /question-stats`，`subject_id: UUID = Query(...)`；
- 响应 Schema `QuestionStatsResponse` 及子项模型，均提供 `from_view` 转换；
- `dependencies.py` 新增 `get_question_stats_service`（每请求独立会话）；
- `app.py` 注册 `question_stats.router`；
- `errors.py` 注册 `QuestionStatsSubjectNotFound` → 404 `SUBJECT_NOT_FOUND`。

## 5. 前端设计

### 5.1 API 模块 `src/api/questionStats.ts`

- 类型与后端响应对应：`QuestionStats`、`StatsSubject`、`StatsOverview`、`StatsStatusItem`、`StatsDifficultyItem`、`StatsSourceItem`、`StatsKnowledgePoint`、`FeedbackHotQuestion`；
- `parseQuestionStats(raw: unknown): QuestionStats`：运行时校验结构、数组、数值非负整数、字符串字段及状态/难度/来源/可见性枚举白名单，异常抛 `ApiError(502, "STATS_RESPONSE_INVALID", "题库统计响应格式异常，请稍后重试")`；
- `getQuestionStats(subjectId: string): Promise<QuestionStats>`：请求 `/admin/question-stats?subject_id=...`（`encodeURIComponent`）并解析。

### 5.2 页面 `src/views/QuestionStatsView.vue`

路由 `/admin/question-stats`（`name: "admin-question-stats"`），管理员角色保护；`AppShell` 管理员导航增加“题库统计”（位于“题目审核”与“预置卷管理”之间）；`AdminHomeView` 增加“题库治理”卡片（链接“进入审核队列”与“查看题库统计”）并更新顶部说明文案。

页面结构：

1. 标题区：标签“题库治理”、标题“题库统计”、说明“按课程查看题库规模、结构分布与反馈治理热点，帮助发现需要优先处理的题目。”
2. 工具栏：课程下拉框（`aria-label="统计课程"`）、刷新按钮（“刷新统计”，加载中禁用并显示“正在刷新…”）；课程树加载失败时显示错误与“重试加载课程”按钮，不展示统计。
3. 统计加载失败：`role="alert"` 错误块 + “重试”按钮；不保留上一课程的旧数据，不显示空状态。
4. 加载中：显示“正在加载题库统计…”，暂无数据区域不渲染空状态；已有数据时点击“刷新统计”保留旧数据并显示“正在刷新…”。
5. 概览卡片（4 张）：有效题库题目、待公共化、复核池积压、待处理反馈；副文案分别为“已通过自动校验或在库的有效题”“自动通过且尚未公开”“停用题与待处理反馈题目”“本课程有效题目上的待处理反馈”。
6. 分布卡片（三列，窄屏单列）：
   - 难度分布：每项标签、数量、整数百分比与 CSS 进度条；有效题库为 0 时显示“暂无有效题目”；
   - 来源分布：AI 生成 / 人工录入 / 导入，同上；
   - 题目状态分布：以全部未删除题目总数为分母展示五态数量与占比，标题副文案标明总数；总数为 0 时显示“暂无题目”。分母为 0 时分布卡片以空状态文案替代全零条形，占比按 0% 计算。
7. 各考点题目数：列表按接口顺序展示所有考点，每行依次为考点（编码 + 名称，停用考点加“已停用”标签）、所属章节、题目数与相对最大值（至少为 1）的横条；底部说明“同一题可关联多个考点，考点题目数之和可能大于有效题库总数。”；无考点显示“该课程暂无考点”。
8. 反馈集中题目 Top 10：有序列表/表格展示名次、题干预览、题型标签、状态标签、反馈总数、待处理数、主要反馈类型、最近反馈时间（本地化时间，非法时间原样展示）；无数据显示“暂无题目反馈”。
9. 无障碍与响应式：错误用 `role="alert"`；加载/刷新状态有文本提示；名次文本可被读屏读取；1366/375/320 三档视口不出现横向溢出（宽表在窄屏改为堆叠行或允许卡片内换行，不允许页面横向滚动）。

交互与状态：

- `onMounted` 调用 `listTree(true)` 获取课程列表，默认选中第一门启用课程（无启用课程取第一门）；无课程时显示“暂无课程，请先在知识体系管理中创建课程”并给出跳转链接 `/admin/knowledge`。
- 切换课程触发加载；使用递增请求序号校验，过期响应（含错误）不覆盖当前课程状态。
- 失败后保留当前选择，点击“重试”重新请求当前课程；课程列表失败重试成功后自动选中默认课程并加载统计。
- 不展示金额/余额/免费/付费文案；不新增依赖。

## 6. 测试与验收

### 6.1 后端

- 单元测试 `tests/unit/test_question_stats.py`：标签与固定顺序、`preview_stem` 边界（80/81 字、空白）、`pick_top_feedback_type`（计数优先、并列按类型顺序、空映射）。
- 接口集成测试 `tests/integration/test_question_stats_api.py`：
  1. 权限与校验：未登录 401、学生 403、缺少/非法 `subject_id` 422、课程不存在 404 `SUBJECT_NOT_FOUND`；
  2. 概览与分布：跨课程、已删除、生成中、已废弃、停用、私有/公共等组合数据的精确计数；难度/来源/状态零值补齐与固定顺序；缺省 0 的课程返回全零分布与空反馈 Top；
  3. 考点统计：多考点关联重复计数、无效/已废弃/生成中题排除、停用考点与零题目考点保留、排序规则、其他课程考点排除；
  4. 反馈 Top 10：仅有效题库、反馈总数与待处理数、主要类型并列规则、时间排序、超过 10 条截断、题干预览截断、题干预览去首尾空白；
  5. 口径一致性：与 `GET /api/v1/admin/review-queue?queue=revision|pending&subject_id=...` 的 `total` 一致；
  6. 数据联动：通过既有反馈与审核接口提交反馈、驳回、停用、恢复后，统计接口返回相应变化。

### 6.2 前端

- `src/api/questionStats.test.ts`：请求地址与编码、完整响应解析、异常响应（缺字段、负数、小数、非法枚举、类型错误）抛 `STATS_RESPONSE_INVALID`。
- `src/views/QuestionStatsView.test.ts`：默认选中首门启用课程并加载；概览、分布百分比、考点行与 Top 列表渲染；切换课程触发新请求并忽略过期响应与过期错误；刷新加载状态与刷新失败重试；统计失败显示错误与重试且不显示旧数据/空状态；课程树失败可重试；空课程提示与跳转；空数据与仅生成中/已废弃题目的空状态；非法时间原样展示。
- `src/router/index.test.ts`：`/admin/question-stats` 管理员角色保护。
- E2E `e2e/question-stats.spec.ts`：管理员通过导航进入题库统计；准备课程、考点、生成题目、提交反馈；验证概览卡片、难度/来源/状态分布、考点题目数、反馈 Top 10 行与刷新后数据更新；1366/375/320 三档视口无横向溢出。

### 6.3 回归基线

实现完成后需通过：后端全量 `pytest`、`ruff check app tests alembic`、`mypy app`；前端 `npm test -- --run`、`npm run type-check`、`npm run build`；全量 Chromium E2E；`git diff --check`。完成后同步更新 `README.md`、`docs/开发交接文档.md`、审查记录与工作日志，并将实际测试数字以最终运行为准。

## 7. 风险与取舍

| 风险/取舍 | 说明与处理 |
|---|---|
| 统计口径与审核队列不一致 | 复核池积压与待公共化分别复用与审核队列相同的条件，并用集成测试锁定与审核接口 `total` 一致 |
| 题目关联多个考点导致计数之和大于有效题库总数 | 页面在考点列表底部明确说明，接口按关联记录计数 |
| 多条聚合查询之间的瞬时不一致 | 管理统计允许秒级不一致；实时聚合不落缓存，页面提供刷新按钮；不引入统计表与后台任务 |
| 大课程聚合查询耗时 | 仅管理员访问、低频刷新；现有 `questions(subject_id, visibility, status, difficulty)`、`question_kp(knowledge_point_id)`、`question_feedbacks(question_id, status, ...)` 索引可支撑；如后续数据量增大再考虑缓存 |
| 反馈集中 Top 10 的“主要反馈类型”并列 | 使用固定类型顺序打破并列，保证结果确定可测试 |
| 停用课程是否可统计 | 允许管理员查看停用课程的统计，课程下拉保留停用课程并在选项名称后标注“（已停用）” |
| 无数据课程 | 仍返回完整结构与零值项，页面用空状态文案区分“无考点/无反馈”，不隐藏概览卡片 |
