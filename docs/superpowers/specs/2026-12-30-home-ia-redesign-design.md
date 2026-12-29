# 首页信息架构重塑与首页数据可信度改造设计

日期：2026-12-30

状态：用户已确认决策点（见 §2），待用户过目本文后进入实施计划。

范围：学生端首页 `StudentHomeView.vue`、侧栏 `AppShell.vue`、个人设置 `UserSettingsView.vue` 与模型设置入口、错题页深链 `WrongReviewView.vue`、学情报告接口 `GET /api/v1/mastery/report` 的 summary 扩展、前端 `api/mastery.ts` 严格解析、相关 Vitest/Playwright 测试与 `docs/UI视觉规范.md` 等文档。

## 1. 背景与目标

产品评审提出两类问题：

1. **信息架构**：围绕“我想练点东西”同时存在智能出题、自动组卷、预置练习册、薄弱点推荐、AI 助手五个入口；侧栏 8 项主导航 + 4 项工具；首页 hero 两个按钮 + 4 格快捷入口 + AI 助手卡片，新用户与答辩老师都无法一眼判断该用哪个。
2. **首页信息过载与可信度**：首屏承载 hero、最多三条并列通知、计划卡、两张 KPI 卡、掌握度概览、今日复习、薄弱点推荐、最近练习、AI 助手、快捷入口；每日目标没有进度闭环；两张 KPI 卡的迷你柱状图是硬编码高度数组 `[35,52,46,68,58,82,94]` 等，指标由前端从最近 50 条练习现算，与学情报告口径不一致；提醒只是“打开页面且到点后显示”的被动横幅但文案未说明；问候语用设备本地小时而提醒判定用北京时间。

目标：

- 按用户意图组织入口：首页只回答“现在做什么”，只保留一个主行动按钮“开始今日练习”（进行中练习时为“继续作答”），按“进行中练习 → 今日到期复习 → 薄弱点推荐 → 智能出题”自动路由；其余入口降为次级（侧栏 / 一行次级文字链接）。
- 首页首屏 = 问候 + 单条通知横幅 + 今日任务卡 + 近 7 天真实趋势卡；其余内容下沉。
- 每日目标闭环：今日已练 X / N 题 + 进度条 + 达成反馈 + 连续打卡天数。
- 删除所有编造图表与数字：KPI 卡替换为来自 `/mastery/report` 的真实 7 天数据；时间基准统一北京时间；提醒文案明确为“打开页面时提醒”。
- 把 2 条核心原则与 16 条执行规则写入 `docs/UI视觉规范.md`，并按新规则更新首页、侧栏与设置页规范。

## 2. 用户已确认的决策点（2026-12-30）

| # | 决策 |
|---|---|
| 1 | 主按钮路由优先级：**进行中练习（继续作答）→ 今日到期复习 → 薄弱点推荐 → 智能出题**；有进行中练习时按钮文案为“继续作答”，其余为“开始今日练习” |
| 2 | 今日已练与连续打卡：**扩展 `GET /api/v1/mastery/report` 的 summary**，新增 `today_answered` 与 `streak_days`（后端按北京时间全历史计算，不封顶 30 天；今天未作答则从昨天起算）；首页调用一次 `days=7` 同时得到任务卡数据与近 7 天趋势 |
| 3 | 侧栏三组：**学习**（首页、智能出题、自动组卷、预置练习册、AI 助手）、**记录**（练习记录、错题复习、学情报告）、**工具**（导出记录、我的反馈、个人设置）。薄弱点推荐不占侧栏位；模型设置从侧栏移出，集成到个人设置页入口；头像菜单保留“个人设置”。管理端侧栏保持现状（管理组 + 题库统计/模型设置工具区） |
| 4 | 主按钮路由到薄弱点推荐时落到 `/recommendations` 页面，由用户看到三条路径与理由后再点生成，不直接创建任务 |

同意的默认处理：

- 给 `/wrong` 增加 `?tab=today` 深链，今日复习相关入口直达“今日复习”标签。
- 移除首页 AI 助手大卡片与 4 格快捷入口，合并为一行次级文字链接（自动组卷、预置练习册、AI 助手、导出记录）。

## 3. 非目标

