# 第十六轮审查记录：作答页顶栏、学情热力与助手回复条优化（2027-01-01）

## 范围

按用户本轮四点反馈修改，分支 `codex/heatmap-layout-polish`（基于第十五轮合并提交 `a89bc4d`）：

1. **练习作答页顶栏**：非专注态标题行与进度轴、进度轴与题目卡之间的上下留白过大，要求压缩。
2. **学情报告页**：对比板块减少纯文字、增加图形；正确率趋势无论几天有效数据都统一画折线图；错题本与薄弱点推荐移到趋势右侧；用 LeetCode 风格热力图表示每日做题数量；去掉各数据下无用的描述性小字。
3. **学习首页**：同样用热力图表示每日做题数量。
4. **学习助手页**：模型与回复时间移到「重新生成」右侧并去掉 `·`、间距统一、整体放大；学情摘要卡图形化；卡片应位于 AI 回复之后、回复操作条之上。

本轮无新数据库迁移（最新仍为 `0023_assistant_message_model`），新增只读接口 `GET /api/v1/mastery/activity`。

## 设计与实现要点

| 块 | 实现 |
|---|---|
| 热力接口 | `domain/learning_report.py` 新增 `ACTIVITY_DAYS = 365`、`ActivityDay`、`ActivityCalendar`、`build_activity`（复用 `build_trend` 补零 + `compute_streak`）；`LearningReportStore.activity(user_id, subject_id, today)` 与 `LearningReportService.get_activity`；`SqlAlchemyLearningReportStore.activity` 先用 `_subject` 校验课程（未知 404），再用 `_daily_counts` 取过去 365 天；`GET /api/v1/mastery/activity?subject_id=` 返回 `start/end/days[{date,answered}]/total_answered/active_days/streak_days` |
| 热力组件 | `components/ActivityHeatmap.vue`：props `days / weeks / label`；周一为首行、按周分列（首列前补空、末列后补空）、5 档蓝色（0 / 1—4 / 5—9 / 10—19 / ≥20）、月份标签、周标签「一/三/五」、底部图例、`weeks` 只取最近 `weeks*7` 天；内部 `.activity-heatmap__scroll` 横向滚动，不撑破页面 |
| 学情报告 | `views/MasteryView.vue`：指标卡删除 `.helper-copy` 小字；新增 `.learning-activity` 每日作答卡（一年 365 天）；对比卡改为双条对比柱 + 差值胶囊 + 掌握度中轴双向条 + 薄弱点 0—100% 区间条；删除 `trendIsSparse` 分支，有作答即画折线图（1 天画点）；无作答时趋势头不重复空态句；`.learning-board__grid` 改为趋势 + 右侧 `.learning-side` 两栏；移除掌握度概览下方重复说明 |
| 学习首页 | `views/StudentHomeView.vue`：`loadLearningData` 并行加载 `getLearningActivity()`；标题「学习热力」，保留近 7 天三格指标，移除 7 天柱状图与相关计算，改为 `.home-week-heatmap` 内 20 周热力图；热力失败独立 `.home-week-card__activity-error` 重试，不影响报告指标；空态改「还没有作答记录」 |
| 助手回复条 | `views/AssistantView.vue`：`.assistant-cards` 移到 `.assistant-msg-actions` 之前；`.assistant-msg-meta` 收进 `.assistant-msg-actions__buttons` 紧跟重新生成按钮，拆成 `.assistant-msg-meta__model` / `__time` 去掉 `·`；按钮 34px、图标 18px、元信息 13px、统一 8px 间距 |
| 学情摘要卡 | `components/AssistantToolCard.vue`：改为 `.assistant-learning-tiles` KPI 数字块（今日待复习、今日已练、连续打卡、近 7 天/累计正确率、已提交练习、累计作答、正确率、活跃错题，正确率带 5px 进度条）+ `.assistant-mastery-list`（名称截断 + 橙条 + 百分比）+ `.assistant-wrong-chips`（题干单行截断 + 错因标签，最近错题最多 3 条）+ 今日待复习题目列表（仅有题目时显示）+ 按分区显示底部链接 |
| 作答页顶栏 | `styles/redesign/pages.css`：`.exercise-workspace:not(.exercise-workspace--focus)` 间距 10px，`.workspace-title-row` 与 `.exercise-progress-strip` 的 `margin-bottom` 归零；标题→进度轴→题目卡各 10px |
| 样式 | `styles/redesign.css`：重写周报对比卡、热力卡、学习侧栏、日常热力组件、助手回复条与学情摘要卡样式；`styles/redesign/pages.css` 移除 `.learning-trend__sparse` 并把看板网格改为两栏（≤960px 单栏、入口两列，≤560px 单列） |

## 审查发现与处理

