# 第十八轮审查记录：学情报告头部回调与首页学习热力三段（2027-01-02）

## 范围

按用户本轮三点反馈修改，分支 `codex/home-mastery-layout`（代码提交 `b146287`，基于第十七轮合并提交 `a91991a`）：

1. 学情报告页：页头标签「过去一年作答 — 题」改回「学习总览」；热力图卡标题「每日作答」改为「过去一年作答 — 题」（不加粗、字号略大）；热力图卡移到「学习总览」上方，即「近 7 天 / 近 30 天」选项上方。
2. 学习首页学习热力卡：固定 16 周（约 4 个月），格子由 12px 放大到 14px（14–16px），移除按容器宽度自适应周数；剩余宽度改为三段并排——近 16 周热力图（约 300px）、近 7 天作答柱 + 正确率折线（约 420px 起，悬停显示「周三 · 10 题 · 20%」）、本周打卡（7 个圆点 + 连续打卡天数 + 今日目标「已答/目标」环）。
3. 学习首页有错题待复习横向提示条时，横条上方大片空白：缩小日期标签到横条的距离，使横条上下间距一致。

本轮**纯前端、无后端与数据库改动**（无新迁移，最新仍 `0023_assistant_message_model`）。

## 设计与实现要点

| 块 | 实现 |
|---|---|
| 学情报告结构 | `MasteryView.vue`：`.learning-activity` 热力卡从 `v-else-if="report"` 块内移到 `.learning-board` 内、`<header class="learning-board__head">` 之前（报告加载/失败时仍独立展示）；页头 `h2` 恢复「学习总览」且不带 `.learning-board__total`（沿用 19px/760），课程下拉与近 7 天/近 30 天保持在头部右侧；热力卡 `h3.learning-board__total` 显示 `activityTotalText`（过去一年作答 N 题 / — 题 / … 题），右侧保留「作答 D 天 · 连续打卡 S 天」，删除「每日作答」文案。 |
| 学情热力标题样式 | `redesign.css` 新增 `.learning-card__head .learning-board__total { margin:0; font-size:17px; font-weight:500; line-height:1.35; }`，以二类选择器覆盖 legacy `.learning-card__head h3` 的 15px/680。 |
| 首页固定 16 周 | `StudentHomeView.vue` 删除 `watch`、`ResizeObserver`、`heatmapEl/heatmapWidth/heatmapWeeks` 与 `HEATMAP_*` 常量；固定 `HOME_HEATMAP_WEEKS = 16`，`ActivityHeatmap :weeks="16"`，段内格子 `--hm-cell: 14px; --hm-gap: 3px`（16 列约 293px）；段头右侧「共作答 N 题」由 `heatWindowTotal` 按同一 16 周整周列窗口求和。 |
| 首页近 7 天趋势 | 新组件 `components/HomeWeekTrend.vue`：props `points`、`windowEnd`；viewBox 420×136，作答柱按最大题数缩放、今日蓝柱；正确率折线 `#d9822b` 仅连接连续有正确率的日期（孤立点只画圆点）；7 个透明命中区 `tabindex="0"`，纯 CSS 悬停/聚焦显示 `.home-week-trend__tip`「周X · N 题 · X%」或「周X · 未作答」，首末列贴边对齐；SVG `aria-label` 给出总作答与总正确率。 |
| 首页本周打卡 | `weekDays` 由 `todayKey`（北京时间，随 30s 时钟）推出本周一至周日，计数取 `activity.days` 与 `report.trend.points` 合并映射；`.home-week-dots` 7 个圆点（已作答蓝点 `.is-done`、今日外圈 `.is-today`、未来浅灰 `.is-future`），`.home-week-streak` 连续打卡 N 天，`.home-week-goal` 48px 目标环（周长 2π×20，`stroke-dasharray` 按 `goalPercent`）中心显示 `已答/目标`；`.home-week-checkin` 撑满并 `justify-content: space-between`。 |
| 首页三段网格 | `.home-week__body` 改为 `300px minmax(0,1fr) minmax(220px,260px)`（gap 12/20px）；三段 `.home-week__block`，后两段左侧 1px 分隔线与 20px 左内边距；`≤1120px` 两列（打卡跨两列、上边框），`≤760px` 单列；各段加载 / 失败 / 空态留在段内。 |
| 首页头部间距 | `.student-home .home-hero--board { padding-bottom: 0; margin-bottom: 18px; }`、`.home-hero__date { margin: 6px 0 0; }`；1366 实测日期标签底 → 错题横幅顶 18px、横幅底 → 今日任务卡顶 18px。 |

