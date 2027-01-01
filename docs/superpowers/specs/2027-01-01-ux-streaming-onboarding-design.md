# 助手真流式、新手引导与体验统一设计（2027-01-01）

基线：`master@5997432`（已含桌宠 v2、学习联动与番茄钟；本轮不修改 `PagePagePet.vue` 的帧动画、拖动、菜单、番茄钟与书签收集册，仅通过 `stores/pagePet.ts` 的 `setTodayStats` 写入真实今日数据）。

用户决策：
- **A（学情周报）**：不做导出，只做本周与上周对比、掌握度变化、薄弱点迁移。
- **B（助手中断落库）**：新增迁移 `0022_assistant_message_status`，`assistant_messages` 增加 `status`（`complete` / `stopped` / `interrupted`），刷新后仍显示「已停止生成」。
- **C（系统配置页）**：本轮只读展示运行参数与用量，不做可写配置中心。
- **D（今日计划状态）**：由真实作答记录推导（未开始 / 进行中 / 已完成），不新增计划表。

## 1. AI 学习助手真流式

### 1.1 模型端口

`application/llm_ports.py` 新增：

```python
@dataclass(frozen=True, slots=True)
class LlmStreamChunk:
    delta: str = ""
    result: LlmResult | None = None   # 终止块：含完整文本、usage、tool_calls、model、request_id

class LlmStreamProvider(Protocol):
    def chat_stream(self, *, feature, messages, temperature, response_format,
                    timeout_seconds, tools=None, tool_choice=None, max_tokens=None) -> AsyncIterator[LlmStreamChunk]: ...
```

`LlmProvider` 既有 `chat` 协议不变，调用方用 `getattr(provider, "chat_stream", None)` 判断是否支持流式；不支持时退回 `chat` 并把整段文本作为单个 `message_delta` 发出（既有测试假实现不受影响）。

- `OpenAICompatibleLlmProvider.chat_stream`：`stream: true`（官方模型附加 `stream_options.include_usage`），逐行解析 `data:`；累积 `choices[0].delta.content` 原样产出 `delta` 块，累积 `delta.tool_calls`（按 `index` 合并 `id` / `function.name` / `function.arguments` 片段），终止时产出 `LlmStreamChunk(result=LlmResult(...))`。状态码映射、响应体上限、超时/网络错误映射与 `chat` 完全一致。
- `DeterministicLlmProvider.chat_stream`：复用 `chat` 的计算结果，把文本按**固定长度分片**（首片与后续片各 6 字，含多字节字符按字符切分）逐个 `yield`，最后产出终止块。保证 E2E 与集成测试可稳定观察到多个 `message_delta` 且最终内容等于 `chat` 的文本。

### 1.2 服务端流式编排

`AssistantService.send_message` 改为协程：先完成**可失败的前置校验**（会话存在、顾问锁获取、附件校验、上下文加载），再返回一个异步事件迭代器；HTTP 层把迭代器直接包装为 `StreamingResponse`（SSE 帧格式不变）。因此 404 / 409 / 422 等错误仍以正常 HTTP 状态返回。

事件协议（`event:` 名称）：

| 事件 | 数据 | 时机 |
|---|---|---|
| `stage` | `{stage, label}` | `understanding` 正在理解问题；`querying` 正在查询学习数据；`generating` 正在准备操作（需确认）；`composing` 正在整理回答 |
| `tool_call` / `confirm_card` | 同既有结构 | 工具执行完成或生成确认卡片后**立即**推送（不再等整轮结束） |
| `message_delta` | `{conversation_id, message_id, delta}` | 最终文本回答的真实逐段增量；`message_id` 在流开始前预生成 UUID |
| `done` | 既有字段 + `message_status` | 保存后发出 |

