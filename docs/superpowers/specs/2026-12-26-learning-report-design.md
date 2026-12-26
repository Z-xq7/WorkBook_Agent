# 学情看板补全设计（FR-10）

日期：2026-12-26

状态：已确认（2026-12-26 用户确认；四项方向与指标口径按本设计进入实施）

依据：`docs/需求规格说明书.md`（FR-10、FR-08-05、Q5）、`docs/概要设计说明书.md`（5.8 难度标定闭环）、`docs/开发交接文档.md`（5.11、剩余开发路线）、`docs/UI视觉规范.md`。

## 1. 目标与已确认决策

在现有 `/mastery` 学情报告页（考点分层掌握度列表）之上，补全 FR-10 的最简学情看板：练习天数、累计题量、正确率趋势、错题消化率、难度标定偏差（内部观测），并提供错题本与薄弱点推荐入口。全部指标从既有作答、错题与快照数据实时只读聚合，**不新增数据库迁移、不调用模型、不写入任何数据、不修改掌握度与推荐业务**。

### 1.1 已确认决策

| 编号 | 决策 | 说明 |
|---|---|---|
| C1 | 补齐 FR-10 六项指标 | 练习天数、累计题量、正确率趋势、分层掌握度（已有，保留不动）、错题消化率、难度标定偏差（内部观测），并加错题本与薄弱点推荐入口 |
| C2 | 原生 SVG 折线图 | 不引入 ECharts 等新依赖；1366/375/320 三档视口由 CSS 与 viewBox 自适应 |
| C3 | 近 7 天 / 近 30 天切换 | 默认近 30 天；切换只重算趋势与窗口内指标，累计类指标为全部历史、不受窗口影响 |
| C4 | 跟随学情页课程下拉 | 课程下拉框从原筛选栏移到学情看板标题行；选“全部课程”时看板聚合全部课程，选具体课程时看板指标与下方章节卡片同按该课程过滤 |

### 1.2 非目标

- 不引入 ECharts 或任何新前端依赖；
- 不做完整学情看板（按题型/难度拆分的趋势、练习完成率、预置卷与个性化卷对照、按时间范围的其他档位）；
- 不做按考点拆分的标定偏差列表、不写入 `kp_difficulty_calibration`、不做难度参数反向校正与提示词联动（FR-08-05 的闭环校正不在本期）；
- 不做学情数据导出、缓存、离线汇总表或定时任务；
- 不修改掌握度概览 `GET /api/v1/mastery`、掌握度历史、错题本、复习计划、推荐与作答接口的任何既有行为；
- 不改变错题“手动移除”语义（仍不改掌握度）；
- 页面不展示金额、余额、免费、付费文案；不触碰 `docs/imports/` 与 `前端概念稿/`。

## 2. 指标口径

### 2.1 公共约定

- 统计对象：仅当前登录用户本人的 `answer_records`（正式作答记录，含错题复习 `is_review=true` 与变式重练；不含草稿与未提交练习）。
- 时区：所有“天”按北京时间（`Asia/Shanghai`，UTC+8）自然日切分；`window_end` 为服务端当前北京时间日期，`window_start = window_end - (days - 1)`，窗口含首尾共 `days` 天。
- 课程过滤：传入 `subject_id` 时，作答按 `answer_records.question_id → questions.subject_id` 过滤，错题按 `wrong_questions.question_id → questions.subject_id` 过滤，标定偏差同作答口径；不传时不过滤。
- 比例字段统一为 `0–1` 的小数，四舍五入保留 3 位小数（`ROUND_HALF_UP`），前端负责展示为整数百分比；分母为 0 时返回 `null`，前端显示“—”。
- 累计类与快照类指标（练习天数、累计题量、累计正确率、错题消化率、难度标定偏差）为全部历史，不受 `days` 影响；趋势与窗口指标（近 N 天正确率、趋势点）只统计 `[window_start, window_end]` 内的作答。

### 2.2 指标定义