## 审查发现与处理

| 序号 | 发现 | 处理 |
|---|---|---|
| 1 | 新趋势图最初复用 `home-week-trend__bar / __value / __tick` 类名，与 `legacy.css` / `components.css` 旧 `.home-week-trend` 柱状图规则（`display:grid`、`height:116px`、柱宽/值标签/刻度样式）冲突，SVG 会被按 HTML 栅格排版压扁 | 组件内部改用 `__bar-mark / __value-label / __day-label / __rate-line / __rate-dot / __hit / __tip`；根 `.home-week-trend` 在 `redesign.css`（晚于 imports）显式覆盖为 `position:relative; display:block; height:auto`；单测按新类名断言 |
| 2 | 正确率折线若把所有有效点直接串成一条 `polyline`，会跨过未作答日形成误导性连线 | 改为按连续有效日期分段（`rateSegments`），孤立有效日只画圆点；`HomeWeekTrend.test.ts` 构造「孤立点 + 连续两点 + 孤立点」断言恰好 1 条折线、4 个圆点 |
| 3 | 浮层若居中定位，首列 / 末列提示会溢出趋势段边界或压到相邻卡片 | 首个子项提示 `left:0; transform:none`、末个子项 `right:0; left:auto; transform:none`；其余居中并限制在命中区上方 |
| 4 | 本周打卡若只读 `activity`，热力接口失败时圆点全部显示未作答，与「本周连续打卡 1 天」矛盾 | `answeredByDate` 合并 `activity.days` 与 `report.trend.points`（后写覆盖），热力失败时仍用报告 7 天趋势画点；打卡文本由同一 `weekDays` 生成 |
| 5 | 热力卡标题原 `h3` 被 legacy `.learning-card__head h3`（15px/680）压过 `.learning-board__total`（17px/500），标题变粗变小 | 以 `.learning-card__head .learning-board__total` 提高优先级；实测标题 17px/500，不加粗且大于辅助文字 |
| 6 | 首页头部原 `padding-bottom:18px + margin-bottom:18px` 使日期到横幅 36px，而横幅到任务卡仅 18px（用户截图问题） | 去掉 hero 底部内边距并把下边距设为 18px；用临时拦截 `/api/v1/review/today` 造出 `.home-review-notice` 实测两段均为 18px（`.local/visual-review/home-r18-notice.png`） |
| 7 | 本周打卡依赖「今天」，jsdom 用真实日期会让星期/圆点断言随运行日期漂移 | `StudentHomeView.test.ts` 学习热力卡 describe 使用 `vi.useFakeTimers({ toFake: ["Date"] })` 固定为 2026-12-30（周三），并保留 afterEach `useRealTimers()` |
| 8 | 首页 1366 宽时三段总宽需恰好填满卡片（原指标列 220 + 自适应热力在宽屏会改变布局） | 1366 实测卡宽 1070：热力 300 / 趋势 428 / 打卡 260 + 间距 40 = 1028（卡片内宽）；1536 实测卡宽 1240：300 / 598 / 260 + 40 = 1198，无右侧大片空白；`home.spec.ts` 断言三段横向排列、热力段 280—310、趋势 >380、末段离卡片右缘 ≤48 |
| 9 | 学情热力卡移出 `report` 条件块后，若仍放在 header 内会受头部 flex 高度影响；且加载/失败时页面不应空白 | 独立为 `.learning-board` 第一个子元素，依赖容器 12px gap 与「学习总览」头部相隔；E2E 断言热力卡底 ≤ 头部顶且热力卡底 < 近 7 天按钮顶 |
| 10 | 旧测试与 E2E 仍断言 `.home-week-card__metrics`、`Role=img`、自适应 52/30/20 周、「学习总览」不在页头等第十七轮口径 | 同步重写或更新 `StudentHomeView.test.ts` 学习热力卡 6 项、`MasteryView.test.ts` 看板用例、E2E `home.spec.ts` 与 `learning-report.spec.ts`；删除自适应周数用例，新增固定 16 周（108 格 / 16 列）用例 |
| 11 | 段头「近 16 周」旁的「共作答 N 题」若直接用 `activity.total_answered` 会统计过去 365 天，与「近 16 周」标题口径不一致（用户在 1 年前有大量作答时会显示偏大） | 新增 `heatWindowTotal`：按与 `ActivityHeatmap` 相同的整周列窗口（末列所在周的周一向前 15 周）过滤后求和；固定 16 周单测在窗口外 2025-12-31 放入 99 题，断言段头仍只显示窗口内 8 题；热力图 `aria-label` 的「共作答 N 题」由组件按可见日期计算，两者一致 |

