# 管理端洞察补全 + AI 助手纯文本与 Markdown 独立审查与验收记录

- 日期：2026-12-30
- 分支：`codex/admin-insight-assistant-md`（基线 `d9044d8`，设计 `504d042`，计划 `08d8f05`）
- 审查方式：只读复核分支差异、逐任务核对设计口径、全量回归与真实端到端验收
- 设计：`docs/superpowers/specs/2026-12-30-admin-insight-assistant-md-design.md`
- 计划：`docs/superpowers/plans/2026-12-30-admin-insight-assistant-md.md`

## 1. 变更范围与提交

- `6a2973d`（Task 1）题库统计后端：`domain/question_stats.py` 新增趋势窗口常量、审核通过/驳回动作集合、生成拦截关卡顺序与标签；`application/question_stats_ports.py` 新增 `QuestionStatsTrendPoint` / `QuestionStatsTrend` / `GenerationGateCountView` 且 `QuestionStatsView` 增加 `trend` 与 `generation_gates`；`question_stats_store.py` 按北京时间自然日聚合五条事件流（新增题目 / 审核通过 / 审核驳回 / 新增反馈 / 已处理反馈，定长补零）与 `task_steps.status='rejected'` 按关卡分组；HTTP 层 `days` 参数与响应 Schema；
- `9a788b6`（Task 2）`ReviewFilter.question_id` 单题直达：`review_store._conditions` 提供 `question_id` 时只保留「未删除 + ID」条件（跳过队列状态与其余筛选），`counts` 仍为全量；`GET /api/v1/admin/review-queue?question_id=` 接口参数；
- `1b20479`（Task 3）助手 `no_tool` 直出文本：`assistant_service._run_model_turn` 无工具调用时非空文本直接作为 `assistant_content`（不建 `refused` 卡）；`assistant_prompts.py` 升级 `assistant.system.v2`（允许学习范围内文本回答、要求简洁 Markdown 且不输出 HTML/脚本）；`deterministic_llm.py` 增加能力问句多级 Markdown 帮助文本（置于工具意图之前）；
- `dca1d24`（Task 4）前端 `utils/markdown.ts` 安全渲染器、`components/AssistantMarkdown.vue`、`AssistantView.vue` 历史与流式气泡接入、`redesign.css` 气泡排版样式；
- `fe4b2fa`（Task 5）`api/questionStats.ts` 严格解析趋势与拦截分布并始终带 `days`；`QuestionStatsView.vue` 7/30 天窗口切换、趋势结论行 + 两张原生 SVG 分组柱图 + 图例、生成拦截条形、Top 10「查看审核详情 →」、考点排序下拉；
- `a9d48e4`（Task 6）`AdminHomeView.vue` 三张待办卡（待审核 / 待处理反馈 / 维护中预置卷，0 显示「已清空」、失败显示「—」）与三张概览卡；`api/review.ts` `question_id` 过滤；`stores/review.ts` `pinnedQuestionId` / `openQuestion` / `clearPinned`；`ReviewView.vue` 读取 `?question_id=`（UUID 校验）与 `?queue=revision` 及定位条；`PresetManagementView.vue` 读取 `?status=` 白名单初始筛选；
- `4613168`（Task 7）E2E：新增 `e2e/admin-insight.spec.ts`（含 1366/375/320 无横向溢出断言）、`e2e/assistant.spec.ts`「AI 学习助手直接文本回复并渲染 Markdown」、`e2e/question-stats.spec.ts` 趋势面板与 Top 10 跳审核详情断言；
- Task 8（本轮收尾提交）：`README.md`、`docs/需求规格说明书.md` v1.9、`docs/UI视觉规范.md`、`docs/开发交接文档.md`、`docs/教师端_未来展望.md`、本审查记录。

## 2. 设计口径复核

