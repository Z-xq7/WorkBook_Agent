# 前端问题清单精修审查记录（2026-12-31）

## 范围

按用户《前端问题清单》逐项修复，并处理审查中发现的新问题。仅改前端结构、样式、单测与 E2E 断言，不改接口、路由、权限、状态机与数据口径；不改 `legacy.css` 遗留规则，新覆盖全部写在 `components.css / pages.css / responsive.css`，新令牌登记在 `tokens.css` 与 `docs/UI视觉规范.md`。

## 逐项落地

### 一、优先修复

1. **统一题目渲染**：`QuestionStem` 复用到错题卡片（`WrongReviewView` 错题本与今日复习）、变式弹窗（`VariantGenerationDialog`）、审核详情（`ReviewDetailDrawer`）、预置卷详情（`PresetPaperDetailView`）、组卷题目预览（`WorkbookView`）；练习结果原本已复用。预置卷编排的已选 / 候选与组卷候选列表改为单行截断（`preset-item__stem`、`preset-candidate__stem`、`workbook-candidate__stem`，`title` 保留全文），列表不再展示大代码块。
2. **作答正误颜色**：根因是 `ExerciseView.optionState` 在判分后仍返回 `selected`，与 `--correct / --wrong` 规则叠加后蓝色胜出。改为判分后不再返回 `selected`，仅保留 `exercise-option--correct / --wrong`；状态图标按“误选 × / 正确 ✓”切换（`optionStateIcon` / `optionIconPath`）。今日复习题（`WrongReviewView`）复用同一规则（`reviewOptionClass / reviewStateIconClass / reviewIconPath`），此前判分后只展示 `selected` 无对错标记。
3. **掌握度语义色**：新增 `utils/masteryTone.ts`（`<0.4` low / `<0.6` mid / 其余 high）与 `masteryToneClass`；`tokens.css` 增加 `--mastery-low/mid/high(-strong/-soft)` 与 `--mastery-track`。应用到首页薄弱点条与百分比、学情章节分与四层 Bloom 条、推荐主攻环与备选条。修复 `.mastery-ring` 仍使用旧紫 `#655df4` 的问题：以 `.mastery-workspace .mastery-ring` 改钴蓝；同时移除 `pages.css` 顶部对 `.mastery-bar span` 的 `!important` 钴蓝强制，改为按 `mastery-tone--*` 着色。
4. **错题页页签**：根因是 `base.css` 的 `.review-tabs.wrong-review-tabs button.active`（特异性 0,3,1）压过 `components.css` 的 `.wrong-review-tabs button.active`（0,2,1）。改为 `.wrong-review-workspace .review-tabs.wrong-review-tabs` 前缀规则（容器 0,3,0 / 按钮 0,4,1），统一浅槽 + 白底选中 + 钴蓝文字，角标缩到 18px 并弱化。

### 二、重点精修

5. **AI 输入区**：`assistant-input` 改为 24px 单行起步、上限 132px，`composer__box` 内边距 8px，发送按钮 38→36px，字数弱化（11px `#9aa1af`，≥850 字才转琥珀）；消息区底部留白 24px；占位文案缩短为“输入学习问题，例如：找一下循环的题”，375/320px 下也保持单行起步。实测输入区约 85px。
6. **学情章节操作**：`查看历史` 仅在已评估且未展开的章节行内出现，默认 `opacity: 0`，悬停 / 聚焦显现（触屏常显）；未评估章节不渲染入口；展开后入口移入详情区末尾（`mastery-chapter-card__history--detail`），行尾不再保留。
7. **薄弱点主攻卡**：`recommendation-card--feature` 改 `display:flex; flex-direction:column`，`recommendation-feature` `flex:1` 撑开使按钮区贴底，淡钴蓝底 `#f8faff`，底部内边距收到 18px；≤520px 主按钮与备选按钮通栏。主攻卡实测与右侧两卡等高，按钮贴底。

### 三、预置卷编排与卷面预览

8. **预置卷编排**：顶部为全宽“卷面信息”卡，`.preset-editor__essentials` 三列网格只放标题 / 课程 / 卷种 / 范围 / 题量 / 难度配比；简介、预估时长、排序值收进 `<details>`“更多卷面设置”（字段非法时 `moreSettingsInvalid` 强制保持展开）。主体 `.preset-editor__layout` 桌面为左候选（吸顶、内部滚动）/ 右已选 + 校验；≤960px 单列且候选区 `order:1` 在前。旧 `@media (min-width:1101px)` 的 `grid-row: 1` 会把表单钉到顶部并压住标题，已用 `grid-column/row: auto` 重置（截图复核）。已选与候选题干单行截断。
9. **`PaperPreview` 语境**：新增 `context: "auto" | "manual" | "detail"`（默认 `auto`）。未配置时统一 `emptyHeader`（待预览 / 待选题 / 0 题）与一次性 `emptyHint`（“预览后显示真实配比”或“加入题目后显示真实配比”），删除“组卷后按实际题目统计 / 难度统计”两句；`detail` 不再出现待生成类占位。自动组卷、预置卷编排、预置卷详情分别传入对应语境。

