# 页页桌面宠物审查记录（2027-01-01 第十轮）

## 结论
- 已在分支 `feat/pagepage-desktop-pet` 完成实现并合并回 `master`；仅改前端代码、前端静态素材与文档，未改后端、数据库与接口。
- 首页内嵌小纸条 `.home-whisper` 已替换为全站桌面宠物 `PagePagePet.vue`：11 组动作共 133 帧精灵表，支持点击互动、按住拖动、记忆位置、按北京时间段问候与随机避重弹出、环境动作、连续忽略生气、彻底关掉与唤回；无“换一句”与 14 秒轮换。
- 发现并修复两处真实交互/测试问题：
  1. **默认真实遮挡**：桌宠初始固定右下角，在学习助手页遮住 Composer 模型选择与发送按钮，在作答页遮住“提交本题 / 提交整卷”，导致 `e2e/assistant.spec.ts` 两项与 `e2e/exercise.spec.ts` 点击超时。已改为路由感知默认落位（详见下文），在 1366×900 与 1280×720 实测不遮挡；用户手动拖动后仍尊重自定义位置。
  2. **E2E 随机文案断言过窄**：`home.spec.ts` 拖动回应正则 `/书签尾巴|自己走|陪着你/` 与第三条固定台词“好啦好啦，站在这儿陪你。”不匹配，随机抽到第三条时失败；已改为 `/书签尾巴|自己走|陪你/`，覆盖全部三条拖动回应。
- 独立评审环境全量 E2E 首轮出现的 `user-settings.spec.ts` 管理员用例超时，经 trace 定位为独立后端进程多轮 E2E 后 PostgreSQL 连接池耗尽（`QueuePool limit of size 5 overflow 10 reached`），与桌宠代码无关；重启我方独立后端后该用例独立通过，随后全量套件亦通过。未重启或影响用户 `5173/8000` 开发服务。

## 实现核对
- `frontend/src/utils/pagePagePet.ts`：`PET_ACTIONS` 11 动作、帧数 / 帧间隔 / 时长 / 循环元数据（合计 133 帧）；文案池按时段顺序生成（凌晨 0–5 点首条“夜猫子，这么晚还不睡是有什么心事吗？”、其他时段对应问候），含学习小技巧、真实冷知识、页页日常、自己玩 / 无聊 / 想让人陪 / 深夜睡眠；`pickPetSpeech` 避开上一条；`isSpeechHoldAction` 覆盖 think / encourage / sleep / bored / lonely / angry。
- `frontend/src/components/PagePagePet.vue`：
  - 精灵表切帧：背景尺寸 `frames*100% 100%`、位移 `frame/(frames-1)*100%`，每帧独立 `setTimeout`；动作优先级、单次 / 循环结束规则与 `prefers-reduced-motion` 静态首帧；卸载清理全部计时器、事件监听与 `matchMedia`。
  - 交互：首次 1.5s 问候；9s 气泡；16–28s 随机再弹；7–13s 环境动作（深夜 45% 睡觉，其余自己玩 / 无聊 / 想让人陪 / 鼓励）；连续两次忽略 650ms 后生气 8s；点击 5.2s 回应；拖动阈值 4px、视口 12px 约束、松手持久化并 5.2s 回应、抑制误触 click。
  - 持久化与关停：位置键 `workbook.pagePagePet.position`、开关 `workbook.pagePagePet.enabled`；关闭显示 `.page-page-pet__restore` 胶囊；唤回 380ms 后展示当前时段首条；无“换一句”。
  - 默认落位：未自定义位置时普通页右下角；`/assistant` 落 `.assistant-sidebar` 右下留白（`sidebar.right - 10`、`bottom - 26`）；作答页落 `.exercise-side` 底部、`.exercise-controls--sticky` 上方 8px（`side.right - 6`、`controls.top - 190 - 8`）；路由切换（`AppShell` 传入 `:path="route.path"`）与缩放重算；锚点异步加载用 `MutationObserver` 等待（最多 6s）；拖动 / 关闭 / 卸载时断开。
  - 无障碍：根 `<aside aria-label="桌面宠物页页">`、整块可聚焦按钮 `aria-label="页页桌宠：点击互动，按住拖动"`、气泡关闭 `aria-label="关掉页页"`、正文 `aria-live="polite"`、唤回按钮 `aria-label="唤回页页桌宠"`；立绘与特效 `alt=""`。
- `frontend/src/styles/redesign/pet.css`（由 `redesign.css` 末尾引入）：152×190 根节点、按钮交互区、投影、精灵切换、6 类特效、292px 气泡（`#fffdf8` / `#dedbd2` / 圆角 `5px 14px 14px 14px`）、左对齐 / 下方翻转、唤回胶囊、关键帧、≤760px 隐藏、reduced-motion 关闭动画并隐藏特效。
- `frontend/src/components/AppShell.vue`：仅 `auth.user?.role === "student" && !layout.focusMode` 挂载并传入 `route.path`。
- 清理：`StudentHomeView.vue` 移除 `HomeWhisper`；`pages.css` 删除 `.home-whisper*` 整段；删除 `HomeWhisper.vue`、`HomeWhisper.test.ts`、`homeWhisper.ts`、`homeWhisper.test.ts`；删除旧单帧素材 10 张；保留 `avatar.webp`、`fx_sparkles.webp`、`fx_confetti.webp`。
- 素材：18 个新姿态由 Seedream 5.5 在薄荷底生成、MediaKit 去底后拼装为 11 张 340×425 横向 WebP 精灵表（约 3.0 MB，133 帧），全部无身体练习本横线；QA 抽样帧无裁切、透明去底干净；构建脚本与原始素材保留在 `.local/assistant-pet/`（Git 忽略）。

## 验证证据
- 全量 Vitest：**82 文件 / 647 项通过**（第九轮 82/642，删除 `HomeWhisper` 与 `homeWhisper` 共 5 项、新增 `pagePagePet.test.ts` 6 项与 `PagePagePet.test.ts` 6 项，净增 5 项）。
- `npm run type-check` 通过；`npm run build` 通过（`vue-tsc --noEmit && vite build`）。
- 定向 E2E：`e2e/assistant.spec.ts` 4 项 + `e2e/exercise.spec.ts` 1 项在独立评审环境 **5 passed**；`e2e/home.spec.ts` **1 passed**。
- 独立评审环境全量 Chromium E2E：31 项全量通过（测试前重启独立后端清空连接池；用户开发服务 `5173/8000` 未触碰）。
- 真实页面截图核对：
  - 1366×900 学习助手：桌宠 `(318,684)`，输入区 `(543,787)-(1303,882)` 完全露出，气泡不压输入区；
  - 1280×720 学习助手：桌宠 `(318,504)`，输入区 `(508,607)-(1252,702)` 完全露出；
  - 1366×900 作答页：桌宠 `(1176,454)`，右栏底 453、吸底操作栏顶 652，提交本题 / 提交整卷无遮挡；
  - 1280×720 作答页：桌宠 `(1090,454)`，提交按钮 `(1147,664)-(1233,702)` 完整可点击，E2E 已实际点击通过。
- 拖动 / 关闭 / 唤回 / 跨页 / 管理员 / 375px 隐藏均由 `home.spec.ts` 与 `PagePagePet.test.ts` 覆盖并通过。

## 未包含范围与后续讨论
- 未实现答题结果联动、专注模式外的新互动菜单、久坐休息提醒等新增创意；已在设计文档列出，待用户确认后再排期。
- 未做后端改动、数据库迁移、新接口与部署配置变更；不触碰 `docs/imports/`、`前端概念稿/`。
