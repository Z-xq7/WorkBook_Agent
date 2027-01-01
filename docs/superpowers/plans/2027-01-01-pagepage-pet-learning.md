# 页页学习联动实施计划（2027-01-01 第十二轮）

1. 复制 22 张精灵表与 7 件道具到 `frontend/public/assistant/`，交付文件夹移出 `public/`。
2. 新增 `utils/petCatalog.ts`、`utils/pagePetPomodoro.ts`，重写 `utils/pagePagePet.ts`（22 动作元数据、反馈文案、掌握度升级提取、书签规则、连续陪伴、纸团落点）。
3. 新增 `stores/pagePet.ts`（事件总线 + 考试安静 + 今日数据）；接入 `ExerciseView`（单题/交卷/考试安静）、`WrongReviewView`（复习反馈）、`StudentHomeView`（发布今日数据）、`AppShell`（navigate）。
4. 重写 `PagePagePet.vue`：rAF 帧循环、淡出、安静条件、事件反应、番茄钟、今日挂牌、复习提醒、接纸团、害羞/眩晕、书签册、季节挂件、菜单扩张；补 `pet.css`。
5. 单测：`pagePagePet.test.ts`（元数据/文案/规则/道具）、`pagePet.test.ts`（事件总线）、`PagePagePet.test.ts`（学习联动 15 项）、`ExerciseView.test.ts`（事件与考试安静断言）、`StudentHomeView.test.ts`（发布今日数据）。
6. E2E：`home.spec.ts` 补挂牌、菜单、番茄钟、书签册、季节挂件；`practice-mode.spec.ts` 补考试安静 `focus`。
7. 全量 Vitest、type-check、build；独立端口 5273/8100 全量 Chromium E2E；1366 截图核对挂牌/菜单/番茄钟/书签册与 375 隐藏；文档同步并合并推送。
