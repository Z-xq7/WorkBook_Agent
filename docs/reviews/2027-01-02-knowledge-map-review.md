# 知识地图（考点星图）实施与审查记录

- 日期：2027-01-02（第二十二轮）
- 设计依据：`docs/superpowers/specs/2027-01-02-knowledge-map-design.md`
- 范围：前端新增知识地图组件、布局与路线纯函数、学情页 / 首页接入、出题页考点预填；**无后端代码改动、无数据库迁移**（最新仍 `0025_assistant_context_summary`）

## 1. 用户确认口径

| 项 | 用户确认 | 落地 |
|---|---|---|
| 命名 | 统一叫「知识地图」 | 首页卡片标题、页面文案统一「知识地图」；学情页区块标题按第 4 点为「知识点掌握度」 |
| 「练这个考点」 | 方案 A | 抽屉主按钮跳转 `/generate?subject=<课程ID>&kp=<考点ID>`，自动预选课程与考点，用户确认题型配比后生成；不新增后端接口 |
| 建议路线 | 方案 A | 由推荐 Top 3 派生 2—4 步路线（「补前驱」展开为前置考点 → 当前考点），去重截断；仅相邻两步存在直接前驱边时高亮该边 |
| 学情页位置 | 正确率趋势后、平均掌握度前，加同级标题「知识点掌握度」 | 「学习总览」区块之后、「平均掌握度」概览卡之前新增 `section#knowledge-map.learning-map-board`，头部 `h2#learning-map-title`「知识点掌握度」 |
| 首页位置 | 询问能否与薄弱点推荐 / 最近练习同排 | **未做三栏同排**：1366 下主区内容宽约 1078px，三栏每栏仅约 345px，容纳不下 4—6 步路线小图；改为「学习热力」之后、双栏之前的整宽一行精简版（左路线步骤、右小图，高度约 210px），≤960px 上下排列 |

## 2. 实现摘要

