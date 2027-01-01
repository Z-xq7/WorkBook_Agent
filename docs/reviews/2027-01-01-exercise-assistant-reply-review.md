# 作答页进度轴与助手回复条修正审查记录

日期：2027-01-01

分支：`codex/exercise-assistant-polish`（基线 `b4e63c8` 第十四轮页页桌宠体验优化）

## 1. 范围

针对用户本轮反馈的两组界面问题：

- 练习作答页：非专注态练习模式残留时钟图标；考试模式计时单独占行；进度轴（题目进度 + 模式切换）高度过高且上下留白大；模式切换胶囊只有左半可点、右半空白。要求计时移到「题目进度」与「模式切换」之间并参照专注模式单行样式。
- 学习助手页：回复下方「复制 / 重新生成」仅在悬停时显示且为不明显的文字；要求改为常显图标式操作，并在回复下方显示所用模型与时间；点击发送后输入框未清空；停止生成按钮带文字且样式与发送按钮不统一。

改动文件：

- 后端：`alembic/versions/0023_assistant_message_model.py`、`infrastructure/assistant_models.py`、`infrastructure/assistant_store.py`、`application/assistant_service.py`、`tests/integration/test_assistant_message_model_migration.py`、`tests/integration/test_assistant_api.py`。
- 前端：`views/ExerciseView.vue`、`styles/redesign/pages.css`、`styles/redesign/responsive.css`、`views/AssistantView.vue`、`styles/redesign.css`、`api/assistant.ts`、`utils/beijingTime.ts`，以及 E2E 暴露的桌宠回归修复 `components/PagePagePet.vue`（`/wrong` 回退落位）；对应单元测试与 E2E（`practice-mode.spec.ts`、`assistant.spec.ts`）。
- 文档：`docs/需求规格说明书.md` v2.1、`docs/UI视觉规范.md` 第十五轮口径、`README.md`、`docs/开发交接文档.md` §5.18 / §10 / §15 / §16 / §17。

## 2. 审查方式

逐项对照用户截图与反馈定位根因：先核对 DOM 结构（计时块为何练习模式仍有图标、为何换行）、CSS 网格/弹性布局（胶囊为何拉伸、卡片为何高）、助手消息操作区的可见性与交互数据来源（模型字段后端是否存在）；再补测试（单测 + E2E 坐标/尺寸断言）与真实 1366 截图核对。

## 3. 根因与处理

| # | 发现（根因） | 处理 |
|---|---|---|
| 1 | `.exercise-progress-strip__timer` 容器常驻 DOM，只有内部文字 `v-if="mode === 'exam'"`，练习模式仍渲染时钟 SVG | 将 `v-if="mode === 'exam'"` 提到整个计时块上，练习模式不渲染任何计时节点（单测断言 `.exercise-progress-strip__timer` 不存在且进度轴内无 SVG） |
| 2 | 进度轴是 3 列 grid（`minmax(0,1fr) minmax(220px,1.2fr) minmax(0,1fr)`），4 个子元素使计时块折到第二行第一列；padding 12px 与两行进度块把卡片撑高 | 改为 flex 单行：meta 自适应、progress `flex: 1 1 180px; max-width: 420px; margin: 0 auto`、timer 与模式切换 `flex: 0 0 auto`；padding 8/14、进度条高 5px、gap 4px、圆角 12px 与纸感描边；E2E 实测高度 46px（≤56 断言） |
| 3 | 模式切换胶囊在 grid 中默认 `stretch`，背景占满第三列约 250px，而两个按钮只有内容宽度，右侧空白区域无法区分是否可点 | 进度轴内 `.exercise-mode-switch` 设 `flex: 0 0 auto; width: auto` 收缩为内容宽度（E2E 断言胶囊宽 ≤180 且末按钮右缘与胶囊右缘差 ≤6px），按钮点击区域与视觉一致 |
| 4 | 设计目标要求计时位于「题目进度」与「模式切换」之间，原 DOM 顺序为 switch 在前 timer 在后 | 模板改为 progress → timer → mode-switch；单测按子节点 className 顺序断言，E2E 用 boundingBox 断言三者在同一行且 `progress.right ≤ timer.left`、`timer.right ≤ switch.left` |
| 5 | `.assistant-msg-actions` 设 `opacity: 0` 且仅 `:hover` / `:focus-within` 显示，内容为「复制」「重新生成」纯文字，不易发现 | 删除悬停显示规则使其常显；改为 `.assistant-msg-actions__buttons` 内的 28×28 图标按钮（复制叠页图标、重新生成双箭头循环图标），复制成功切 ✓ 并加 `.assistant-msg-action--copied`（绿色）；`aria-label`/`title` 保留语义，文字放 `.visually-hidden` 供读屏；E2E 断言操作条 `opacity=1` 且 SVG 可见 |
| 6 | 助手消息载荷只有 `content/status/created_at`，没有所用模型，历史回复无法展示模型名 | 新增可空列 `assistant_messages.model VARCHAR(64)`（迁移 `0023_assistant_message_model`，`downgrade` 删除列）；`save_turn(assistant_model=...)` 只写入助手消息（新建与重新生成替换两条路径），服务层传 `state.model or None`；`get_conversation` 载荷加 `"model"`；拒答/保护等未解析模型时为 `null` |
| 7 | 前端回复时间缺少格式化；跨天/跨年显示需统一按北京时间 | `beijingTime.ts` 新增 `formatBeijingClock`、`formatBeijingReplyTime`：当天 `HH:mm`、跨年同年 `MM-DD HH:mm`、跨年 `YYYY-MM-DD HH:mm`、非法值返回空串并加单测；`AssistantView` 用 `message.model` 与 `created_at` 渲染 `.assistant-msg-meta`（无模型只显示时间，不显示费用金额） |
| 8 | 点击发送后草稿只在回复完成时才 `clearComposer()`，等待与流式期间输入框仍显示已发送问题 | `sendContent` 在捕获 `content`/附件后立即 `draft.value = ""`；首包前失败（非取消、无已生成文本）在 catch 中恢复 `draft = content`；完成/停止/部分内容后失败沿用 `clearComposer()` 清理附件；E2E 断言点击发送后输入框立即为空，单测用可控 Promise 断言「发送中为空、失败后恢复」 |
| 9 | 停止按钮是带文字的 `secondary-action` 胶囊（与 36px 圆形发送按钮不统一） | 改为独立 `.assistant-stop`：36×36 圆形、白底 1px 描边、深色圆角方块图标，仅图形显示，`aria-label`/`title="停止生成"`；单测断言文本为空且 SVG 存在、`aria-label` 正确 |
| 10 | 沙箱内运行 E2E 时用户开发服务正占用 5173/8000（`start-local.ps1` 记录为存活进程会拒绝启动），且脚本启动/退出会覆盖或删除 `.local/run/processes.json` | 不停止用户服务；先备份并临时移走 `processes.json`，使用 `.local/playwright-alt.config.cjs`（baseURL 5273、webServer 端口 8100/5273、测试库 + 假 Embedding/LLM），结束后把备份复制回 `processes.json`；记入交接文档 §15 第 54 条 |
| 11 | 既有单测通过 `.assistant-msg-action` 的 `.text()` 查找「复制 / 重新生成」，纯图标化会破坏既有断言 | 图标按钮内保留 `.visually-hidden` 文本节点，`.text()` 与 Playwright `toContainText` 仍读取到「复制 / 重新生成 / 已复制」，同时视觉上不显示文字；新增断言校验图标与 `aria-label`，不削弱既有交互覆盖 |
| 12 | 进度轴改为 flex 后 `legacy.css` 的 `@media (max-width:760px)` 仍写 `grid-template-columns / grid-column` | 在 `responsive.css` 追加 `.exercise-progress-strip` 的窄屏规则（`flex-wrap: wrap`、progress `order: 5; flex: 1 1 100%`），第一行保留来源、计时与模式切换 |
| 13 | 全量 E2E 在默认 1280×720 下 `wrong-review.spec.ts` 点「提交复习」被桌宠拦截：第十四轮侧栏吸附在 720 高度放不下（导航与账号卡之间仅约 137px < 190+44），回退到右下角正好压住错题卡片右下角的「提交复习」按钮 | 按既有路由锚点约定，`PagePagePet.defaultSpot()` 在侧栏放不下且路径为 `/wrong`（含子路径）时回退到正文左下角（`.app-main.left + 24`，底边距 26px），不遮挡卡片右下角操作；新增单测断言 1280×720 下落到 `(248, 504)`；重跑 `wrong-review`、`wrong-review-variants`、`pet-experience` 3 项通过 |

