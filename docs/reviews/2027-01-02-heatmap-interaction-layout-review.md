# 第十七轮审查记录：热力图交互、学情与首页布局优化（2027-01-02）

## 范围

按用户本轮六点反馈修改，分支 `codex/heatmap-interaction-layout`（基于第十六轮合并提交 `c35985f`）：

1. 首页「学习热力」卡右侧约 60% 空白：卡片改两列（左 220px 竖排三格指标，右热力图），周数按右列容器宽度自适应 `clamp(20, floor((宽度 − 24) / 15), 52)`，最多 52 周。
2. 学情报告「每日作答」卡右侧约 400px 空白：格子随容器放大（13 → 15/16/18px，间距 3/4px），填满卡片宽度；汇总信息移到卡片头右侧。
3. 热力图补交互：悬停/聚焦纸感 tooltip（「M 月 D 日 · 作答 N 题 · 正确率 X%」/「未作答」）、方向键按周/日移动、格子可聚焦、点击下钻 `/history?date=YYYY-MM-DD` 且练习记录按日期筛选。
4. 学情报告「正确率趋势」卡过宽、折线两侧留白：卡片收窄到 700px 贴合折线图，右侧学习入口占满剩余宽度。
5. 学情报告布局：「每日作答」移到学习总览指标上方，去掉「学习总览」小标签，改为「过去一年作答 N 题」（不加粗、字号略大）。
6. 首页「新手三步」卡：三步不再撑满整行，改为单行紧凑步骤条（状态小标签紧跟标题），整卡高度约 96px，完成自动消失逻辑保持。

本轮**无新数据库迁移**（最新仍为 `0023_assistant_message_model`）；扩展只读接口 `GET /api/v1/mastery/activity`（每日新增 `correct_rate`）与 `GET /api/v1/exercises`（新增 `date` 查询参数）。

## 设计与实现要点

| 块 | 实现 |
|---|---|
| 热力接口 | `domain/learning_report.py`：`ActivityDay.correct_rate: float \| None = None`，`build_activity` 透传 `TrendPoint.correct_rate`（无作答为 `None`）；`LearningActivityResponse` 每日项新增 `correct_rate`。无写入、无额外查询。 |
| 练习历史日期筛选 | `ExerciseQueryStore.list_history` / `ExerciseQueryService.history` / `SqlAlchemyExerciseStore.list_history` 新增 `day: date \| None = None`；`GET /api/v1/exercises` 新增 `date: date \| None`（FastAPI 校验，非法 422）；存储层 `exists` 子查询按 `AnswerRecord.created_at` 北京自然日 + `scored_answer_filter()` + `ExerciseItemRecord.exercise_id == ExerciseRecord.id` 匹配当日有作答记录的练习，可与 `status`、分页叠加。 |
| 热力组件 | `components/ActivityHeatmap.vue`：根 `role="group"` + 汇总 `aria-label`；`weeks` 改为按整周列裁剪（末列所在周的周一向前 `weeks` 列）；格子改为 `<button>`（`aria-label` 每日描述、`data-correct-rate`、roving tabindex），方向键左右 ±7 天 / 上下 ±1 天并 `nextTick` 聚焦；悬停/聚焦显示 `.activity-heatmap__tooltip`（绝对定位于根、左右夹紧、鼠标离开/失焦/滚动隐藏）；点击 `emit("select", date)`。 |
| 学情报告 | `views/MasteryView.vue`：页头 `h2` 改 `.learning-board__total`「过去一年作答 N 题」，移除「学习总览」标题；每日作答卡移到指标条上方，卡头右侧 `.learning-activity__meta`「作答 D 天 · 连续打卡 S 天」；热力图 `@select` → `openHistoryDate` → `router.push({ path: "/history", query: { date } })`。样式：热力格子在 `≥1360 / ≥1410 / ≥1520` 视口切 15 / 16 / 18px（间距 4px），卡片主体占宽约 95%；`.learning-board__grid` 改 `minmax(0, 700px) minmax(0, 1fr)`，趋势卡 `max-width: 700px`，右侧入口宽屏并排 / ≤1400px 竖排 / ≤1220px 单栏 / ≤560px 单列。 |
| 首页学习热力 | `views/StudentHomeView.vue`：`.home-week__body` 两栏（左 220px 竖排三格浅纸指标卡，右热力区或加载/失败/空态）；`ResizeObserver` 测量右列宽度，`heatmapWeeks = clamp(20, floor((宽度 − 24) / 15), 52)`，`aria-label` 同步「近 N 周每日作答热力图」；点击下钻同 `/history?date=`；`≤900px` 单栏且指标横排三列。 |
| 新手三步卡 | `views/StudentHomeView.vue` + `redesign.css`：头部标题与提示横排（`.home-onboarding__title`），步骤改 `flex-wrap` 内容宽度 `inline-flex` 步骤条，顺序「序号/✓ → 标题 → 状态小标签」，状态变圆角胶囊（未完成浅灰 / 已完成浅绿）；`≤780px` 纵向排列；三步完成后自动消失逻辑未改。 |
| 练习记录日期筛选 | `views/HistoryView.vue` + `api/exercises.ts`：`listExercises(..., date)`；`normalizeDateQuery` 校验路由 `date`（格式与真实日期，非法忽略）；筛选栏 `.history-date-filter` 日期胶囊 +「清除日期」`router.replace("/history")`；日期无记录空态「YYYY-MM-DD 没有练习记录」+「清除日期筛选」；监听 `route.query.date` 支持路由变化重载。 |
| 样式 | `styles/redesign.css`（热力按钮/tooltip/格子断点、页头标签、趋势网格、首页两栏、新手三步、学情卡头）；`styles/redesign/pages.css`（移除旧两栏规则、追加 `.history-date-filter`）。 |

