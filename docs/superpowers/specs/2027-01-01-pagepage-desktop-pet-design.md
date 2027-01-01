# 页页桌面宠物设计（2027-01-01 第十轮）

## 背景与目标
1. 上一轮（第九轮）将 Q 版学习助手「页页｜折页书狐·轻装原版」与首页“学习小纸条”合并为 `.home-whisper`，但仅存在于首页，帧率低、动作少，也没有桌面宠物形态。
2. 本轮按用户确认的六项要求升级为全局桌面宠物：
   - 类 Codex 的桌面宠物效果，只保留一个悬浮角色，不再使用首页内嵌小纸条卡片；
   - 提高帧率并补充更多动作素材；
   - 增加打招呼、自己玩、无聊、想让人陪、被冷落后生气、睡觉、被拖动等动作；
   - 支持拖动、视口内约束并记住位置；
   - 话语随机弹出且按北京时段问候，可彻底关掉并随时唤回；**移除“换一句”按钮和 14 秒自动轮换**；
   - 不修改后端、数据库与接口，只改前端代码、前端静态素材与文档。
3. 范围：仅学生角色、非专注模式、>760px 桌面视口显示；管理员与 ≤760px 不渲染；沿用既有暖纸配色与视觉规范。

## 视觉与素材
- 角色沿用已确认的「页页｜折页书狐·轻装原版」身份：奶油纸页身体（无练习本横线）、折纸三角耳、额头朱砂橙四角星、珊瑚橙腮红、深墨蓝轮廓、钴蓝折页书签尾与铅笔；色值 `#112F3B`、`#FBF6ED`、`#DD4D24`、`#2457D6`。
- 新素材：以 Seedream 5.5 在薄荷底色上生成 18 个新姿态，经 MediaKit 透明去底后构建 11 张横向精灵表（WebP，340×425，共 133 帧，合计约 3.0 MB），放入 `frontend/public/assistant/pet/`：
  `idle.webp`、`greet.webp`、`think.webp`、`celebrate.webp`、`encourage.webp`、`play.webp`、`bored.webp`、`lonely.webp`、`angry.webp`、`sleep.webp`、`drag.webp`。
- 旧版 10 张单帧角色素材（`idle.webp`、`greet_02/03.webp`、`think_01/02.webp`、`celebrate_01..03.webp`、`encourage_01/02.webp`）下线；保留 `avatar.webp`（512×512 透明 WebP）、`fx_sparkles.webp`、`fx_confetti.webp`。
- 动作元数据（`src/utils/pagePagePet.ts`）：

| 动作 | 帧数 | 帧间隔(ms) | 总时长(ms) | 循环 | 主要触发 |
| --- | ---: | ---: | ---: | --- | --- |
| idle | 12 | 125 | 1500 | 是 | 默认待机 |
| greet | 12 | 90 | 1080 | 否 | 时段关怀、点击回应、拖动落地 |
| think | 10 | 120 | 1200 | 是 | 学习小技巧气泡 |
| celebrate | 12 | 80 | 960 | 否 | 冷知识、摸摸头庆祝 |
| encourage | 10 | 120 | 1200 | 是 | 深夜关怀、鼓励类文案 |
| play | 15 | 85 | 1275 | 否 | 环境“自己玩纸团” |
| bored | 14 | 160 | 2240 | 是 | 环境无聊、无聊文案 |
| lonely | 12 | 110 | 1320 | 是 | 环境想让人陪、陪伴文案 |
| angry | 14 | 80 | 1120 | 否 | 连续两次被忽略后的生气 |
| sleep | 12 | 240 | 2880 | 是 | 深夜环境打盹、睡眠文案 |
| drag | 10 | 90 | 900 | 是 | 按住拖动中 |