## 4. 有意保留或后续可再看的小事

- 计时仍由前端 `duration_ms` 草稿用时汇总（每秒轮询），未改变口径；本轮只调整展示位置与练习模式不渲染。
- 助手消息模型字段对历史消息为 `null`，这些消息只显示回复时间；跨年时间格式为 `YYYY-MM-DD HH:mm`。
- 助手操作条目前只有复制与重新生成（用户参考图里的点赞、朗读、更多等未引入，避免出现无后端支撑的假操作）。
- 停止按钮的圆形样式与发送按钮同尺寸同位置；真实流式下停止中状态在单元测试与 CSS 中确认，E2E 因确定性假模型流式极快未截流中状态截图。
- 断网/首包前失败恢复草稿仅恢复文本，不恢复附件（附件在发送期间仍显示在输入区上方并随 `clearComposer()` 清理），与原有失败处理一致。

## 5. 验证数据（2027-01-01）

| 检查 | 结果 |
|---|---|
| 后端 `test_assistant_message_model_migration.py` | 1 passed（升 0023 / 降 0022 / 再升） |
| 后端 `test_assistant_api.py` + `test_assistant_message_status_migration.py` + `test_assistant.py` | 71 passed（含消息 `model`、用户消息 `model is None`、重新生成更新 `model` 与 `created_at`） |
| 后端全量 `pytest -q`（`PYTEST_DEBUG_TEMPROOT=.local/pytest-temproot-r15`） | **914 passed in 901.47s（15 分 01 秒）** |
| `ruff check app tests alembic` / `mypy app` | All checks passed / Success: no issues found in 207 source files |
| 前端全量 Vitest | **90 个文件 / 786 项 passed** |
| `npm run type-check` / `npm run build` | 通过 / 构建成功（入口 `index-DHKcMf7e.js` 210.04 kB / gzip 78.96 kB，样式 `index-CFkipBTZ.css` 486.66 kB / gzip 79.46 kB） |
| Chromium E2E（独立端口 5273/8100，`.local/playwright-alt.config.cjs`，`--trace off` + 新输出目录） | **35 项分三段全部通过**：A 12 passed（1.2m）、B 11 passed（1.2m）、C 12 passed（1.4m）；定向复核 `practice-mode`/`exercise`/`tutor` 3 passed、`assistant` 5 passed、`wrong-review`/`wrong-review-variants`/`pet-experience` 3 passed |
| 视觉核对 | `.local/visual-review/exercise-strip-exam-1366.png`（进度轴单行、计时位于进度与模式切换之间、胶囊收缩）；`.local/visual-review/assistant-actions-1366.png`（图标操作常显、右侧 `deepseek-flash · 20:42`） |
