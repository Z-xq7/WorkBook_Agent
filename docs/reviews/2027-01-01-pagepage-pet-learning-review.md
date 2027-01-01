# 页页学习联动审查记录（2027-01-01 第十二轮）

## 结论

按三步规划完成页页学习联动，接入美术 v2 全部 22 个动作（715 帧、20.0–30.3fps）与 7 件道具，纯前端、无后端改动与迁移。最终：Vitest **83 文件 / 688 项**通过；`npm run type-check`、`npm run build` 通过；独立端口（5273/8100，测试库 + 假 Embedding/LLM）全量 Chromium E2E **31 passed**（4.8 分钟）；1366×900 与 375 截图核对。

## 素材挑选与使用

| 素材 | 使用情况 |
|---|---|
| 22 个动作精灵表 | 全部替换旧素材并写入 `PET_ACTION_META`：idle/greet/think/celebrate/encourage/play/bored/lonely/angry/sleep/drag 替换为高帧率版；read（番茄钟专注待机）、nod（答对/复习答对/接住纸团）、comfort（答错/低分）、combo（连对 3 的倍数）、stretch（专注完成与休息开始）、focus（考试安静）、point（到期复习提醒）、sip（环境小憩）、shy（连续摸头）、dizzy（大幅甩动落地）、gift（掌握度升级）为新增触发。 |
| blank_sign | 今日挂牌 `.page-page-pet__sign` 底图，牌面叠真实“今日 x[/goal]”“待复习 n”，点击跳转。 |
| maple / snowflake / sakura / lantern | 季节挂件 `.page-page-pet__prop--seasonal`，按北京时间季节/元旦切换，菜单可关并记忆。 |
| desk_lamp / earplugs | 不单独叠加：`focus` 动作已内置台灯与耳塞，避免重复绘制（遵循 manifest 提示）。 |

交付文件夹 `frontend/public/桌宠动画素材/` 含 48MB 预览视频与脚本，已移出 `public/` 到 `.local/pet-assets-v2-delivery/`（不参与构建与提交）。

## 第一步：学习闭环联动

| 项 | 实现 |
|---|---|
| 单题反馈 | `ExerciseView.checkCurrent()` 判定成功后 `pet.notifyAnswer(is_correct)`：答对 `nod`，连对 3 的倍数 `combo`（“连对 3 题”），答错 `comfort`。 |
| 交卷反馈 | `confirmSubmit()` 拿到结果后先解除考试安静再 `notifyExerciseSubmitted(result)`：掌握度跨 40%/60% 阈值 `gift`（“「考点」掌握度从 x% 升到 y%”）、全对 `celebrate`、≥60% `nod`、否则 `comfort`。 |
| 错题复习反馈 | `WrongReviewView.submitReview()` 成功后 `notifyReviewResult(result)`：`wrong_status === "mastered"` 出师 `celebrate`，否则掌握度升级 `gift` / 答对 `nod` / 答错 `comfort`。 |
| 考试安静 | `ExerciseView` 监听 `mode === "exam" && status === "ongoing"` 设置 `examQuiet`；桌宠切 `focus`、清空气泡、停自动搭话与环境动作；交卷或离开恢复。 |
| 安静边界 | `quietChat` 只停自动闲聊/环境/提醒；学习事件与点击仍可触发；`chatPaused` 仍可学习反馈。 |

## 第二步：番茄钟 / 行动入口 / 今日挂牌

- **番茄钟**：右键菜单“开始 25 分钟专注 / 结束专注（剩 mm:ss）/ 结束休息（剩 mm:ss）”；专注阶段 `read` + `.page-page-pet__timer`（实测“专注 24:59”），完成进入 5 分钟休息并发放 `focus-25` 书签；休息结束 `greet` 提示。`{phase, endsAt}` 存 `workbook.pagePagePet.pomodoro`，中途结束不发书签，关闭桌宠清空，重挂载仅未过期时续上。
- **行动入口**：菜单“查看今日任务”跳 `/`；今日挂牌点击有到期复习去 `/wrong?tab=today` 否则 `/`；到期复习提醒气泡内 `.page-page-pet__cta`“去复习 →”。跳转由 `AppShell` 传入 `navigate = router.push`。
- **今日挂牌**：`StudentHomeView` 加载后把真实 `today_answered` 与今日复习条数发布到 `stores/pagePet`；桌宠挂载不再额外请求（实测 `/settings` 直接加载 0 次相关请求），只在交卷/复习后刷新一次；无数据时隐藏挂牌，不显示虚构数字；每日目标仅在个人设置已加载时显示 `/goal`。
- **到期复习提醒**：当日首次且 `todayReviewCount > 0`、气泡空闲后 `point` 气泡（含真实条数）与 CTA；同日一次（`workbook.pagePagePet.reviewReminderDate`）。