| 指标 | 字段 | 定义 |
|---|---|---|
| 练习天数 | `summary.practice_days` | 全部历史中有正式作答的不同北京时间日期数（`count(distinct 北京日期)`）；无作答为 0 |
| 累计题量 | `summary.total_answered` | 全部历史正式作答记录条数；同一题多次作答每次各计 1 |
| 累计正确率 | `summary.overall_correct_rate` | `total_answered` 中 `is_correct = true` 的占比；`total_answered = 0` 时为 `null` |
| 窗口作答量 | `summary.window_answered` | 窗口内正式作答记录条数 |
| 窗口正确率 | `summary.window_correct_rate` | 窗口内正确条数 ÷ `window_answered`；窗口无作答为 `null` |
| 趋势 | `trend.points[]` | 固定返回 `days` 个连续自然日（升序，含无作答日）：`date` 为 `YYYY-MM-DD`，`answered`、`correct` 为该日计数，`correct_rate = correct / answered`，无作答日为 `null`；窗口上方指标与趋势同源 |
| 错题消化 | `wrong_digestion` | 当前范围内全部入本错题按 `wrong_questions.status` 计数：`active` 待复习、`mastered` 已掌握、`removed` 手动移除；`total = active + mastered + removed`；`rate = mastered / (active + mastered)`；`active + mastered = 0` 时 `rate = null` |
| 错题消化率说明 | — | 手动移除不计入分子与分母（用户主动移除不代表掌握），但单独展示 `removed` 数量；全部历史、不受 `days` 影响 |
| 难度标定偏差 | `difficulty_calibration` | 全部历史正式作答，按作答时快照的自评难度分档：`coalesce(nullif(snapshot->>'self_assessed_difficulty',''), answer_records.difficulty)`；快照值非三档枚举时回退 `answer_records.difficulty`；目标正确率取概要设计 5.8：基础 `0.85`、提高 `0.65`、进阶 `0.45` |
| 分档明细 | `difficulty_calibration.tiers[]` | 固定顺序 `basic` / `intermediate` / `advanced` 三档：`difficulty`、`label`、`target_rate`、`answered`、`actual_rate`（`null` 当该档无作答）、`deviation = |actual_rate - target_rate|`（按未舍入实测值计算后保留 3 位；无作答为 `null`） |
| 平均绝对偏差 | `difficulty_calibration.mean_abs_deviation` | `Σ(该档作答数 × |该档实测正确率 - 该档目标正确率|) ÷ Σ该档作答数`，即按作答加权的平均绝对偏差，保留 3 位；`sample_count = Σanswered` 为 0 时为 `null` |

### 2.3 中文标签

| 维度 | 取值 | 标签 |
|---|---|---|
| 自评难度 | `basic` / `intermediate` / `advanced` | 基础 / 提高 / 进阶 |
| 错题状态 | `active` / `mastered` / `removed` | 待复习 / 已掌握 / 已移除 |

难度与错题标签由后端下发或前端复用既有 `difficultyLabel`；前端展示统一走既有标签工具函数，避免重复维护。

## 3. 接口契约

### 3.1 请求

`GET /api/v1/mastery/report?days=30&subject_id=<UUID 可选>`

- 需要登录（`get_current_user`，与学生/管理员一致；只返回当前用户本人数据，管理员访问得到本人空数据）；未登录 401 走既有认证错误；
- `days`：查询参数，默认 `30`，仅允许 `7` 或 `30`，其他值返回 422（既有请求校验错误）；
- `subject_id`：可选，合法 UUID；格式非法返回 422；课程不存在返回 `404 SUBJECT_NOT_FOUND`（“课程不存在”）；停用课程仍可查询；
- 只读，不写审计、不调用模型、不写用量；响应走既有统一的 `Cache-Control: no-store`。

### 3.2 错误码

| 场景 | HTTP | code | message |
|---|---|---|---|
| 未登录或令牌无效 | 401 | 既有认证错误码 | 既有文案 |
| `days` 非 7/30 或不是整数 | 422 | 既有请求校验错误 | 既有文案 |
| `subject_id` 不是合法 UUID | 422 | 既有请求校验错误 | 既有文案 |
| 课程不存在 | 404 | `SUBJECT_NOT_FOUND` | 课程不存在 |

