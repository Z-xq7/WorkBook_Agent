# 知识地图（考点星图）设计

> 2027-01-02 第二十二轮。用户确认：统一命名「知识地图」；「练这个考点」采用 A（跳 `/generate` 预填考点与课程，用户确认题量后生成）；建议路线采用 A（由现有推荐 Top 3 派生 2—4 步路线，无后端新算法）；学情页放在「正确率趋势」之后、「平均掌握度」之前并增加与「学习总览」同级的标题「知识点掌握度」；首页放精简重点版。无后端改动、无数据库迁移。

## 1. 目标与边界

- 在学情报告页提供完整版可交互知识地图：节点 = 启用考点，连线 = 前驱关系（箭头由前驱指向后继），节点颜色 = 掌握状态（已掌握 / 待加强 / 未学习），高亮「建议路线」。
- 在学习首页提供精简重点版：只画建议路线节点及其 1 跳邻接点（最多 8 个），路线步骤竖排在左、小图在右，高度约 220—280px。
- 点击节点打开考点详情抽屉：考点信息、掌握度分层、前置 / 后继考点（可继续点击跳转）、所属推荐理由；主按钮「练这个考点」跳转 `/generate?subject=<课程ID>&kp=<考点ID>` 并预填该考点。
- 不做：后端新接口、新推荐算法、跨会话记忆、按任意考点一键生成（仍由用户确认后生成）。

## 2. 数据口径

| 项 | 来源 | 口径 |
|---|---|---|
| 节点与关系 | `GET /api/v1/kp/tree`（默认仅启用） | 按单门课程展示；章节按 `sort_order`、`code`，考点按 `sort_order`、`code` 排序；关系取 `relations`（`prerequisite_id` 为起点、`knowledge_point_id` 为终点），缺失时回退节点自带 `prerequisites`；忽略自环与重复边 |
| 掌握度 | `GET /api/v1/mastery` | `answered_count === 0` → 未学习；否则 `overall < 0.6` → 待加强；`overall ≥ 0.6` → 已掌握（与学情页平均掌握度「已作答」「待加强」口径一致） |
| 建议路线 | `GET /api/v1/recommendations?subject_id=` | 依次取 Top 3：非「补前驱」项取该项考点，标签用其推荐路径（攻当前 / 巩固）；「补前驱」项先取推荐路径的 `scope_kp_id`（前置考点，标签「补前驱」），再追加当前考点（标签「攻当前」）；按考点 ID 去重、最多 4 步 |
| 路线高亮 | 本地判定 | 仅当相邻两步在图中存在 `前一步 → 后一步` 的直接前驱边时加粗高亮该边；不为不相邻或无边步骤伪造连线，顺序由路线条数字角标表达 |
| 课程选择 | 学情页跟随「学习总览」课程下拉；首页自动 | 传入学情页 `selectedSubject`；为「全部课程」或首页未指定时，优先取推荐第一名所属课程，否则取第一个有启用考点的课程；学情页卡片头部显示当前课程名 |

## 3. 布局与组件

- 纯函数 `frontend/src/utils/knowledgeMap.ts`：
  - `buildKnowledgeMapGraph(tree, mastery, subjectId)` 生成节点 / 边 / 状态；
  - `pickMapSubject(tree, mastery, requestedId, recommendations)` 选择单门课程；
  - `deriveLearningRoute(nodes, items)`、`highlightedRouteEdgeIds(route, edges)`；
  - `selectCompactGraph(graph, route, limit=8)` 取路线节点 + 1 跳邻接点；
  - `layoutKnowledgeMap(nodes, edges, options)`：最长前驱路径分层（DFS + 访问中集合防环），同层按前驱 / 后继平均位置做 3 轮重心排序，列内垂直居中；与任何节点无连线的孤立考点合并到右侧（或独立时整块）网格区，最多 `gridMaxColumns` 列，避免丢节点。