关键规则：
- 工具调用轮保持非流式（`chat`），先推 `stage(understanding)` → 工具执行前 `stage(querying)`/`stage(generating)` → 工具结果事件；决定进入最终文本回答时再推 `stage(composing)` 并以 `chat_stream` 流式输出。
- 拒答、模型不可用、保护阈值触发、参数非法、未知工具等兜底分支逐字复用既有文案与草稿；文本以真实 `message_delta` 推送（兜底文案同样分段）。
- 文本累计截断上限 4000 字（与既有 `assistant_content = text[:4000]` 一致），超过后不再推增量。
- 用量结算与月度保护：每次模型调用的 usage 在调用结束时记账，流式调用以终止块 `result.usage` 记账；`usage is None` 时按字符数估算（`estimated=true`）。
- 中断（客户端停止 / 断开）：生成器在 `except (asyncio.CancelledError, GeneratorExit)` 中把已生成文本（非空）落库为 `status='stopped'`、`message_status='stopped'`，并以后台任务完成落库与解锁，避免阻塞取消传播；模型异常但已产出部分文本时同样保留已生成部分、`status='interrupted'`，并以 `stage` 之外的最后增量 + `done` 说明降级。若尚未产生任何文本则按既有失败兜底保存。
- 保存：`TurnSaved` 增加 `status`；`AssistantRepository.save_turn` 新增可选 `user_message_id`、`assistant_message_id`（默认仍生成 UUID）与 `message_status`（默认 `complete`）；`get_conversation` 的消息载荷增加 `status` 字段（`complete`/`stopped`/`interrupted`）。

### 1.3 重新生成

`POST /api/v1/assistant/conversations/{conversation_id}/messages/{message_id}/regenerate`：对**最后一条助手消息**重新回答（`message_id` 非最后一条助手消息返回 409 `ASSISTANT_REGENERATE_UNSUPPORTED`，会话不存在 404）。行为：
- 读取上下文时排除目标助手消息（使用其之前的全部消息，最后一条应为用户消息）。
- 不新增用户消息、不增加 `turn_count`；删除原助手消息及其工具调用记录，以相同 `seq` 写入新助手消息与新工具调用；用量 token / cost 照常累加。
- 返回与发送消息相同的 SSE 事件流（含 `stage` / `message_delta` / `done`）。

### 1.4 前端助手页

- 阶段提示：`pending.stageLabel` 随 `stage` 事件变化；无正文且无阶段时显示「正在思考…」，有阶段时显示阶段文案（如「正在查询学习数据…」）。
- 停止生成：`AbortController` 绑定到当前请求，发送按钮在生成中变为「停止生成」；中止后保留页面已显示的部分文本，重新拉取会话，若服务端已落库 `stopped` 则显示「已停止生成，内容已保留」。
- 复制回答：每条助手消息（含流式完成后）带「复制」按钮，复制纯文本/Markdown 原文，成功后按钮短暂显示「已复制」。
- 复制代码块：`AssistantMarkdown` 的代码块右上角提供「复制代码」按钮。
- 重新生成：最后一条助手消息带「重新生成」按钮（流式进行中或会话已结束禁用），调用再生端点并以流式事件替换该消息；失败保留原消息。
- 流中断（无 `done`）：保留已显示部分，提示「回答中断，已保留已生成内容」。

## 2. 今日计划统一：`GET /api/v1/me/today-plan`

新增领域模块 `app/domain/today_plan.py`（纯函数）：
- `decide_primary(ongoing, due_review_count, weak_point)`：优先级 **进行中练习 → 今日到期复习 → 薄弱点推荐 → 智能出题**；返回 `action / label / reason / path / exercise_id / kp_code / kp_name`。
- `build_today_plan(...)`：组装响应视图（见下），并派生 `status`（`not_started` / `in_progress` / `completed`）。

