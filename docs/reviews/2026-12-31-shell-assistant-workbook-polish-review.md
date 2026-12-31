# 外壳、助手与组卷界面调整审查记录（2026-12-31 第二轮）

## 范围

按用户截图反馈的 5 项问题做前端调整，不改接口、路由、权限与业务口径。

## 改动明细

1. **移除顶栏**：`AppShell.vue` 删除 `.shell-topbar`（右上角“我的反馈”铃铛与 `.avatar-shell` 头像）及只服务于它的 `logout` 逻辑与 `useRouter` 引用；`.app-main` 顶部留白在 `shell.css` 调为 26px（≤760px 16px）。页面 e2e 断言改为 `.shell-topbar` 数量为 0。
2. **左下角用户卡 / 账号菜单**：底部用户卡右侧“退出”按钮替换为“消息提示”铃铛链接（`.sidebar-user__notice` → `/feedback`，`aria-label="消息提示"`，`title="消息提示"`）；头像按钮补 `title` 为显示名。`.user-menu` 在 `shell.css` 定位改为 `left: 14px; bottom: 78px`（实测菜单底边 822px，头像顶边 836px，位于头像上方），≤760px 改为 `top: 64px; right: 10px`（此时用户卡在顶部条右侧）。菜单内容（个人设置 / 管理端 / 退出登录）不变。
3. **智能出题去“模型”**：`GenerationView.vue` 移除 `ModelSourceNotice` 引用，标题行仅在进行中任务时显示“返回出题条件”；无引用的 `ModelSourceNotice.vue`、`ModelSourceNotice.test.ts` 一并删除。`e2e/assistant.spec.ts` 中两处模型来源断言改为断言智能出题页不再出现 `.model-source-notice`；模型生效与清除仍由 `/settings/model` 页面文案断言覆盖。
4. **自动组卷按考点折叠**：`WorkbookView.vue` 按考点范围改为与智能出题一致：搜索框（`name="workbook-point-search"`）、章节折叠（默认展开第一章，搜索命中临时展开）、章节头“全选本章”、底部已选考点可移除标签。新增 `expandedPointChapters / pointQuery / filteredPointGroups / selectedPoints` 与响应函数；`onSubjectChange` 同步清空搜索与展开态。组卷范围内 `.workbook-check-option` 以平铺行样式覆盖旧卡片外观（保留 class 与 `name="workbook-point"` 供单测与 E2E 使用）。章节头标题在窄屏单行省略、考点计数不换行。
5. **AI 助手改“学习助手”与布局**：删除 `.assistant-head`，把 `h1#assistant-title`“学习助手”放到 `.assistant-sidebar` 顶部，“历史会话”与“新建会话”紧随其后；右侧整块为 `.assistant-chat`。`.assistant-view .assistant-layout` 高度改为 `calc(100vh - 108px)`（最小 680px），`.assistant-view .assistant-sidebar` 取消旧 `max-height: min(72vh, 760px)`，实测左右两栏等高（790px / 790px）。≤760px 保留历史抽屉并在会话标题行显示 `.assistant-mobile-title`（`role="heading" aria-level="1"`）“学习助手”。

## 审查中发现并一并处理

- 助手左栏因 `base.css` 的 `max-height: min(72vh, 760px)` 比右侧聊天区矮 142px，已覆盖为 `max-height: none`。
- 窄屏章节头长名称与“N 个考点”换行错位，改为名称单行省略、计数不换行（同时改善智能出题页）。
- ✓ 删除已无引用的 `ModelSourceNotice` 组件与测试（Vitest 基线 611 → 609）。

## 自动验证

- Vitest：**80 文件 / 609 项**全部通过（新增 `WorkbookView` 折叠章节/搜索/全选/移除用例；`AssistantView` 补充标题位置与移动端标题断言）。
- `npm run type-check`：通过。
- `npm run build`：通过（仅既有单 chunk > 500 kB 提示）。
- Chromium E2E：**30 passed**（约 3.4 分钟，独立端口 5273/8100 + 测试库 + 确定性假模型）。迭代记录：首次全量 29/30（`assistant.spec.ts` 旧模型来源断言，改为断言 `.model-source-notice` 不再出现）；中间两次全量出现 29/30 与 28/30，失败均为浏览器中途跳回登录页（`user-settings` 长链路与 `assistant` 翻页后），与 2026-12-30 审查记录中“个人设置长链路回登录页、单独复验通过”的既有刷新竞态一致；两个 spec 单独复跑分别 2/2、3/3 通过；最终一次全量 **30 passed**。
- 人工截图核对（1366×900、375×812、320×700）：首页无顶栏且左下角铃铛与头像并排；账号菜单在左下角头像上方弹出（桌面 x=14、菜单底 822px < 头像顶 836px），移动端在顶部右侧且不溢出；学习助手左栏标题 + 历史会话与右侧聊天等高；智能出题无“模型”入口；组卷按考点折叠面板桌面与移动端正常；320px 下学生 5 页无横向溢出。
- `git diff --check`：通过。

## 环境恢复

- 测试服务（8100/5273）用 `scripts/stop-local.ps1` 停止；`.local/run/processes.json` 恢复为用户原记录（backend 24328 / worker 20636 / frontend 33384）；用户 8000/5173 保持运行且健康检查 200。临时配置、截图与调试脚本已删除。

## 说明

- “消息提示”在左下角用户卡中为铃铛图标按钮，带 `aria-label` 与 `title`“消息提示”，未显示文字标签以免挤压 224px 侧栏中的显示名；如需直接显示“消息提示”四个字可再调。
- 移动端账号区在顶部条右侧，账号菜单相应仍在右上弹出；只有桌面端改为左下角头像上方弹出。