- 不做浏览器 Notification / PWA 推送；只把文案改为“打开首页时提醒”。
- 不合并 `/settings/model` 页面表单进 `/settings`（保留独立路由与页面，供题目生成/助手/题内提示上下文链接直达）；只在个人设置内增加入口并给模型设置页加“返回个人设置”链接。
- 不改管理端侧栏、管理首页。
- 不改导出、题库、错题等其他页面结构。
- 不新增数据库迁移、不新增后端接口路径、不改提醒/偏好字段名与语义。

## 4. 方案取舍

### 4.1 首页结构

- 方案 A（采用）：**重排首屏**。hero 只留北京时间问候与日期；单条通知横幅；今日任务卡（唯一主按钮 + 待复习/今日已练进度/连续打卡）；近 7 天真实趋势卡；下方保留掌握度概览、薄弱点推荐、最近练习，删去“今日复习明细卡”“AI 助手卡”“4 格快捷入口”，底部一行次级文字链接。
- 方案 B：保留现有所有卡片，只把按钮数量减一、把假柱图换真数据。信息过载仍在，首屏仍需滚动才能找到“现在做什么”，且重复的今日复习卡与任务卡并存。不采用。
- 方案 C：为首页新建独立聚合接口 `/api/v1/home/summary`。需要新端口/新服务/新测试，且与学情报告口径重复，违反复用既有口径原则。不采用。

### 4.2 进度与打卡数据

- 方案 A（采用）：扩展 `/mastery/report` 的 `summary`，增加 `today_answered` 与 `streak_days`。与学情报告同口径同过滤（含 `scored_answer_filter` 与可选 `subject_id`），首页只调一次 `days=7`。
- 方案 B：前端调用 `days=30` 从 trend 推算。会让连续打卡封顶 30 天，且与真实全历史不符；首页多传 23 个无用点。不采用。
- 方案 C：新增独立接口 `/api/v1/home/today`。多一个需要维护的口径来源。不采用。

### 4.3 侧栏与模型设置入口

- 方案 A（采用）：学生侧栏三个带标签分组（学习/记录/工具），移除底部 `.sidebar-utilities` 区块（仅学生）；模型设置作为个人设置页内的入口块（学习偏好分区下方 + 设置页左侧导航的外部链接），`/settings/model` 路由与上下文链接不变；模型设置页头部增加“返回个人设置”。
- 方案 B：保留底部工具区，只改项目。仍是“组 + 工具区”两套视觉层级，未落实“合并为三组”。不采用。

## 5. 详细设计

### 5.1 后端：`GET /api/v1/mastery/report` summary 扩展

响应 `summary` 在保留现有字段顺序含义的基础上新增两个非负整数：

| 字段 | 口径 |
|---|---|
| `today_answered` | 所选范围（全课程或 `subject_id` 指定课程）内，**北京时间今天**计入统计的有效作答条数；过滤条件与 trend/window 完全一致（`scored_answer_filter`，含复习、变式等正式作答，不含待评分/失败的参考评分题）；等于 `trend.points` 最后一天（`window_end = today`）的 `answered` |
| `streak_days` | 所选范围内截止今天的连续打卡天数：从今天（若今天有作答）或昨天（若今天尚未作答）往前数，连续每个北京自然日至少有 1 条有效作答的天数；遇到缺日即停；不封顶（不受 7/30 天窗口限制）；无任何作答为 `0` |

实现：

- 领域纯函数 `compute_streak(active_days: Iterable[date], today: date) -> int` 放在 `backend/app/domain/learning_report.py`：`days = set(active_days)`；起始日 `today if today in days else today - 1 天`；递减计数直到不在集合中；未来日期自然被忽略。
- 端口 `LearningReportSummary`（`app/application/learning_report_ports.py`）增加 `today_answered: int`、`streak_days: int`。
- 存储 `SqlAlchemyLearningReportStore`（`app/infrastructure/learning_report_store.py`）：
  - `today_answered` 直接取 `daily_counts.get(today, (0, 0))[0]`（窗口已含今天）。
  - 新增 `_answered_days(user_id, subject_filter)`：`SELECT DISTINCT date(timezone('Asia/Shanghai', created_at))` 按与 `_lifetime_counts` 相同的 join/过滤条件（`AnswerRecord` join `QuestionRecord`、outerjoin `ReferenceGradeRecord`、`scored_answer_filter`、可选 `subject_filter`），返回 `set[date]`；`streak_days = compute_streak(days, today)`。每次报告多一次轻量 distinct 查询。
