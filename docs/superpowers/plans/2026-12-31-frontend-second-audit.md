# 第二轮前端审查优化实施计划（2026-12-31 第七轮）

## 任务

1. 薄弱点推荐：重写 `recommendationReason`（数据依据 + 无依据隐藏）；模板拆为 `recommendation-list + recommendation-alternates`；圆环/指标行/备选条标注“本层次 / 全层次汇总”；`RecommendationView.test.ts` 同步并补无依据用例。
2. 错题复习：`WrongReviewView.vue` 增加 `selectedWrongId / selectedWrong` 与 `selectWrong`（窄屏滚动到详情）；列表项 `.wrong-list-item` + 详情 `.wrong-card`；导出/勾选/分页行为保持；统一样式；`WrongReviewView.test.ts` 适配并补分栏切换测试；E2E `wrong-export` 改用 `.wrong-list-item`、`reference-questions` 先点列表项。
3. 练习结果：`deltaText/deltaClass` 增加持平与中性态；摘要文案去重；逐题工具条吸顶；错因计数列不换行；更新 `ExerciseResultReferenceView.test.ts` 并补持平用例；`preset-paper.spec.ts` 同步摘要断言。
4. 练习记录：文案改“可导出 N 份”；导出面板改顶部分隔线样式；`HistoryView.test.ts` 补断言。
5. 题库统计：空反馈改单句摘要；CSS 固定像素宽渲染并保持 `viewBox` 常量；`QuestionStatsView.test.ts` 补空反馈用例。
6. 其余：`GenerationForm` 禁用态、`WorkbookView` 总题量行、`PresetShelfView` 空态、`MasteryView` 入口、`UserSettingsView` 列宽、`StudentHomeView` 圆点状态类、`ReviewQueueTable` 质量分与 title、`AssistantView` 回到最新逻辑与角标、`AppShell` 侧栏间距（`shell.css`）；相应单测补充。
7. 全量验证：`npx vitest run`、`npm run type-check`、`npm run build`；独立端口（5273/8100）全量 Chromium E2E；1366/375/320 截图核对（重点：推荐两列 16px 间距、错题分栏页高与列表滚动、统计图字号 10px、设置卡 760px、侧栏无滚动、工作台外无横向溢出）；更新文档（UI视觉规范、README、交接文档、review 记录、工作日志）。