| 文件 | 变更 |
|---|---|
| `frontend/src/utils/knowledgeMap.ts`（新） | 纯函数：`pickMapSubject`（指定课程 → 推荐第一名所属有考点课程 → 首个有启用考点课程）、`buildKnowledgeMapGraph`（仅启用章节 / 考点，按章节与考点排序；状态：未作答 → 未学习、`overall < 0.6` → 待加强、其余 → 已掌握；关系过滤同课程两端、去重、忽略自环；缺失 `relations` 时回退节点 `prerequisites`）、`deriveLearningRoute`、`highlightedRouteEdgeIds`、`selectCompactGraph`（路线节点 + 1 跳邻接点，上限 6）、`layoutKnowledgeMap`（最长前驱路径分层 + DFS 访问中集合防环 + 前驱 / 后继重心排序 3 轮 + 列内垂直居中；孤立考点单独网格区，最多 `gridMaxColumns` 列） |
| `frontend/src/components/KnowledgeMap.vue`（新） | `variant: full / compact`；`subjectId` 变化只重拉推荐；`mastery` 传入时不自行请求（学情页传页面 `overview` 与 `masteryLoading`，错误 / 重试与页面一致）；未传入时自行请求 `/mastery`；自带加载 / 失败重试 / 空态 / 掌握度不可用 / 精简版无路线空态 / 推荐局部重试。HTML 节点按钮（绝对定位）+ 底层 SVG 贝塞尔边与双色箭头；悬停 / 聚焦 tooltip；点击节点打开 Teleport 到 body 的右侧抽屉（`role=dialog`、`aria-modal`、Esc / 遮罩 / 关闭按钮、打开聚焦关闭按钮、关闭回到触发节点）；节点、路线步骤均为可聚焦按钮；`aria-label` 含状态、掌握度、作答题数、路线步序 |
| `frontend/src/views/MasteryView.vue` | 新增「知识点掌握度」区块与完整版 `KnowledgeMap`；`#knowledge-map` 哈希锚点：等学情看板与热力数据稳定后（`reportLoading` 结束且热力成功或失败）`scrollIntoView`，避免先滚动后被上方卡片撑开顶出视口 |
| `frontend/src/views/StudentHomeView.vue` | 学习热力卡之后、双栏之前渲染精简版 `KnowledgeMap` |
| `frontend/src/components/generation/GenerationForm.vue` | 新增 `initialPointId` prop：在当前课程启用考点中命中则选中该考点、展开章节、清空其他已选考点与认知层次；切换课程清空选择后重新应用预填，防止同一轮 prop 更新中预填被清空覆盖；用户手动取消 / 改选后不被重新覆盖（仅依赖 prop 变化） |
| `frontend/src/views/GenerationView.vue` | 加载知识树后调用 `resolvePrefillTarget(store.tree, route.query.kp)`（以 `kp` 在启用树中的归属为准，不信任 `subject` 参数），`store.selectSubject` 并把 `initialPointId` 传给表单；`route.query.kp` 变化时重新解析 |
| `frontend/src/utils/generationPrefill.ts`（新） | `resolvePrefillTarget`：跳过停用课程 / 章节 / 考点，未知考点返回 null |
| `frontend/src/styles/redesign.css` | 追加知识地图、精简版两栏、抽屉、响应式与 `.learning-map-board` / `.mastery-workspace` 规则 |
| 测试（新 / 改） | `utils/knowledgeMap.test.ts`（15 项）、`utils/generationPrefill.test.ts`（3 项）、`components/KnowledgeMap.test.ts`（11 项）、`GenerationForm.test.ts` 新增 2 项（共 15 项）、`MasteryView.test.ts` 新增标题与顺序用例、`StudentHomeView.test.ts` 新增首页精简版用例、E2E `learning-report.spec.ts` 扩展 3 考点 + 2 关系、完整地图节点 / 路线 / 抽屉 / 预填 / 锚点断言、`home.spec.ts` 扩展精简版位置 / 高度 / 图例 / 入口 / 锚点断言 |

## 3. 自审发现并修复的问题

1. **学情页复用 `.learning-board` 导致既有 E2E 选择器歧义**：新知识地图区块初版带 `.learning-board` 类，`learning-report.spec.ts` 中 `board.locator(".learning-board__head h2")` 同时匹配「学习总览」与「知识点掌握度」两个标题（strict mode 失败）。改为独立 `.learning-map-board`（自带 flex 列布局与 16px 下边距），测试选择器保持原样。
2. **学情页 320 / 375 视口页面级横向溢出**：`.mastery-workspace` 原为未显式声明列模板的 CSS Grid（隐式 `auto` 列），完整版画布最小宽度 720px 将整列撑到约 762px，触发首页热力 / 指标卡整体溢出。修复：`.mastery-workspace { grid-template-columns: minmax(0, 1fr); }`、`.learning-map-board { min-width: 0; }`、`.learning-map-board > .knowledge-map { min-width: 0; }`；修复后 320 视口根节点 `scrollWidth = 320`，画布溢出仅限卡片内部滚动区。
3. **出题页预填与切换课程清空的竞态**：从知识地图跳转时 `store.selectSubject` 与 `prefillPointId` 同一轮更新，Vue 在同一 flush 内先执行了 `initialPointId` 预填 watcher（选中考点），再执行 `selectedSubjectId` watcher（切换课程清空已选），最终未选中任何考点。修复：在课程切换 watcher 清空后再次调用 `applyInitialPoint()`；统一测试模拟「切换课程 + 同时传入预填考点」，防止回归。另以浏览器日志定位确认原因为监听器执行顺序，非预填解析失败。
4. **完整版 1366 下孤立考点被卡片裁切**：完整版初版节点 140×48、横间距 52，9 考点（5 层连通 + 1 个孤立节点）总宽 1118px > 卡片内宽约 1032px，右侧「注释与缩进」只露出半个。调整为 124×46、横间距 38、纵间距 14 后总宽约 969px，9 个节点与连线完整显示；仅有真实密集多层课程才需卡片内横向滚动。
5. **精简版宽度收紧**：节点 112 → 96、横间距 30 → 20、上限 8 → 6、两栏比例 `0.62fr / 1.7fr`，保证 6 节点链路在 1366 卡内完整显示且卡片高度约 210px；375 / 320 下画布在卡片内横向滑动并显示提示，页面无横向溢出。
6. **锚点滚动时机**：`onMounted` 立即 `scrollIntoView` 时上方热力卡与学情看板仍在加载，数据到达后会把地图区块顶出视口；改为等待 `reportLoading` 结束且热力加载成功 / 失败后执行一次。

