# 外壳、助手与组卷界面调整设计（2026-12-31 第二轮）

## 背景与目标

用户复查后提出 5 项界面问题：全站右上角消息提示与头像顶栏需移除；左下角用户头像弹出的账号菜单需改为贴在头像上方，且右下角“退出”改为“消息提示”；智能出题页右上角“模型”入口需去掉；自动组卷“按考点”范围需改为与智能出题一致的可折叠章节；AI 学习助手需改名为“学习助手”，名称与历史会话同处左侧、右侧整块为聊天区。

本轮仍为纯前端结构与样式调整，不改后端接口、路由、权限与业务逻辑。

## 方案

1. **移除顶栏**：删除 `AppShell.vue` 的 `.shell-topbar`（右上角“我的反馈”铃铛与 `.avatar-shell` 头像）以及仅服务该按钮的退出逻辑；`.app-main` 顶部留白由 `shell.css` 调整为 26px（≤760px 16px）。
2. **左下角用户卡与账号菜单**：底部用户卡右侧“退出”按钮替换为“消息提示”铃铛入口（`.sidebar-user__notice`，`aria-label="消息提示"`、`title="消息提示"`，链接 `/feedback`）；头像按钮补 `title=显示名`。账号菜单 `.user-menu` 桌面改为 `left: 14px; bottom: 78px`（位于头像卡上方），≤760px 保持顶部右侧弹出（用户卡此时在顶部条右侧）；菜单内容不变（个人设置、管理端、退出登录）。
3. **智能出题去模型入口**：`GenerationView.vue` 移除 `ModelSourceNotice` 及其 import；未使用的 `ModelSourceNotice.vue` 与单测一并删除；进行中任务仍保留“返回出题条件”按钮。
4. **自动组卷按考点折叠**：`WorkbookView.vue` 复用智能出题的交互——搜索框（`workbook-point-search`）、按章节折叠（默认展开第一章，搜索命中自动展开）、章节头“全选本章”、已选考点可移除标签；`.workbook-check-option` 样式在组卷范围内覆盖为平铺行以与智能出题视觉一致，并保留该 class 与 `name="workbook-point"` 供既有测试与 E2E 使用。
5. **助手布局**：`AssistantView.vue` 去掉独立 `.assistant-head`，把 `h1#assistant-title`“学习助手”放入 `.assistant-sidebar` 顶部；`.assistant-layout` 高度改为 `calc(100vh - 108px)`（最小 680px），取消旧 `.assistant-sidebar` 的 `max-height` 使左右两栏等高；≤760px 抽屉折叠时在会话标题行显示 `.assistant-mobile-title`（`role="heading" aria-level="1"`）“学习助手”。

## 取舍

- 移动端账号区位于顶部条右侧，菜单仍在右上弹出，不强行放在底部（否则会覆盖头像）。
- “消息提示”采用铃铛图标 + `aria-label/title="消息提示"`，与旧顶栏铃铛语义一致并避免挤压 224px 侧栏中的显示名。
- 移动端助手标题通过 `role="heading" aria-level="1"` 的 span 保留页面可达名称，避免两个可见 `h1`。
- 删除已无引用的 `ModelSourceNotice` 组件与其 3 项单测；Vitest 基线随之变为 80 文件 / 609 项。
- E2E 中退出流程统一改为“打开左下角头像菜单 → 点击“退出登录””，并新增账号菜单位置断言（菜单在头像上方且靠左）。

## 影响文件

- `frontend/src/components/AppShell.vue`、`UserMenuPanel.vue`（未改内容）
- `frontend/src/views/AssistantView.vue`、`GenerationView.vue`、`WorkbookView.vue`
- 删除 `frontend/src/components/ModelSourceNotice.vue`、`ModelSourceNotice.test.ts`
- 样式：`styles/redesign/shell.css`、`components.css`、`pages.css`、`responsive.css`
- 测试：`WorkbookView.test.ts`、`AssistantView.test.ts`、`e2e/user-settings.spec.ts`、`auth-smoke.spec.ts`、`feedback.spec.ts`、`knowledge-base.spec.ts`、`knowledge-management.spec.ts`、`preset-paper.spec.ts`
- 文档：`docs/UI视觉规范.md`