### 3.3 响应（200）

```json
{
  "scope": {
    "days": 30,
    "window_start": "2026-11-27",
    "window_end": "2026-12-26",
    "subject": { "id": "uuid", "name": "Python 程序设计" }
  },
  "summary": {
    "practice_days": 12,
    "total_answered": 138,
    "overall_correct_rate": 0.739,
    "window_answered": 38,
    "window_correct_rate": 0.684
  },
  "trend": {
    "points": [
      { "date": "2026-11-27", "answered": 0, "correct": 0, "correct_rate": null },
      { "date": "2026-11-28", "answered": 5, "correct": 4, "correct_rate": 0.8 }
    ]
  },
  "wrong_digestion": {
    "active": 6,
    "mastered": 11,
    "removed": 3,
    "total": 20,
    "rate": 0.647
  },
  "difficulty_calibration": {
    "sample_count": 96,
    "mean_abs_deviation": 0.09,
    "tiers": [
      { "difficulty": "basic", "label": "基础", "target_rate": 0.85, "actual_rate": 0.88, "deviation": 0.03, "answered": 40 },
      { "difficulty": "intermediate", "label": "提高", "target_rate": 0.65, "actual_rate": 0.6, "deviation": 0.05, "answered": 32 },
      { "difficulty": "advanced", "label": "进阶", "target_rate": 0.45, "actual_rate": 0.52, "deviation": 0.07, "answered": 24 }
    ]
  }
}
```

- `scope.subject` 在未传 `subject_id` 时为 `null`；
- `trend.points` 始终返回 `days` 项；`difficulty_calibration.tiers` 始终按固定顺序返回三项（无作答的档 `actual_rate`/`deviation` 为 `null`、`answered = 0`）；
- 字段名与层级固定，前端按此严格解析。

## 4. 分层设计

### 4.1 领域层 `app/domain/learning_report.py`

纯计算，无 IO：

- 常量：`ALLOWED_WINDOWS = (7, 30)`、`DEFAULT_WINDOW_DAYS = 30`、`DIFFICULTY_ORDER = (Difficulty.BASIC, Difficulty.INTERMEDIATE, Difficulty.ADVANCED)`、`TARGET_CORRECT_RATES = {basic: 0.85, intermediate: 0.65, advanced: 0.45}`（与概要设计 5.8 对齐）、`DIFFICULTY_LABELS`；
- `ratio(numerator: int, denominator: int) -> float | None`：分母为 0 返回 `None`；否则用 `Decimal` 计算并 `ROUND_HALF_UP` 保留 3 位（未舍入值另行提供给偏差计算）；
- `build_trend(start: date, days: int, daily_counts: Mapping[date, tuple[int, int]]) -> list[TrendPoint]`：生成连续 `days` 天（含无作答日，计数 0、比率为 `None`），日期升序；窗口外或多余日期忽略；
- `compute_digestion(counts: Mapping[str, int]) -> WrongDigestion`：取 `active`/`mastered`/`removed`（缺失按 0），`total` 求和，`rate = mastered / (active + mastered)`；
- `compute_calibration(counts: Mapping[str, tuple[int, int]]) -> DifficultyCalibration`：按 `DIFFICULTY_ORDER` 生成三档明细；`deviation = abs(actual_raw - target)`；`mean_abs_deviation = Σ(answered × deviation_raw) / Σanswered`（分母为 0 为 `None`），最终保留 3 位；
- 视图数据类：`LearningReportScope`（`days`、`window_start`、`window_end`、`subject_id`、`subject_name`）、`TrendPoint`、`WrongDigestion`、`CalibrationTier`、`DifficultyCalibration`。

### 4.2 应用层 `app/application/learning_report_ports.py`、`learning_report_service.py`

- 视图数据类：`LearningReportSummary`、`LearningReportView`，以及复用领域数据类；`SubjectBriefView`；
- 异常 `LearningReportSubjectNotFound`（`code = "SUBJECT_NOT_FOUND"`，默认文案“课程不存在”）；
- `LearningReportStore` 协议：`async def report(user_id: UUID, subject_id: UUID | None, days: int, today: date) -> LearningReportView`；
- `LearningReportService`：薄封装，`learning_report(user_id, subject_id, days)` 计算 `today = datetime.now(BEIJING).date()` 后调用存储，并校验 `days in ALLOWED_WINDOWS`（防御性，非法抛 `ValueError`）。