| 设计点 | 复核结果 |
|---|---|
| 趋势窗口与默认值（决策 1） | `GET /admin/question-stats?subject_id=&days=7|30`，默认 7；非法 `days`（如 14）返回 422；`points` 长度恒等于 `days` 且从 `today-(days-1)` 起连续到 `today`；`days=30` 覆盖第 8 天前旧事件（集成测试断言） |
| 北京时间分桶（决策 3） | `func.date(func.timezone("Asia/Shanghai", col))`，下界为北京 00:00 的 aware datetime；集成测试构造北京 00:30（UTC 前一日 16:30）计入北京当天、昨日 23:30 计入昨日 |
| 五条事件流口径 | `new_questions` 过滤 `is_deleted=false`；审核动作 `audit_logs.action = "question.{action}"` 且 join 题目限定课程（不筛已删除，保留历史事件）；`new_feedback`/`resolved_feedback` join 未删除题目；课程隔离与删除题目排除均有测试；单测断言审核动作集合与 `ReviewAction` 全值一一对应且通过/驳回不重叠 |
| 生成拦截口径（决策 4） | `task_steps.status='rejected'` + `updated_at` 窗口 + `task_group='generation'` + `params->>'subject_id'` 为本课程；固定六关卡含 0 返回，未知 gate 追加（测试以 `custom_gate` 验证）；导出任务（`task_group='export'`）不计入 |
| 审核单题直达（决策 5） | 提供 `question_id` 时已公共化 `active` 题可打开、`suspended` 题在 `queue=revision` 下同样返回、筛选栏其余参数不影响结果、未命中返回空列表 `total=0`、`counts` 保持全量；非法 UUID 422；不带 `question_id` 行为与现有 14 项测试一致 |
| 统计页交互 | 切换 7/30 天按 `days` 重新请求并隔离过期响应（`statsSerial` + `days` 比对）；结论行 `本窗口新增 X 题、审核处理 Y 题；当前待公共化 Z 题` 由 `trend.points` 与 `overview.pending_public` 计算；空数据不画空柱并给空态文案；考点排序在过滤后分页前执行、相同时保持目录顺序、切换回到第一页 |
| 管理首页待办 | 三张卡均为整卡 `RouterLink` 指向约定目标；「待处理反馈」按启用课程 `pending_feedback` 汇总（任一失败为 `null`）；「维护中预置卷」取 `listAdminPresetPapers({page:1,size:1,status:"maintenance"}).total`；0 显示「已清空」、`null` 不显示该标签；概览卡只剩 3 张 |
| 助手纯文本直出（决策 6） | 无工具调用且 `text.strip()` 非空 → `assistant_content = text[:4000]`、`tool_calls=[]`、`fallback=false`、不建 `refused` 卡（集成测试断言事件流无 `tool_call`/`confirm_card` 且落库消息 `tool_calls=[]`）；无工具调用且空文本 → 保留 `refused/no_tool` + `FALLBACK_MESSAGE`；模型失败/未知工具/确认绕过分支未改；同一会话后续工具型问题（「查一下我的学情」）仍走 `query_learning_state` |
| 提示词 v2 | 版本号与两条新约束文本有单测断言，原 2—5 条与工具说明、目录格式（`- 课程代码：{code}；`）保持不变 |
| 确定性假 LLM | 能力问句分支位于工具意图匹配之前，返回固定多级 Markdown（`## 我可以帮你`、`### 怎么开始`、5 项无序列表含粗体小标题、有序列表、行内代码 `pdf`），不暴露内部工具名 |
| Markdown 渲染（决策 7） | `renderMarkdown` 先按块扫描、对非代码文本做 `escapeHtml` 再内联解析；只输出白名单标签与固定属性；链接仅 `http/https/mailto` 并带 `target="_blank" rel="noopener noreferrer"`；`<script>`、`<img onerror>`、`javascript:` 均被转义或退化；围栏代码块内不再解析内联；表格单元格按表头补列/截断；`snake_case` 不被斜体化；空输入返回空串 |
| 助手气泡接入 | 历史 assistant 气泡与流式 pending 气泡渲染 `AssistantMarkdown`，用户气泡保持纯文本插值（视图测试断言用户气泡中 `**…**` 不产生 `strong`、助手气泡不残留 `## ` 与 `**`） |
| 教师端展望 | `docs/教师端_未来展望.md` 含现状定位、布置预置卷与班级掌握度热力图两项展望（复用能力 / 需补数据 / 答辩口径），不改代码 |