### 四、出题 / 组卷 / 审核 / 趋势

10. **智能出题**：`subjects.length === 1` 时用静态课程上下文 `.generation-subject-static`（不显示下拉箭头），多课程才渲染 `#generation-subject`；认知层次字段移到考点范围之后、题型配比之前；`更多题型（N）` 加折叠箭头图标，`--open` 时旋转。
11. **审核**：`ReviewQueueTable` 待公共化队列且状态为 `auto_passed` 时不再渲染可见状态标签（保留 `visually-hidden` 文案），停用 / 公共可用等异常状态照常显示。`ReviewDetailDrawer` 拆为题干（`QuestionStem` + 选项）/ 答案 / 解析 / 元数据四区（`.review-block`、`.review-answer-row`、`.review-facts`），元数据改为错因提示、难度、认知层次、质量分、来源模型，底色改纸感 `#f7f5ef`。
12. **题库统计趋势**：`buildTrendChart` 按 `trendChartWidth` 计算宽度（7 天 320、30 天 `12 + 30×18 = 552`），`TrendChart` 增加 `width`；30 天每柱宽度约 3.28（旧为 1 且重叠）。模板 `viewBox` 用实际宽度并挂 `stats-trend-chart__svg--long`（窄容器 `min-width: 540px` + `overflow-x:auto`）；≤760px 两图单列；旧紫色 `#4f46e5` 等柱色换为现行语义色。
13. **学情趋势图**：≤640px 时 `.learning-trend__svg` 最小宽 520px 且容器可横向滚动，避免 `640×190` 缩放到手机宽度后坐标文字过小。

## 审查中发现并一并修复的问题

- 预置卷编排旧栅格定位覆盖：截图核对时发现表单被旧 `grid-row: 1` 顶到标题上方，已重置（见上）。
- 今日复习题判分后无对错区分：仅剩 `selected` 蓝底，已补 `--correct / --wrong` 与图标。
- 掌握度条 `!important` 钴蓝阻断语义色：`pages.css` 顶部规则改为按 `mastery-tone` 着色；同时修复 `.mastery-ring` 旧紫底。
- 统计趋势 30 天柱宽 1 单位重叠：按天加宽并支持窄屏横向滚动。
- 移动端 320px 预置卷配比输入三列被压成单列，改为保留三列窄输入（375/320 无横向溢出）。

## 自动验证

- Vitest：**81 文件 / 611 项**全部通过（原 80 / 600，新增 masteryTone 5 项、PaperPreview 2 项、WrongReviewView 1 项、MasteryView 1 项、GenerationForm 2 项，另在既有用例补充断言）。
- `npm run type-check`：通过。
- `npm run build`：通过（仅既有单 chunk > 500 kB 提示）。
- Chromium E2E：**30 passed**（3.2 分钟）。最终代码在独立端口 5273/8100（测试库 + 确定性假模型）全量复跑 30 项通过；未动用户 5173/8000 开发服务。
- 人工截图核对（1366×900、375×812、320×700）：预置卷编排（桌面含“更多卷面设置”展开、375/320 单列）、智能出题（认知层次前置、更多题型箭头）、AI 助手输入区单行、错题页签分段样式、学情章节（未评估无历史、展开后历史在详情末尾）、薄弱点主攻卡、题库统计 30 天趋势（桌面 / 手机）均已查看，无横向溢出（320px 下学生 7 页 + 管理 3 页 `scrollWidth` 差值为 0）。
- `git diff --check`：通过。

## 环境恢复

- 测试服务（8100/5273）由 `scripts/stop-local.ps1` 停止；`.local/run/processes.json` 已恢复为用户原有记录（backend 24328 / worker 20636 / frontend 33384）；用户 8000/5173 健康检查均为 200。
- 临时 `playwright.alt.config.ts`、截图与调试脚本均已删除。

## 遗留说明

- `docs/开发交接文档.md` §16 曾写 Vitest 78/594，本轮已同步为 81/611；其旧基线描述（12-30 管理端洞察）已注明本轮轮次。
- 题库统计 30 天趋势在 375px 以下需要横向滑动查看后段日期（为保留 10px 坐标文字可读性的有意取舍）。
