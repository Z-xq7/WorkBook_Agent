# 首页信息架构重塑与数据可信度改造实施计划

设计：`docs/superpowers/specs/2026-12-30-home-ia-redesign-design.md`
分支：`codex/home-ia-redesign`（基线 `b3fd71a`，设计提交 `4efb9b5`）

## 任务总览

| # | 范围 | 主要文件 | 验证 |
|---|---|---|---|
| 1 | 学情报告 summary 新增 `today_answered` / `streak_days` | 后端 domain / ports / store / schema + 单测 + 集成测试 | pytest 单元与集成 |
| 2 | 前端学情报告严格解析与夹具 | `src/api/mastery.ts`、`mastery.test.ts`、`MasteryView.test.ts` | Vitest + type-check |
| 3 | 北京时间工具 | `src/utils/beijingTime.ts` + 测试 | Vitest |
| 4 | 学生侧栏三组化 | `src/components/AppShell.vue` | Vitest + E2E |
| 5 | 模型设置入口并入个人设置 + 提醒文案 | `UserSettingsView.vue`、`ModelSettingsView.vue` + 测试 | Vitest |
| 6 | 首页重构（任务卡、单横幅、真实 7 天卡、下沉） | `StudentHomeView.vue`、`redesign.css`、`StudentHomeView.test.ts` | Vitest + type-check + build |
| 7 | 错题页 `?tab=today` 深链 | `WrongReviewView.vue` + 测试 | Vitest |
| 8 | E2E 更新与新增 `home.spec.ts` | `e2e/*.spec.ts` | Playwright |
| 9 | 文档、审查、全量回归与合并 | `UI视觉规范.md`、交接文档、README、审查记录、日志 | 全量 pytest / Vitest / E2E |

## Task 1 后端 summary 扩展

- `domain/learning_report.py`：`compute_streak(active_days: Iterable[date], today: date) -> int`。
- `application/learning_report_ports.py`：`LearningReportSummary` 加 `today_answered: int`、`streak_days: int`（放在 `window_correct_rate` 之后）。
- `infrastructure/learning_report_store.py`：`_answered_days`（同 `_lifetime_counts` 的 join/过滤 + 可选课程过滤，`DISTINCT date(timezone('Asia/Shanghai', created_at))`）；`today_answered = daily_counts.get(today, (0, 0))[0]`；`streak_days = compute_streak(days, today)`。
- `interfaces/http/learning_report_schemas.py`：响应 summary 增两字段并透传。
- 测试：
  - `tests/unit/test_learning_report.py`：`compute_streak` 空集、仅今天、今天+昨天、今天缺卡从昨天起算、断档、未来日期忽略、跨 30 天以上不封顶。
  - `tests/integration/test_learning_report_api.py`：更新空用户与主用户各 summary 精确断言（主用户全课程 today_answered=2、streak_days=4；课程 A today_answered=1、streak_days=4；窗口 7 同；其他用户 today_answered=5、streak_days=1；空用户 0/0；停用课程 0/0）；新增「今天未作答从昨天起算」独立用户（T-1、T-2 作答，今天无作答 → today_answered=0、streak_days=2）与课程过滤；新增作答后 today_answered 立即增加。

## Task 2 前端学情报告解析

- `api/mastery.ts`：`LearningReportSummary` 加 `today_answered`、`streak_days`；`parseReportSummary` 用 `reportCount` 校验并增加一致性：`today_answered <= total_answered`、`total_answered === 0 => streak_days === 0`、`streak_days <= practice_days`；`parseLearningReport` 校验 `summary.today_answered === points[last].answered`。
- `api/mastery.test.ts`：夹具补两字段（last answered=0、streak_days=2）；空夹具 streak_days=0；新增非法用例（缺字段、与 trend 末点不一致、streak > practice_days、total=0 但 streak>0、today_answered > total_answered）。
- `views/MasteryView.test.ts`：`makeReport` 补 `today_answered`（末点 answered）与 `streak_days`（practiceDays>0 ? 1 : 0），并支持 `streakDays` 覆盖。

## Task 3 北京时间工具

- `utils/beijingTime.ts`：`beijingHour`（`hour % 24`）、`beijingMinutes`（北京时区时*60+分）、`beijingGreeting`（<11 上午好 / <14 下午好 / <18 傍晚好 / 其余 晚上好）、`formatBeijingTodayText`（`zh-CN` 月日周）、`beijingDateKey`（`YYYY-MM-DD`）。
- `utils/beijingTime.test.ts`：固定 UTC 时刻覆盖跨日（UTC 16:30 属于北京次日）、00 点、边界小时（10:59/11:00、13:59/14:00、17:59/18:00）、日期文本、dateKey。

## Task 4 侧栏

- `AppShell.vue`：学生 `navGroups` 三组：学习（学习首页、智能出题、自动组卷、预置练习册、AI 助手）、记录（练习记录、错题复习、学情报告）、工具（导出记录、我的反馈、个人设置）；学生 `utilityItems` 为空数组，模板 `.sidebar-utilities` 加 `v-if="utilityItems.length > 0"`；管理端保持不变；移除 `target` 图标，新增 `gear` 图标供个人设置使用。