- 桌宠根节点 `.page-page-pet`：`position: fixed`，尺寸 152×190（保持 4:5），`z-index: 55`，`pointer-events: none`；内部 `.page-page-pet__mover` 为整块可点击 / 拖动按钮（`pointer-events: auto`），精灵以 `background-image` + `backgroundSize: frames*100% 100%` + `backgroundPosition` 切帧，地面有柔和椭圆投影。拖动时投影缩小变淡；`touch-action: none` 防止触屏滚动干扰。
- 特效层按状态显示：`think` / `encourage` 星屑（`fx_sparkles.webp`，74px 呼吸浮动）；`celebrate` 彩屑（`fx_confetti.webp`，140% 宽缓慢摆动）；`sleep` 三个递增的 `z`；`angry` 井字怒气线条；`bored` 三点省略号；`lonely` 心形线条。特效不响应指针。
- 气泡 `.page-page-pet__bubble`：292px 宽、`#fffdf8` 纸感底、1px `#dedbd2` 边框、圆角 `5px 14px 14px 14px`、阴影 `0 16px 34px -24px rgba(17,47,59,.45)`；头部 22px 头像 + “页页” + 类型标签（时段关怀 / 学习小技巧 / 冷知识 / 页页日常，按 `data-kind` 使用浅蓝 / 浅琥珀 / 浅珊瑚 / 中性纸灰底） + 关闭按钮（`aria-label="关掉页页"`）；正文 13px / 1.62、`text-wrap: pretty`。292px 宽保证 20 字首条文案单行显示。
- 气泡智能翻转：`y < 210` 时改为下方展开；`x < 300` 时改为左侧对齐展开，避免贴近左 / 上边缘时被视口裁切。
- 唤回态 `.page-page-pet__restore`：右下角固定胶囊按钮，含 36px 头像与“页页”，`aria-label="唤回页页桌宠"`；≤760px 与桌宠本体一起隐藏；管理员不渲染。

## 交互与状态机
- 显示优先级：`dragging` > `transientAction` > `speechMood`（气泡要求保持的动作：think / encourage / sleep / bored / lonely / angry）> `idle`。
- 逐帧计时：每次动作变化重置到第 0 帧，用 `setTimeout` 逐帧推进；单次动作到末帧停住，循环动作继续；`prefers-reduced-motion: reduce` 时固定静态首帧并关闭环境动作调度、隐藏特效层与 CSS 动画。
- 首次问候：挂载后 1500ms 展示当前北京时间段首条文案；凌晨 0–4:59 固定为“夜猫子，这么晚还不睡是有什么心事吗？”（`care`，`encourage`），其余时段依次为早上好 / 中午 / 下午 / 晚上问候（`care`，`greet`）。气泡展示 9 秒后收起并进入随机间隔。
- 随机话语：气泡消失后 16–28 秒再次弹出，从本地固定池随机抽取并避开上一条；池包含时段关怀、学习小技巧（`think`）、真实冷知识（`celebrate`）、页页自己玩（`play`）、无聊（`bored`）、想让人陪（`lonely`）、日常聊天；21 点后与凌晨额外加入睡眠文案（`sleep`）。所有文案写入 `pagePagePet.ts`，不接新闻或外部数据源。
- 环境动作：每 7–13 秒掷一次随机数，在没有拖动、临时动作与气泡时触发：深夜（<5 点或 ≥22 点）45% 睡觉 5.6 秒；其余分支为自己玩、无聊 4.2 秒、想让人陪（弹出 lonely 气泡 9 秒）或捧星鼓励 2.8 秒。
- 忽略生气：自动弹出的气泡若在 9 秒内无人点击 / 拖动，记一次忽略；连续 2 次忽略后延迟 650ms 触发 `angry` 生气文案，展示 8 秒；点击或拖动会把忽略计数清零并取消待触发生气。
- 点击回应：点击桌宠随机回应（摸摸头庆祝 / 页页在呢 / 加油 / 伸懒腰），气泡 5.2 秒；气泡头 `×` 按钮调用 `closePet` 彻底关闭桌宠并显示唤回胶囊。
- 拖动：`pointerdown` 后移动超过 4px 才进入拖动，避免误触；拖动期间切换 `drag` 动作并清空气泡与临时计时器；位置以视口 12px 边距约束；松手写入 `localStorage` 并弹出拖动回应 5.2 秒；拖动结束后抑制下一次误触 click。
- 持久化：
  - `workbook.pagePagePet.position`：`{x, y}` 自定义位置；有自定义位置时窗口缩放只做视口内 clamp，不再自动换位。
  - `workbook.pagePagePet.enabled`：`"0"` 表示用户彻底关闭；关闭后显示唤回胶囊，刷新仍保持关闭；点唤回写回 `"1"`，380ms 后重新展示当前时段首条问候。
- 移除项：不再有“换一句”按钮、14 秒轮换定时器、首页正文流内小纸条与 `.home-whisper*` 样式 / 组件 / 工具函数。