- HTTP Schema `LearningReportSummaryResponse` 增加两个字段并在 `from_view` 透传。
- 该改动为**纯新增字段**，不迁移、不改请求参数、不改错误码；`subject_id` 过滤同样作用于两个新字段（前端首页不传 `subject_id`，即跨课程口径）。

### 5.2 前端 API 严格解析（`frontend/src/api/mastery.ts`）

- `LearningReportSummary` 接口增加 `today_answered: number`、`streak_days: number`。
- `parseReportSummary` 用 `reportCount` 校验两字段，并增加一致性校验（任一不满足抛 `REPORT_RESPONSE_INVALID`）：
  - `today_answered` 必须等于 `trend.points` 最后一点的 `answered`（在 `parseLearningReport` 中比较）；
  - `today_answered <= total_answered`；
  - `total_answered === 0` 时 `streak_days === 0`；
  - `streak_days <= practice_days`（`practice_days` 为全历史有作答的不同北京日期数）。
- 同步更新 `mastery.test.ts` 合法夹具与新增非法响应用例；`MasteryView.test.ts` 的报告夹具补齐两字段。

### 5.3 北京时间工具（`frontend/src/utils/beijingTime.ts` 新建）

- `beijingHour(date: Date): number`（`Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Shanghai", hour: "2-digit", hour12: false })`，注意 `24` 归零处理：`hour % 24`）。
- `beijingGreeting(date: Date): string`：`<11` 上午好、`<14` 下午好、`<18` 傍晚好、其余 晚上好。
- `formatBeijingTodayText(date: Date): string`：`Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "long", day: "numeric", weekday: "long" })`。
- `beijingDateKey(date: Date): string`：`YYYY-MM-DD`（Asia/Shanghai），用于跨日检测（见 §5.6.1）。
- `StudentHomeView` 的问候语、日期文本与 `beijingMinutesNow` 统一使用 `Asia/Shanghai`；删除 `new Date().getHours()`。
- 新增 `src/utils/beijingTime.test.ts`，用固定 UTC 时刻断言跨日/边界小时的北京输出。

### 5.4 侧栏（`frontend/src/components/AppShell.vue`）

- `studentNavGroups`：

  | 分组 | 项目（顺序） |
  |---|---|
  | 学习 | 首页（`/`，exact）、智能出题（`/generate`）、自动组卷（`/workbook/new`）、预置练习册（`/preset-papers`）、AI 助手（`/assistant`） |
  | 记录 | 练习记录（`/history`）、错题复习（`/wrong`）、学情报告（`/mastery`） |
  | 工具 | 导出记录（`/workbooks`）、我的反馈（`/feedback`）、个人设置（`/settings`） |

- 学生不再渲染底部 `.sidebar-utilities`（`utilityItems.length === 0` 时 `v-if` 隐藏容器）；管理端保持“管理”分组 + 题库统计/模型设置工具区不动。
- 新增个人设置图标（齿轮/滑杆线性图标），`target` 图标不再使用可移除；`sliders` 仍供管理端模型设置与个人设置使用。
- 路由不改：`/recommendations`、`/settings/model` 等全部保持可达；薄弱点推荐从首页薄弱点卡片、学情报告学习入口、练习结果页进入；模型设置从 `/settings` 及题目生成/助手/题内提示的上下文链接进入。
- 新增侧栏 E2E 断言（见 §5.8）。

### 5.5 个人设置与模型设置入口（`UserSettingsView.vue`、`ModelSettingsView.vue`）

- `UserSettingsView.vue`：
  - 设置页左侧分区导航末尾增加外部链接“模型设置 →”（`RouterLink to="/settings/model"`，类 `settings-nav__link`）。
  - 学习偏好分区下方新增 `settings-subsection`：标题“模型设置”、一行说明“配置题目生成与 AI 助手使用的自定义模型；API Key 只写不回显。”、`RouterLink class="secondary-action" to="/settings/model"` 文案“前往模型设置”。
- `ModelSettingsView.vue`：头部增加返回链接“← 返回个人设置”（`RouterLink to="/settings"`）。
- 通知提醒分区文案改为被动提醒口径：
  - `#settings-reminder-enabled` 标签 `<strong>开启每日练习提醒</strong>`，说明改为“到达设定时间后，打开首页时在页面顶部显示站内提醒；不发送浏览器推送、短信或邮件。”
  - `#settings-review-due-notice` 说明改为“开启后，今日有到期待复习的错题时，打开首页会在顶部横幅提示；到达每日提醒时间时也优先提示复习错题。”
