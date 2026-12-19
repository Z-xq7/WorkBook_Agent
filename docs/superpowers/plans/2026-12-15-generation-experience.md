# 生成体验纵切实施计划

> **给自动化执行者：** 必须使用 `superpowers:subagent-driven-development` 或 `superpowers:executing-plans` 按任务实施。步骤使用复选框（`- [ ]`）跟踪。

**目标：** 交付“选择条件 → 创建任务 → 实时进度 → 首题就绪 → 查看题目”的完整可用路径，同时保证答案不提前泄露、断线可恢复且不留下长事务。

**架构：** 后端从现有任务与练习表构造只读快照，每秒短会话采样后以 SSE 推送四类幂等事件；前端用带 Bearer 的 `fetch` 流解析事件，失败后重连并降级轮询。新增只读练习详情与 `/generate` 页面，不增加事件表或作答功能。

**技术栈：** Python 3.11、FastAPI、SQLAlchemy Async、PostgreSQL、Vue 3、Pinia、TypeScript、Vitest、Playwright。

**设计：** `docs/superpowers/specs/2026-12-15-generation-experience-design.md`

## 全局约束

- Native 本机开发，不使用 Docker；测试只使用 `workbook_agent_test`。
- 代码注释、文档、提交说明和用户文案使用汉字；代码标识符与稳定错误码使用英文。
- 真实密钥只在被忽略的 `.local/env.local`，不得进入代码、测试、日志、URL 或提交。
- 页面遵循 `prototype/` 与 `docs/UI视觉规范.md`，主色固定 `#4f46e5`，不引入新组件库。
- SSE 仅任务所有者可读，其他用户统一返回 `404 GENERATION_TASK_NOT_FOUND`。
- SSE 流等待期间不得持有数据库事务、连接或行锁；每次采样和鉴权各自使用短会话。
- 学生响应不得包含答案、解析、错因提示、质量分、来源模型、向量或 Prompt。
- 事件是幂等快照；题目按 `question_id` 去重，终态与最新阶段覆盖旧值，最终以任务查询接口校准。
- 不新增数据库迁移，不改变生成任务状态机、模型调用或质量闸门。
- 每项测试先失败再实现；每个任务完成后运行定向测试、Ruff/mypy 或前端类型检查，再单独提交。

## 审查重点

1. **断线重连与重复快照**：同一连接只发新增题，新连接可重放已有题；客户端重连不能重复显示、漏掉终态或把旧阶段覆盖新阶段。
2. **越权与答案泄露**：他人任务/练习均表现为不存在；哪怕快照和数据库含答案，学生接口和页面也不得输出。
3. **流分块与代理心跳**：UTF-8 字符、`\r\n`、多行 `data:`、注释心跳和任意网络分块都不能丢失或拼坏事件。
4. **刷新、并发重试与取消**：`?task=` 可恢复权威状态；重复点击只创建一个任务；取消、失败、部分成功和过期任务不会卡在加载态。
5. **长连接数据库资源**：空流、终态立即关闭、客户端断开和数据库短暂失败都不能遗留未关闭会话、定时器或连接。

---

### Task 1：生成事件模型与幂等游标

**文件：**
- 新建：`backend/app/application/generation_stream.py`
- 新建：`backend/tests/unit/test_generation_stream.py`

**接口：**
- 使用：`GenerationTaskView`、`TaskStatus`
- 产出：`GenerationStreamSnapshot`、`GenerationStreamEvent`、`snapshot_task(task: GenerationTaskView) -> GenerationStreamSnapshot`、`GenerationEventCursor.advance(snapshot: GenerationStreamSnapshot, emitted_at: datetime) -> tuple[GenerationStreamEvent, ...]`、`format_sse(event: GenerationStreamEvent) -> str`

