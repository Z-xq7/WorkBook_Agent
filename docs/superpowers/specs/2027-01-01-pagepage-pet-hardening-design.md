# 页页桌面宠物加固设计（2027-01-01 第十一轮）

## 目标

修复独立评审中列出的 P0/P1/P2 问题（帧率与补帧按用户要求交由另一位开发处理，不在本轮范围），保持 11 组动作与既有素材不变。

## 关键设计

1. **按视口/路由真正不渲染**：新增 `isPetSuppressedAt(width, path)`：`≤760px` 任意路由、`/assistant` 且 `≤1024px` 时不渲染桌宠与唤回胶囊，组件不创建帧/话语/环境计时器；关闭状态（`workbook.pagePagePet.enabled=0`）同样不预加载。素材改为按当前动作懒加载（`preloadAction`），不再挂载后一次性预加载全部 11 张。
2. **助手页停靠区**：`≥1025px` 时通过学习助手侧栏底部预留区（`.assistant-sidebar` `padding-bottom:216px`、内容区独立滚动、`.assistant-conv-list` 内部滚动）让桌宠停在会话列表下方的固定停靠区，避免压住历史会话与删除按钮；唤回胶囊状态预留 `68px`。`/assistant` 且 `≤1024px` 由 `isPetSuppressedAt` 隐藏，避免单栏布局遮挡 Composer。
3. **拖动与中断**：拖动使用 `setPointerCapture`，`pointerup`/`pointercancel` 校验 `pointerId`；`pointercancel` 后恢复自动话语调度；拖动结束后用 400ms 时间窗抑制误触 `click`，替换原先 0ms 定时器方案。
4. **气泡与可访问性**：新增 `computeBubblePlacement()` 按视口尺寸与文本估算气泡高度/宽度决定上下、左右翻转；气泡鼠标悬停与键盘聚焦时暂停自动隐藏；关闭按钮改为“关闭桌宠页页（可从右下角重新唤回）”，关闭后焦点移到唤回按钮、唤回后焦点回到桌宠；常驻 `role="status" aria-live="polite"` 区域只播报首次/唤回/点击/拖动/生气，不再把随机自动话语逐条播报；`prefers-reduced-motion` 下只保留首次问候，不再自动再弹与环境动作。
5. **页面可见性**：监听 `visibilitychange`，隐藏时暂停帧、话语、环境、生气计时器，恢复可见后续跑气泡隐藏/下一条话语。
6. **右键轻量菜单**：`contextmenu` 打开“回到默认位置 / 暂停搭话 / 继续搭话 / 关闭桌宠”，`role="menu"` + 方向可聚焦、Esc 关闭；暂停搭话写入 `workbook.pagePagePet.chatPaused`，不删除自动回应按钮（点击仍可互动）。
7. **兜底与基址**：素材路径基于 `import.meta.env.BASE_URL`；精灵表加载失败（`Image.onerror`）时退回头像 `avatar.webp`；特效/头像加载失败隐藏破图；`PET_BUBBLE_WIDTH` 等常量与纯函数集中在 `utils/pagePagePet.ts`，并新增测试校验精灵表实际宽度 = 帧数 × 340、高度 = 425。
8. **代码组织**：将视口约束、窄屏/路由抑制、气泡定位抽为纯函数放 `utils/pagePagePet.ts`，组件内统一计时器清理路径并保留完整清理函数；`hasCustomPosition` 改为响应式以驱动右键菜单禁用态。

## 未纳入本轮

- 帧率提升、补帧与素材压缩：按用户安排由另一位开发更换新素材后再处理。
- 菜单/暂停入口放入个人设置：本轮以桌宠右键菜单提供轻量入口，后续可按需同步到设置页。