- 头像菜单 `UserMenuPanel.vue` 保持“个人设置”入口，不新增模型设置项。
- 首页移除模型设置快捷入口（随快捷入口区块一并移除）。
- 所有既有指向 `/settings/model` 的上下文链接（`ModelSourceNotice`、`QuestionTutor` 保护/不可用提示、`AssistantView` 等）保持不变。

### 5.6 首页重构（`frontend/src/views/StudentHomeView.vue`）

#### 5.6.1 数据加载

`loadLearningData` 并行请求（`Promise.allSettled`）：

1. `todayReviews()` → `todayReviewCount`、`todayReviewItems`；
2. `listExercises("", 1, 50)` → `recentExercises`（用于进行中练习与最近练习）；
3. `getMasteryOverview()` → `mastery`；
4. `getRecommendations()` → `recommendationItems`（取前 3）；
5. `getLearningReport(7)` → `weeklyReport`（新增；解析失败视同报告请求失败）。

各自失败互不影响：`reviewsFailed / recentFailed / masteryFailed / recommendationFailed / reportFailed` 独立标记；`learningSequence` 丢弃过期响应（沿用）；统一提供重试按钮重新调用 `loadLearningData`。偏好加载沿用 `useUserSettingsStore`。

跨日刷新：现有 30 秒时钟定时器在更新 `clockNow` 的同时比较 `beijingDateKey(new Date())` 与上次加载时的北京日期；日期变化（北京零点跨日）时自动重新执行 `loadLearningData()`，使“今日已练”“待复习”“今日复习/连续打卡”与近 7 天趋势切换到新的一天；不会每 30 秒轮询数据（仅跨日触发一次）。

#### 5.6.2 今日任务卡（唯一主按钮）

- `nextStep` computed 路由优先级（数据失败按下表降级，不阻塞）：

  | 顺序 | 条件 | `to` | 按钮文案 | 卡片说明（reason） |
  |---|---|---|---|---|
  | 1 | 存在 `ongoing` 练习且最近练习请求成功 | `/exercises/{id}` | 继续作答 | 继续完成「课程 · 来源」，还剩 K 题 |
  | 2 | 最近练习/复习请求均成功、`todayReviewCount > 0`（不受 `review_due_notice_enabled` 控制，该开关只控制横幅） | `/wrong?tab=today` | 开始今日练习 | 今天有 N 道错题到期待复习，先巩固错题 |
  | 3 | 最近练习/推荐请求均成功、`recommendationItems.length > 0` | `/recommendations` | 开始今日练习 | 先补强薄弱考点「首个推荐考点名」 |
  | 4 | 其余（含复习/推荐请求失败、推荐为空（如所有考点已达标或课程暂无启用考点）） | `/generate` | 开始今日练习 | 按你的学情生成一组新练习 |

  说明：推荐分支与首页“薄弱点推荐”卡片使用同一份 `getRecommendations()` 结果，做到“卡片有推荐，主按钮就去推荐”；新用户在有启用考点时后端按初始掌握度返回推荐，因此也会进入 `/recommendations` 页查看路径与理由后再生成（符合决策点 4）；没有任何推荐时才落到智能出题。

- 初始加载未完成（`learningLoading` 且尚无任何学习数据）时主按钮禁用并显示“正在准备今日任务…”；数据到达后启用。
- 主按钮为真实 `<button>`（`router.push(nextStep.to)`），样式沿用主渐变胶囊；全页不再有第二个主按钮样式控件（最近练习空态改用次级文字链接）。
- 卡片指标（三栏，桌面横向、≤680px 单列）：
  - **待复习**：`todayReviewCount` 题（加载中 `…`；`reviewsFailed` 显示 `—`）；
  - **今日已练**：`${today_answered} / ${daily_goal} 题` + 进度条（百分比封顶 100）；`reportFailed` 显示 `—`；达成（`today_answered >= daily_goal`）时展示“今日目标已达成”正向徽标；
  - **连续打卡**：`streak_days` 天（`reportFailed` 或偏好未加载未知时 `—`；0 天显示“连续打卡 0 天”）。
- 卡片底部一行小字（若 `reviewsFailed || reportFailed || recentFailed`）：`学习数据加载失败` + 文字按钮“重试”。

#### 5.6.3 近 7 天真实趋势卡（替换两张假 KPI 卡）