## 3. 审查中发现并处理的问题

| # | 发现 | 处理 |
|---|---|---|
| 1 | FastAPI 对 `Literal[7, 30]` 查询参数不做字符串→整数转换：`days=7` 也被 422 | 改为 `Annotated[int, Query(...)] = 7` + 接口内 `days in TREND_WINDOW_DAYS` 校验抛 `ApiError(422, "VALIDATION_ERROR", "请求参数无效")`，与 `/mastery/report` 一致；新增测试覆盖 `days=14` 422 |
| 2 | mypy strict：聚合计数 `int(count)` 返回类型为 `Any`/`object` 报错、测试导入顺序 E501 | 新增 `_as_int(value: object) -> int` 辅助并统一替换；调整测试文件 `from datetime import ...` 两行写法；`ruff`/`mypy app` 通过 |
| 3 | 确定性假 LLM 帮助文本常量初次插入未落到模块顶层（`class` 定位失败分支未生效），能力问句仍被「讲解/生成」等意图抢先匹配 | 将 `_ASSISTANT_CAPABILITY_TEXT` 置于 `DeterministicLlmProvider` 之前并保持能力分支为 `_assistant_result` 第一段意图判断；集成测试以真实事件流验证无工具卡 |
| 4 | `tests/unit/test_question_stats.py` 审核动作断言需保证 `ReviewAction` 全值被通过/驳回集合精确覆盖 | 测试用 `{f"question.{a.value}" for a in ReviewAction}` 与两个集合做相等与互斥断言，后续新增审核动作会在单测直接失败提示同步 |
| 5 | 统计页视图测试首轮 4 处期望错误：审核处理数写错、考点升序第 2 页首项、降序首项与次项、`RouterLink` 桩未拼接 `question_id` | 修正为按 `new_questions` 与 `review_passed + review_rejected` 实际求和、按稳定排序实际结果断言、桩模板拼接 `?question_id=` 与真实链接形态 |
| 6 | 审核 store 定位模式下处理反馈后 `openQuestion` 会清空 `notice`（`select` 内重置），提示语丢失 | `resolveFeedback` / 冲突分支在重载定位题目前先保存 `notice`/`error`，重载后恢复；新增测试断言处理反馈后仍保留定位与提示 |
| 7 | `ReviewView.test.ts` 深链用例使用非法 ID `"question-1"`，被组件 UUID 校验过滤而走普通队列 | 改为合法 UUID（`2222…`），同时保留「非法 `question_id` 忽略」独立用例 |
| 8 | 审核 store 新测试补丁因文件末尾缺少闭合 `});` 导致语法错误 | 补齐前置 `describe` 闭合后再追加新 `describe`，测试全过 |
| 9 | `stores/review.test.ts` 新用例的反馈处理结果 mock 字段与 `FeedbackResolveResult` 不符（type-check 报错） | 改为完整结果形态（`id`/`question_id`/`status_label`/`resolution_*`/`question_version`/`question_status`/`question_visibility`/`pending_count`） |
| 10 | 预置卷页与审核页测试未 mock `useRoute`，页面初始化读 query 时依赖真实路由 | 两个测试文件补齐 `vi.mock("vue-router", ...)` 与 `routeState.query`，`beforeEach` 重置；新增 `status=maintenance` 与非法 `status` 用例 |
| 11 | 全量 pytest 第 1 次运行：878 项进度点全部通过（无 F/E），但进程退出码为 1，日志尾部出现 `[safe-delete][SAFE_DELETE_BULK_CONFIRM_REQUIRED]`（pytest 会话开始清理 `pytest-of-hp/garbage-*` 60 个文件触及沙箱单轮 50 文件阈值） | 将 `PYTEST_DEBUG_TEMPROOT` 指向 `.local/pytest-temproot`（全新目录，避免跨会话垃圾回收）重跑全量 |
| 12 | 全量 pytest 第 2 次运行：`877 passed, 1 failed`（926.19s），失败项 `tests/integration/test_document_processing.py::test_worker_restart_expires_stale_job_without_reembedding` 卡在 `await asyncio.wait_for(worker, timeout=2)`（`stop_event` 置位后 2 秒内 `run_worker` 未退出） | 单跑该文件同样 2 项 worker 关闭超时（`test_worker_polls_job_and_stops_gracefully` 同点）；在 `master`（`d9044d8`）临时工作树复跑同一用例同样失败；本轮未改 `app/worker.py` 与 4 个子 worker，判定为既有环境/时序敏感用例（上一轮全量曾通过），非本分支回归；第 1 次全量 878 项全部通过亦印证时序敏感 |
| 13 | 统计页窗口切换分组标签设计与实现命名不一致（设计 `aria-label="统计窗口"`） | 组件对齐设计改为「统计窗口」，重跑 `QuestionStatsView.test.ts` 13 项通过 |
| 14 | 需求规格说明书新增段落与既有 `FR-25-09 埋点与内部观测` 编号重复 | 新增段改为 `FR-25-10 回复排版` 并移至 `FR-25-09` 之后 |