## Task 5 个人设置与模型设置入口

- `UserSettingsView.vue`：`settings-nav` 末尾加 `RouterLink.settings-nav__link`「模型设置 →」→ `/settings/model`；学习偏好卡片表单后加 `settings-subsection`（`h3` 模型设置 + 说明「配置题目生成与 AI 助手使用的自定义模型；API Key 只写不回显。」+ `RouterLink.secondary-action`「前往模型设置」）；通知提醒两段说明改为打开首页可见的站内提醒口径。
- `ModelSettingsView.vue`：标题行 `title-actions` 前加 `RouterLink secondary-action`「← 返回个人设置」→ `/settings`。
- 测试：`UserSettingsView.test.ts` 导航项断言追加外部链接、模型设置入口存在、提醒文案含“打开首页”；`ModelSettingsView.test.ts` 断言返回链接。

## Task 6 首页重构

- `StudentHomeView.vue`：按设计 §5.6 重写脚本与模板：
  - 引入 `useRouter` 与 `beijingTime` 工具；问候/日期/提醒全部北京时间；删除 emoji 与副标语。
  - 五路 `Promise.allSettled`（新增 `getLearningReport(7)`、`reportFailed`、`weeklyReport`）；30 秒时钟检测 `beijingDateKey` 跨日自动重载。
  - 单横幅 `activeNotice`（feedback > reminder > review）互斥。
  - 今日任务卡：`nextStep` 四分支、初始加载禁用、待复习/今日已练进度/目标徽标/连续打卡、失败重试。
  - 近 7 天真实趋势卡：真实指标与柱高（`Math.max(4, round(answered / max * 56))` px）、今日高亮、`role="img"` + aria-label + visually-hidden 列表、无数据提示、失败重试。
  - 首屏以下：主列掌握度概览 + 薄弱点推荐，侧列最近练习（空态次级链接）；删除今日复习明细、AI 助手卡、快捷入口；底部 `.home-secondary-links` 四个文字链接。
- `redesign.css`：新增 `.home-notice`、`.home-task-card*`、`.home-week-card*`、`.home-secondary-links` 样式及 ≤900/680px 适配；不新增令牌。
- `StudentHomeView.test.ts` 重写：路由四分支与失败降级、初始禁用、进度/达成/打卡/偏好未加载、真实柱高随数据变化、aria 与隐藏列表、单横幅优先级与标为已读后切换、提醒到点与跨日、北京时间问候、报告失败重试、最近/掌握度/推荐失败降级、次级链接、无假柱图/无 home-today/home-assistant/home-quick。

## Task 7 错题页深链

- `WrongReviewView.vue`：`useRoute`；初始 `tab` 从 `route.query.tab === "today"`；`watch` query 变化复用 `switchTab`；`wrongTotal` 改为 `number | null`（初始 `null`，模板显示 `—`，分页/统计做空值保护）；today 分支 `Promise.allSettled([todayReviews(), listWrong(queryForPage())])`，listWrong 成功同步 `wrong`/`wrongTotal`，失败 `wrongTotal = null` 且不阻塞今日复习。
- `WrongReviewView.test.ts`：`/wrong?tab=today` 默认选中今日复习、同步真实错题数；`listWrong` 失败时今日复习仍展示且计数为 `—`。

## Task 8 E2E

- 更新 `assistant.spec.ts`（侧栏「AI 助手」）、`preset-paper.spec.ts`（侧栏「预置练习册」）、`recommendation.spec.ts`（侧栏无「薄弱点推荐」，首页卡片「查看薄弱点推荐」进入）、`user-settings.spec.ts`（任务卡目标与 `.home-reminder`）。
- 新增 `e2e/home.spec.ts`：播种课程与考点、新学生登录；断言侧栏三组（学习 5、记录 3、工具 3，不含薄弱点推荐/模型设置）、任务卡初始目标 0 / N、点击主按钮落到 `/recommendations`、`/settings` 模型设置入口与返回、`/wrong?tab=today` 默认今日复习与真实错题计数、三档视口无横向溢出。

## Task 9 文档与收尾

- `docs/UI视觉规范.md`：新增「核心原则与 16 条执行规则」原文；改写侧栏、个人设置、首页、模型设置、测试基线段落；删除「不实现连续学习天数」。
- `docs/开发交接文档.md`、`README.md`：学情报告 summary 两字段、首页/侧栏/模型设置入口、测试数字。
- 新增 `docs/reviews/2026-12-30-home-ia-redesign-review.md` 与 `.workbuddy/memory/2026-12-30.md`、更新 `MEMORY.md`。
- 全量回归（后端 pytest 与 E2E 串行）、恢复 `.local/run/processes.json`、合并 `master`（push 留沙箱外）。