- 标题“近 7 天”+ 右侧“学情报告 ›”（`/mastery`）。
- 两个真实指标：`近 7 天作答 {summary.window_answered} 题`、`正确率 {percent(window_correct_rate) 或 —}`；均来自 `weeklyReport`（`days=7`，与学情报告同口径，包含复习/变式等全部正式作答）。
- 7 根柱形：原生 SVG / CSS 柱高来自 `trend.points[i].answered` 相对最大值（最大值为 0 时全部显示基线并提示“近 7 天还没有作答记录”）；今日柱高亮；每根柱 `height >= 4px` 仅用于可见性，`aria-hidden="true"` 的图形配 `role="img"` 与 `aria-label`（例如“近 7 天每日作答数：12-24 5 题，… 12-30 12 题”），另提供 `visually-hidden` 列表读出逐日作答数。**不得再出现任何硬编码高度。**
- 加载中显示“正在加载近 7 天数据…”；失败显示“近 7 天数据加载失败，请重试”+ 重试按钮。

#### 5.6.4 单条通知横幅

首屏只渲染一条横幅（`<section class="home-notice" :class="variantClass" role="status">`），按优先级取第一个成立项：

| 优先级 | 条件 | 内容与动作 | 保留类名 |
|---|---|---|---|
| 1 | `feedback && unread_count > 0 && preferences.feedback_notice_enabled` | 标题“题目反馈处理结果”+“N 条未读”；列表最多 3 条（类型标签、处理结果、题干摘要、处理说明）；“查看全部”链接 `/feedback`；“全部标为已读”按钮（保留错误 `role="alert"` 与禁用态） | `home-feedback-notice` |
| 2 | `preferences.daily_reminder_enabled` 且北京时间已到 `daily_reminder_time` | 若 `preferences.review_due_notice_enabled` 且 `todayReviewCount > 0`：`已到练习时间（HH:MM），今日还有 N 道错题待复习` + 链接“去复习错题 →”`/wrong?tab=today`；否则：`已到练习时间（HH:MM），开始今天的练习吧` + 链接“去开始练习 →”`/generate` | `home-reminder` |
| 3 | `preferences.review_due_notice_enabled` 且 `todayReviewCount > 0` | `今日有 N 道错题到期待复习` + 链接“去错题复习 →”`/wrong?tab=today` | `home-review-notice` |

- 三者互斥：未读反馈标为已读后，若满足 2 或 3 则横幅自动切换为对应内容。
- `review_due_notice_enabled` 只控制“提醒”类内容（横幅与提醒文案是否提错题）；不影响任务卡“待复习 N 题”的展示与主按钮的路由优先级（到期复习仍优先）。
- 提醒文案明确为打开页面可见（配合设置页文案），不宣称推送。

#### 5.6.5 首屏以下

- `.home-board`：主列保留“掌握度概览”“薄弱点推荐”（原样保留类名 `home-mastery`、`home-weak` 与加载/失败/空态）；侧列只保留“最近练习”（`home-recent`，空态次级链接“去智能出题”）。移除“今日复习明细卡”（`home-today`），其功能由任务卡“待复习 N 题 + 开始今日练习 → `/wrong?tab=today`”承担。
- 移除 AI 助手大卡片（`home-assistant`）与快捷入口网格（`home-quick`）。
- 底部一行次级文字链接 `.home-secondary-links`：自动组卷（`/workbook/new`）、预置练习册（`/preset-papers`）、AI 助手（`/assistant`）、导出记录（`/workbooks`）。普通文字链接样式，不用主按钮/卡片。
- hero：`h1`（北京时间问候 + 名字，保留 `.visually-hidden` 的“欢迎回来，”以兼容现有标题断言）、日期行、去掉原副标语与两个按钮；不再放任何按钮或链接。

### 5.7 错题页深链 `?tab=today`

- `WrongReviewView.vue` 使用 `useRoute()`：初始化 `tab` 为 `route.query.tab === "today" ? "today" : "wrong"`；`watch(() => route.query.tab, ...)` 同步切换（复用 `switchTab` 逻辑加载对应数据，清空导出选择与错误）。
- `tab === "today"` 的加载同时请求 `todayReviews()` 与 `listWrong(queryForPage())`（`Promise.allSettled`）：今日复习成功即正常展示；错题本列表成功时同步更新 `wrong`、`wrongTotal`，使顶部“错题本记录”和标签徽标数字正确；`listWrong` 失败不阻塞今日复习，`wrongTotal` 置 `null` 并在模板显示 `—`（不再假显示 0）。`wrong` 分支逻辑不变。
- 首页任务卡、通知横幅中的今日复习入口统一使用 `/wrong?tab=today`。
- 不改变标签切换时 URL 的既有行为（保持不写回 query）。

