# 体验与性能收口（流式助手、今日计划、学情周报、管理端用量）审查记录

日期：2027-01-01

分支：`codex/ux-streaming-onboarding`（基线 `5997432`，设计 `2a0ebd2`，计划 `c5961d3`）
设计：`docs/superpowers/specs/2027-01-01-ux-streaming-onboarding-design.md`
计划：`docs/superpowers/plans/2027-01-01-ux-streaming-onboarding.md`

## 1. 范围

对应第三轮产品意见的六块改动，用户确认的决策点：A 学情周报不做导出、只做前后期对比；B 新增迁移 `0022_assistant_message_status` 给 `assistant_messages` 加 `status`；C 管理端「用量与运行参数」只读展示、不做可写配置中心；D 今日计划「已开始/已完成」由真实作答推导、不新增计划表；不改桌宠帧动画 / 拖动 / 菜单 / 番茄钟 / 书签逻辑。

- 后端：LLM 流式端口与两个 Provider（OpenAI 兼容 SSE、确定性 6 字分片）；迁移 `0022_assistant_message_status`；助手会话流式化（`stage` / `tool_call` / `confirm_card` / `message_delta` / `done`）、停止落库 `stopped`、中途失败 `interrupted`、最后一条回答 `regenerate`；`GET /api/v1/me/today-plan` 与助手 `plan_learning` 第 1 天对齐；学情报告 `comparison`（本期与上期、掌握度净变化、薄弱点迁入迁出）；`GET /api/v1/admin/usage?days=30|90`。
- 前端：助手阶段提示、`AbortController` 停止、复制回答 / 代码块、重新生成、消息状态提示；`api/todayPlan.ts` + `stores/todayPlan.ts` + `AppShell` 挂载加载 + 首页主导行动后端优先与新手三步引导；学情周报对比卡与标定块移除；`ConceptHint` 五处、入口定位句、空态按钮、练习模式隐藏计时；管理端三视图 `ConfirmDialog` 替换 6 处原生确认；`AdminUsageView`；出题结果折叠 + 吸底操作条；`AppDateInput`；字号与浅灰对比度统一；24+ 路由懒加载与无引用 CSS 清理。
- 文档与配置：`docs/需求规格说明书.md` v2.0、`docs/UI视觉规范.md` 第十三轮口径、`README.md`、`docs/开发交接文档.md` §5.17 / §9.5 / §15 / §16 / §17、SDD 账本。

## 2. 审查方式

逐任务 TDD 提交（Task 1–11 各自先失败用例后实现并提交，Task 12 做全量回归与文档），随后按设计文档逐条核对：流式事件顺序与取消语义、锁与会话并发、重新生成的边界与权限、今日计划口径复用与用户隔离、周报统计过滤（`scored_answer_filter`）、只读配置是否脱离可写路径、前端取消/失败回滚、桌宠避让与响应式约束、E2E 与实际交互一致性。

## 3. 发现与处理