## 默认落位与避让
- 未手动拖动过时（无 `position` 存储），按当前路由自动落位；手动拖动后尊重用户位置。
- 普通页面：视口右下角，右边距 30px、底边距 26px（1366×900 为 `left:1184; top:684`）。
- 学习助手 `/assistant`：桌面端输入区与发送按钮位于底部右侧，默认右下角落点会遮挡；改为落在右侧历史会话栏（`.assistant-sidebar`）右下留白：`x = sidebar.right - 152 - 10`，`y = sidebar.bottom - 190 - 26`。1366×900 实测 `(318, 684)`，1280×720 实测 `(318, 504)`；输入区、模型选择、发送按钮与快捷提问完全露出。
- 作答页 `/exercises/:id`：底部吸底操作栏（`.exercise-controls--sticky`，含下一题 / 提交本题 / 提交整卷）位于桌面底部；改为落在右侧辅助栏（`.exercise-side`）底部、吸底栏上方：`x = side.right - 152 - 6`，`y = controls.top - 190 - 8`。1366×900 实测 `(1176, 454)`，1280×720 实测 `(1090, 454)`，均不遮挡提交按钮与答题卡。
- 路由切换（`PagePagePet` 接收 `AppShell` 传入的 `route.path`）和窗口缩放时重新计算；作答页 / 助手页内容异步渲染时，通过 `MutationObserver` 等待锚点元素出现后再落位（最多观察 6 秒），组件卸载或用户拖动时立即断开。专注模式隐藏桌宠，不参与落位。

## 代码组织
- `frontend/src/utils/pagePagePet.ts`：动作元数据、常量、本地文案池、`buildPetSpeechPool`、`pickFrom`、`pickPetSpeech`、`isSpeechHoldAction`。
- `frontend/src/components/PagePagePet.vue`：桌宠组件（帧动画、环境动作、气泡、拖动、持久化、路由避让、关闭 / 唤回、预加载）。
- `frontend/src/styles/redesign/pet.css`：桌宠、气泡、特效、唤回胶囊、关键帧、响应式与 reduced-motion 样式；由 `redesign.css` 末尾引入。
- `frontend/src/components/AppShell.vue`：仅在 `auth.user?.role === "student" && !layout.focusMode` 挂载并传入 `route.path`。
- `frontend/src/views/StudentHomeView.vue`：移除 `HomeWhisper` 引入 / 渲染；`pages.css` 删除 `.home-whisper*` 整段；删除 `HomeWhisper.vue/.test.ts`、`homeWhisper.ts/.test.ts`。

## 测试与文档
- `src/utils/pagePagePet.test.ts`（6 项）：凌晨 0–5 点夜猫子首条与其余时段问候、池覆盖小技巧 / 冷知识 / 日常 / 睡眠、随机抽取避重与边界、生气 / 摸摸头 / 拖动回应动作、11 组精灵表元数据与 133 帧、气泡保持动作集合。
- `src/components/PagePagePet.test.ts`（6 项）：首次延迟时段问候 / 精灵表切帧 / 无“换一句”、点击与关闭 / 唤回、连续两次忽略生气、拖动约束与位置记忆、学习助手 / 作答页自动避让与拖动后保留用户位置、reduced-motion 静态首帧。
- `src/views/StudentHomeView.test.ts`：删除 `.home-whisper` 断言，保留首页其余功能断言。
- `e2e/home.spec.ts`：全局桌宠可见、气泡无“换一句”、精灵表背景图请求 200、拖动、关闭持久化与唤回、/settings 全局存在、管理员无桌宠、移动端隐藏且无横向溢出。
- `docs/UI视觉规范.md` 增补第十轮口径并更新回归基线；`docs/开发交接文档.md` 与 `README.md` 增补本轮条目。
- 不修改 `docs/imports/`、`前端概念稿/` 与后端代码。

## 待用户确认的后续创意（本轮未实现）
1. 答题结果联动：提交本题 / 整卷后页页根据答对或答错做短暂庆祝 / 鼓励动作（与现有页页不阻塞操作的方式一致）。
2. 专注模式自动安静：进入专注模式时桌宠自动隐藏或退到角落打盹，退出后回来。
3. 轻量互动菜单：右键或长按桌宠出现“摸摸头 / 藏起来 / 回到右下角（重置位置）”等一两个动作，不堆叠复杂设置。
4. 久坐休息提醒：连续学习超过设定时长时由页页提醒起身活动，可关闭且不打断作答计时。