- [ ] **步骤 1：写失败单测**
  - `test_snapshot_task_reads_progress_result_and_safe_usage`
  - `test_cursor_emits_stage_first_question_and_normal_ready_in_order`
  - `test_cursor_only_emits_incremental_stage_and_questions_for_duplicate_snapshots`
  - `test_cursor_emits_partial_failed_and_cancelled_terminal_once`
  - `test_format_sse_is_single_json_line_with_event_name_and_double_newline`

  断言首题到达时顺序为 `stage_changed`、`first_question_ready`、`question_ready`；第二题只发 `question_ready`；终态先补剩余题再发一次 `task_finished`。无效阶段回退 `retrieving`，无效计数回退 `0`。

- [ ] **步骤 2：运行红灯**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/unit/test_generation_stream.py -q`  
  预期：导入失败或名称未定义。

- [ ] **步骤 3：实现纯事件模型**

  `GenerationStreamSnapshot` 使用冻结数据类，包含 `task_id`、`exercise_id`、`status`、`stage`、`target`、`succeeded`、`failed`、`question_ids: tuple[UUID, ...]`、安全错误字段与 Token/费用汇总。游标只保存已发阶段、已发题目 ID 集合与是否已发终态；不访问数据库，不保存原始任务字典。

- [ ] **步骤 4：运行绿灯**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/unit/test_generation_stream.py -q`  
  预期：全部通过。

- [ ] **步骤 5：提交**

  `git add backend/app/application/generation_stream.py backend/tests/unit/test_generation_stream.py`  
  `git commit -m "feat: model idempotent generation stream events"`

---

### Task 2：所有者鉴权的数据库驱动 SSE

**文件：**
- 修改：`backend/app/interfaces/http/dependencies.py`
- 修改：`backend/app/interfaces/http/generation.py`
- 修改：`backend/app/interfaces/http/app.py`
- 修改：`backend/tests/integration/test_generation_api.py`

**接口：**
- 使用：Task 1 的 `snapshot_task`、`GenerationEventCursor`、`format_sse`
- 产出：`get_stream_current_user(request, authorization) -> User`；`generation_event_stream(load_snapshot, *, poll_interval, heartbeat_interval, clock) -> AsyncIterator[str]`；`GET /api/v1/generation-tasks/{task_id}/stream`

- [ ] **步骤 1：追加失败集成测试**
  - `test_stream_requires_owner_and_terminal_task_replays_and_closes`
  - `test_stream_response_disables_buffering_and_keeps_sse_cache_policy`
  - `test_stream_database_failure_after_start_ends_without_leaking_trace`

  在现有 `generation_api` 夹具中创建并取消任务，读取 SSE 至结束，断言事件名、JSON 字段、`404` 所有权与终止。用替换 `app.state.session_factory` 的可控短会话工厂断言每次采样后上下文退出，且流 `yield` 期间没有活跃会话。

- [ ] **步骤 2：运行红灯**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/integration/test_generation_api.py -q`  
  预期：流端点返回 `404` 或新测试失败。

- [ ] **步骤 3：实现鉴权、采样和响应**

  `get_stream_current_user` 在返回用户前关闭自己的会话，复用现有 Bearer 错误映射。流工厂每次用 `async with sessions()` 查询 `get_task_for_user` 并立即返回快照；首轮立即采样，无事件时每秒采样一次，每 15 秒发送 `: keep-alive`。终态发出后返回。

  `StreamingResponse` 显式设置设计第 5.1 节的三个头。安全头中间件只在响应未设置 `Cache-Control` 时补 `no-store`，不覆盖 SSE 策略。流内异常只记录异常类型，不发堆栈、密钥或模型内容。

- [ ] **步骤 4：运行定向验证**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/unit/test_generation_stream.py tests/integration/test_generation_api.py -q`  
  再运行：`..\.venv\Scripts\ruff.exe check app tests/integration/test_generation_api.py` 与 `..\.venv\Scripts\mypy.exe app`  
  预期：全部通过。

- [ ] **步骤 5：提交**

  提交上述四个文件，信息为 `feat: stream generation progress from durable state`。

---

### Task 3：所有者鉴权的只读练习详情