### 4.3 基础设施层 `app/infrastructure/learning_report_store.py`

`SqlAlchemyLearningReportStore(session)` 只读查询：

1. 若传入 `subject_id`：查 `subjects` 取 `id/name`，不存在抛 `LearningReportSubjectNotFound`；
2. 累计指标：`answer_records` 按 `user_id`（及 `questions.subject_id`）聚合 `count(*)`、`count(*) FILTER (WHERE is_correct)`、`count(DISTINCT date(timezone('Asia/Shanghai', created_at)))`；
3. 趋势：窗口边界用北京时间自然日换算为 UTC 时间点 `[window_start 00:00, window_end+1 00:00)`；按 `date(timezone('Asia/Shanghai', created_at))` 分组统计当日作答数与正确数，再由领域函数补齐连续日期；
4. 错题消化：`wrong_questions JOIN questions` 按 `user_id`（及课程）分组统计 `status` 三态计数；
5. 标定偏差：`answer_records JOIN questions JOIN exercise_items`，自评难度取 `snapshot->>'self_assessed_difficulty'`，空值或非三档枚举回退 `answer_records.difficulty`（SQL `CASE` 实现），按档分组统计作答数与正确数；再由领域函数计算三档与加权平均绝对偏差；
6. 组装视图返回，所有聚合下推到数据库，不把明细行加载到 Python。

### 4.4 接口层 `app/interfaces/http/learning_report.py`、`learning_report_schemas.py`

- `router = APIRouter(prefix="/mastery", tags=["学情看板"])`；
- `GET /report`：`days: int = Query(default=30)`（FastAPI 的 `Literal[7, 30]` 不会把查询串 `"30"` 转成整数，故接口层接收整数后校验 `days in ALLOWED_WINDOWS`，不合法抛 `422 VALIDATION_ERROR`）、`subject_id: UUID | None = Query(default=None)`；
- 响应 Pydantic 模型：`LearningReportResponse` 及子模型（`Scope`、`SubjectBrief`、`Summary`、`Trend`、`TrendPoint`、`WrongDigestion`、`DifficultyCalibration`、`CalibrationTier`），字段与 3.3 一致；`window_start/window_end/date` 输出 `YYYY-MM-DD` 字符串；
- `dependencies.py` 新增 `get_learning_report_service`（每请求独立会话）；`app.py` 注册路由；
- `errors.py` 注册 `LearningReportSubjectNotFound` → 404 `SUBJECT_NOT_FOUND`。

## 5. 前端设计

### 5.1 API 模块 `src/api/mastery.ts`

- 新增类型：`LearningReport`、`LearningReportScope`、`LearningReportSummary`、`LearningTrendPoint`、`WrongDigestion`、`DifficultyCalibration`、`CalibrationTier`；
- `parseLearningReport(raw: unknown): LearningReport`：严格运行时校验——`scope.days` 只能为 7/30；`scope.subject` 为 `null` 或 `{id, name}`；日期为合法 `YYYY-MM-DD`；计数为非负整数且 `correct ≤ answered`；比例为 `0–1` 数字或 `null`，且 `null` 与分母为 0 一一对应；`trend.points` 长度等于 `days`、首尾等于窗口起止、逐日连续递增，且作答合计等于 `window_answered`；`wrong_digestion.total` 等于三态之和；`tiers` 恰为三档且顺序固定 `basic/intermediate/advanced`，合计等于 `sample_count`；偏差在 `0–1` 或 `null`；任何不合法抛 `ApiError(502, "REPORT_RESPONSE_INVALID", "学情看板响应格式异常，请稍后重试")`；
- `getLearningReport(days: 7 | 30, subjectId?: string): Promise<LearningReport>`：请求 `/mastery/report?days=...`，`subjectId` 非空时追加 `&subject_id=${encodeURIComponent(subjectId)}`，解析后返回。