### 5.8 测试与文档

**后端**

- `tests/unit/test_learning_report.py`：`compute_streak` 覆盖空集合、仅今天、今天+昨天、今天缺卡但昨天及之前连续、断档、未来日期忽略、跨 30 天以上不封顶。
- `tests/integration/test_learning_report_api.py`：更新空用户与主用户 summary 精确断言（含 `today_answered`、`streak_days`），补充“今天未作答时从昨天起算”的独立用户场景与主题过滤下的 streak；新增作答后 `today_answered` 立即增加。

**前端单测（Vitest）**

- `api/mastery.test.ts`：夹具补字段；新增非法响应（缺少 `today_answered`/`streak_days`、`today_answered` 与 trend 末点不一致、`streak_days > practice_days`、`total_answered=0` 但 streak>0）。
- `views/MasteryView.test.ts`：夹具补两字段，既有断言不变。
- `utils/beijingTime.test.ts`（新）：跨 UTC 日界的问候语与日期文本。
- `views/StudentHomeView.test.ts`：重写为覆盖任务卡四种路由分支与失败降级、初始加载禁用、目标进度/达成徽标/连续打卡、7 天真实柱高来自报告数据（不同数据得到不同柱高）、单横幅互斥与优先级及“全部标为已读”后切换、北京时间问候、报告失败重试、推荐/最近/掌握度失败、次级链接存在；删除旧 KPI 假柱图与 `home-today` 断言。
- `views/UserSettingsView.test.ts`：新增模型设置入口链接与说明文案。
- `views/ModelSettingsView.test.ts`：返回个人设置链接。
- `views/WrongReviewView.test.ts`：带 `tab=today` 查询参数挂载时默认选中今日复习标签，并断言同时加载错题本数量（成功显示真实数量；`listWrong` 失败时今日复习仍展示、错题本计数显示 `—` 而非 0）。

**E2E（Chromium）**

- 更新因入口变动失效的断言：`preset-paper.spec.ts`（“挑选一套练习”→ 侧栏“预置练习册”或次级链接）、`assistant.spec.ts`（“进入 AI 助手”→ 侧栏“AI 助手”）、`recommendation.spec.ts`（不再断言侧栏“薄弱点推荐”；改为断言不在侧栏 + 从首页“查看薄弱点推荐”进入）、`user-settings.spec.ts`（`.home-plan-panel__goal` 改为任务卡目标选择器；`.home-reminder` 仍可见且含 `00:00`）。
- 新增 `e2e/home.spec.ts`：用管理员 API 播种一门有考点的课程后，新学生登录 → 侧栏三组（学习 5 项、记录 3 项、工具 3 项，含导出记录/我的反馈/个人设置，不含薄弱点推荐/模型设置）、任务卡“开始今日练习”点击进入 `/recommendations`（有推荐时；无推荐考点时落到 `/generate` 由单测覆盖）、任务卡显示“今日已练 0 / N 题”与连续打卡、`/settings` 内“前往模型设置”跳到 `/settings/model` 且可返回、`/wrong?tab=today` 默认选中今日复习且“错题本记录”与标签徽标不显示为 0（新建错题后断言真实计数）、1366/375/320 无横向溢出。
- 保持反馈通知 `.home-feedback-notice` 类名与“全部标为已读”按钮，`feedback.spec.ts` 主流程不变；如因优先级顺序导致其断言受影响则同步调整。

**文档**

- `docs/UI视觉规范.md`：新增“核心原则与执行规则”章节（2 条核心原则 + 16 条执行规则原文）；改写“侧栏导航”“学生首页”“个人设置页/通知提醒文案”“模型设置入口”“测试基线数字”等章节，删除“不实现连续学习天数”的旧约束并写明连续打卡的来源与口径。
- `docs/开发交接文档.md`：§1/§4/§5.11.1（报告 summary 新字段）、§14 导航与首页描述、§16/§17 测试基线与路由入口变化、§18 新设计/审查索引；`README.md` 中学情报告接口说明补两字段、首页/侧栏描述同步。
- 完成后新增 `docs/reviews/2026-12-30-home-ia-redesign-review.md` 与工作日志。

