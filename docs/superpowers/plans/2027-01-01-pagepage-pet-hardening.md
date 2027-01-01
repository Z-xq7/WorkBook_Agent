# 页页桌面宠物加固实施计划（2027-01-01 第十一轮）

1. 扩展 `utils/pagePagePet.ts`：BASE_URL 资源基址、`PET_STORAGE_CHAT_PAUSED`、`clampPetPosition`、`isPetSuppressedAt`、`computeBubblePlacement` 与气泡宽度常量。
2. 重构 `PagePagePet.vue`：视口/路由抑制与恢复、关闭态/窄屏零预加载、按动作懒加载与失败头像兜底、拖动 pointer capture / pointerId / pointercancel 恢复 / 400ms 抑制、气泡动态翻转与悬停聚焦暂停、关闭/唤回焦点管理、常驻 live region、reduced-motion 停止自动话语、visibilitychange 暂停、右键菜单（回默认位置/暂停搭话/关闭）。
3. `pet.css`：气泡宽度变量、加载失败头像、右键菜单样式、助手 `≥1025px` 侧栏停靠区预留与列表内部滚动。
4. 单测：补窄屏/助手窄屏不渲染与零素材请求、关闭态零预加载、pointercancel 恢复、visibility 暂停、悬停暂停、右键菜单暂停/继续/重置、加载失败兜底、焦点转移、素材尺寸与帧数一致性。
5. E2E：`home.spec.ts` 增加助手停靠区 `padding-bottom ≥200` 与 900px 下桌宠隐藏断言；全量 E2E 与独立后端复跑连接池导致的既有失败。
6. 文档：UI视觉规范第十一轮口径、README、交接文档、设计/计划/审查记录与工作日志。
