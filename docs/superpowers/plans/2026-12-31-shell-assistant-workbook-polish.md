# 外壳、助手与组卷界面调整实施计划（2026-12-31 第二轮）

1. 应用外壳改造
   移除 `.shell-topbar` 与退出逻辑；用户卡右侧改为“消息提示”铃铛；账号菜单改左下角头像上方（移动端右上）；调整 `.app-main` 顶部留白。
   验证：`e2e/user-settings.spec.ts` 菜单位置与标题断言、截图核对 1366/375/320。

2. 智能出题移除模型入口
   删除 `GenerationView` 中 `ModelSourceNotice` 引用与无引用组件；保留“返回出题条件”。
   验证：`npm run type-check`、截图核对页面标题行。

3. 自动组卷按考点折叠
   增加搜索、章节折叠（默认展开首个）、全选本章、已选标签；覆盖组卷范围内 `.workbook-check-option` 为平铺行。
   验证：`WorkbookView.test.ts` 新增折叠/搜索/全选/移除用例、E2E `workbook.spec.ts`。

4. AI 助手布局与改名
   `h1` 改“学习助手”并移入左侧栏顶部；取消侧栏 `max-height`、去掉头部行、调整布局高度；移动端补标题。
   验证：`AssistantView.test.ts` 结构与文案断言、截图核对左右等高。

5. 全量验证与交付
   `npm test -- --run`、`npm run type-check`、`npm run build`、独立端口 Chromium E2E；`git diff --check`；同步 `UI视觉规范.md`、审查记录，合并 `master` 并推送。