### 5.9 涉及文件清单

- 后端：`app/domain/learning_report.py`、`app/application/learning_report_ports.py`、`app/infrastructure/learning_report_store.py`、`app/interfaces/http/learning_report_schemas.py`、`tests/unit/test_learning_report.py`、`tests/integration/test_learning_report_api.py`。
- 前端：`src/utils/beijingTime.ts`（新）、`src/utils/beijingTime.test.ts`（新）、`src/api/mastery.ts` 及测试、`src/views/StudentHomeView.vue` 及测试、`src/views/UserSettingsView.vue` 及测试、`src/views/ModelSettingsView.vue` 及测试、`src/views/WrongReviewView.vue` 及测试、`src/components/AppShell.vue`、`src/styles/redesign.css`（首页与新入口样式）、E2E 更新与新增 `e2e/home.spec.ts`。
- 文档：`docs/UI视觉规范.md`、`docs/开发交接文档.md`、`README.md`、新审查记录、`docs/superpowers/plans/2026-12-30-home-ia-redesign.md`。

## 6. 风险与应对

| 风险 | 应对 |
|---|---|
| 首页依赖报告接口，接口失败时进度区不可用 | 任务卡 CTA 与待复习/进行中/推荐均独立降级；报告失败仅进度与趋势卡显示 `—`/重试，不阻塞主按钮 |
| 移除侧栏“薄弱点推荐”“模型设置”降低可发现性 | 首页薄弱点卡片与学情报告学习入口仍直达推荐页；个人设置页新增模型设置入口并保留全部上下文链接与 `/settings/model` 路由 |
| 首页加载时短暂数据不全导致 CTA 指向错误路由 | 初始加载完成前主按钮禁用；失败源自动跳过对应路由分支 |
| 旧 E2E/单测依赖首页旧 DOM 与文案 | 同步改写测试但保留核心断言强度；反馈横幅保留 `.home-feedback-notice` 类名，提醒横幅保留 `.home-reminder`，复习提醒保留 `.home-review-notice` |
| 连续打卡口径歧义 | 明确“今天未作答时从昨天起算、不封顶、按所选课程范围、与学情报告同一过滤”；领域函数与接口测试双向覆盖 |
| 报告响应新增必填字段对旧客户端的兼容 | 本项目前后端同仓同版本部署；前端严格解析与后端测试同步更新，文档写明字段口径 |
| 推荐对零作答新用户默认非空，主按钮会进入 `/recommendations` 而非 `/generate` | 与首页“薄弱点推荐”卡片的数据来源保持一致（卡片有推荐则主按钮去推荐页，用户仍可看到路径与理由后再生成）；无启用考点或全部达标/推荐为空时自动落到 `/generate`，单测覆盖；新 home E2E 用播种课程保证确定性 |
| 直接打开 `/wrong?tab=today` 时错题本计数为 0 的假数字 | 今日标签同时拉取 `listWrong` 更新计数，失败时显示 `—` 而不是 0（见 §5.7） |
| 页面停留跨过北京零点后“今日”数据过期 | 30 秒时钟定时器检测 `beijingDateKey` 变化，跨日时自动重新加载学习数据（见 §5.6.1） |

## 7. 附录：产品原则与执行规则（原文，将逐字写入 `docs/UI视觉规范.md`）

### 核心原则

1. 让布局自己表达信息关系
2. 优先用画面传递信息，少用文字解释

### 16 条执行规则

1. 删除界面多余的解释说明文字
2. 删除标题上方多余的小标签
3. 靠布局结构表达元素之间的关系
4. 优先用图形、示意图表达，能用图就不用文字
5. 把文字下拉选择改成可视化选择控件
6. 单页只保留一个核心重点，避免多重点分散注意力
7. 标签不泛滥，仅用来标注特殊、重要信息
8. 不要做多层边框嵌套（框套框）
9. 卡片尺寸不要全统一，区分主次大小
10. UI风格贴合产品气质，设计呼应产品
11. 去掉无意义的多余阴影
12. 文案贴合用户真实处境，不用空泛宣传话术
13. 删除纯装饰用的Emoji
14. 删除无依据、编造的数字和热度数据
15. 卡片圆角不要过大，避免过度圆润
16. 页面内间距不要全统一，用间距区分层级