**文件：**
- 新建：`backend/app/application/exercise_ports.py`
- 新建：`backend/app/infrastructure/exercise_store.py`
- 新建：`backend/app/interfaces/http/exercise_schemas.py`
- 新建：`backend/app/interfaces/http/exercises.py`
- 修改：`backend/app/interfaces/http/dependencies.py`
- 修改：`backend/app/interfaces/http/app.py`
- 修改：`backend/app/interfaces/http/errors.py`
- 修改：`backend/tests/integration/test_generation_api.py`

**接口：**
- 产出：`ExerciseQuestionView`、`ExerciseItemView`、`ExerciseDetailView`、`ExerciseNotFound`、`ExerciseQueryStore.get_for_user(exercise_id: UUID, user_id: UUID) -> ExerciseDetailView`、`GET /api/v1/exercises/{exercise_id}`
- 使用：`ExerciseRecord`、`ExerciseItemRecord`、`SubjectRecord`

- [ ] **步骤 1：写失败接口测试**
  - `test_exercise_detail_returns_only_owner_visible_question_fields`
  - `test_exercise_detail_hides_answer_analysis_quality_and_model_fields`
  - `test_exercise_detail_returns_404_for_other_user_and_missing_id`

  在夹具中为本人练习写入两道含完整答案快照的条目，断言按 `seq` 返回题干、选项、难度、层次、考点码与免责声明；响应键集合中不存在 `answer`、`analysis`、`error_cause_hint`、`quality_score`、`source_model`、`embedding`。

