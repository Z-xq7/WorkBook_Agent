# 页页学习联动设计（2027-01-01 第十二轮）

## 目标

接入绘图同学交付的 v2 高帧率素材（22 动作 / 715 帧 / 20–30.3fps + 7 件道具），把页页从“陪伴层”升级为参与学习闭环：单题/交卷/错题复习反馈、考试安静、番茄钟、今日挂牌与行动入口、接纸团、书签收集册、季节挂件。纯前端，不改后端接口与迁移，不伪造数据。

## 素材接入

- `sheets/*.webp` 22 张替换/新增到 `frontend/public/assistant/pet/`；`props/*.webp` 7 件到 `frontend/public/assistant/props/`。交付文件夹（48MB 预览视频与脚本）移出 `public/` 到 `.local/pet-assets-v2-delivery/`，避免 Vite 把预览资源打进构建产物，也不把大体积素材提交仓库。
- 元数据唯一来源 `utils/petCatalog.ts`：22 动作 `frames/frameMs/loop/endsAt/label`、7 件道具（含锚点、建议宽度）、季节挂件规则、9 枚书签定义与发放/解析、连续陪伴天数。`utils/pagePagePet.ts` 继续作为公共出口（`export *`）。
- 帧循环改为 `requestAnimationFrame` 累加 dt（上限 120ms，单帧最多追 5 帧）按 `frameMs` 切帧；单次动作播到末帧停住。末帧不回 idle 的 8 个动作（nod/comfort/combo/stretch/sip/shy/dizzy/gift）结束前 130ms 加 `.page-page-pet--fading` 淡出（`endsAt: start_pose/custom_pose`）。旧版 `fx_sparkles/fx_confetti` 贴图不再叠加（新动作已内置星星/纸团）。

## 学习事件总线

`stores/pagePet.ts`（Pinia）：
- 事件：`answer`（correct、streak）、`exercise-submitted`（correct、total、masteryUps）、`review-result`（correct、mastered、masteryUps）；`notifyAnswer/notifyExerciseSubmitted/notifyReviewResult` 只从真实结果派生，掌握度升级用 `extractMasteryUps` 取跨过 40% / 60% 阈值的变化（每考点取最高阈值）。
- 安静：`examQuiet`，ExerciseView 在 `mode === "exam" && status === "ongoing"` 时置位，交卷/离开清零。
- 今日数据：`todayAnswered / todayReviewCount` 由 StudentHomeView 加载后 `setTodayStats` 发布；桌宠挂载不发请求，只在交卷/复习事件后刷新一次。`useOptionalPetStore()` 在没有激活 Pinia 的旧测试中安全返回 null。
- 组件用带序号的 `eventSeq` 侦听，不排队，不补播隐藏期间的事件。

## 组件行为

- 显示优先级：`dragging > transient > speechMood > restingAction > idle`；`restingAction`：番茄钟专注 `read`、考试安静 `focus`。
- 安静条件 `quietChat = chatPaused || examQuiet || pomodoroPhase === "focus"` 停自动搭话、环境动作与提醒；学习事件反馈、点击与拖动仍可触发。进入考试安静会清空气泡/临时动作。
- 反馈：单题答对 `nod`、连对 3 的倍数 `combo`、答错 `comfort`；交卷掌握度升级 `gift`、全对 `celebrate`、≥60% `nod`、否则 `comfort`；复习出师 `celebrate`、升级 `gift`、答对 `nod`、答错 `comfort`；气泡 `kind=reaction`（标签“学习反馈”）、`data-bubble-source="event"`、5.8s、进入读屏播报；新书签以“新书签：「…」。”拼在气泡末尾。
- 番茄钟：菜单“开始 25 分钟专注 / 结束专注（剩 mm:ss）”或休息阶段“结束休息（剩 mm:ss）”；专注时 `read` + `.page-page-pet__timer` 每秒刷新；25 分钟完成 → 发 `focus-25` 书签、`stretch` 气泡、进入 5 分钟休息；休息结束 `greet` 气泡并清空。状态 `{phase, endsAt}` 存 `workbook.pagePagePet.pomodoro`，重挂载只在未过期时续上（过期清除、不补庆祝）；关闭桌宠即结束。
- 今日挂牌：`blank_sign`（宽 160/340、中心 y=308，避开摸头中心点），两行“今日 x[/goal]”“待复习 n”；无数据隐藏；点击有到期复习去 `/wrong?tab=today`，否则 `/`；`navigate` 由 AppShell 传入 `router.push`。
- 到期复习提醒：当天首次且 `todayReviewCount > 0`，等气泡空闲后 `point` + CTA“去复习 →”，同日只一次（`workbook.pagePagePet.reviewReminderDate` = 北京日期）。
- 接纸团：环境动作命中 `play` 时生成 `.page-page-pet__ball`（3.5s、冷却 120s、落点在视口内），点击接住 `nod` + 气泡与 `ball-catch` 书签。
- 摸头 / 拖动：1.8s 内连续 3 次摸头改播 `shy`；拖动累计位移 ≥720px 松手播 `dizzy`；普通拖动台词不变。
- 书签收集册：居中弹层（3×3，≤520px 两列，Esc/关闭按钮关闭并把焦点还给桌宠），9 枚书签及解锁日期存 `workbook.pagePagePet.stickers`；菜单显示“书签收集册（N/9）”。规则：初次答对、连对三题、全对通关、专注二十五分钟、错题出师、接球高手、掌握升级、深夜陪伴（0–5 点挂载）、连续三天（`workbook.pagePagePet.visit`，北京自然日）。
- 季节挂件：`.page-page-pet__prop--seasonal` 按北京时间（元旦 1/1–1/3 灯笼、12–2 雪花、3–5 樱花、9–11 枫叶、夏季无），菜单“季节挂件：开/关”存 `workbook.pagePagePet.seasonal`；`desk_lamp`/`earplugs` 已内置在 `focus` 动作不重复叠。
- 22 个动作全部有触发路径；`closePet` 清理番茄钟、纸团、提醒与书签册；`haltPetRuntime`/可见性暂停同步停掉番茄钟计时与纸团、提醒。

## 非目标

- 不改后端、不加迁移、不接外部新闻/天气、不做积分抽奖；不修改专注模式下隐藏桌宠的既有行为。