## 4. 验证结果

| 项 | 结果 |
|---|---|
| 前端单元测试 `npx vitest run` | **96 files / 841 tests passed**（19.12s；基线 93 / 808，新增 33 项） |
| 类型检查 `npm run type-check` | 通过 |
| 生产构建 `npm run build` | 通过；入口 `index-C1Ay98gJ.js` 210.04 kB / gzip 78.94 kB，`KnowledgeMap` 分包 31.05 kB / gzip 11.13 kB，样式 `index-B-P0Gp4T.css` 511 kB |
| 相关 E2E（Chromium，5273/8100 + 测试库） | **8 passed (59.9s)**：`learning-report.spec.ts`、`home.spec.ts`、`generation.spec.ts` 2 项、`generation-multitype.spec.ts`、`reference-questions.spec.ts`、`recommendation.spec.ts`、`attribution-diagnosis.spec.ts` |
| 视觉核对 | 1366 / 375 / 320：学情完整版（9 节点 + 2 层分支 + 孤立节点）、抽屉、首页精简版 6 节点与路线；320/375 页面 `scrollWidth == innerWidth`（无页面横向溢出） |
| 后端 | 未改动后端代码与迁移，未重跑后端 pytest；沿用第二十一轮基线（单元 566 passed、全量 pytest 上轮未取得、迁移最新 `0025`） |
| 环境 | 测试服务已停止，`.local/run/processes.json` 已从备份 `processes.user-r22.json` 恢复，用户 5173 / 8000 服务未动；临时探头脚本已删除 |

## 5. 已知边界与后续可选

- 建议路线按推荐 Top 3 顺序派生，不是图拓扑排序：路线步骤可能不按图的从左到右顺序出现（例：推荐先攻某节点再巩固更左侧的前驱节点）；仅相邻两步有真实前驱边时才高亮连线，不伪造关系。
- 学情页「全部课程」时地图只展示单门课程（推荐第一名所属课程，否则首个有考点课程）；切换课程使用「学习总览」课程下拉，不在地图内重复提供课程选择。
- 首页精简版独立请求 `/kp/tree`、`/mastery`、`/recommendations`（与父页面请求不共享），以保持卡片级故障隔离；均为轻量只读 GET，入口页面不会重复触发。
- 窄屏（≤640）完整版与窄屏精简版画布在卡片内横向滑动（已提示「左右滑动查看完整地图」）；未做缩放到全图可见，避免节点文字小于可读字号。
- 超多层课程（> 6 层）在桌面端画布可能超过卡片宽度而出现卡片内横向滚动条；滚动提示仅在窄屏 CSS 断点显示，桌面以大画布自身滚动条为准（后续可加 `ResizeObserver` 按实际溢出显示提示）。
- 「练这个考点」仅跳转预填出题页，不提供任意考点一键生成 10 题（方案 A 边界）；出题仍由用户确认题型配比。
- 本次未运行全部 35 项 E2E（仅运行与改动相关的 7 个文件 8 项）；视觉核对脚本与截图位于本地 `.local/`，未纳入版本库。