- [ ] **步骤 2：运行红灯**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/integration/test_generation_api.py -q`  
  预期：练习接口为 `404`，新断言失败。

- [ ] **步骤 3：实现仓储、用例与路由**

  仓储一次读取练习和课程，再按 `seq` 读取条目；映射器用明确白名单从不可变快照构造视图，无法识别的题型或字段视为数据错误，绝不回退返回整个字典。缺失或非本人练习统一抛 `ExerciseNotFound`，HTTP 端映射 `404 EXERCISE_NOT_FOUND`。

  `ExerciseDetailResponse` 与设计第 5.2 节字段完全一致；路由用现有请求级会话依赖，不加入写接口与提交逻辑。

- [ ] **步骤 4：运行定向验证**

  运行：`..\.venv\Scripts\python.exe -m pytest tests/integration/test_generation_api.py -q`  
  再运行 Ruff 与 mypy，预期全部通过。

- [ ] **步骤 5：提交**

  提交新增文件及路由、错误映射修改，信息为 `feat: expose owner-only exercise preview`。

---

### Task 4：前端 SSE 解析与鉴权流传输

**文件：**
- 新建：`frontend/src/api/sse.ts`
- 新建：`frontend/src/api/sse.test.ts`
- 修改：`frontend/src/api/http.ts`
- 修改：`frontend/src/api/http.test.ts`

**接口：**
- 产出：`SseEvent { event: string; data: string; id: string | null }`、`SseParser.push(chunk: string): SseEvent[]`、`SseParser.finish(): SseEvent[]`、`consumeSse(body: ReadableStream<Uint8Array>, onEvent): Promise<void>`
- 产出：`HttpClient.openStream(path: string, options?: { signal?: AbortSignal }): Promise<Response>`
- 使用：现有 `AuthBridge` 的令牌读取与刷新

- [ ] **步骤 1：写失败单测**
  - 解析器：`test_parses_events_split_across_arbitrary_chunks`
  - 解析器：`test_preserves_multiline_data_crlf_comments_and_utf8`
  - 解析器：`test_flushes_last_event_without_trailing_blank_line`
  - 客户端：`test_open_stream_sends_bearer_and_refreshes_once_on_401`
  - 客户端：`test_open_stream_propagates_abort_and_safe_api_error`

- [ ] **步骤 2：运行红灯**

  运行：`npm test -- --run src/api/sse.test.ts src/api/http.test.ts`  
  预期：新文件或方法缺失。

- [ ] **步骤 3：实现解析与流请求**

  解析器按规范合并多行 `data:`，忽略 `:` 心跳与未知字段，支持 `\n`、`\r\n` 与跨块残留。字节层使用流式 `TextDecoder(..., { stream: true })`；结束时 flush 解码器。

  `openStream` 复用 `request` 的头部构造、刷新一次逻辑与 `apiError` 映射，但成功后返回仍可读取的 `Response`，不得调用 `json()`。Abort 信号传给底层 `fetch`，流期间不打印令牌。

- [ ] **步骤 4：运行定向验证**

  运行：`npm test -- --run src/api/sse.test.ts src/api/http.test.ts` 与 `npm run type-check`  
  预期：全部通过。

- [ ] **步骤 5：提交**

  提交两个源文件和两个测试文件，信息为 `feat: add authenticated sse stream transport`。

---

### Task 5：生成 API、重连与轮询控制

**文件：**
- 新建：`frontend/src/api/generation.ts`
- 新建：`frontend/src/api/generationStream.ts`
- 新建：`frontend/src/api/generationStream.test.ts`

**接口：**
- 产出：`GenerationTaskStatus`、`GenerationTask`、`GenerationEvent` 联合类型、`createGenerationTask(payload, idempotencyKey)`、`getGenerationTask(id)`、`cancelGenerationTask(id)`、`getExercise(id)`
- 产出：`runGenerationStream({ taskId, onEvent, onModeChange, signal, wait, openStream }): Promise<"finished" | "aborted">`
- 使用：Task 4 的 `consumeSse` 与 `apiClient.openStream`

- [ ] **步骤 1：写失败单测**
  - `test_parses_all_four_generation_events_and_ignores_unknown_payload`
  - `test_reconnects_five_times_then_falls_back_to_polling`
  - `test_terminal_event_triggers_authoritative_get_once`
  - `test_duplicate_question_events_are_suppressed`
  - `test_abort_stops_retry_sleeps_polling_and_active_stream`

  使用可控 `ReadableStream`、内存 `wait` 与假 `openStream`；断言重试间隔精确为 `1,2,4,8,8` 秒，降级轮询为 `2` 秒，终态先返回结果再发最终校准请求。

- [ ] **步骤 2：运行红灯**

  运行：`npm test -- --run src/api/generationStream.test.ts`  
  预期：模块不存在。

- [ ] **步骤 3：实现 API 与控制循环**

  API 函数沿用 `apiClient.request`；`ApiError` 增加 `details: Record<string, unknown> | null`，不丢稳定错误详情。事件解码对每种事件校验最小字段，未知名称或无效 JSON 只触发校准，不抛到页面。

  控制器维护 `seenQuestionIds`、最新阶段、是否终态和模式 `stream | polling | reconnecting`。每次连接前先校准；正常收到业务事件时重置无事件计数。终态后读取一次任务并返回，轮询与重连期间均响应 Abort。

- [ ] **步骤 4：运行定向验证**

  运行：`npm test -- --run src/api/generationStream.test.ts src/api/http.test.ts` 与 `npm run type-check`  
  预期：全部通过。

- [ ] **步骤 5：提交**

  提交新增文件和 `http.ts` 详情解析修改，信息为 `feat: run resilient generation progress client`。

---

### Task 6：生成状态仓库与恢复语义

**文件：**
- 新建：`frontend/src/stores/generation.ts`
- 新建：`frontend/src/stores/generation.test.ts`
- 修改：`frontend/src/api/knowledge.ts`（仅在需要导出公开树类型时做类型别名，不复制接口）

**接口：**
- 使用：Task 5 的生成 API、流控制器；`listTree(false)`
- 产出：`useGenerationStore()`，状态含 `tree`、`task`、`exercise`、`streamMode`、`loading`、`creating`、`cancelling`、`error`；动作含 `loadKnowledge()`、`createTask(input)`、`attachTask(taskId)`、`cancelCurrent()`、`stop()`、`clearCurrent()`

**幂等输入类型：** `subjectId`、`knowledgePointIds`、`singleChoiceCount`、`difficulty: "auto" | Difficulty`、`bloomLevels`。

- [ ] **步骤 1：写失败仓库测试**
  - `test_load_knowledge_uses_public_tree_and_selects_first_active_subject`
  - `test_create_task_writes_query_target_and_loads_exercise_after_first_question_event`
  - `test_create_retry_reuses_idempotency_key_until_success_or_form_change`
  - `test_same_scope_conflict_exposes_existing_task_id_from_error_details`
  - `test_attach_terminal_task_calibrates_and_loads_ready_items`
  - `test_cancel_and_stop_abort_stream_and_timers`

- [ ] **步骤 2：运行红灯**

  运行：`npm test -- --run src/stores/generation.test.ts`  
  预期：仓库不存在。

- [ ] **步骤 3：实现状态与动作**

  仓库只依赖 API 和流控制器。创建动作生成随机幂等键并保留到成功或显式 `resetIdempotency()`；调用 `router.replace` 不放在仓库内，返回 `task_id` 由视图更新查询参数。事件到达时更新 `succeeded/target/failed/stage`；首次题与新增题后按任务 ID 重新读取练习详情，确保不信任事件里的额外字段。终态清空 `streamMode`，出错保留已有题目。

- [ ] **步骤 4：运行定向验证**

  运行：`npm test -- --run src/stores/generation.test.ts src/api/generationStream.test.ts` 与 `npm run type-check`  
  预期：全部通过。

- [ ] **步骤 5：提交**

  提交仓库和测试，信息为 `feat: coordinate generation state and recovery`。

---

### Task 7：出题页面、导航与视觉实现

**文件：**
- 新建：`frontend/src/components/generation/GenerationForm.vue`
- 新建：`frontend/src/components/generation/GenerationProgress.vue`
- 新建：`frontend/src/components/generation/ReadyQuestionList.vue`
- 新建：`frontend/src/components/generation/GenerationForm.test.ts`
- 新建：`frontend/src/components/generation/GenerationProgress.test.ts`
- 新建：`frontend/src/views/GenerationView.vue`
- 修改：`frontend/src/router/index.ts`、`frontend/src/router/index.test.ts`
- 修改：`frontend/src/components/AppShell.vue`
- 修改：`frontend/src/views/StudentHomeView.vue`
- 修改：`frontend/src/styles/base.css`

**接口：**
- 使用：Task 6 的 `useGenerationStore`；`listTree(false)` 的课程、章节、考点、难度和四层认知类型
- 产出：路由 `/generate`，登录后学生与管理员均可访问

- [ ] **步骤 1：写失败组件与路由测试**
  - 表单：`test_requires_subject_points_and_count_before_submit`
  - 表单：`test_offers_only_bloom_levels_allowed_by_selected_points`
  - 表单：`test_preserves_idempotency_for_unknown_result_and_emits_scope_choice`
  - 进度：`test_shows_queue_stage_partial_failure_and_first_question_ready`
  - 进度：`test_cancel_requires_confirmation_and_disable_during_request`
  - 题目：`test_displays_only_stem_options_metadata_and_ai_disclaimer`
  - 路由：`/generate` 对登录学生和管理员可进入，未登录回登录页。

- [ ] **步骤 2：运行红灯**

  运行：`npm test -- --run src/components/generation src/views src/router/index.test.ts`  
  预期：组件与路由不存在。

- [ ] **步骤 3：实现页面和交互**

  `GenerationView` 负责读取 `?task=`、更新 URL、挂载/卸载流与控制滚动，不把业务网络逻辑写进模板。表单按设计第 6.2 节实现课程、章节分组考点、题量、难度、可选认知层次；`409` 优先显示已有任务入口。进度卡展示排队、四阶段、成功/目标、失败数、取消确认和 AI 免责声明；题目卡只渲染类型定义中的展示字段。

  顶栏新增“智能出题”；学生首页删除占位阶段文字，提供明确入口和“选择考点、逐题校验、即时查看”三步说明。CSS 沿用现有 token 与按钮/卡片体系，实现两栏到单栏、44px 触控目标、焦点样式、减少动画和 320px 无溢出。

- [ ] **步骤 4：运行定向检查**

  运行：`npm test -- --run src/components/generation src/views src/router/index.test.ts`  
  再运行 `npm run type-check`、`npm run build`，预期全部通过。

- [ ] **步骤 5：提交**

  提交上述组件、视图、路由、导航、样式和测试，信息为 `feat: add generation workspace`。

---

### Task 8：无真实模型账单的浏览器验证

**文件：**
- 修改：`scripts/start-local.ps1`
- 修改：`frontend/playwright.config.ts`
- 新建：`frontend/e2e/generation.spec.ts`

**接口：**
- 产出：`start-local.ps1 -UseFakeLlm`，在读取 `.local/env.local` 后强制 `LLM_PROVIDER=deterministic_fake`
- 使用：本地 API、确定性假 LLM 的 Worker、Task 5 流与 Task 7 页面

- [ ] **步骤 1：先让 Playwright 配置请求尚不存在的假模型开关**

  在 `playwright.config.ts` 的启动命令加入 `-UseFakeLlm`，并建立只含启动准备断言的空 E2E 场景。此步骤不得启动默认真实 LLM 路径。

- [ ] **步骤 2：运行红灯**

  运行：`npm run e2e -- --project=chromium --grep "generation"`  
  预期：`start-local.ps1` 因未知参数 `-UseFakeLlm` 立即失败，尚未启动后端、Worker 或真实模型请求。

- [ ] **步骤 3：实现安全假模型开关与浏览器场景**

  在读取 `.local/env.local` 之后，脚本遇到 `-UseFakeLlm` 才把进程环境设为 `deterministic_fake`；未传开关时不改变原值。E2E 测试先以管理员 API 创建唯一课程、章节和考点，再以学生登录 `/generate`，选择考点、题量 1、创建任务，等待首题与终态，断言看到题干和四个选项、没有答案与解析，刷新带 `?task=` 的地址后仍看到同一题。另一个断言覆盖取消任务和空题目状态。

- [ ] **步骤 4：运行浏览器验证**

  运行：`npm run e2e -- --project=chromium`  
  预期：原 3 项与新增场景全部通过，且 worker 日志不出现真实 LLM 域名请求。

- [ ] **步骤 5：提交**

  提交脚本、配置和 E2E，信息为 `test: cover generation journey without paid model`。

---

### Task 9：文档、整模块审查与合并

**文件：**
- 修改：`README.md`
- 新建：`docs/reviews/2026-12-15-generation-experience-review.md`

**接口：**
- 使用：前八项全部产生物

- [ ] **步骤 1：更新 README**

  记录 `/generate` 使用方式、SSE 端点及事件、断线与轮询行为、只读练习接口不返回答案、取消语义、`-UseFakeLlm` 的测试边界和本阶段不包含作答。

- [ ] **步骤 2：执行完整验证矩阵**

  后端依次运行 `pytest -q`、`ruff check .`、`mypy app`；前端运行单测、类型检查、生产构建与 Chromium E2E。记录真实数量与耗时，不以局部通过代替全量。

- [ ] **步骤 3：整模块自审**

  逐项核对本计划五个审查重点与设计所有不变量；检查浏览器 1366px/375px 截图、加载与错误文案、键盘焦点、数据库会话生命周期、日志与 Git 跟踪文件密钥扫描。发现 Critical/Important 必须新增失败测试后修复，重新跑全量并更新报告。

- [ ] **步骤 4：写中文审查报告并提交**

  报告包含结论、五类风险核对、发现与修复、验证数据、作者自审限制和已知范围。提交 README 与报告，信息为 `docs: record generation experience review`。

- [ ] **步骤 5：推送并合并**

  推送分支，切到 `master` 后 `git merge --ff-only`，推送 `origin/master`；确认本地与远端指向同一提交、工作区干净、所有本地服务停止。

---

## 自审记录

- 设计覆盖：SSE、短会话、鉴权、重连/轮询、只读练习白名单、首页/导航、响应式、测试、安全与合并均有对应任务。
- 类型一致性：后端快照到游标到 SSE，再到前端事件联合类型与仓库动作逐级复用；练习响应字段与页面展示字段一致。
- 风险覆盖：五个审查重点均在单测、接口测试或浏览器测试中有明确断言。
- 范围控制：不增加迁移、事件表、作答、审核、推荐或新依赖；所有实现都用现有框架与测试设施完成。
