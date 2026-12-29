# 首页信息架构重塑与数据可信度改造审查记录

日期：2026-12-30

分支：`codex/home-ia-redesign`（基线 `b3fd71a`，设计 `4efb9b5`，计划 `f2c0a48`）
设计：`docs/superpowers/specs/2026-12-30-home-ia-redesign-design.md`
计划：`docs/superpowers/plans/2026-12-30-home-ia-redesign.md`

## 1. 范围

- 后端：`GET /api/v1/mastery/report` 的 `summary` 新增 `today_answered`、`streak_days`（`domain/learning_report.compute_streak`、端口、存储 `_answered_days`、HTTP Schema），无迁移、无新接口、无请求参数/错误码变化。
- 前端：`utils/beijingTime.ts`、`api/mastery.ts` 严格解析、`StudentHomeView.vue` 重构、`AppShell.vue` 学生侧栏三组、`UserSettingsView.vue` 模型设置入口与提醒文案、`ModelSettingsView.vue` 返回链接、`WrongReviewView.vue` `?tab=today` 深链与计数占位、`redesign.css` 新版块与窄屏收缩。
- 测试：后端 `test_learning_report.py`（新增 `compute_streak` 用例）、`test_learning_report_api.py`（精确断言与今天未作答新用户场景）；前端 `mastery.test.ts`、`MasteryView.test.ts`、`beijingTime.test.ts`（新）、`StudentHomeView.test.ts`（重写 26 项）、`UserSettingsView.test.ts`、`ModelSettingsView.test.ts`、`WrongReviewView.test.ts`（新增 3 项）；E2E 更新 `assistant`/`preset-paper`/`recommendation`/`user-settings`，新增 `home.spec.ts`。
- 文档：`docs/UI视觉规范.md`（新增核心原则与 16 条执行规则原文并改写侧栏/设置/首页/模型设置/基线）、`docs/开发交接文档.md`、`README.md`。

## 2. 审查方式

按任务逐项 TDD 提交后，核对设计文档 §5.1—§5.9 与实现差异，重点检查：口径一致性（报告过滤条件、课程范围、北京时间分日）、失败降级（五路数据各自失败不阻塞主按钮）、互斥优先级（单横幅）、窄屏溢出、旧测试与 E2E 入口迁移、文档口径一致性。

## 3. 发现与处理