### 5.2 页面 `src/views/MasteryView.vue`

保留现有概览环、搜索/仅看候选筛选、章节卡片与掌握度历史抽屉不变；课程下拉框从原筛选栏移至学情看板标题行（仍以 `selectedSubject` 驱动下方章节卡片过滤）。页面自上而下顺序为：标题 → 学情看板 → 原有掌握度概览环 → 考点筛选栏（搜索 + 仅看推荐候选）→ 章节卡片。学情看板结构如下：

1. **看板标题行**：小标签“学情看板”，标题“学习总览”，说明“按当前课程范围统计，数据来自你的真实作答记录。”；右侧控件区包含课程下拉框（`aria-label="选择课程"`，选项“全部课程” + 各课程名称，数据取自掌握度概览的 `subjects`，概览加载失败时仅保留“全部课程”）与时间范围切换按钮组 `role="group"` `aria-label="趋势时间范围"`（按钮“近 7 天”“近 30 天”，`aria-pressed`，默认近 30 天；位于标题行不随看板主体卸载，加载中禁用，避免焦点丢失与连点）；
2. **四张指标卡**（CSS grid，桌面四列、窄屏两列/单列）：
   - 练习天数：`practice_days` 天，副文案“有正式作答的累计天数”；
   - 累计作答：`total_answered` 题，副文案“累计正确率 X%”或“暂无作答”；
   - 近 N 天正确率：`window_correct_rate` 转整数百分比或“—”，副文案“近 N 天作答 M 题”；
   - 错题消化率：`wrong_digestion.rate` 转整数百分比或“—”，副文案“已掌握 A · 待复习 B · 已移除 C（不计入）”，无错题时“暂无错题”；
3. **趋势卡**：标题“正确率趋势”，摘要“近 N 天作答 X 题，正确率 Y%”，无任何作答时显示空态文案“近 N 天还没有作答记录”；图中折线只连接有作答的日期点、不补零，无作答日不画点；
   - 原生 SVG：`viewBox` 自适应宽度（`0 0 640 190`），横向参考线 0%/25%/50%/75%/100% 及刻度文字；x 轴刻度 7 天时逐日显示 `MM-DD`，30 天时取索引 0、7、14、21、29 五处；数据点 `<circle>` 带 `<title>`“YYYY-MM-DD：作答 N 题，正确率 X%”；`role="img"` 与汇总 `aria-label`；另有 `visually-hidden` 的有序列表逐日列出有作答的日期与数据供读屏；
4. **难度标定偏差卡**（内部观测）：标题旁“内部观测”标签；概览行“平均绝对偏差 0.09（参考目标 ≤ 0.15）· 样本 96 题”，无样本显示“暂无作答样本”；三档行各显示“基础/提高/进阶”、目标 85%/65%/45%、实测百分比（无作答显示“暂无”）、偏差 `0.03`（无作答显示“—”）、作答 N 题；接口与内部计算保留 3 位小数，页面偏差与平均绝对偏差固定按 2 位小数展示；副说明“按作答时快照的自评难度与实测正确率对比，仅作内部观测，不参与对外验收。”；
5. **学习入口卡**：两个 `RouterLink`：“错题本”（→ `/wrong`，副文案“待复习 X 题”）与“薄弱点推荐”（→ `/recommendations`，副文案“查看薄弱考点与补强路径”），无错题时副文案“暂无待复习错题”。

交互与状态：

