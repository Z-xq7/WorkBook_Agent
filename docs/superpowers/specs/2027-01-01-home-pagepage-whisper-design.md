# 页页学习小助手接入与学习小纸条合并设计（2027-01-01 第九轮）

## 背景
1. 用户已确认 Q 版学习助手「页页｜折页书狐·轻装原版」母版与全套动作素材（透明底、无身体练习本横线）。
2. 首页已有本地固定的「学习小纸条」（`HomeWhisper.vue` + `utils/homeWhisper.ts`）：时段问候、14 秒轮换、换一句、收起 / 展开与凌晨夜猫子首条均已上线。
3. 本轮目标是把页页接入前端，并与学习小纸条合并为同一个组件：由页页以对话气泡承载原小纸条的全部文案与交互，不破坏已有测试与功能口径；仅生成并接入图片素材，不修改后端、数据库或接口。

## 视觉与素材
- 沿用已确认的暖纸配色：深墨蓝 `#112F3B`、奶油米白 `#FBF6ED`、朱砂橙 `#DD4D24`、钴蓝 `#2457D6`；气泡底色 `#fffdf8`，1px `#dedbd2` 边框。
- 将 `.local/assistant-sprites/web/` 的 13 张规范画布 PNG 转为透明 WebP（质量 90）放入 `frontend/public/assistant/`：角色帧 640×800、头像 512×512、特效 512×512；总计约 0.8 MB（原 PNG 约 4.9 MB），保留透明通道与原始画布比例。源 PNG 继续保留在 `.local/assistant-sprites/` 供追溯。
- 桌面端（`>760px`）：`.home-whisper` 固定右下角 `right: 20px; bottom: 16px`，宽 `min(392px, calc(100vw - 32px))`；左侧页页立绘 124×154，右侧纸感气泡 `flex: 1`（宽度约 270px），圆角 `4px 14px 14px 14px`；气泡左侧 SVG 三角尾巴按立绘脸部高度锚定（`bottom: 69px`），不随文案行数上下漂移。
- 窄屏（`≤760px`）：`.home-whisper` 回到正文流内（位于首页标题 / 日期之后、今日任务卡之前），立绘 86×108，气泡自适应宽度，隐藏“14 秒自动换一句”小字，仅保留“换一句”；不产生横向溢出。
- 气泡头部：浅钴蓝“页页”小徽标 + 加粗“学习小纸条” + 类型标签（时段关怀 / 学习小技巧 / 冷知识，按 `data-kind` 使用浅蓝 / 浅琥珀 / 浅珊瑚底）+ 右侧 24px 收起按钮。正文 13px / 1.62；底部左侧自动轮换提示、右侧描边“换一句”。
- 收起态：带 36px `avatar` 的“学习小纸条”胶囊按钮（`aria-label="展开学习小纸条"`）；桌面端容器宽度随内容收缩并保持右下角锚定（`.student-home .home-whisper--closed { width: auto; justify-content: flex-end; }`），避免透明容器拦截下方点击；窄屏在正文流内左对齐。

## 交互与动作
- `utils/homeWhisper.ts` 文案池与 `buildHomeWhispers(date)` 保持不变；新增：
  - `HomeWhisperKind = "care" | "tip" | "fact"`、`HOME_WHISPER_KIND_LABELS` 与 `classifyHomeWhisper(text)`（按“小技巧：”“冷知识：”固定前缀分类）。
  - `HomeWhisperMood = "greet" | "think" | "celebrate" | "encourage"` 与 `homeWhisperMood(text)`：小技巧 → `think`；冷知识 → `celebrate`；含“夜猫子 / 凌晨 / 夜深人静”的时段关怀 → `encourage`；其余关怀 → `greet`。
- `HomeWhisper.vue` 帧序与时长（ms）：
  - `greet`：`idle` 210 → `greet_02` 220 → `idle` 180 → `greet_03` 260（循环）。
  - `think`：`think_01` 640 ↔ `think_02` 640。
  - `celebrate`：`celebrate_01` 170 → `celebrate_02` 180 → `celebrate_02` 170 → `celebrate_03` 360。
  - `encourage`：`encourage_01` 760 ↔ `encourage_02` 820。
- 特效：`think` / `encourage` 叠加 `fx_sparkles`，`celebrate` 叠加 `fx_confetti`，`greet` 不叠加；特效只做位移 / 旋转 / 缩放轻动效，不使用发光或渐变。
- 文案切换（换一句、14 秒轮换、跨时段刷新）、收起 / 展开及动作变化时重置到当前动作首帧并重新计时；挂载后预加载全部帧与特效图，避免切换闪烁。
- 保留原功能：每 14 秒轮换（`ROTATE_INTERVAL_MS = 14_000`，仅在展开态推进）、点击“换一句”、收起 / 展开、凌晨 0–5 点首条精确为“夜猫子，这么晚还不睡是有什么心事吗？”，所有文案本地固定、不接新闻源、不伪造数据。
- 无障碍与降级：保留 `aside[aria-label="学习小纸条"]`、收起 / 展开 `aria-label` 与按钮可见文字；立绘与特效 `alt=""` 装饰化；`prefers-reduced-motion: reduce` 时 JS 不推进帧（停在静态首帧），CSS 关闭入场 / 文字 / 特效循环并隐藏特效层。

## 测试与文档
- `HomeWhisper.test.ts`：新增类型标签 / 动作 / 特效 / 帧切换、凌晨 14 秒轮换与手动换一句、收起态头像与收起期间不轮换、reduced-motion 静态首帧断言。
- `homeWhisper.test.ts`：新增类型分类、动作映射与文案池覆盖断言。
- `StudentHomeView.test.ts`：北京时间跨日用例增加凌晨页页帧断言。
- `e2e/home.spec.ts`：首页小纸条断言扩展为立绘加载、类型标签非空、换一句生效、收起为头像按钮并可重新展开。
- 同步修订 `docs/UI视觉规范.md`（品牌 IP 与第九轮口径）与 `docs/开发交接文档.md`；不触碰 `docs/imports/`、`前端概念稿/` 与后端代码。