| # | 发现 | 处理 |
|---|---|---|
| 1 | 连续打卡口径：若今天无作答要从昨天起算；未来日期不得延续也要忽略；超过 30 天不封顶 | 领域纯函数 `compute_streak` 按集合递减；单测覆盖空集/仅今天/今天+昨天/今天缺卡从昨天/断档/未来日期/跨 45 天；集成测试新增独立用户（T-1、T-2 有作答、今天无作答、课程 B 仅 T-20 有作答）验证全课程 `today_answered=0, streak_days=2`、课程 B `streak_days=0` |
| 2 | `_answered_days` 必须与累计统计同过滤（`scored_answer_filter`、参考评分表 outerjoin、可选课程） | 按 `_lifetime_counts` 的 join/where 实现 `SELECT DISTINCT date(timezone('Asia/Shanghai', created_at))`，并用主用户/课程 A/其他用户/空用户精确断言验证 |
| 3 | 学情报告新增字段前端严格解析的一致性：`today_answered` 必须等于 trend 末点 `answered`，且不超过 `total_answered`；无作答时 `streak_days=0`；`streak_days<=practice_days` | `parseLearningReport` 增加四项一致性校验与 7 个非法响应单测；`MasteryView.test.ts` 夹具同步补齐字段 |
| 4 | 首页首屏原三条横幅并列、两个主按钮/入口重复 | 单 `.home-notice` 互斥渲染（反馈 > 到点提醒 > 到期错题），保留原类名 `.home-feedback-notice`/`.home-reminder`/`.home-review-notice`；标为已读后自动落到下一条；主按钮为唯一 `button.primary-action`，单测断言页面仅一个主按钮样式控件；未读反馈与提醒在偏好未加载时按设计不检查 `loaded` 仍可展示反馈（沿用旧行为，见 §4） |
| 5 | 首页主按钮初始加载时可能按空数据落到错误路由 | `initialLoadDone` 门控：首次 `Promise.allSettled` 完成前按钮禁用并显示“正在准备今日任务…”；某个数据源失败会自动跳过对应分支，报告失败不影响主按钮；单测覆盖四分支、失败降级、禁用态 |
| 6 | 旧“本周已练 / 平均正确率”KPI 卡使用硬编码柱高 `[35,52,46,68,58,82,94]`，与学情报告口径不一致 | 删除两张卡，改为 `.home-week-card` 复用 `getLearningReport(7)` 的 `window_answered`、`window_correct_rate` 与 `trend.points`；柱高 `max(4px, round(answered/max*56))`，全 0 显示基线并提示“近 7 天还没有作答记录”；今日柱高亮；`role="img"` + `aria-label` + visually-hidden 列表；单测用两组不同数据断言柱高变化且不再存在 `.home-kpi-card` |
| 7 | 今日任务卡需要今日已练目标进度与连续打卡，偏好未加载时不能显示假值 | `today_answered / daily_goal` + 进度条 + 达成徽标；`streak_days` 在报告失败或偏好未加载时显示 `—`；达成徽标要求偏好已加载；单测覆盖 4/10、10/10、20/15（未加载偏好）场景 |
| 8 | 问候语使用设备本地小时、提醒判定与日期用北京时间，跨时区会不一致 | 新增 `utils/beijingTime.ts`（`beijingHour` `%24`、`beijingMinutes`、`beijingGreeting`、`formatBeijingTodayText`、`beijingDateKey`），首页问候/日期/提醒/跨日检测全部改用；删除 emoji 与副标语；固定 UTC 时刻单测覆盖跨日与 11/14/18 点边界 |
| 9 | 页面停留跨过北京零点后今日数据不刷新 | 30 秒时钟同时比较 `beijingDateKey`，变化时调用 `loadLearningData()`；单测验证 23:59:40 → 00:00:10 触发一次重拉，同日继续走动不重复拉取（不轮询数据） |
| 10 | 侧栏“薄弱点推荐 / 模型设置 / 导出记录 / 我的反馈”底部工具区与首页入口重复；模型设置无处归属 | 学生侧栏改三组（学习 5 / 记录 3 / 工具 3：导出记录、我的反馈、个人设置），学生不渲染 `.sidebar-utilities`；管理端保持原分组与工具区；个人设置左侧导航末尾与学习偏好卡片底部新增模型设置入口（`/settings/model` 路由与上下文链接不变），模型设置页头部新增“← 返回个人设置”；E2E 断言三组数量与不含薄弱点推荐/模型设置 |
| 11 | 提醒开关文案暗示推送，实际仅在打开页面且到点后显示 | 设置页两段说明改为“到达设定时间后，打开首页时在页面顶部显示站内提醒；不发送浏览器推送、短信或邮件。”与“打开首页会在顶部横幅提示”；首页提醒/错题横幅文案同步；设计文档与 README 口径一致 |
| 12 | `/wrong?tab=today` 直接打开时顶部“错题本记录”与标签徽标显示 0，且今日复习入口还要再点一次标签 | `WrongReviewView` 读取 `route.query.tab` 初始化并 `watch` 同步；今日分支 `Promise.allSettled([todayReviews(), listWrong(queryForPage())])` 同步真实错题数，失败时 `wrongTotal=null` 显示 `—` 且不阻塞复习；`wrongTotal` 初始改 `null`；单测覆盖深链、同步计数、列表失败占位与 query 切换 |
| 13 | 375px 视口下新版块引入后首页出现横向滚动 | E2E 实测 `document.scrollWidth=386 > 375`，定位为 `.home-board` 内“掌握度概览”卡片被长章节名撑开；在 `redesign.css` 为看板卡片与内部网格补 `min-width: 0` 与 `grid-template-columns: minmax(0, 1fr)`，复测 375/320 无溢出 |
| 14 | 新增 `e2e/home.spec.ts` 首轮把今日已练写成 0，实际播种提交的 5 道错题就是今天的 5 条有效作答 | 修正 E2E 预期为 `5 / 15 题`、连续打卡 1 天、近 7 天作答 5 题，并保留待复习 0、推荐路由与真实错题书数量 5 的断言 |
| 15 | `docs/UI视觉规范.md` 仍残留“不实现连续学习天数”“默认导出格式复选框”等旧约束 | 新章节收入 2 条核心原则与 16 条执行规则原文；删除旧约束，改写侧栏/首页/设置/模型设置/基线（Vitest 74 文件 522 项、E2E 26 项） |
| 16 | 全量 E2E 首轮出现 2 项失败：`workbook.spec.ts` 仍点旧首页“设置组卷条件”；`user-settings.spec.ts` 共享学生在全量顺序下残留未读反馈，单横幅优先级使 `.home-reminder` 被反馈横幅顶替（定向跑时反馈已读故未暴露） | `workbook.spec.ts` 改为侧栏主导航“自动组卷”；`user-settings.spec.ts` 在断言提醒前若存在 `.home-feedback-notice` 先点“全部标为已读”，验证单横幅自动切换，真实交互覆盖不削弱；重跑全量 26 项通过 |

