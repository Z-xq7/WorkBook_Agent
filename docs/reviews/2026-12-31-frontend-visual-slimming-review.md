# 前端质感优化审查记录（2026-12-31 第四轮）

## 1. 结论

按《前端优化清单.md》完成全部七部分优化，纯前端改动、无后端与数据库变更。核心结果：首页近 7 天学习卡压缩至 245px 且内部扁平化；学习助手去掉外框并改为轻量会话列表与 760px 统一阅读列；作答页新增完整专注模式（任务栏、侧栏图标栏、页签辅助栏、吸底操作区）；学情页改为指标数据带 + 稀疏趋势摘要 + 移动端少刻度；智能出题/自动组卷共用课程上下文并补充过渡与加载骨架；管理端状态与质量分去胶囊、低频操作悬停显现；全局统一“学习助手”命名、分层字号与 150–160ms 轻量动效。

## 2. 改动清单

| 领域 | 文件 | 说明 |
|---|---|---|
| 首页 | `views/StudentHomeView.vue`、`StudentHomeView.test.ts` | 去宣传副标题、图例与内层图表框；指标改横向细线分隔数据条；零值不显示数字；柱图高度 116px，卡片实测 245px |
| 助手视觉 | `views/AssistantView.vue`、`AssistantView.test.ts`、`api` 未改 | ≥1025px 去外框/圆角/背景，仅留 1px 竖线；54px 标题栏；轻量会话列表（标题 + 最近时间、状态圆点、悬停删除、>8 条搜索）；760px 阅读列；紧凑 Composer（无附件约 95px）；AI 正文 15px |
| 专注模式 | `stores/workspaceLayout.ts`、`components/AppShell.vue`、`views/ExerciseView.vue`、`QuestionTutor.vue`、`QuestionFeedback.vue`、`ExerciseView.test.ts` | 进入/退出专注；60px 任务栏；桌面侧栏折叠为 64px 图标栏（`title` 悬停名称、离开作答页自动恢复）；答题卡/提示/反馈页签 + `autoExpand` 自动展开；底部操作吸底且专注桌面端整屏 `100vh`（底边 = 900px） |
| 学情 | `views/MasteryView.vue`、`MasteryView.test.ts` | 四 KPI 合并 `.learning-metrics--strip`；1 个有效日期显示 `.learning-trend__sparse`；≤640px 轴刻度缩减为 3 个、取消 520px 滚动并放大 SVG 字号；图表右内边距 32 防末位标签裁切；未评估章节降权 |
| 智能出题/组卷 | `components/CourseContextField.vue`、`generation/GenerationForm.vue`、`generation/PracticeBlueprint.vue`、`workbook/PaperPreview.vue`、`workbook/PaperPreview.test.ts`、`views/WorkbookView.vue`、`WorkbookView.test.ts` | 共用课程上下文（单课程静态 `.generation-subject-static`、多课程下拉 `name="subject"`）；总题量数字 `value-swap`；进度条 150ms 过渡；`PaperPreview` `loading` 骨架与 `.workbook-preview-skeleton` |
| 管理端 | `components/review/ReviewQueueTable.vue`/`.test.ts`、`views/KnowledgeManagementView.vue`、`components/knowledge-base/DocumentTable.vue` | 题型/难度 `.review-meta` 纯文本；质量分去胶囊按分着色；状态改 `.review-status`/.document-status 圆点文字；知识考点与文档低频操作悬停/聚焦显现（触屏常显） |
| 命名/字号/动效 | `AppShell.vue`、`router/index.ts`、`ModelSettingsView.vue`/`.test.ts`、`components.css`、`pages.css`、`responsive.css` | 导航/路由/模型设置统一“学习助手”；解析与 AI 正文 15px；150–160ms 过渡与 shimmer 骨架；`prefers-reduced-motion` 关闭 |
| E2E | `assistant.spec.ts`、`home.spec.ts`、`tutor.spec.ts`、`feedback.spec.ts`、`practice-mode.spec.ts`、`learning-report.spec.ts` | 导航命名、悬停删除、页签交互自动展开、专注模式断言、稀疏趋势自适应 |

## 3. 复核中发现并修正的问题

| 问题 | 处理 |
|---|---|
| 首页卡实测 235px 略低于目标区间 | 图表高度 108→116px、底部内边距 +2px，复测 245px |
| 助手仍残留旧圆角卡片边框 | `components.css` 顶部统一卡片规则给 `.assistant-sidebar/.assistant-chat` 加了 14px 圆角与 1px 边框；在 ≥1025px 以更高优先级显式清零并仅保留竖线 |
| Composer 实测 104px 偏高 | 收敛内边距与底部间距后实测 95px |
| 专注模式侧栏未收窄 | `.app-sidebar` 的 `flex: 0 0 var(--sidebar-w)` 仍占 224px；补 `flex: 0 0 64px; min-width/max-width: 64px` 后实测 64px |
| 专注模式底部操作条停在内容下方而非视口底部 | 由 `position: sticky` 改为桌面端整屏 flex 布局（任务栏固定、内容区内部滚动、操作条作为底部 flex 项），实测底边 = 900px |
| 学情移动端末尾日期被 SVG 视口裁切 | `CHART.right` 16→32，末位刻度完整显示 |
| E2E 反馈用例超时 | 右侧改为页签后 `.question-feedback__toggle` 位于默认隐藏面板；更新 `feedback.spec.ts` 先点击“反馈”页签，交互自动展开后复跑通过 |
| 课程上下文单测失败 | 共享组件下拉补 `name="subject"`；`WorkbookView.test.ts` 单课程断言改为静态上下文 |

## 4. 验证数据

| 验证项 | 结果 |
|---|---|
| 前端 Vitest | **80 文件 / 626 项**全部通过（新增专注模式、页签、稀疏趋势、移动刻度、骨架、助手搜索、轻量列表等用例） |
| `npm run type-check` | 通过 |
| `npm run build` | 通过（仅既有单 chunk 体积提示） |
| Chromium E2E（独立端口 5273/8100） | **31 passed**（约 2.8 分钟；含新增专注模式断言） |
| 后端 | 本轮未改代码/迁移；沿用第三轮 `ruff`、`mypy` 与助手/模型/迁移相关 pytest 126 项结果 |
| 截图尺寸核对 | 首页近 7 天卡 1366×900 高 245px；助手 1366×900 `scrollHeight = innerHeight = 900`、layout/sidebar/chat 无边框圆角、聊天区透明、Composer 95px；专注模式侧栏 64px、任务栏 60px、底部操作条底边 900px、横向溢出 0；首页/学情/专注模式在 375 与 320 横向溢出均为 0 |
| 环境 | 测试服务已停止，8100/5273 关闭；用户 8000/5173 健康检查 200；`.local/run/processes.json` 已恢复为当前用户记录；临时截图脚本与 alt 配置已删除 |

## 5. 已知边界

- 专注模式状态不跨刷新持久化（刷新后回到常规作答布局），进入后离开作答页自动恢复侧栏与外壳状态。
- 历史会话只提供删除（无重命名后端能力）；搜索在超过 8 条时出现，仅按标题做本地过滤。
- 学情稀疏阈值按“有效作答日期仅 1 天”处理；2 天及以上仍绘制折线（无连线时保留单点）。
- 管理端知识库文档状态与操作样式已同步去胶囊化，其余管理表未做结构改动。