- 组件 `frontend/src/components/KnowledgeMap.vue`：
  - props：`variant: "full" | "compact"`、`subjectId?: string | null`、`mastery?: MasteryOverview | null`（传入时不再自行请求，学情页传页面 `overview` 保持数据与重试一致；未传时组件自行请求 `/mastery`）、`masteryLoading?: boolean`；
  - 组件自行请求 `/kp/tree` 与当前课程的 `/recommendations`（`subjectId` 变化只重拉推荐），自带加载 / 失败重试 / 空态 / 推荐不可用局部重试；失败不影响页面其他卡片；
  - 画布为 HTML 节点按钮（绝对定位）+ 底层 SVG 边（贝塞尔曲线 + 箭头）混合，不依赖图库；节点、路线步骤均为可聚焦按钮；悬停 / 聚焦显示 tooltip（全名、状态、掌握度、作答题数）；抽屉经 Teleport 挂到 body，支持 Esc、遮罩点击、关闭按钮关闭，打开时焦点进入关闭按钮，关闭后回到节点；
  - 尺寸：完整版节点 124×46、横间距 38、纵间距 14（5 层 + 1 个孤立节点在 1366 下约 969px，不出现横向滚动）；精简版节点 96×40、横间距 20、纵间距 12，最多 6 个节点；完整版窄屏（≤640px）画布保持最小宽度横向滚动并显示「左右滑动查看完整地图」提示，不缩小到不可读；精简版 ≤960px 改为上下布局（路线在上、图在下），375/320 画布在卡片内横向滑动，无页面横向溢出。
- 颜色与无障碍：已掌握（青绿实线）、待加强（琥珀实线）、未学习（暖灰虚线）；节点同时显示文字状态（如「待加强 · 42%」），不只靠颜色；图例固定展示三项；路线节点带数字角标与蓝色描边；选中节点有焦点环。

## 4. 页面落位

- 学情报告 `/mastery`：在「学习总览」区块（含正确率趋势与学习入口）之后、「平均掌握度」概览卡之前，新增 `<section id="knowledge-map" class="learning-board learning-map-board">`，头部 `<h2>知识点掌握度</h2>`（复用 `.learning-board__head` 样式，与「学习总览」同级），下方渲染 `KnowledgeMap variant="full" :subject-id="selectedSubject || null" :mastery="overview" :mastery-loading="loading && !overview"`。首页「查看完整地图 ›」跳 `/mastery#knowledge-map`，学情页挂载时若 `window.location.hash === "#knowledge-map"` 则滚动到该锚点。
- 学习首页 `/`：在「学习热力」卡之后、「薄弱点推荐 / 最近练习」双栏之前，新增整宽卡片 `KnowledgeMap variant="compact"`（不放进双栏做三列：1366 视口主区内容宽约 1078px，三列每列仅约 345px，路线 4 步小图需约 540px，会被压到字号不可读）。精简版内部为左右两栏（左路线步骤、右小图），压缩纵向高度，卡片头部含「知识地图」标题、课程名与「查看完整地图 ›」链接。

## 5. 出题页预填

- `KnowledgeMap` 主按钮跳转 `/generate?subject=<subjectId>&kp=<kpId>`。
- `frontend/src/utils/generationPrefill.ts`：`resolvePrefillTarget(tree, kpId)` 根据考点 ID 在启用课程树中查找所属课程（考点存在且启用才返回），供 `GenerationView` 使用。
- `GenerationView`：加载知识树后解析 `route.query.kp`（`subject` 可作辅助但不信任，以树中归属为准），调用 `store.selectSubject(ownerSubjectId)` 并把 `initialPointId` 传给 `GenerationForm`。
- `GenerationForm`：新增 `initialPointId?: string | null` prop，当该考点在当前课程启用考点中存在时自动选中、展开所属章节并清空其他已选考点；用户后续手动改动不受影响；预填后仍由用户确认题型配比并点击生成。

## 6. 测试与验证

- 单测：`utils/knowledgeMap.test.ts`（状态分档、关系与排序、课程选择优先级、路线派生与去重 / 上限、高亮边判定、分层 / 防环 / 孤立节点布局、精简子图）；`utils/generationPrefill.test.ts`；`components/KnowledgeMap.test.ts`（完整版渲染 / 图例 / 路线 / 抽屉 / 练这个考点跳转 / 状态与重试 / 课程切换 / 精简版子图与空态 / Esc 关闭）；`GenerationForm.test.ts` 增加 `initialPointId` 用例；`MasteryView.test.ts` 增加「知识点掌握度」标题与顺序断言；`StudentHomeView.test.ts` 增加首页知识地图位置与渲染断言。
- E2E：`learning-report.spec.ts` 在已有完整流程课程上补建 3 个考点与前驱关系，断言完整版节点数、图例、路线条、点击节点抽屉与「练这个考点」跳转 `/generate?...` 预填、首页精简版卡片位于学习热力卡与双栏之间、点击「查看完整地图 ›」跳到学情页锚点。
- 验证：`npm run type-check`、`npm run build`、Vitest 全量、E2E 相关文件；无后端改动（后端测试与迁移不变）。