## 4. 已知取舍与边界

- **趋势为事件流非存量快照**：无每日库存表，结论行回答「本窗口新增 / 处理了多少、当前还欠多少」，不还原历史某日积压；审核处理含停用（`suspend`）与驳回、丢弃。
- **30 天趋势日期标签每 10 天标一次**（设计写每 5 天）：320–1366 宽视口下 30 天 6 个标签更清晰，标签值仍完整保留在每根柱的 `<title>`；7 天每天标注。
- **审核单题直达不改 `counts`**：`question_id` 查询下 `counts` 仍返回全量待公共化与复核池计数，避免审核页 Tab 数字跳动；单题模式隐藏批量条并改标题为「指定题目」，不存在 404 语义（空列表 + 错误提示）。
- **单题直达只对 UUID 字符串生效**：前端对非 UUID 的 `question_id` 忽略并按普通队列初始化（防止脏链接报错）。
- **助手直出文本仍受限于 4000 字截断**（沿用原 `assistant_content` 上限）；系统提示第 1 条与新增第 6 条共同约束「课程学习范围、Markdown、不输出 HTML/脚本」，但对真实模型的范围外拒答仍依赖提示词与既有 `refusal_check`，本轮未新增规则过滤。
- **Markdown 为自写子集**：不支持嵌套列表、任务列表、图片、引用内多段、HTML 内联；链接仅 `http/https/mailto`；表格不支持单元格内转义竖线；这些按设计取舍，不引入 `marked`/`DOMPurify` 依赖。
- **管理首页待处理反馈按启用课程逐个 `question-stats` 汇总**：任一课程失败整项显示「—」（与题库总量口径一致），不为单项部分成功显示半截数字。
- **统计导出、教师/班级角色、历史快照表不在本轮**（设计非目标）；教师端仅产出 `docs/教师端_未来展望.md`。

## 5. 验证结果（2026-12-30）

