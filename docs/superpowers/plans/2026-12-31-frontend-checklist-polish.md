# 前端问题清单精修实施计划（2026-12-31）

1. 掌握度语义色基础设施
   新增 `utils/masteryTone.ts` 与单测；在 `redesign/tokens.css` 增加 `--mastery-low/mid/high(-strong/-soft)` 与 `--mastery-track`。
   验证：`npx vitest run src/utils/masteryTone.test.ts`。

2. 题目渲染统一
   `WrongReviewView`（错题卡片、今日复习）、`VariantGenerationDialog`、`ReviewDetailDrawer`、`PresetPaperDetailView`、`WorkbookView`（组卷预览）改用 `QuestionStem`；`ReviewDetailDrawer` 拆为题干 / 答案 / 解析 / 元数据四区；预置卷编排与组卷候选列表改为单行截断。
   验证：`WrongReviewView.test.ts`、`ReviewDetailDrawer.test.ts`、`PresetPaperDetailView.test.ts`、`PresetPaperEditorView.test.ts`。

3. 作答选项状态与错题页签
   `ExerciseView.optionState` 判分后不返回 `selected`，图标按状态切换 ✓ / ×；今日复习复用同一逻辑；`components.css` 以 `.wrong-review-workspace` 前缀覆盖旧页签样式。
   验证：`ExerciseView.test.ts`、`WrongReviewView.test.ts`。

4. 掌握度语义色落地
   首页薄弱点条与百分比、学情章节分与 Bloom 条、推荐主攻环与备选条挂 `masteryToneClass`；总掌握度环改钴蓝。
   验证：`MasteryView.test.ts`、`RecommendationView.test.ts`、`StudentHomeView.test.ts`。

5. AI 输入区与学情 / 推荐精修
   压缩输入框高度、发送按钮 36px、字数弱化、消息区底部留白；学情历史入口按评估状态与展开状态显隐；推荐主攻卡按钮贴底、淡钴蓝底、移动端通栏。
   验证：`MasteryView.test.ts` 新增历史入口断言；构建与截图核对。

6. 卷面预览语境与预置卷编排重构
   `PaperPreview` 新增 `context` 并去掉重复提示；预置卷编排顶部精简 + “更多卷面设置”折叠 + 左候选右已选双栏；自动组卷与预置详情传入对应语境。
   验证：`PaperPreview.test.ts`、`PresetPaperEditorView.test.ts`、`PresetPaperDetailView.test.ts`、E2E `preset-paper.spec.ts`。

7. 出题 / 组卷 / 审核收尾与趋势图
   智能出题单课程静态上下文、认知层次前置、更多题型折叠行；审核列表隐藏默认状态；统计 30 天趋势加宽与窄屏适配；学情趋势窄屏可滚动。
   验证：`GenerationForm.test.ts`、`ReviewQueueTable.test.ts`、`QuestionStatsView.test.ts`。

8. 全量验证与交付
   `npm test -- --run`、`npm run type-check`、`npm run build`、独立端口 Chromium E2E（`-c playwright.alt.config.ts`）；更新 `UI视觉规范.md`、审查记录，`git diff --check` 后合并 `master` 并推送。