| # | 发现 | 处理 |
|---|---|---|
| 1 | `stream_provider()` 直接用 `getattr(provider, "chat_stream", None)` 让 mypy 无法确定类型，且不支持流式的 Provider 需要明确退化 | `llm_ports.stream_provider()` 用 `cast` 探测并返回 `LlmStreamProvider | None`；服务端仅在存在时按 chunk 消费，否则一次产出后走原路径；`test_llm_stream.py` 覆盖支持/不支持两种 Provider 与分片聚合（8 项） |
| 2 | OpenAI 兼容流式解析中 `dict[str, object]` 属性访问被 mypy 拒绝；SSE 行内有空行、注释、`[DONE]`、分片 `tool_calls` 与末尾 `usage` 多种形态 | 引入 `_ParsedStreamChunk` dataclass 与 `_merge_tool_call` / `_assemble_tool_calls`；逐行解析 `data:`，忽略注释与非 JSON 行，`[DONE]` 结束；`stream_options.include_usage` 走官方字段；非 2xx 复用 `_raise_for_status` 错误映射 |
| 3 | 客户端断开 / 浏览器停止生成时 `AsyncIterator` 无 `aclose()` 类型；在 `finally` 中直接 `await` 落库会阻塞连接收尾甚至被取消 | `_produce_events` 声明为 `AsyncGenerator`；取消时 `producer.aclose()` 后 `_persist_interrupted` 落库 `stopped`；锁释放在 `finally` 用 `asyncio.ensure_future` + `asyncio.shield` + `suppress(CancelledError)` |
| 4 | 重新生成若新增用户消息会重复计轮次、重复扣费展示错误；非最后一条或他人消息必须拒绝 | `regenerate` 校验本人会话内消息且为最后一条助手消息，否则 `409 ASSISTANT_REGENERATE_UNSUPPORTED`；不新增用户消息、不增 `turn_count`；`save_turn` 替换模式复用 `message_id` 与 `seq`、删除旧 `ToolCallRecord`；集成测试覆盖中段消息 409 与其他用户 404 |
| 5 | 旧助手集成测试写死事件顺序 `kinds[0] == "tool_call"`，新增 `stage` 后失败；兜底分支缺草稿事件 | 断言放宽为 `kinds[0] == "stage"` 且 `non_stage[0] == "tool_call"`；拒答/模型不可用/保护/模型错误/无工具兜底统一补 `_draft_event`；`done` 的 `message_status` 仅在非 `complete` 时附加，旧前端用例保持等值 |
| 6 | 新用户今日计划受推荐口径影响并非总是 `generate`：`recommend()` 把掌握度为 0 的未练考点视为薄弱点 | 与既有首页「薄弱点推荐」口径一致，保留后端行为；E2E 改为断言主导行动来自接口返回值（四值白名单 + 按钮文案/理由/跳转路径与 `primary` 一致），不再假设新用户必为 `generate`（记入交接文档 §15 第 42 条） |
| 7 | `today_plan_store` 中 `Exists.join` 用法错误、进行中练习查询返回元组无法取属性 | 改为 `session.scalar(select(AnswerRecord.id).join(...))` 与 `session.scalar(select(ExerciseRecord)...)`；`SubjectRecord` 从 `knowledge_models` 导入；集成测试覆盖进行中练习、到期复习、薄弱点、新生四种分支与 onboarding 勾选 |
| 8 | 学情周报掌握度增量需要「窗口开始前同一批 (考点, 层次) 基线」，普通 ORM 查询会取到窗口内记录；薄弱点迁入/脱离需要窗口内首末对照 | store 用 `DISTINCT ON (knowledge_point_id, bloom_level) ... WHERE created_at < :start_at` 原生 SQL 取基线；`_weak_point_units` 聚合窗口内首条 before 与末条 after；`compute_mastery_delta` 保留 3 位小数；`classify_weak_point_moves` 阈值 0.6、按变化幅度排序取前 5；测试修正 `kp.a` 0.2 > `kp.e` 0.01 的排序预期 |
| 9 | 管理端用量窗口 `days` 若用 `Literal[7,30]` 会因查询参数为字符串直接 422 | 采用 `Annotated[int, Query]` + 接口内 `USAGE_WINDOWS` 校验；本月成本按北京时间自然月起点；成功率=成功/(成功+失败) 使用 `Decimal` 3 位；测试按上月最后一天是否落入 30 天窗口动态断言 |
| 10 | 学生端移除难度标定后 E2E 仍在断言 `.learning-calibration`；管理端导航新增「用量与参数」后 `admin-insight` 断言 6 项失败 | 学情 E2E 改断言 `.learning-weekly`（四种量、两个薄弱点分区、7/30 天切换标题）；管理端 E2E 更新为 7 项并包含「用量与参数」 |
| 11 | 管理端挂起/驳回/废弃/批量/删除预置卷/覆盖未保存等操作改 `ConfirmDialog` 后，`question-review` E2E 仍用 `page.once("dialog")` 且被遮罩拦截点击；`PresetManagement`/`PresetPaperEditor` 测试 `window.confirm` 未被 spy | E2E 改为在 `alertdialog`（「确定停用这道题并送入复核池吗？」）内点确认按钮；组件测试显式 `vi.spyOn(window, "confirm").mockReturnValue(true)` 后断言未被调用；`feedback` E2E 同步改为 `alertdialog` 交互 |
| 12 | 新增 `.result-action-bar` 吸底条后，「开始作答」被桌宠默认落位（视口右下）遮挡，`generation-multitype` / `reference-questions` / `wrong-review-variants` 点击超时；桌宠 `defaultAnchorReady` 只在 6 秒内等待锚点，而生成可能更久 | 沿用桌宠既有避让约定（`/assistant`、`/exercises/:id`）为 `/generate` 增加落位：操作条出现时停在 `actionBar.top - 190 - 8`，锚点等待上限放宽到 120 秒；新增桌宠单测并更新清理选择器；未改桌宠动画/拖动/菜单/番茄钟/书签逻辑 |
| 13 | 辅助字号统一到 ≥12px 后 1366×650 视口学生侧栏 11 项溢出 6px；`home.spec` 同时硬约束 `linkPitch≥36`、`groupGap≥10`、`logoGap≥14` | 保留分组间距 12 与 Logo 间距，改为链接高 35px（`linkPitch=37`）与侧栏上下 padding 14 / 6；复跑 `home.spec` 通过（溢出为 0 且三项间距达标） |
| 14 | `ReadyQuestionList` 折叠用 `v-show`，jsdom 下 `isVisible()` 对 `display:none` 内联样式判定与浏览器不一致 | 测试改断言 `style` 含 / 不含 `display: none`；组件测试新增折叠后隐藏、展开恢复与吸底条常显断言 |
| 15 | `ConceptHint` 挂到归因面板头部后，`AttributionPanel.test.ts` 的 `wrapper.get("button")` 命中「知道了」按钮导致失败 | 测试改为用 `.attribution-panel__head button` 精确定位处理按钮；「知道了」按钮保留在 DOM 前部不影响真实交互 |
| 16 | 路由懒加载替换后主包 809.73kB → 199.02kB；清理 CSS 的脚本初版 `out.append` 会重复输出片段 | 脚本改为只输出缩进前缀后干跑比对（588273 → 558348 字节，约 29KB），保留 `-` 前缀与 `--${` 动态拼接类名不删；补充 `router/index.test.ts` 懒加载用例与 vue-tsc 校验 `UNREPLACED` 残留（实际替换全部命中） |
| 17 | 单进程全量 E2E（34 项）在 WorkBuddy 沙箱里两度触发 `SAFE_DELETE_BULK_CONFIRM_REQUIRED`（Playwright 在最后一项清理 `.playwright-artifacts-*` 临时文件时单进程删除计数达到 50）；另一次全量 `user-settings` 在 375/320 视口循环出现 `.settings-card` 10 秒为 0，单跑与后续全量均通过 | 确认沙箱删除保护是环境限制（每次全量均在不同用例的 teardown 或该长用例超时上抖动，业务断言本身均可在单跑/分段跑中通过）；改为分段两次运行（18 项 + 16 项）均在 2 分钟内全绿；`user-settings` 与 `wrong-review` 单跑亦通过；交接文档 §15 第 39/48 条补充该现象与分段运行方式 |