响应（`GET /api/v1/me/today-plan`，需登录）：
```
{
  "date": "YYYY-MM-DD",                       // 北京时间自然日
  "primary": {"action","label","reason","path","exercise_id","kp_code","kp_name"},
  "today_answered": 0, "daily_goal": 20, "goal_reached": false,
  "streak_days": 0, "due_review_count": 0,
  "ongoing": {"exercise_id","title","subject_name","source_label","total","answered","remaining"} | null,
  "weak_point": {"kp_code","kp_name","path_label"} | null,
  "status": "not_started" | "in_progress" | "completed",
  "onboarding": {
    "completed": bool,
    "steps": [
      {"key": "generate", "title": "生成第一套练习", "done": bool, "path": "/generate"},
      {"key": "practice", "title": "练习模式逐题作答并看错题解析", "done": bool, "path": "/history"},
      {"key": "review", "title": "完成一次今日错题复习", "done": bool, "path": "/wrong?tab=today"}
    ]
  }
}
```
口径：
- `today_answered：`复用学情报告 `today_answered`（已判分作答，北京时间今天）；`streak_days` 复用 `compute_streak`；`daily_goal` 读用户偏好 `daily_goal`（默认与学情一致）。
- `due_review_count`：`review_plans.status='pending' AND due_date <= 今天（北京）` 且错题 `status='active'` 的条数。
- `ongoing`：该用户最新一条 `status='ongoing'` 的练习（`exercises` + 课程名 + 已记录作答数），`remaining = max(0, total_count - answered)`。
- `weak_point`：复用助手 `plan_learning` 的推荐/薄弱点数据源（推荐优先，其次掌握度升序的已作答薄弱考点），取第一条。
- `status`：`goal_reached` 或（存在进行中练习则未完成；无进行中练习且今日有作答）→ 今日有作答且（达成目标或有进行中已作答练习）为 `in_progress`，达成目标为 `completed`，无作答且无进行中为 `not_started`。精确规则：`completed = goal_reached`；`in_progress = not completed and (today_answered > 0 or ongoing is not None)`；否则 `not_started`。
- `onboarding`（由真实记录推导，不落库）：
  - `generate`：存在任意 `exercises` 记录（含历史）；
  - `practice`：存在至少一条 `exercises.mode='practice'` 且已有作答记录（`answer_records.exercise_item_id` 非空），且错题本存在至少一条 `wrong_questions`（说明遇到过错题并展开过解析入口）；
  - `review`：存在至少一条 `review_plans.status='completed'`。
- 助手 `plan_learning` 第 1 天改用同一 `decide_primary` 结果：存在进行中练习时第 1 天为「继续完成进行中的练习（还剩 N 题）」，否则保持原「到期复习 > 考点攻坚 > 智能出题」；`build_learning_plan` 增加可选参数 `primary`（缺省时行为不变）。

前端：新增 `stores/todayPlan.ts`（`load(force)`、`plan`、`error`、`loaded`，请求串行丢弃过期响应）。`AppShell` 在学生角色挂载时调用一次 `todayPlan.load()`，并把 `today_answered` / `due_review_count` 写入 `petStore.setTodayStats`（桌宠深链进入任意页面也有挂牌数据）；`StudentHomeView` 任务卡改用 `todayPlan.plan.primary`（文案与路由来自后端），保留原加载失败时的兜底按钮；并加入新手引导卡片（`onboarding.completed` 为假时显示在首页右列，可关闭并记 `localStorage: workbook.onboarding.dismissed`，步骤完成自动打勾，全部完成后显示完成态与关闭按钮）。

## 3. 新手引导与空态

- 首页「新手三步」卡片 `.home-onboarding`：三条步骤（图标 + 标题 + 去向链接），已完成项打勾并由后端推导；关闭后不再显示（本地记住）；三步全部完成时卡片顶部显示「三步已完成」。
- 关键概念首次说明：`components/ConceptHint.vue`（`name` 对应文案表：练习模式、错题归因、变式训练、参考评分、题内提示），首次出现显示一行说明，点击「知道了」后按 `name` 写入 `localStorage: workbook.concept.<name>`，后续不再显示。挂载位置：作答页模式开关下方（练习模式）、练习结果页归因列（错题归因）、变式对话框（变式训练）、简答/代码题评分说明（参考评分）、题内提示按钮旁（题内提示）。
- 三个生成入口页头定位句：智能出题「按你的学情生成一组新练习」、自动组卷「按课程、考点与题型条件组卷」、预置练习册「零成本秒开，按专项直接领取」。
- 空态补下一步：`EmptyState` 支持插槽操作按钮，`HistoryView`、`FeedbackView`、`WrongReviewView`、`MasteryView` 的主要空态补「去智能出题 / 去反馈」等主按钮。

## 4. 学情周报（无导出）