## 保留项（按用户决策/范围）

- 学情报告热力卡仍为过去一年 365 天、5 档按题数着色、13/15/16/18px 视口断点、纸感 tooltip、方向键 ±7/±1 天与点击下钻 `/history?date=`。
- 学情正确率趋势卡仍为 700px 并排右侧入口；学情周报仍不导出。
- 首页学习热力卡只展示近 16 周热力，不再做 52 周或自适应；近 7 天趋势柱状图与正确率折线只表达 7 天窗口，不增加 30 天切换。
- 新手三步卡、桌宠、助手、后端接口与数据库均未改动。

## 验证结果

| 检查 | 结果 |
|---|---|
| 前端定向 Vitest | `HomeWeekTrend.test.ts` 2 项、`StudentHomeView.test.ts` 33 项、`MasteryView.test.ts` 13 项：**3 文件 / 48 项 passed**（另含 `ActivityHeatmap.test.ts` 4 项的一轮为 50 项 passed） |
| 前端全量 Vitest | **92 个文件 / 800 项 passed**（较第十七轮 +1 文件 +1 项：新增 `HomeWeekTrend.test.ts` 2 项、学习热力卡 7→6 项） |
| `npm run type-check` / `npm run build` | 通过 / 构建成功（入口 `index-C6rqYIny.js` 210.04 kB / gzip 78.96 kB；样式 `index-StYkpe43.css` 500,962 B ≈ 489.22 kB / gzip 81,949 B ≈ 80.03 kB） |
| Chromium E2E | **35 项分三段全部通过**（用户 5173/8000 开发服务运行中；手动以 `.local/playwright-alt.config.cjs` 同参数 5273/8100 起测试库 + 假 Embedding/LLM 测试服务，临时配置 `reuseExistingServer: true`：A 12 passed 1.2m / B 11 passed 1.1m / C 首次 11 passed + 1 failed（既有 `user-settings.spec.ts:330` 管理员用例在 375/320 视口 10s 偶发超时，见交接文档 §15 第 48 条），单跑 7.4s 通过后 C 段整段复跑 12 passed 1.4m；`home` 新增三段/固定 16 周/趋势悬停/7 圆点/目标环断言；`learning-report` 新增学习总览标题、热力卡标题与热力卡在头部/近 7 天选项上方断言） |
| 视觉与实测数据 | `.local/visual-review/home-r18-1536.png`：卡宽 1240，热力 300 / 趋势 598 / 打卡 260，热力 111 格；`home-r18-1366.png`：卡宽 1070，热力 300 / 趋势 428 / 打卡 260；`mastery-r18-1536.png`：热力卡顶 87 高 260（标题「过去一年作答 5 题」17px/500），学习总览头部顶 359，指标条顶 415，趋势卡 700 / 右侧入口 528 并排；`home-r18-notice.png`：日期底 → 错题横幅顶 18px、横幅底 → 任务卡顶 18px；1366/375/320 无横向溢出 |
| 后端 | 本轮未改后端代码与迁移；沿用第十七轮全量 918 passed 与 `ruff`/`mypy` 结论，不重复执行后端全量 |
| 环境清理 | 临时截图脚本已删除；测试服务 5273/8100 已停止（`scripts/stop-local.ps1`）；`.local/run/processes.json` 已从 `processes.user-r18.json` 恢复，用户 5173/8000 服务始终运行 |
