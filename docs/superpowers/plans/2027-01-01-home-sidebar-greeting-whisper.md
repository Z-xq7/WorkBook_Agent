# 首页侧栏、问候与小纸条实施计划（2027-01-01 第八轮）

1. 调整 `redesign/shell.css` 侧栏标准间距与 `redesign/responsive.css` 矮视口媒体阈值（640 / 580），实测 768 / 650 / 614 / 560 无滚动。
2. 修改 `utils/beijingTime.ts` 问候边界与 `beijingTime.test.ts` / `StudentHomeView.test.ts`。
3. 新增 `utils/homeWhisper.ts`、`components/HomeWhisper.vue`、`pages.css` 样式与对应单测；接入 `StudentHomeView.vue`。
4. 补充 `e2e/home.spec.ts` 侧栏间距与小纸条断言；运行全量 Vitest、type-check、build、home E2E 与 1366/375 截图核对。
5. 同步文档并合并推送。
