# 题内讲解 Markdown 与外壳细节修正实施计划（2026-12-31 第五轮）

> 依据：`docs/superpowers/specs/2026-12-31-shell-admin-tutor-polish-design.md`。纯前端，无后端与迁移改动。

## 任务 1：题内提示 / 讲解 / 追问 Markdown 渲染

- [x] `frontend/src/components/QuestionTutor.vue` 引入 `AssistantMarkdown`，替换提示内容、完整讲解、追问回答三处纯文本输出。
- [x] `frontend/src/styles/redesign/components.css` 追加 `.question-tutor__md .assistant-md` 纸感样式与 `.question-tutor__answer-label`。
- [x] `QuestionTutor.test.ts` 补充渐进提示、完整讲解与追问的 Markdown 渲染断言（含不展示 `##` / `**`）。
- [x] `e2e/tutor.spec.ts` 追问文本断言适配块级换行（正则 `\s*`）。

## 任务 2：学生侧栏压紧去滚动条

- [x] `redesign/shell.css` 用 `.app-sidebar .wordmark` / `.app-sidebar .account.sidebar-user` 覆盖 `legacy.css`；导航项 34px、分组间距 1px、标签 3/2px、导航组间距 8px、侧栏 16/12px、用户卡 7px 8px。
- [x] `redesign/responsive.css` 增加 `@media (max-height: 700px) and (min-width: 761px)` 紧凑密度。
- [x] 实测 1366×900 / 768 / 720 / 700 / 650 / 614 / 580 / 560 下 `.sidebar-nav` 溢出均为 0、账号卡可见。
- [x] `e2e/home.spec.ts` 增加 1366×650 无纵向滚动断言。

## 任务 3：管理首页间距与数据概览标题

- [x] `views/AdminHomeView.vue` 增加 `.admin-stats-section` 与 `h2.admin-section-title`“数据概览”，保留 `.admin-stats` 内三张 `.admin-stat-card`。
- [x] `redesign/pages.css` 设置待办区 24px、数据概览区 26px 下边距与网格间距 14/16px、区块标题样式。
- [x] `AdminHomeView.test.ts`、`e2e/admin-insight.spec.ts` 增加标题与间距断言。

## 任务 4：管理端侧栏

- [x] `components/AppShell.vue` 管理分组加入“题库统计”（题目审核之后），删除 `adminUtilityItems`、`utilityItems` 与 `.sidebar-utilities` 模板。
- [x] `e2e/admin-insight.spec.ts` 校验管理导航 6 项、无底部工具栏与“模型设置”。

## 任务 5：管理端账号菜单

- [x] `components/UserMenuPanel.vue` 快捷入口按角色计算（管理员：题目审核 / 题库统计 / 预置卷管理），补充对应图标，移除“管理端”项。
- [x] `UserMenuPanel.test.ts` 更新管理员用例；`e2e/user-settings.spec.ts` 管理端用例改为校验管理快捷入口并点击“题目审核”。

## 任务 6：测试、文档与合并

- [x] 全量 `npm test -- --run`（80 文件 / 628 项）、`npm run type-check`、`npm run build`。
- [x] 独立端口 5273/8100 + 测试库 + 假模型运行全量 Chromium E2E（31 项）。
- [x] 截图核对：管理首页、管理端侧栏与账号菜单、1366×614 学生侧栏、结果页题内 Markdown 讲解。
- [x] 同步 `docs/UI视觉规范.md`、`README.md`、`docs/开发交接文档.md`、审查记录；停止测试服务并恢复 `.local/run/processes.json`。
