# 题内讲解 Markdown 与外壳细节修正审查记录（2026-12-31 第五轮）

## 1. 结论

用户提出的 5 项问题全部完成，均为前端改动（无后端接口、无迁移）。Vitest 80 文件 / 628 项、`npm run type-check`、`npm run build` 通过；独立端口（5273/8100，测试库 + 假 Embedding/LLM）Chromium E2E **31 passed**（约 3.5 分钟）；1366×614 / 1366×560 截图与尺寸测量确认学生侧栏无滚动条。已 `--ff-only` 合并 `master`。

## 2. 逐项修复与根因

### 2.1 题内 AI 讲解未渲染 Markdown（作答页 / 练习结果页 / 错题复习）

- 根因：`QuestionTutor.vue` 将后端返回的 Markdown 文本直接插值到 `<p>`，`##`、`**`、代码围栏原样显示。
- 修复：引入现有 `AssistantMarkdown`（`utils/markdown.ts` 转义 + 白名单），渐进提示、完整讲解改为 `.question-tutor__md` 内渲染；追问回答改为 `.question-tutor__answer`（“答：”前缀 `.question-tutor__answer-label` + `.question-tutor__md`）。作答页、结果页、错题卡片、今日复习均复用该组件。
- 样式：`redesign/components.css` 追加 `.question-tutor__md .assistant-md` 纸感覆盖（正文 13px / 1.75、标题 13–14px、行内代码 `#efede7`、代码块 `#f7f5ef` 细边框可横向滚动、表格表头 `#f5f3ed`、链接钴蓝）；覆盖旧 `assistant-md` 紫色系，避免题内面板出现页面主色之外的颜色。

### 2.2 学生侧栏滚动条（11 项导航 + 账号卡）

- 根因：`redesign/legacy.css` 的 `.app-sidebar .wordmark { padding: 2px 8px 20px; margin-bottom: 4px }`、`.app-sidebar .account.sidebar-user { margin-top: 8px; padding: 9px 10px }` 特异性更高，导致上一轮压缩未生效；导航项 38px 时总高约 698px，在 1366×768@125%（614px 可视高度）下溢出约 70–80px。
- 修复：`redesign/shell.css` 以 `.app-sidebar .wordmark` / `.app-sidebar .account.sidebar-user` 覆盖：导航项 34px、分组间距 1px、分组标签外边距 3px/2px、导航组间距 8px、侧栏内边距 16/12px、用户卡内边距 7px 8px；`redesign/responsive.css` 新增 `@media (max-height: 700px) and (min-width: 761px)`：侧栏 12/10px、导航项 32px、分组间距 0、导航组间距 5px、标签 2px/1px、用户卡 5px 8px。保留 `overflow-y: auto` 兜底。
- 实测（`.sidebar-nav` 溢出 `scrollHeight - clientHeight`）：1366×900/768/720/700/650/614/580/560 均为 **0**，11 项最后一项底边 476px、账号卡底边 549–603px，均未超出视口；1366×614 全屏截图确认无滚动条。

### 2.3 管理首页待办与统计卡间距 + 统计区标题

- 根因：`.admin-todo` 无下边距，`.admin-stats` 仅有下边距且紧贴待办区；统计区无区块标题。
- 修复：`AdminHomeView.vue` 增加 `.admin-stats-section` 与 `h2.admin-section-title#admin-stats-title`“数据概览”（内部仍为 3 张 `.admin-stat-card`）；`redesign/pages.css` 设置 `.admin-todo` 下边距 24px、`.admin-stats-section` 下边距 26px、section 内 `.admin-stats` 下边距 0、待办网格 14px、统计网格 16px、区块标题 15px/680。
- 实测 1366×900：待办区底边 262px、数据概览标题顶边 286px（间距 24px）、统计卡顶边 319px；无重叠。

### 2.4 管理端侧栏：题库统计并入管理分组、移除模型设置

- `AppShell.vue`：管理分组 6 项（管理首页、知识体系、知识库、题目审核、题库统计、预置卷管理）；删除 `adminUtilityItems`、`utilityItems` 与 `.sidebar-utilities` 模板，管理端不再渲染底部工具栏与“模型设置”入口。
- `/settings/model` 路由与页面保持可达：管理端与普通用户均可从 `/settings` 左侧导航“模型设置 →”进入（个人设置页链接对全角色显示）；题目生成、助手、题内提示上下文链接不变。

### 2.5 管理端账号菜单快捷入口

- `UserMenuPanel.vue`：快捷入口改为 `computed` 按角色区分；管理员为题目审核（`/admin/review`）、题库统计（`/admin/question-stats`）、预置卷管理（`/admin/preset-papers`），补充 `clipboard`、`pie`、`stack` 图标；学生保持我的组卷 / 错题本 / 学情报告；移除“管理端”列表项，列表项仅“个人设置”“退出登录”。
- 实测 1366×900 菜单文本与链接：无“管理端”，三项快捷入口分别指向 `/admin/*`。