## 4. 有意保留或后续可再看的小事

- 首页未读反馈横幅沿用旧逻辑：只要接口返回未读且默认 `feedback_notice_enabled=true` 就展示，不等待偏好加载完成（与设计 §5.6.4 条件一致，也保证设置接口失败时反馈通知仍可见）；若设置接口仍待返回，关闭该开关的用户可能短暂看到反馈横幅后消失，与旧版行为相同。
- `/wrong` 标签切换不写回 URL 查询参数（设计要求保持既有行为），因此从 `/wrong?tab=today` 手动点回“错题本”后，再次点击同一 `/wrong?tab=today` 链接（query 未变）不会触发 `watch`；属极少数路径，后续如需可在切换标签时同步 `router.replace`。
- 跨日刷新在 `loadLearningData` 结束时记录北京日期键；若请求进行中刚好跨过北京零点，极端情况下本次数据可能混合前后两天，下一轮 30 秒时钟不会再触发；概率极低，后续可在请求开始与结束各比较一次日期键。
- 首页某个数据源在重试时失败会保留该板块上一次成功数据（`recentExercises`/`mastery`/`recommendationItems` 沿用旧逻辑，`weeklyReport` 失败时清空）；报告失败已按设计显示 `—` 与错误。
- 未新增浏览器 Notification / PWA 推送、未把 `/settings/model` 表单合并进 `/settings`、未改管理端侧栏与管理首页。

## 5. 验证数据（2026-12-30）

| 检查 | 结果 |
|---|---|
| 后端单元 `tests/unit/test_learning_report.py` | 7 passed（含 `compute_streak`） |
| 后端集成 `tests/integration/test_learning_report_api.py` | 4 passed（含今天未作答从昨天起算新用户） |
| 后端全量 `pytest -q` | 857 passed in 804.27s（13 分 34 秒） |
| `ruff check app tests alembic` / `mypy app` | 通过 / 193 个源文件通过 |
| 前端全量 Vitest | 74 个文件 / 522 项通过 |
| `npm run type-check` / `npm run build` | 通过（仅既有单 chunk 体积提示） |
| Chromium E2E（`--trace off`，独立输出目录） | 26 passed（2.8 分钟） |
| 定向 E2E | `home.spec.ts` 1 passed；`assistant`/`feedback`/`preset-paper`/`recommendation`/`user-settings` 6 passed |

### 分提交记录

- `4d8ae4b` 学情报告新增 `today_answered` / `streak_days` 与测试；
- `98d737b`（Task 2）前端学情报告严格解析与夹具；
- `7100df3`（Task 3）`utils/beijingTime.ts` 与跨日边界测试；
- `bcbc3da`（Task 4）`AppShell.vue` 学生侧栏三组化；
- `25386db`（Task 5）个人设置模型设置入口与被动提醒文案；
- `93850f9`（Task 6）首页改为今日任务卡与真实近七天趋势；
- `1298f91`（Task 7）错题页 `?tab=today` 深链与计数占位；
- `d462908`（Task 8）E2E 更新、`home.spec.ts` 与 375px 看板收缩修复；
- 文档与收尾提交见 `git log --oneline`。