`GET /api/v1/mastery/report?days=7|30` 响应新增 `comparison`：
```
"comparison": {
  "current": {"start","end","answered","correct","correct_rate","active_days"},
  "previous": {"start","end","answered","correct","correct_rate","active_days"},
  "mastery_delta": float | null,          // 掌握度净变化（保留 3 位小数）
  "weak_points": {
    "entered": [{"kp_code","kp_name","value"}],   // 本窗口新降为薄弱（掌握度 < 0.6）或掌握度下降 ≥ 0.1
    "exited": [{"kp_code","kp_name","value"}]     // 本窗口由薄弱回升到 ≥ 0.6
  }
}
```
- `current` = 最近 `days` 天窗口（含今天）；`previous` = 紧邻的同长度窗口；按 `answer_records.created_at` 北京时间自然日统计（沿用 `scored_answer_filter`）。
- `mastery_delta`：当前 `masteries.value` 均值 − 窗口开始前各 `(kp, bloom)` 最近一次 `mastery_history.after_value` 均值（无历史时按 0.3 基线？——不引入假基线：若窗口前无历史且当前存在掌握度记录，则 `mastery_delta = null`，页面显示「暂无对比基线」）。逐单元差值求和/单元数四舍五入 3 位。
- `weak_points`：以 `masteries` 当前值（按知识点对 bloom 层级聚合的平均值）与本窗口内 `mastery_history` 首次 `before_value` 聚合值比较；`exited`：`before < 0.6 and after >= 0.6`；`entered`：`before >= 0.6 and after < 0.6`（最多各 5 条）。
- `MasteryView` 顶部新增「本周对比」卡片（近 7 天固定）：作答量、正确率、练习天数本周 vs 上周及差值；掌握度净变化；薄弱点迁入/迁出列表；`days=30` 时比较 30 天与上一个 30 天。
- 「难度标定偏差・内部观测」从学生端移除：`MasteryView` 不再渲染该 `<details>` 块（后端字段保留以免破坏旧接口契约，但不再在学生页面展示）；改为在管理端「用量与运行参数」页脚的「难度标定观测」区域展示（管理端新接口，见 §5）。

## 5. 管理端整改

### 5.1 确认弹窗统一
把 6 处原生 `window.confirm` 全部改为 `ConfirmDialog`（`variant="danger"`，标题/正文写清后果）：`ReviewView` 4 处（不采纳反馈、采纳并修改反馈、停用送入复核池、批量驳回）、`PresetManagementView` 1 处（删除预置卷）、`PresetPaperEditorView` 1 处（离开未保存编辑）。

### 5.2 用量与运行参数页（只读）
后端 `GET /api/v1/admin/usage?days=30`（管理员；`days` 白名单 30/90，默认 30，非法 422）：
```
{
  "window": {"days": 30, "start_date": "YYYY-MM-DD", "end_date": "YYYY-MM-DD"},
  "month": {"label": "2027-01", "cost_yuan": 0.0, "tokens_in": 0, "tokens_out": 0},
  "by_feature": [{"feature","label","calls","failed","tokens_in","tokens_out","cost_yuan"}],
  "by_model":   [{"model","model_source","calls","tokens_in","tokens_out","cost_yuan"}],
  "generation": {"total","succeeded","failed","cancelled","success_rate"},
  "calibration": {"sample_count","mean_abs_deviation","tiers":[{"difficulty","label","target_rate","actual_rate","deviation","answered"}]},
  "config": {
    "llm_provider", "assistant_model", "assistant_monthly_protection_yuan",
    "assistant_daily_session_limit", "assistant_max_turns", "assistant_max_output_tokens",
    "question_feedback_suspend_threshold", "generation_dedup_threshold",
    "generation_scorecard_threshold", "reference_point_hit_threshold",
    "mastery_short_answer_weight", "llm_max_transient_retries", "llm_task_timeout_seconds"
  }
}
```
- `by_feature` 特征中文名在 `domain/usage.py` 定义（assistant 学习助手、generate 题目生成、variant 变式、selfcheck 答案自检、scorecard 评分卡、explain 讲解、tutor_hint / tutor_explain / tutor_ask 题内提示、reference_grade 参考评分、embedding 向量化；未知特征原样显示）。
- `month` 为北京时间当前自然月（`model_usages.created_at >= 月初`）全部模型成本合计。
- `generation` 统计窗口内 `generation_tasks.task_group='generation'` 的 `succeeded / failed / cancelled`，`success_rate = succeeded / (succeeded + failed)`。
- `calibration` 复用学情看板的标定口径（全部学生样本汇总，窗口内作答），无样本返回 0 与空。
- 前端 `AdminUsageView.vue`（路由 `/admin/usage`，标题「用量与运行参数」）：窗口 30/90 天切换、本月成本与 token、按功能与按模型表格、生成成功率、只读运行参数清单（带口径说明「修改需调整服务端环境变量并重启」）、难度标定观测。管理首页模块卡与侧栏管理组补「用量与运行参数」入口（`AppShell.vue` 管理导航）。不提供任何写操作。