## 第三步：接纸团 / 书签收集册 / 季节挂件

- **接纸团**：环境动作选中 `play` 时生成可点击纸团（3.5s、冷却 120s、落点限制在视口内），接住 `nod` + “接住啦”与 `ball-catch` 书签；未接住静默消失。
- **书签收集册**：9 枚（初次答对、连对三题、全对通关、专注二十五分钟、错题出师、接球高手、掌握升级、深夜陪伴、连续三天），`role="dialog" aria-modal="true"`，3×3 网格 / ≤520px 两列，展示解锁日期或“未解锁”，Esc 与关闭按钮关闭并把焦点还给桌宠；状态存 `workbook.pagePagePet.stickers`，新解锁拼在反馈气泡末尾；全部来自真实事件或本地真实日期记录，不含积分/抽奖。
- **季节挂件**：元旦 1/1–1/3 灯笼、12–2 雪花、3–5 樱花、9–11 枫叶、夏季无；菜单“季节挂件：开/关”存 `workbook.pagePagePet.seasonal`。

## 帧动画与淡出

- `requestAnimationFrame` 累加 dt 按 `frameMs` 切帧；单次动作停在末帧；页面隐藏/减少动效/窄屏不排帧。单测验证 200ms 后帧号前进、减少动效保持 0。
- 末帧不回 idle 的 8 个动作结束前 130ms 加 `.page-page-pet--fading` 淡出（单测验证 nod 在 840ms 进入淡出、970ms 回 idle 并清类）。
- 连续摸头 3 次（1.8s 内）→ `shy`；拖动累计位移 ≥720px → `dizzy`（200px 常规拖动仍为原拖动台词，不破坏既有 E2E）。

## 验证与修复记录

- **单测**：新增 `stores/pagePet.test.ts` 4 项；`pagePagePet.test.ts` 由 9 项扩到 19 项（元数据/淡出/文案/掌握度/书签/陪伴/季节/番茄钟/纸团/素材尺寸）；`PagePagePet.test.ts` 由 14 项扩到 29 项（联动、交卷、复习、考试安静、番茄钟完成与中断、挂牌与 CTA、无数据隐藏、菜单入口、书签册、季节、接纸团、害羞/眩晕、淡出、刷新时机）；`ExerciseView.test.ts` 补单题/交卷/考试安静断言；`StudentHomeView.test.ts` 补发布今日数据断言。
- **E2E**：`home.spec.ts` 增加挂牌、菜单四项、番茄钟开始/结束、书签册 9 枚与 Esc、季节挂件开关；`practice-mode.spec.ts` 增加考试模式 `data-action="focus"`。
- **修复记录**：① 初版桌宠在每次页面挂载都请求今日报告与复习接口，导致测试后端连接池压力升高、长套件末尾 `user-settings` 掉登录；改为首页发布共享状态、桌宠仅在交卷/复习后刷新，并在新后端上复跑全量 31 项通过。② 今日挂牌初始居中方案会盖住“摸头”点击中心，下移到 y=308 后 `mover.click()` 命中正常（浏览器实测）。③ 剩余气泡期间“继续搭话”500ms 气泡被安静监听器覆盖，安静监听器增加已有定时器时不覆盖的守卫。
- **浏览器实测**：1366×900 首页挂牌“今日 895/15 / 待复习 298”（测试库累计数据）、点击中心命中摸头、菜单 7 项、番茄钟 `read` + “专注 24:59”、书签册 9 枚且焦点在关闭按钮、375 隐藏且无横向溢出；`/settings` 直接加载时无额外报告/复习请求。
- **环境**：交付包移出 `public/`；测试服务 5273/8100 已停止，`.local/run/processes.json` 已恢复为测试前的用户记录；临时脚本移入 `.local/visual-review/tmp-scripts/`。

## 说明

- 今日数据依赖先访问学习首页（或交卷/复习后刷新）；直接深链进入其他页面时挂牌暂不显示，不请求、不虚构。若后续希望任意入口都有挂牌，可在后端提供聚合端点后接入。
- 季节挂件按公历月与元旦判定，未内置农历节日表（春节/元宵等）；如需农历节日可后续引入固定表。
