# 页页桌宠体验优化实施计划（2027-01-01 第十四轮）

1. 新增 `utils/petStorage.ts`（按用户隔离的存储键、设置结构、旧键迁移）与 `utils/petAsk.ts`（问页页提示词），扩展 `utils/petCatalog.ts`（九枚不同造型书签、学习日记录）与 `utils/pagePagePet.ts`（三档节律、吸附侧栏计算与顶部留白、窄气泡宽度、书签规则）。
2. 重写 `utils/pagePetPomodoro.ts`：15/25/45 预设、暂停继续、旧数据迁移、基线已答字段。
3. 重写 `stores/pagePet.ts`：按用户绑定设置、`setAskContext/requestAssistant/consumeAssistantAsk`、`notifyAnswer(hinted)` / `notifyExerciseSubmitted(hintedSolved)`；`AppShell` 绑定用户；`QuestionTutor` 发出 `hintUsed`。
4. 重写作答页 / 错题页 / 结果页的上下文注册与离开清理；`AssistantView` 消费待发送提问自动新建会话并发送。
5. 重写 `PagePagePet.vue`：吸附侧栏与 `ResizeObserver` 重定位、活跃布局、气泡只关自身、⋯入口 + 主操作 + 更多、三档节律与休息、挂牌单条信息与左上角/头顶、计时胶囊与面板、后台完成与通知、佩戴书签、书签册焦点陷阱与暂停动画、真实学习书签、问页页、滚动收起气泡。
6. 新增 `PetBookmark.vue` 与 `pet.css` 样式；个人设置新增「学习伙伴」分区。
7. 测试：重写 `pagePagePet.test.ts`、`pagePet.test.ts`、`PagePagePet.test.ts`，新增 `petAsk.test.ts`；更新 `ExerciseView/UserSettingsView/WrongReviewView/ExerciseResultView/AssistantView/QuestionTutor` 测试；更新 `e2e/home.spec.ts`、`e2e/practice-mode.spec.ts`，新增 `e2e/pet-experience.spec.ts`，`e2e/user-settings.spec.ts` 卡片数 5→6。
8. 全量 Vitest、type-check、build、fresh 测试后端全量 E2E；1366 截图核对吸附、菜单、专注面板、书签册、学习伙伴设置；同步文档并合并推送。