- `onMounted` 并行触发 `load()`（既有掌握度概览）与 `loadReport()`（学情看板）；两者独立加载、独立错误、独立重试，互不阻塞，概览失败不影响看板展示，看板失败不影响考点列表；
- `loadReport` 维护递增请求序号 `reportSerial`：过滤条件变化时先清空旧报告并显示加载态；过期响应（含错误）不覆盖当前状态；请求失败显示 `role="alert"` 错误块“学情看板加载失败，请稍后重试”（或 `ApiError.message`）与“重试”按钮；
- 看板自身加载中显示“正在加载学情看板…”，失败时仅展示错误与重试，不展示空态；成功但无数据时仍展示四张指标卡与空态文案；
- 课程下拉变化（`selectedSubject`）：重新调用 `loadReport(当前 days, selectedSubject || undefined)`，并继续保留原有对下方章节卡片的客户端过滤；下拉变化过程中若在途请求返回则按 `reportSerial` 丢弃；
- 切换 7/30 天：更新 `reportDays` 并重新请求，保留课程过滤；按钮留在看板标题行不卸载，请求在途时禁用（页面主体为“正在加载学情看板…”加载态）；请求序号 `reportSerial` 仍作为过期响应与过期错误的兜底丢弃机制；
- 不展示金额、余额、免费、付费文案；不新增依赖。

### 5.3 样式

- 在 `frontend/src/styles/redesign.css` 末尾追加 `.learning-*` 区块（或复用现有 `.kb-card`/`.mastery-*` 令牌）：指标卡、趋势卡、标定卡、入口卡与 SVG 容器；
- 桌面采用 CSS grid：第一行四张指标卡；第二行趋势卡占两列、右侧上下为标定偏差卡与学习入口卡；≤1080px 单列堆叠（指标卡两列），≤420px 指标卡与学习入口卡单列；
- SVG `width: 100%; height: auto; display: block;`，容器 `min-width: 0`；按钮/标签可换行；1366/375/320 三档视口无横向溢出；
- 沿用现有色彩令牌与圆角、阴影，不新增颜色常量。

## 6. 测试与验收

### 6.1 后端

- 单元 `tests/unit/test_learning_report.py`：
  - `ratio` 四舍五入 3 位与分母 0 返回 `None`；
  - `build_trend` 连续补零、窗口外忽略、升序；
  - `compute_digestion`：三态计数、`removed` 不进分母、全 0 时 `rate=None`；
  - `compute_calibration`：三档固定顺序、目标正确率 0.85/0.65/0.45、无作答档 `actual/deviation=None`、加权平均绝对偏差按作答数加权、全空 `None`。
- 集成 `tests/integration/test_learning_report_api.py`（使用既有 `empty_test_database`、`test_database_url`、`MutableClock` 或直接写入带时间的作答记录）：
  1. 鉴权与参数：未登录 401；`days=14`/`days=0`/`days=abc` 422；非法 `subject_id` 422；不存在的课程 404 `SUBJECT_NOT_FOUND`；
  2. 空用户：`practice_days=0`、`total_answered=0`、各项比例为 `null`、`trend.points` 为 `days` 个全空日、`wrong_digestion` 全 0 且 `rate=null`、`calibration.tiers` 三档全空、`mean_abs_deviation=null`；`scope.subject=null`；
  3. 指标正确性：构造跨北京时间日期（含 UTC 15:59/16:00 跨日边界）的多次作答，校验 `practice_days` 按北京日期去重、累计与窗口口径、`trend` 补零与日期范围、窗口外作答不计入窗口但计入累计；
  4. 课程过滤：两门课程数据混合，带 `subject_id` 时只统计该课程；`scope.subject` 返回对应课程；不带时聚合全部；
  5. 错题消化：active/mastered/removed 三态计数、课程过滤、`rate` 排除 removed、无 active/mastered 时为 `null`；
  6. 标定偏差：优先取快照 `self_assessed_difficulty`、快照缺失或非法回退 `answer_records.difficulty`、三档加权平均绝对偏差与手算结果一致（含 3 位舍入）、课程过滤；
  7. 数据隔离：另一用户的作答、错题、错题计划不影响当前用户结果；包含 `is_review=true` 的复习作答计入统计；
  8. 实时性：新增一条作答记录或错题后再次请求，指标立即变化（无缓存）。
- 回归：`pytest`（全量）、`ruff check app tests alembic`、`mypy app`。

### 6.2 前端