| 序号 | 发现 | 处理 |
|---|---|---|
| 1 | 学情趋势删掉稀疏文字分支后，无作答时标题下 `trendSummary` 与空态句都输出「近 N 天还没有作答记录」造成重复 | 标题副文案改为 `v-if="trendHasData"`，空态只保留一处 |
| 2 | 薄弱点迁移区间条 `(0.7 - 0.5) * 100` 出现 `19.999999999999996%` 浮点尾数 | `moveRangeStyle` 对 left / width 四舍五入到 1 位小数，单测断言 `width: 20%` 通过 |
| 3 | 首页把「无作答」判定从 7 天趋势改为热力总量后，原有「趋势为空但历史有数据」的场景应正常展示热力 | `hasActivity` 改为判断 `activity.days` 中是否存在 `answered > 0`；7 天指标仍可全部为 0 而热力显示历史，单测覆盖 160 天窗口只保留最近 140 天 |
| 4 | 热力接口失败时若把整张首页报告卡标为告警，会误导覆盖学情指标 | 报告失败与热力失败拆开：报告失败沿用 `reportFailed` 与卡底重试；热力失败仅在热力区显示「每日作答热力加载失败 + 重试」 |
| 5 | 每日作答汇总在热力卡头与组件底部可能重复 | 组件底部只保留图例，汇总句（过去一年作答 N 题 · 作答 D 天 · 连续打卡 S 天）只在学情报告卡头显示；无障碍摘要仍写入 `role="img"` 的 `aria-label` |
| 6 | 助手工具卡原先在操作条之后，用户明确要求移到回答与操作条之间 | 模板调整顺序；新增单测断言末轮内容 HTML 中 `assistant-cards` 位于 `assistant-msg-actions` 之前；E2E 断言学情卡底边 ≤ 首轮操作条顶边 |
| 7 | 助手模型与时间移到「重新生成」右侧后，只剩时间（无模型）或文字过长时可能挤压按钮 | `.assistant-msg-actions__buttons` 使用 `flex-wrap: wrap`，元信息内部 8px 间距、时间不换行；E2E 断言元信息在重新生成按钮右侧且与按钮中轴对齐（误差 ≤4px） |
| 8 | 学情摘要卡底部链接原先分散在各分区，改为数字块后容易缺失（如仅 `report` 分区时仍应有 `/mastery`） | 底部链接按分区条件渲染：`mastery/report` → 查看学情报告，`wrong/today` → 错题本，始终有薄弱点推荐；`AssistantToolCard.test.ts` 覆盖 `sections=["report"]` 与四分区两种情况 |
| 9 | 首页、学情报告、助手单测与 E2E 多处断言旧文案与旧类名（`.home-week-trend__bar`、`.learning-trend__sparse`、`deepseek-flash · HH:mm`、`上期 X · delta`） | 同步更新单测与 E2E：首页改为热力格子 `data-answered` / 等级类断言；学情报告改为始终折线图 + 热力 365 格 + 右侧入口坐标断言；助手改为 meta 结构与位置断言；练习模式新增顶栏间距 6—12px 断言 |
| 10 | 移除掌握度概览下方说明句会影响原单测断言 | 更新为卡片自身文案「共 N 个考点 / 已作答…」并断言 `.mastery-overview-note` 不存在 |
| 11 | 全量 Vitest 与后端全量 pytest 并行运行时，2 个对 CPU 敏感用例超时（`router/index.test.ts` 懒加载 5s 超时、`ExerciseView.test.ts` 桌宠事件时序） | 后端全量结束后串行复跑全量 Vitest 确认通过；记录为并行负载导致的偶发超时，非代码回归 |
| 12 | 新增只读接口未做写入与副作用 | 只有 `SELECT` 聚合，不写库、不占用 LLM 调用；未知 `subject_id` 返回 404 与学情报告一致 |

## 保留项（按用户决策/范围）

- 助手消息仍不显示费用金额；用户消息仍不显示时间与模型。
- 学情周报仍不做导出。
- 热力图不做点击下钻与按题量筛选，仅悬停 `title` 提示日期与题数。
- 连续打卡仍沿用 `compute_streak` 规则（今日未答从昨天起算，断档即停），接口在 365 天窗口内计算。

## 验证结果

| 检查 | 结果 |
|---|---|
| 后端定向 `test_learning_report.py` + `test_learning_report_api.py` | 19 passed（含新增 `build_activity` 2 项、`/mastery/activity` 集成 1 项） |
| 后端全量 `pytest -q`（`PYTEST_DEBUG_TEMPROOT=.local/pytest-temproot-r16c`） | **915 passed + 2 failed in 1812.48s（30 分 12 秒）**；2 项失败均为既有 `test_document_processing.py` 的 worker 2 秒停止时序用例（`test_worker_polls_job_and_stops_gracefully`、`test_worker_restart_expires_stale_job_without_reembedding`），在本次慢速全量运行中触发 `asyncio` 2 秒 `TimeoutError`；单独复跑 **2 passed in 9.77s**，与本轮改动无关 |
| `ruff check app tests alembic` / `mypy app` | All checks passed / Success: no issues found in 207 source files |
| 前端全量 Vitest（后端全量结束后串行） | **91 个文件 / 793 项 passed**（92 项新增：`ActivityHeatmap.test.ts` 2、`mastery.test.ts` +3、`MasteryView.test.ts` / `StudentHomeView.test.ts` / `AssistantView.test.ts` / `AssistantToolCard.test.ts` 改写） |
| `npm run type-check` / `npm run build` | 通过 / 构建成功（入口 `index-CL56ajmG.js` 210.04 kB / gzip 78.97 kB；样式 `index-B5p0A7FK.css` 493.73 kB / gzip 80.69 kB） |
| Chromium E2E（`.local/playwright-alt.config.cjs`，5273/8100 + 测试库 + 假 Embedding/LLM，`--trace off` + 新输出目录，`processes.json` 每段前后备份恢复） | **35 项分三段全部通过**：A 12 passed（2.2m）/ B 11 passed（2.0m）/ C 12 passed（2.4m）；`practice-mode` 新增顶栏上下间距 6—12px 断言通过；`learning-report` 新增 365 格热力图、今日有作答、右侧入口坐标、始终折线图断言通过；`home` 学习热力格子与今日作答 >0 通过；`assistant` 学情卡位于操作条之上、元信息在重新生成按钮右侧且同轴、无 `·` 断言通过 |
| 视觉核对 | `.local/visual-review/mastery-r16.png`、`home-r16.png`、`assistant-learning-r16.png`、`assistant-actions-1366.png`、`exercise-strip-exam-1366.png` |