## 6. 智能出题结果区与桌面布局

- `GenerationView`：左列表单外层 `position: sticky; top: 16px; align-self: start`；右列 `ReadyQuestionList` 改为摘要卡：默认只显示题量、题型分布与服务端已给摘要行，提供「展开全部题目 / 收起」按钮（展开后仍完整显示，保留既有 E2E 行为：默认仍展示？——见下）；「开始作答」做成 `.result-action-bar` 吸底操作条（`position: sticky; bottom: 0`）。
  - **兼容约束**：既有 E2E 与 Vitest 断言生成完成后结果题面文本可见。因此默认**保持展开**；新增「收起题目 / 展开题目」切换（摘要行 + 题量/题型分布始终可见），并加吸底操作条。左列表单 `sticky` 不改变 DOM 结构。
- 三层容器规范写入 `docs/UI视觉规范.md`：页面底（纸色画布，无卡片外框）、1px 描边纸卡（默认内容容器，圆角 14px、无阴影）、深色焦点卡（仅首页今日任务卡，深墨底 + 亮色主 CTA）。助手页的细竖线阅读列保持为「页面底 + 细线分隔」不裹卡片，作为第三类页面的明确例外写入规范。
- 错题日期筛选：新增 `components/AppDateInput.vue`（统一外框 36px、字号 13px、右侧清除按钮、无值时显示占位「选择日期」），`WrongReviewView` 起止日期改用它（仍产出 `YYYY-MM-DD` 字符串，保留 `aria-label` 与既有筛选逻辑）。
- 作答页练习模式隐藏「用时」：`ExerciseView` 头部与进度条计时仅在 `mode === "exam"` 显示（考试模式保留）；练习模式不再显示计时。
- 辅助文字：`tokens.css` / `components.css` 中 11px、11.5px 的辅助文字统一提升到 ≥12px，弱化的三级文字色对比度按 `--c-text-3: #687386` 在纸白底（#fffdf8）下 ≥ 4.5:1，替换更浅的临时灰色（#8b90aa、#9aa0b8 等）用于正文辅助文案处。

## 7. 性能

- `router/index.ts`：全站路由组件改为动态 `() => import(...)`（登录、外壳、首页、管理首页可保留静态以便首屏；其余 20+ 视图按路由分包）。Vitest 中使用路由的测试需兼容异步组件，`router.isReady()` 等待。
- 清理 CSS：用脚本核对 `src/styles/**/*.css` 中在 `src/`、`e2e/`、`index.html` 均未出现的类选择器，删除确认无引用的规则块（动态拼接类与 `:deep`/全局工具类保守保留），构建前后对比 `dist/assets/*.css` 体积并记录到审查记录。

## 8. 测试与验收

- 后端：新增 `tests/unit/test_today_plan.py`、`test_usage.py`、助手流式单测（`test_deterministic_llm_stream.py` / `test_openai_stream.py`）；集成：`test_assistant_stream_api.py`（stage、多段 delta、停止落库、重新生成、非最后一条 409）、`test_today_plan_api.py`、`test_mastery_weekly_api.py`、`test_admin_usage_api.py`；迁移测试 `0022`。
- 前端 Vitest：markdown 代码块复制、助手停止/复制/重新生成/阶段提示、todayPlan store、首页新手引导、学情对比卡、管理用量页、ConfirmDialog 替换、AppDateInput、练习模式隐藏计时、路由懒加载（路由表仍可解析名称）。
- E2E（现有 31 项保持通过）：更新 `admin` 相关弹窗用例（原生 dialog → ConfirmDialog）、新增 `onboarding-today-plan.spec.ts`、`assistant` 流式阶段/停止/复制/重新生成断言、`admin-usage.spec.ts`、`mastery` 周报对比断言；测完恢复 `.local/run/processes.json`。
- 不包含：周报导出、可写配置中心、每日计划表、题内提示/追问流式（第二阶段）、教师班级角色。
