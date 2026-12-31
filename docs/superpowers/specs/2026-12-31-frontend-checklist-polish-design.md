# 前端问题清单精修设计（2026-12-31）

## 背景

用户检查整站后整理了新一轮《前端问题清单》，聚焦题目渲染一致性、作答正误颜色、掌握度语义色、错题页签、AI 输入区高度、学情章节操作、薄弱点主攻卡、预置卷编排结构与智能出题/自动组卷/审核列表的收尾项。本轮只做前端结构与样式优化，不改接口、路由、权限、状态机与数据口径。

## 目标

1. 同一道题在错题卡片、今日复习、审核详情、练习结果、预置卷详情、变式弹窗、组卷预览中使用同一套 `QuestionStem`（段落 + 深色代码块）；列表预览保持单行截断。
2. 作答选项判分后只表达“正确 / 误选”：误选为浅红底红边红字母加 ×，正确项为浅绿底绿边加 ✓；未判分时才使用钴蓝选中态。错题页今日复习复用同一规则。
3. 全站掌握度建立一条颜色规则：低于 40% 琥珀（待加强），40%–59% 钴蓝（发展中），60% 及以上青绿（已掌握）；总掌握度圆环固定钴蓝。首页薄弱点、学情章节与四层 Bloom 条、推荐主攻环与备选条均使用 `masteryToneClass`。
4. 错题页页签以更高优先级覆盖 `base.css` 旧蓝色胶囊，沿用全站分段选择器；计数角标缩小弱化。
5. AI 输入区压缩到约 84–96px 起步，发送按钮 36px，字数默认弱化；消息区底部留白。
6. 学情章节列表：未评估章节不显示历史入口；已评估章节悬停 / 聚焦显现，展开后入口移入详情区末尾。
7. 薄弱点主攻卡：淡钴蓝底、按钮贴底、移动端通栏，不增加说明模块。
8. 预置卷编排：顶部只保留必要设置，低频字段（简介、预估时长、排序值）收进“更多卷面设置”；主体尽早进入左候选、右已选 + 卷面预览双栏；`PaperPreview` 按 `auto / manual / detail` 语境区分占位文案。
9. 智能出题：单课程显示静态课程上下文；认知层次紧跟考点范围；更多题型改为带箭头的折叠行。审核列表隐藏“待公共化”默认状态标签；审核详情分区呈现。
10. 题库统计 30 天趋势按天加宽并可横向滚动，窄屏单列；学情正确率趋势窄屏可横向滚动。

## 关键取舍

- **根因优先**：作选项问题源自 `optionState` 在判分后仍返回 `selected`，与 `--correct/--wrong` 优先级叠加；本轮改为判分后不返回 `selected`，并同步图标路径（误选 ×）与班级名。错题页签问题源自 `base.css` 的 `.review-tabs.wrong-review-tabs button.active` 特异性更高；本轮以 `.wrong-review-workspace` 前缀提高优先级覆盖，而不是修改 `base.css` 遗留规则。
- **色值不新造**：掌握度三档使用现有调色板派生的 `--mastery-low/mid/high`（琥珀 `#b36a0c`、钴蓝 `#2457d6`、青绿 `#16745b`），在 `tokens.css` 登记、在 `UI视觉规范.md` 同步。
- **列表与详情分离**：预置卷编排的已选与候选列表保持单行截断（避免 30 题长卷把页面拉长），详情页与组卷预览展示完整题干与代码块。
- **预置卷编排 DOM 顺序**：表单全宽置顶，主体容器内 DOM 为“已选 + 校验”在前、“候选”在后；桌面用显式网格列让候选居左，≤960px 用 flex `order` 让候选排在前面，避免移动端先看到空卷面再找选题入口。
- **“更多卷面设置”校验联动**：详情默认收起；预估时长或排序值非法时强制保持展开，避免错误提示藏在折叠区里。
- **趋势图**：7 天保持 320 单位 `viewBox`；30 天按 `12 + 天数 × 18` 加宽到 552，保证每根柱子宽度 > 3 单位；通过 `min-width + overflow-x:auto` 在窄屏保留可读性。

## 非目标

- 不改后端接口、数据库、生成逻辑与统计口径；
- 不重做信息架构、路由与导航；
- 不新增主题文件，不修改 `legacy.css` 既有规则（新覆盖写入 `components.css / pages.css / responsive.css`）。

## 影响文件

- 组件：`QuestionStem.vue`（仅样式上下文）、`ReviewDetailDrawer.vue`、`ReviewQueueTable.vue`、`PaperPreview.vue`、`VariantGenerationDialog.vue`、`GenerationForm.vue`；
- 视图：`ExerciseView.vue`、`WrongReviewView.vue`、`MasteryView.vue`、`RecommendationView.vue`、`StudentHomeView.vue`、`PresetPaperDetailView.vue`、`PresetPaperEditorView.vue`、`WorkbookView.vue`、`QuestionStatsView.vue`；
- 工具：新增 `utils/masteryTone.ts`；
- 样式：`redesign/tokens.css`、`components.css`、`pages.css`、`responsive.css`；
- 测试：相应 `*.test.ts` 与 `e2e/preset-paper.spec.ts`、`e2e/workbook.spec.ts`。
