# 前端质感优化实施计划

**分支**：`codex/frontend-optimization-round`（从 `master` 切出，完成后 `--ff-only` 合并）

1. 首页近 7 天学习卡扁平化（`StudentHomeView.vue`、`components.css`、`responsive.css`、单测）。
2. 学习助手扁平化、轻量会话列表与搜索、760px 阅读列（`AssistantView.vue`、`components.css`、单测、E2E）。
3. 作答页专注模式：`stores/workspaceLayout.ts`、`AppShell.vue` 折叠图标栏、`ExerciseView.vue` 任务栏/页签/吸底操作、`QuestionTutor.vue`/`QuestionFeedback.vue` `autoExpand`、样式与单测/E2E。
4. 学情页指标带、稀疏趋势、移动端刻度与章节层级（`MasteryView.vue`、`pages.css`、`responsive.css`、单测、E2E）。
5. 智能出题/自动组卷：`CourseContextField.vue`、蓝图/预览过渡与骨架、样式与单测。
6. 管理端：审核表与知识/文档表去标签化、悬停操作（`ReviewQueueTable.vue`、`KnowledgeManagementView.vue`、`DocumentTable.vue`、样式、单测）。
7. 统一命名（`AppShell.vue`、`router/index.ts`、`ModelSettingsView.vue`）、字号与动效样式、reduced-motion。
8. 验证：Vitest、type-check、build、Chromium E2E 全量、截图核对 1366/375/320；同步视觉规范/README/交接文档、写审查记录、合并推送。