| 检查 | 命令 | 结果 |
|---|---|---|
| 后端全量 pytest（第 1 次） | `cd backend && ..\.venv\Scripts\python.exe -m pytest -q` | 878 项进度点全部通过（无 F/E）；退出码被沙箱对 pytest 临时目录的批量清理保护污染（`safe-delete` 阈值 50，`garbage-*` 60 个文件），非测试失败 |
| 后端全量 pytest（第 2 次，隔离临时根） | `PYTEST_DEBUG_TEMPROOT=../.local/pytest-temproot pytest -q` | **877 passed, 1 failed**（926.19s）；失败项为既有 `test_document_processing.py::test_worker_restart_expires_stale_job_without_reembedding` 2 秒关闭超时（见 §3 #12，master 同样失败） |
| 该失败用例定向复核 | `pytest tests/integration/test_document_processing.py -q` | `2 failed, 15 passed`（两条 worker 关闭 2 秒超时）；`master`（`d9044d8`）临时工作树单跑 `test_worker_polls_job_and_stops_gracefully` 同样 failed |
| 后端静态检查 | `ruff check app tests alembic`；`mypy app` | 通过；**195 个源文件**通过 |
| 前端单测 | `cd frontend && npx vitest run` | **78 个文件 / 594 项**通过（窗口标签对齐设计后重跑 `QuestionStatsView.test.ts` 13 项通过） |
| 前端类型与构建 | `npm run type-check`；`npm run build` | 通过（仅既有单 chunk 体积提示） |
| Chromium E2E | `npx playwright test --trace off --output=test-results-e2e-20261230b` | **30 passed**（3.3 分钟；含新增 `admin-insight.spec.ts` 与助手 Markdown 用例） |

补充数据点：
- 后端本轮新增用例：`tests/unit/test_question_stats.py` +1（4→5）、`tests/integration/test_question_stats_api.py` +2（7→9，趋势与北京日界/30 天扩展/课程隔离、生成拦截窗口与课程隔离）、`tests/integration/test_review_store.py` +2（14→16，单题直达任一状态与接口参数校验）、`tests/integration/test_assistant_api.py` +1（13→14，直出文本无卡且工具链路仍通）、`tests/unit/test_assistant.py` 断言更新（17 项，提示词 v2 与两条新约束）；全量由 872 增至 878；
- 前端本轮新增/更新：`utils/markdown.test.ts` 10 项、`components/AssistantMarkdown.test.ts` 3 项、`AssistantView.test.ts` 11 项（+2）、`api/questionStats.test.ts` 24 项（含趋势与拦截解析校验、30 天 URL）、`QuestionStatsView.test.ts` 13 项（+4：趋势结论与图表、窗口切换、Top 链接、考点排序）、`AdminHomeView.test.ts` 6 项（+3：三待办与三概览、清零标签、维护卷单路失败）、`stores/review.test.ts` 19 项（+6：直达/停用题/未命中/返回队列/定位下处理反馈/常规加载清定位）、`ReviewView.test.ts` 6 项（+4：直达与返回队列/未命中/revision 深链/非法 ID）、`PresetManagementView.test.ts` 11 项（+2：status 初始筛选与非法值）；全量由 76 文件 553 项增至 78 文件 594 项；
- E2E 新增：`e2e/admin-insight.spec.ts`（三张待办卡文案/链接/概览卡数量 + 1366/375/320 无横向溢出 + 待处理反馈跳复核池 + 维护中预置卷跳待维护筛选）、`e2e/assistant.spec.ts`「AI 学习助手直接文本回复并渲染 Markdown」（真实流式落库 + `.assistant-md h2/h3/strong/ol/code` 且无工具卡）；`e2e/question-stats.spec.ts` 扩展趋势面板、7/30 切换与 Top 10 跳转审核详情并返回队列；全量 30 项通过。

## 6. 交接事项

- 本分支无新迁移，开发库与测试库均无需升级；合并后工作区仅剩用户未跟踪目录（`docs/imports/`、`前端概念稿/`）。
- 需用户在沙箱外执行 `git push origin master`（沙箱内推送会挂起，未代推）。
- `.local/run/processes.json` 已按 `processes.user.json` 恢复；`test-results-e2e-*` 已清理。