## 审查发现与处理

| 序号 | 发现 | 处理 |
|---|---|---|
| 1 | `ActivityHeatmap` 原先 `weeks > 0` 时 `slice(-weeks*7)` 再按首日星期前补空格，55 周/51 周切片会产生 `weeks + 1` 列（末列仅空或部分），末列被 `.activity-heatmap__scroll` 横向裁掉；首页 1366 下最后一天（今天）格子只有一半可点，E2E `hover()` 落在卡片上导致 tooltip 不出现 | 改为整周列裁剪（最后一天所在周的周一为末列向前 `weeks` 列），`columns.length <= weeks`；新增单测断言 2 周窗口恰为 2 列、10 个日期格；自适应用例更新为 52/30/20 列对应 361/207/137 个日期格；首页 1366 实测 357 格全部可见 |
| 2 | 热力 tooltip 若放在 `.activity-heatmap__scroll` 内会被 `overflow-x: auto` 裁剪；若用 `position: fixed` 又受祖先 transform 影响 | tooltip 改为 `.activity-heatmap` 根的绝对定位子元素（根 `position: relative`）；计算左侧位置夹紧到 `[110, 根宽−110]`，顶部 `格子顶 − 根顶 − 8`，`translate(-50%, -100%)`；滚动容器 `@scroll`、根 `@mouseleave`、格子 `@blur` 隐藏；root 上左右越界不再被裁；单测断言相邻日期与无作答 tooltip 文案 |
| 3 | 若只靠 `title` 而非自定义 tooltip，无法满足「纸感 tooltip」且 AX 只有整图摘要 | 去掉每格 `title`，改 `aria-label` 完整描述；根节点由 `role="img"` 改为 `role="group"`（避免交互子元素被读屏忽略）；tooltip 本身 `role="tooltip" aria-hidden="true"` 避免重复播报；单测断言按钮标签、tooltip 文案与 `select` 事件 |
| 4 | 学情报告热力格子断点若按 52 列估算，365 天实际可能占 53 列（周一对齐后的前导空位），在 1400 视口会溢出卡片 4—10px 产生内部滚动 | 按 53 列重算断点为 1360 / 1410 / 1520；实测 1366 视口用 15px（宽 1027 / 卡片内宽 1034）、1536 视口用 18px（body 1186 / 卡片 1270 附近，相机实测卡宽 1240 时 body 1186 ≈ 95.6%），无横向滚动 |
| 5 | 学情页头与「每日作答」卡头都显示「作答 D 天 · 连续打卡 S 天」，重复信息 | 页头只保留「过去一年作答 N 题」，汇总只在每日作答卡头右侧显示；同步去掉未用样式 `.learning-board__meta` 并更新单测 |
| 6 | 趋势卡收窄到 700px 后，右侧入口若仍沿用 `minmax(220px, 280px)` 会把剩余宽度留空；宽屏两张入口卡挤在 280px 内又过窄 | 网格改 `minmax(0, 700px) minmax(0, 1fr)`；入口卡 `>1400px` 两列并排（1536 下卡片各约 258px），`≤1400px` 单列竖排（1366 下 358px 宽），`≤1220px` 网格单栏且侧栏限宽 700px；E2E 断言趋势卡 ≤701px、svg 宽 > 卡片 85%、入口在趋势右侧同顶对齐 |
| 7 | 首页热力卡原本三格指标横排上方 + 20 周固定，1280/1536 下大面积留白；若继续放上方，卡片无法形成左右两栏 | 改 `.home-week__body` 两栏，左 220px 三格竖排独立浅纸卡（`#f9f7f2` + `#e6e2d9`），右热力区；`ResizeObserver` 自适应周数，jsdom 默认 `clientWidth=0` 回退 20 周并在测试中伪造宽度与 observer 回调验证 52/30/20 周；`aria-label` 随周数同步 |
| 8 | 首页热力图在 1366 视口右列 790px，`weeks` 计算值为 51 → 依赖第 1 条的整周裁剪才恰好 51 列（原 52 列会横向溢出 15px 并裁掉今天格子） | 整周裁剪同时解决；首页 1366 实测 357 格全部在容器内，E2E 悬停今天格显示 tooltip「1 月 2 日 · 作答 5 题 · 正确率 20%」；1280/1366 自适应 45/51 周（>140 格），不再固定 20 周 |
| 9 | 点击格子下钻到 `/history?date=` 需要后端日期筛选，若按 `ExerciseRecord.started_at` 或 UTC 日过滤会漏跨天练习与北京时间 00:00—08:00 的记录 | 后端按 `AnswerRecord.created_at` 的北京时间自然日 + `scored_answer_filter()` 匹配，子查询从 `AnswerRecord` 经 `ExerciseItemRecord` 关联到 `ExerciseRecord`；集成测试覆盖今日 2 份跨课程、前日 2 份、空日 0 份、与 `status` 组合、隔离用户、非法日期 422、匿名 401；E2E 点击今天格后断言 URL、日期胶囊、练习记录非空，再点「清除日期」回 `/history` 且胶囊消失 |
| 10 | 热力日期缩略语在中文里缺少空格（原设计「12 月 31 日」）；tooltip 文案格式需与用户示例一致 | 统一 `monthDayText` 输出「M 月 D 日」；tooltip `M 月 D 日 · 作答 N 题 · 正确率 X%`，aria-label `M 月 D 日，作答 N 题，正确率 X%`；单测断言「12 月 1 日 · 作答 1 题 · 正确率 50%」与「12 月 5 日 · 未作答」 |
| 11 | `HistoryView` 的日期查询若非法（如 `2026-02-30`）或 `route.query.date` 数组形态，直接传给后端会出现 422 或拼接异常 | `normalizeDateQuery` 只接受字符串并校验日期回环；非法日期视为无筛选（不请求 date 参数），单测覆盖 `2026-02-30`；路由监听只在新值与本地 `dateFilter` 不同时重载，避免清除日期时重复请求 |
| 12 | 新手三步原为三等分 grid，每步 1/3 宽度只放一小段文字，整卡高约 130px 把热力卡推到第二屏 | 改 `flex-wrap` 内容宽度步骤条，单步 `inline-flex`，状态改 11.5px 圆角小标签紧跟前；头部标题与提示同排；1536 实测整卡高 90px，E2E 断言 ≤104px、三步同 top y、单步宽 < 卡片 40%、总宽 ≤820px |
| 13 | 全量后端回归暴露既有日期敏感测试：`test_admin_usage_api.py::test_admin_usage_aggregates_window_month_generation_and_config` 在非每月 1 日运行时，`today-1` 的助手记录仍在当月，`month.tokens_in/out` 少了 50/20 导致断言失败（`master` 同样复现，与本轮改动无关） | 在该测试中按 `(today - 1).month == today.month` 动态加上昨日记录 token；该文件单独复跑 3 passed；不改变业务代码与接口口径 |
| 14 | 测试断言大量依赖旧文案/结构（`role="img"`、`title`、`过去一年作答` 在卡内、`学习总览`、页头 meta 等） | 同步单测与 E2E：`ActivityHeatmap.test.ts` 4 项（按钮/标签、tooltip、点击与方向键、整周裁剪）、`mastery.test.ts` 加正确率解析校验、`MasteryView.test.ts` 改页头标签/顺序/下钻、`StudentHomeView.test.ts` 改 role/自适应周数/点击路由、`HistoryView.test.ts` 加日期胶囊/空态/非法日期 3 项；E2E `home` / `learning-report` / `onboarding-today-plan` 按新布局断言 |