## 4. 有意保留或后续可再看的小事

- 取消（停止生成）后由后台任务 `_persist_interrupted` 落库 `stopped`；若进程恰在取消瞬间被强杀，该条可能保持未落库（前端已先展示本地草稿并标记已停止，重新进入会话时以库为准）。属可接受的最终一致性，后续如需可在 Worker 增加清理。
- `regenerate` 以「当前会话最后一条用户消息」为输入重新跑模型；若该轮原本是写工具轮（确认卡），重新生成会重新生成确认卡而不是执行写操作，不会重复扣费或重复建任务。
- 今日计划的新用户主导行动沿用推荐口径：库里存在启用考点且推荐非空时，新用户会先看到「生成薄弱点练习」而非「开始自主练习」。若后续希望新用户先自主练习，可在 `today_plan_store._weak_point` 增加「存在正式作答记录才取薄弱点」的门槛。
- `todayPlan` 在 `AppShell` 学生挂载时加载一次（每次整页刷新 1 个请求），为首页任务卡与桌宠挂牌共用；学习助手页也会携带该请求，后续如需可只在非 `/assistant` 路由触发。
- 前端「重新生成」在会话刷新失败时用 `stream.cards` 回填 `tool_calls` 作为本地兜底展示，仅发生于接口短暂不可用的降级路径；正常路径均以服务端会话详情为准。
- 管理端用量页的「近 30/90 天」只影响窗口统计，本月成本固定按北京时间自然月计算；只读配置 13 项来自 `Settings` 当前进程值，修改仍需走服务端环境变量与重启。
- 未包含：题内提示流式、周报导出、可写配置中心、计划表（用户决策 A/B/C/D 明确不做）、教师端与 Docker 部署。

## 5. 验证数据（2027-01-01）

| 检查 | 结果 |
|---|---|
| 后端单元 `test_llm_stream.py` / `test_today_plan.py` / `test_usage.py` / `test_learning_report.py` | 8 / 4 / 3 / 6 passed |
| 后端集成 `test_assistant_api.py` / `test_assistant_message_status_migration.py` | 20 / 1 passed |
| 后端集成 `test_today_plan_api.py` / `test_admin_usage_api.py` / `test_learning_report_api.py` | 4 / 3 / 16 passed |
| 后端全量 `pytest -q`（`PYTEST_DEBUG_TEMPROOT=.local/pytest-temproot-0101b`） | **913 passed in 896.13s（14 分 56 秒）** |
| `ruff check app tests alembic` / `mypy app` | All checks passed / Success: no issues found in 207 source files |
| 前端全量 Vitest | **89 个文件 / 740 项 passed** |
| `npm run type-check` / `npm run build` | 通过 / 构建成功（入口 `index-DX0P_4Vq.js` 199.02 kB，gzip 74.78 kB；视图分包最大 `LoginView` 50.72 kB、`AssistantView` 47.87 kB、`ReviewView` 44.05 kB） |
| Chromium E2E（`--trace off` + 新输出目录） | 34 项分段运行 **18 passed（1.8m）+ 16 passed（2.0m）**；单进程全量 34 项三次运行均在最后一项清理 `.playwright-artifacts-*` 时触发沙箱 `safe-delete` 单进程 50 文件阈值（`count:50`，环境限制，非断言失败；其中一次为 `user-settings` 在 375/320 视口 `.settings-card` 10 秒未出，单跑与其余全量均通过） |
| 定向 E2E 复核 | `wrong-review.spec.ts` 1 passed（38.8s）；`user-settings.spec.ts` 2 passed（45.5s）；`admin-usage` / `onboarding-today-plan` / `assistant`（5 项含复制与重新生成）7 passed；`home.spec.ts` 1 passed |