- `src/api/mastery.test.ts`：请求路径与 `days`/`subject_id` 编码；完整响应解析；缺字段、`days` 非 7/30、比例越界、负计数、日期格式非法、趋势点数不等于 `days`、tier 顺序错误、`null` 比例合法等用例（不合法抛 `REPORT_RESPONSE_INVALID`）；
- `src/views/MasteryView.test.ts`：保留既有概览/搜索/历史用例（mock 新增 `getLearningReport`）；新增：
  - 初始加载后展示四项指标、趋势标题摘要、标定三档与学习入口链接（href 指向 `/wrong`、`/recommendations`）；
  - 趋势 SVG 仅对窗口内有作答的日期渲染数据点，空数据时显示空态文案且不渲染折线；
  - 切换“近 7 天”以 `days=7` 重新请求并更新趋势；切换课程以 `subject_id` 重新请求；过期响应与过期错误被丢弃；
  - 看板失败显示 `role="alert"` 与重试，重试成功后恢复；概览失败不影响看板，看板失败不影响考点卡片；
  - 空数据（无作答、无错题、无标定样本）文案与“—”占位；
  - 切换请求期间时间范围按钮留在标题行且禁用，切换课程与时间范围会重新请求，过期响应与过期错误被丢弃；
- `src/router/index.test.ts`：学情页路由不变；无需新增路由；
- E2E `e2e/learning-report.spec.ts`：沿用共享测试学生账号（不改动账号资料/偏好，免恢复），每次运行通过管理员接口新建唯一课程并用“作答前后差值 + 新课程过滤”断言，避免受历史累积数据影响；学生完成 5 题练习后进入 `/mastery`，验证指标与接口一致、趋势点数量、标定卡、课程过滤、7/30 天切换、错题本/薄弱点推荐入口跳转；1366/375/320 三档视口无横向溢出。

### 6.3 回归基线

实现完成后需通过：后端全量 `pytest`、`ruff check app tests alembic`、`mypy app`；前端 `npm test -- --run`、`npm run type-check`、`npm run build`；相关 Chromium E2E；`git diff --check`。完成后同步更新 `README.md`、`docs/开发交接文档.md`（5.11 学情项状态与接口说明）、审查记录与工作日志，并将实际测试数字以最终运行为准。

## 7. 风险与取舍

| 风险 / 取舍 | 说明与处理 |
|---|---|
| 趋势折线跨过无作答日可能被误读 | 折线只连接有作答点、不补零；空日无点，点带完整日期 `<title>` 与读屏列表 |
| 累计与窗口口径混用造成误解 | 卡片与接口字段分别标明“累计”“近 N 天”，接口文档与测试锁定口径；`days` 只影响窗口指标与趋势 |
| 难度标定偏差与 FR-08-05 “按考点聚合、偏差超阈值校正”不一致 | 本期按用户维度三档汇总，只做只读内部观测；不写 `kp_difficulty_calibration`、不改生成参数，后续若做闭环校正另立专题设计 |
| 自评难度快照缺失或非法 | SQL 用 `CASE` 回退 `answer_records.difficulty`（该列无 DB CHECK，写入链路保证三档且存储层按三档过滤兜底，本期不加迁移），集成测试覆盖“快照优先于记录难度”与缺失/非法回退 |
| 多条聚合查询非同一快照 | 四条聚合按 READ COMMITTED 顺序执行，恰好有查询间隙提交作答时可能瞬时不自洽；接受为低概率观测误差，不引入事务隔离级别或 CTE 复杂度，需要严格一致时后续另议 |
| 聚合查询随作答量增长变慢 | 仅本人数据、低频访问；`answer_records(user_id, created_at)`、`wrong_questions(user_id, status, last_wrong_at)`、`exercise_items` 主键可支撑；暂不加缓存/汇总表，后续按需优化 |
| 切换筛选的竞态响应覆盖 | 前端用递增 `reportSerial` 丢弃过期响应与错误，测试覆盖 |
| 时区边界导致日期错位 | 全部按 `Asia/Shanghai` 分组与计算窗口，测试构造 UTC 15:59/16:00 跨日记录锁定 |
| 课程筛选与章节卡片原逻辑冲突 | 看板接口按 `subject_id` 过滤，下方卡片继续客户端过滤，两者共用同一 `selectedSubject`，行为一致 |
| 概览接口失败 | 看板独立请求与独立错误，互不阻塞 |