## 保留项（按用户决策/范围）

- 热力图仍不做按正确率筛选或按题量区间筛选；只按作答题数分 5 档颜色。
- 学情周报仍不做导出；首页「学习热力」仍最多 52 周（约一年）。
- 从学情页某门课程筛选下点击格子跳到 `/history?date=` 时不额外带 `subject_id`（按用户指定 URL 仅带 `date`，练习记录页展示当日全部课程记录）。
- 学情报告与首页的暖纸配色、卡片圆角与既有全局规范不变；不引入 ECharts 或 Canvas。

## 验证结果

| 检查 | 结果 |
|---|---|
| 后端定向（`test_learning_report.py` + `test_learning_report_api.py`） | **20 passed in 22.47s**（含 `build_activity` 正确率断言、热力接口 `correct_rate` 与 `GET /api/v1/exercises?date=` 集成测试） |
| 后端定向（`test_admin_usage_api.py`，修复日期敏感断言后） | **3 passed in 8.27s** |
| 后端全量 `pytest -q`（`PYTEST_DEBUG_TEMPROOT=.local/pytest-temproot-r17full2`） | **918 passed in 925.74s（15 分 25 秒）**；首轮 917 passed + 1 failed（既有 `test_admin_usage_aggregates_window_month_generation_and_config` 在非月初运行时漏算昨日失败记录 token，已改为按是否同月动态计算后全量重跑通过） |
| `ruff check app tests alembic` / `mypy app` | All checks passed! / Success: no issues found in 207 source files |
| 前端全量 Vitest | **91 个文件 / 799 项 passed**（较上轮 +6：`ActivityHeatmap.test.ts` 2→4 项、`StudentHomeView.test.ts` +1、`HistoryView.test.ts` +3；`mastery.test.ts` 与 `MasteryView.test.ts` 更新断言） |
| `npm run type-check` / `npm run build` | 通过 / 构建成功（入口 `index-C86gOHlr.js` 210.04 kB / gzip 78.97 kB；样式 `index-C4qFCm4t.css` 496.60 kB / gzip 81.22 kB） |
| Chromium E2E（`.local/playwright-alt.config.cjs` 5273/8100 + 测试库 + 假 Embedding/LLM，`--trace off` + 新输出目录，`processes.json` 前后备份恢复） | **35 项分三段全部通过**：A 12 passed（1.2m）/ B 11 passed（1.2m）/ C 12 passed（1.4m）；`home` 新增两栏/自适应周数/填充率/tooltip 断言；`learning-report` 新增页头标签/卡片顺序/填充率/趋势卡 700px/热力 tooltip、方向键、点击下钻、清除日期断言；`onboarding-today-plan` 新增单行步骤与高度 ≤104px 断言 |
| 视觉与实测数据 | `.local/visual-review/home-r17-1536.png`：1536 视口卡宽 1240、左列 220、右列 960、热力主体 801（52 周 / 363 格）、新手三步整卡高 90px；`mastery-r17-1536.png`：卡宽 1240、热力主体 1186（占卡片 95.6%，18px 格 / 4px 间距）、趋势卡 700 / svg 662、右侧入口 528 两张并排；`mastery-r17-1366.png`：卡宽 1070、热力主体 1027（占 96.0%，15px 格 / 4px 间距）、趋势卡 700 / svg 662、入口竖排 358；E2E 实测首页 1366 显示 357 格（51 周）末列完整可悬停，1280 显示 315 格（45 周）；页面 1366 / 375 / 320 无横向溢出 |

