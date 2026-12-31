# 题内讲解 Markdown 与外壳细节修正设计（2026-12-31 第五轮）

## 背景

第四轮质感优化后，用户按实际使用与截图提出 5 项问题：题内 AI 讲解仍显示原始 Markdown 标记、学生侧栏在常见笔记本可视高度出现滚动条、管理首页待办与统计卡过近且统计区缺少区块标题、管理端侧栏“题库统计/模型设置”位置不合适、管理端账号菜单快捷入口指向学生端页面。本轮为纯前端修正，无后端接口与数据库迁移变更。

## 范围与方案

### 1. 题内提示 / 完整讲解 / 追问按 Markdown 渲染

- `QuestionTutor.vue` 引入 `AssistantMarkdown`（复用 `utils/markdown.ts` 白名单渲染器），将 `hint.content`、`state.explain.content` 由 `<p>` 改为 `.question-tutor__md > AssistantMarkdown`；追问条目改为 `.question-tutor__answer`（`.question-tutor__answer-label`“答：” + `.question-tutor__md`）。
- 作答页、练习结果页、错题复习（错题卡片与今日复习结果）均复用同一组件，一处改动全部生效。
- 样式追加在 `redesign/components.css`：`.question-tutor__md .assistant-md` 覆盖旧紫色系，改为纸感配色（正文 13px / 1.75、标题 13–14px、行内代码 `#efede7`、代码块 `#f7f5ef` 底与细边框且可横向滚动、表头 `#f5f3ed`、链接钴蓝）。窄侧栏下代码块、表格用 `max-width: 100%; overflow-x: auto`。
- 安全：沿用 `renderMarkdown` 的整段转义 + 白名单标签，不保留原始 HTML。

### 2. 学生侧栏去掉滚动条

- 根因：`redesign/legacy.css` 的 `.app-sidebar .wordmark { padding: 2px 8px 20px; margin-bottom: 4px }` 与 `.app-sidebar .account.sidebar-user { margin-top: 8px; padding: 9px 10px }` 特异性高于 `shell.css` 的单类规则，压紧未生效；导航项 38px、分组间距与标签外边距叠加后约 698px，低于常见 1366×768@125%（614px）可视高度。
- `redesign/shell.css` 改用 `.app-sidebar .wordmark` 与 `.app-sidebar .account.sidebar-user`：导航项 34px、分组间距 1px、标签外边距 3px/2px、导航组间距 8px、侧栏内边距 16/12px、用户卡内边距 7px 8px。
- `redesign/responsive.css` 新增 `@media (max-height: 700px) and (min-width: 761px)`：侧栏 12/10px、wordmark 下边距 6px、导航组间距 5px、分组间距 0、标签 2px/1px、导航项 32px、用户卡 5px 8px。保留 `overflow-y: auto` 作为更矮视口兜底。

### 3. 管理首页间距与“数据概览”标题

- `AdminHomeView.vue`：数据统计区改为 `section.admin-stats-section > h2.admin-section-title#admin-stats-title（数据概览） + .admin-stats`，三张统计卡结构不变。
- `redesign/pages.css`：`.admin-todo` 下边距 24px、`.admin-stats-section` 下边距 26px、`section` 内 `.admin-stats` 取消旧下边距；待办卡与统计卡网格间距 14/16px；区块标题 15px/680，与“管理模块”标题统一。

### 4. 管理端侧栏

- `AppShell.vue`：`navGroups` 管理分组加入 `题库统计`（排在“题目审核”之后，共 6 项）；删除 `adminUtilityItems`、`utilityItems` 与 `.sidebar-utilities` 模板片段（管理端不再有底部工具栏与“模型设置”入口）。`/settings/model` 路由保持不变，仍可从个人设置页“模型设置 →”及题目生成/助手/题内提示上下文链接进入。

### 5. 管理端账号菜单

- `UserMenuPanel.vue`：`shortcuts` 改为按角色计算的 `computed`：学生保持“我的组卷 / 错题本 / 学情报告”；管理员为“题目审核（`/admin/review`）/ 题库统计（`/admin/question-stats`）/ 预置卷管理（`/admin/preset-papers`）”，并补充 `clipboard`、`pie`、`stack` 三个图标；删除“管理端”列表项与 `admin` 图标。列表项统一为“个人设置”“退出登录”。

## 测试与文档

- 单测：`QuestionTutor.test.ts` 新增提示与讲解/追问 Markdown 渲染断言；`UserMenuPanel.test.ts` 管理端用例改为验证管理快捷入口且无“管理端”；`AdminHomeView.test.ts` 增加“数据概览”标题与 `.admin-stats-section` 断言。
- E2E：`tutor.spec.ts` 追问断言改为正则容忍块级换行；`home.spec.ts` 增加 1366×650 `.sidebar-nav` 无纵向滚动断言；`admin-insight.spec.ts` 增加管理端侧栏 6 项、无 `.sidebar-utilities`/“模型设置”、待办与数据概览区间距 ≥16px 与标题断言；`user-settings.spec.ts` 管理端用例改为校验快捷入口并点击“题目审核”。
- 文档：`docs/UI视觉规范.md` 新增“2026-12-31 细节修正口径（第五轮）”并修正侧栏/账号菜单/管理首页/模型设置入口描述；`README.md`、`docs/开发交接文档.md` 同步基线、测试数字与路由说明。