## 3. 变更文件

| 文件 | 改动 |
|---|---|
| `frontend/src/components/QuestionTutor.vue` | 引入 `AssistantMarkdown`，提示/讲解/追问回答按 Markdown 渲染 |
| `frontend/src/styles/redesign/components.css` | 追加题内 Markdown 纸感样式与追问前缀样式 |
| `frontend/src/styles/redesign/shell.css` | 学生侧栏间距、导航项高度、用户卡内边距；覆盖旧高特异性规则 |
| `frontend/src/styles/redesign/responsive.css` | 新增 `@media (max-height: 700px) and (min-width: 761px)` 侧栏紧凑密度 |
| `frontend/src/views/AdminHomeView.vue` | 新增 `.admin-stats-section` 与“数据概览”标题 |
| `frontend/src/styles/redesign/pages.css` | 管理首页区块间距、网格间距与区块标题样式 |
| `frontend/src/components/AppShell.vue` | 管理端导航 6 项；移除工具区与“模型设置”入口 |
| `frontend/src/components/UserMenuPanel.vue` | 管理端快捷入口替换为管理页面；移除“管理端”项与图标 |
| `frontend/src/components/QuestionTutor.test.ts` | 新增 2 项 Markdown 渲染用例 |
| `frontend/src/components/UserMenuPanel.test.ts` | 管理端用例改为校验管理快捷入口且无“管理端” |
| `frontend/src/views/AdminHomeView.test.ts` | 增加“数据概览”标题与 `.admin-stats-section` 断言 |
| `frontend/e2e/tutor.spec.ts` | 追问回答断言容忍 `答：` 与正文间的块级换行 |
| `frontend/e2e/home.spec.ts` | 新增 1366×650 学生侧栏无纵向滚动断言 |
| `frontend/e2e/admin-insight.spec.ts` | 新增管理端侧栏 6 项、无工具栏/模型设置、数据概览标题与间距断言 |
| `frontend/e2e/user-settings.spec.ts` | 管理端用例改为校验三个管理快捷入口并点击“题目审核”；用例标题更新 |
| `docs/UI视觉规范.md`、`README.md`、`docs/开发交接文档.md` | 同步第五轮口径、基线、测试数字与路由说明 |

## 4. 测试与验证

| 项目 | 结果 |
|---|---|
| 前端单测 | Vitest **80 文件 / 628 项**通过（626 项 → 628 项，新增 2 项 Markdown 渲染用例；管理端菜单与首页用例更新） |
| 类型检查 / 构建 | `npm run type-check` 通过；`npm run build` 通过（仅既有单 chunk 体积提示） |
| Chromium E2E | **31 passed**（约 3.5 分钟，独立端口 5273/8100 测试库 + 假模型；未动用户 8000/5173） |
| 单测专项 | `QuestionTutor.test.ts` 17/17、`UserMenuPanel.test.ts`、`AdminHomeView.test.ts` 及作答/结果/错题视图测试均通过 |
| 截图核对 | 结果页题内讲解渲染 `h2` / `strong` / `code` / `pre.md-code` / `table.md-table`，`rawMarkdownVisible = false`；1366×614 学生侧栏无滚动条；管理首页间距与标题正常；管理端账号菜单仅 3 个管理快捷入口 |
| 后端 | 本轮未改后端代码与迁移（最新仍为 `0021_assistant_attachments`），沿用第三轮 `ruff`、`mypy` 与助手相关 pytest 126 项结果 |

## 5. 备注与遗留

- 题内追问“答：”与 Markdown 正文为两个块级元素，`innerText` 会在两者间产生换行；单测 `text()` 仍为连续文本，E2E 断言已用 `\s*` 兼容。
- Markdown 渲染复用 `utils/markdown.ts` 的能力边界：支持 h1–h4、加粗/斜体/删除线、行内代码、代码块、有序/无序列表（单层）、引用、分隔线、表格与 http(s)/mailto 链接，不渲染原始 HTML、嵌套列表、任务列表与公式；超长代码块与宽表格在题内窄栏中横向滚动，不撑破页面。
- 侧栏紧凑密度在高度 ≤700px 生效；视口低于约 548px 时会重新出现内部滚动（保留 `overflow-y: auto` 兜底，避免内容被裁切）。
- `frontend/src/assets/brand/` 目录在本机权限异常（`Permission denied`，无法枚举、未跟踪），与本轮改动无关；已提醒用户自行确认是否需要保留或清理。
- `.local/run/processes.json` 已恢复为用户原记录（backend 7588 / worker 7792 / frontend 8248），用户开发服务 8000/5173 始终未动。
