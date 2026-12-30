# 管理端洞察补全 + AI 助手纯文本与 Markdown 设计文档

- 日期：2026-12-30
- 分支：`codex/admin-insight-assistant-md`（基线 `d9044d8`）
- 范围：管理员题库统计页、管理首页、题目审核单题直达、预置卷管理页兜底筛选、AI 学习助手（后端文本直出 + 前端 Markdown 渲染）
- 状态：待确认

## 1. 背景与目标

产品评审提出三组问题：

1. **管理端重治理、轻洞察**：题库质量统计是实时聚合，没有时间趋势、没有钻取（Top 10 反馈题目点不进题目详情）、看不到生成失败集中在哪一关；管理首页看不到「先干什么」。
2. **AI 助手无法不调用工具直接回复文本**：当前 `no_tool` 分支无条件造 `refused` 卡并回兜底文案，「你可以帮我做什么？」「解释一下 for 循环」这类问题得不到正常回复。
3. **助手消息未做 Markdown 适配**：模型回复的标题、列表、加粗、代码块、表格在气泡里是原始符号。

目标：

1. 统计页新增「近 7 / 30 天趋势」（新增题目、审核通过、审核驳回、新增反馈、已处理反馈）与「生成拦截分布」（按关卡），选 7/30 天切换重新加载；以一句话结论回答「积压变多还是变少」。
2. 统计页反馈 Top 10 题目可点进审核详情；审核队列支持按 `question_id` 单题直达（不限队列，含已公共化的题）；预置卷管理支持 `?status=` 初始筛选。
3. 考点题目数列表支持排序（目录顺序 / 题数少→多 / 多→少）。
4. 管理首页顶部增加三张可点击待办卡（待审核、待处理反馈、维护中预置卷），概览卡精简为 3 张。
5. AI 助手 `no_tool` 且模型返回非空文本时直接作为 `assistant_content` 返回，不创建工具卡；文本为空仍走原兜底；系统提示升级允许学习范围内直接文本回答。
6. 助手气泡（含流式回显）渲染安全 Markdown；确定性假 LLM 对「你能做什么」类问句返回多级 Markdown 便于测试与演示。
7. 新增 `docs/教师端_未来展望.md`（教师布置预置卷、班级掌握度热力图），不改代码。

非目标：

- 不做统计 CSV / Excel 导出（用户建议中未列）。
- 不新增教师 / 班级角色与相关表结构。
- 不做时间序列历史快照表（无新迁移，趋势由现有表与 `audit_logs` 事件流聚合）。
- 不引入 npm markdown 依赖（自写安全渲染器）。
- 不改 `refusal_check`、写工具确认流程、流式协议与消息表结构。

约束：

- 后端四层单向依赖（domain → application → infrastructure → interfaces/http）；HTTP 请求模型 `extra="forbid"`；无新迁移。
- 管理端仍保留原生确认弹窗（上一轮明确不改）。
- 新界面遵守 `docs/UI视觉规范.md` 核心原则与 16 条执行规则（不堆装饰、不用无依据数字、卡片圆角不过大、优先图形）。
- 后端 pytest 与 Chromium E2E 串行；E2E 用 `--trace off --output=<全新目录>`；跑完恢复 `.local/run/processes.json`。

## 2. 已确认决策

| # | 问题 | 结论 |
|---|---|---|
| 决策 1 | 统计页 7/30 天切换位置 | **并入现有 `GET /admin/question-stats`**，新增查询参数 `days=7|30`（默认 7），一次请求返回趋势与拦截分布 |
| 决策 2 | 「待处理反馈」待办卡跳转 | **审核页复核池** `/admin/review?queue=revision`（有 pending 反馈的题都在复核池，可在详情处理） |
| 决策 3 | 趋势口径 | 事件流按北京时间自然日聚合：新增题目、审核通过、审核驳回、新增反馈、已处理反馈；不造历史快照 |
| 决策 4 | 生成失败口径 | `task_steps.status='rejected'` 按 `gate` 分组，窗口内本课程生成任务 |
| 决策 5 | 单题直达范围 | `review-queue` 提供 `question_id` 时放宽队列状态条件，未删除题目均可打开；`counts` 仍返回全量 |
| 决策 6 | 助手纯文本直出 | 无工具调用且无既有工具草稿时：文本非空 → 直出；文本为空 → 原 `refused/no_tool` + 兜底；已有草稿时保持原逻辑（非空覆盖、空兜底） |
| 决策 7 | Markdown 实现 | 自写 `utils/markdown.ts`（先整体转义后解析、协议白名单、无原始 HTML），不新增依赖 |

### 方案取舍

- **趋势数据源**：题目状态没有变更历史，无法还原「某天结束时积压多少」；用 `audit_logs` 审核动作 + `questions.created_at` + `question_feedbacks.created_at/resolved_at` 的事件流回答「新增 vs 处理」。备选新增每日快照表需要迁移与定时任务，超出本轮范围。
- **单题直达**：复用 `review-queue` 加可选 `question_id` 参数与现有响应结构，前端不需要新 API；备选新增 `GET /admin/questions/{id}/review` 会多一套 schema 与解析。已公共化的 active 题也必须能打开，因此提供 `question_id` 时不附加队列状态条件。
- **Markdown**：不引入 `marked` + `DOMPurify`（项目当前无任何 markdown 依赖，答辩环境离线构建风险），自写渲染器约 200 行、有完整单测守住 XSS 边界；支持标题、粗体、斜体、删除线、行内代码、围栏代码块、有序/无序列表、引用、分隔线、表格、链接、换行。
- **助手提示词**：升级 `assistant.system.v2`。允许学习范围内直接文本回答，但查询个人数据/执行操作仍必须调用白名单工具；范围外问题仍拒答；要求输出简洁 Markdown。

## 3. 后端：题库统计扩展

### 3.1 领域 `backend/app/domain/question_stats.py`

新增常量（保持现有标签风格）：

```python
TREND_WINDOW_DAYS: tuple[int, ...] = (7, 30)
DEFAULT_TREND_WINDOW_DAYS = 7

REVIEW_PASS_ACTIONS: tuple[str, ...] = (
    "question.publish",
    "question.edit_publish",
    "question.restore",
    "question.edit_restore",
)
REVIEW_REJECT_ACTIONS: tuple[str, ...] = (
    "question.reject",
    "question.discard",
    "question.suspend",
)

GENERATE_GATE_ORDER: tuple[str, ...] = (
    "schema",
    "dedup",
    "selfcheck",
    "scorecard",
    "llm",
    "timeout",
)
GENERATE_GATE_LABELS: dict[str, str] = {
    "schema": "格式校验",
    "dedup": "查重",
    "selfcheck": "答案自检",
    "scorecard": "评分卡",
    "llm": "模型调用",
    "timeout": "生成超时",
}
GENERATE_GATE_UNKNOWN_LABEL = "其他"

def generate_gate_label(gate: str) -> str:
    return GENERATE_GATE_LABELS.get(gate, gate or GENERATE_GATE_UNKNOWN_LABEL)
```

- 审核动作值来自 `review_store` 写入的 `f"question.{action.value}"`（`ReviewAction` 七个值全覆盖）。
- 未知 gate 排在已知项之后，按 gate 名字典序，标签用原值（空值用「其他」）。

### 3.2 应用层契约 `backend/app/application/question_stats_ports.py`

```python
@dataclass(frozen=True, slots=True)
class QuestionStatsTrendPoint:
    date: date
    new_questions: int
    review_passed: int
    review_rejected: int
    new_feedback: int
    resolved_feedback: int

@dataclass(frozen=True, slots=True)
class QuestionStatsTrend:
    days: int
    points: tuple[QuestionStatsTrendPoint, ...]

@dataclass(frozen=True, slots=True)
class GenerationGateCountView:
    gate: str
    label: str
    count: int
```

- `QuestionStatsView` 增加 `trend: QuestionStatsTrend`、`generation_gates: tuple[GenerationGateCountView, ...]`。
- 端口签名 `stats_for_subject(self, subject_id: UUID, *, days: int = DEFAULT_TREND_WINDOW_DAYS) -> QuestionStatsView`。
- `QuestionStatsService.get_stats(subject_id, *, days=DEFAULT_TREND_WINDOW_DAYS)` 透传。

### 3.3 存储 `backend/app/infrastructure/question_stats_store.py`

窗口：`today = beijing_today()`；`start_date = today - timedelta(days=days - 1)`；`points` 长度固定为 `days`，日期从 `start_date` 到 `today`（含两端，空日补 0）；查询条件统一用下界 `created_at >= datetime(start_date 00:00, tzinfo=BEIJING)`（`resolved_at` 同理），分组表达式 `func.date(func.timezone("Asia/Shanghai", col))`（与 `learning_report_store` 同写法），返回的 date 与 `start_date..today` 对齐（`date` 对象可能是 `datetime.date`，统一转 `date`）。

五条聚合（全部按 `subject_id` 隔离，题目维度过滤 `is_deleted = false`，时间下界同上）：

| 字段 | 来源 | 过滤 / 分组 |
|---|---|---|
| `new_questions` | `questions.created_at` | `subject_id=… AND is_deleted=false`，`GROUP BY 北京日` |
| `review_passed` / `review_rejected` | `audit_logs` join `questions`（`questions.id = audit_logs.target_id`） | `target_type='question'`、`action IN (通过/驳回集合)`、`questions.subject_id=…`（不筛 `is_deleted`，保留历史事件）；按 `case(action IN REVIEW_PASS → 'passed' ELSE 'rejected')` 与北京日分组 |
| `new_feedback` | `question_feedbacks` join `questions` | `question_feedbacks.created_at`，`questions.subject_id=… AND questions.is_deleted=false`，按北京日 |
| `resolved_feedback` | 同上 | `resolved_at IS NOT NULL` 且 `resolved_at >= 下界`，按 `resolved_at` 北京日 |
| `generation_gates` | `task_steps` join `generation_tasks` | `task_steps.status='rejected'`、`task_steps.updated_at >= 下界`、`generation_tasks.task_group='generation'`、`generation_tasks.params->>'subject_id' = str(subject_id)`，`GROUP BY gate` |

- `generation_gates` 返回顺序：`GENERATE_GATE_ORDER` 中 count 为 0 的也返回（固定结构，前端决定是否显示 0 行）；窗口内未出现的其他 gate 不补零，仅出现的按字典序追加。
- 注意 `task_steps.status` 以字符串比较即可（无额外枚举导入）。
- 不新增 SQL 文件，不新增索引（数据量小；沿用现有查询风格）。

### 3.4 HTTP 接口与 Schema

- `backend/app/interfaces/http/question_stats.py`：
  - `days: Annotated[int, Query(...)] = 7`，接口内校验 `days in TREND_WINDOW_DAYS`，非法值抛 `ApiError(422, "VALIDATION_ERROR", "请求参数无效")`（与 `/mastery/report` 同写法；FastAPI 对 `Literal[7,30]` 查询参数不做字符串到整数的转换，实测直接 422）。
  - 调用 `service.get_stats(subject_id, days=days)`。
- `backend/app/interfaces/http/question_stats_schemas.py`：新增 `QuestionStatsTrendPointResponse`、`QuestionStatsTrendResponse`、`GenerationGateCountResponse`，每个带 `from_view`；`QuestionStatsResponse` 增加对应字段与映射。
- 响应 JSON 增量（旧字段不变）：

```json
{
  "trend": {
    "days": 7,
    "points": [
      {"date": "2026-12-24", "new_questions": 3, "review_passed": 1, "review_rejected": 0,
       "new_feedback": 2, "resolved_feedback": 1}
    ]
  },
  "generation_gates": [
    {"gate": "schema", "label": "格式校验", "count": 4}
  ]
}
```

## 4. 后端：审核单题直达

- `backend/app/application/review_ports.py`：`ReviewFilter` 增加 `question_id: UUID | None = None`。
- `backend/app/infrastructure/review_store.py` `_conditions`：
  - 若 `filters.question_id is not None`：**不追加**队列状态条件（pending 的 `status=auto_passed AND visibility=private` 与 revision 的 `_revision_condition()` 均跳过），改为 `conditions.append(QuestionRecord.id == filters.question_id)`，且不再附加 `subject_id / knowledge_point_id / question_type / model / task_id` 过滤（其它筛选对单题直达无意义，避免前端传空；直接返回 1 条或 0 条）。
  - 未提供 `question_id` 时与现状完全一致。
- `list_queue` 的 `total`、`items`、`counts` 逻辑复用；`order_by` 可保持现状（单条结果无影响）。
- `backend/app/interfaces/http/review.py`：`list_review_queue` 增加 `question_id: UUID | None = None` 查询参数，构造 `ReviewFilter(..., question_id=question_id)`。
- 未找到题目（不存在 / 已删除 / UUID 不存在）→ 空列表，`total=0`，不报 404（审核页显示空态即可）。

## 5. 前端：题库统计页

### 5.1 API 严格解析 `frontend/src/api/questionStats.ts`

- 新增类型：

```ts
export interface StatsTrendPoint {
  date: string;              // YYYY-MM-DD
  new_questions: number;
  review_passed: number;
  review_rejected: number;
  new_feedback: number;
  resolved_feedback: number;
}
export interface StatsTrend { days: 7 | 30; points: StatsTrendPoint[]; }
export interface StatsGenerationGate { gate: string; label: string; count: number; }
```

- `QuestionStats` 增加 `trend: StatsTrend`、`generation_gates: StatsGenerationGate[]`。
- `getQuestionStats(subjectId, days: 7 | 30 = 7)` 请求 `/admin/question-stats?subject_id=…&days=…`。
- 校验：`trend.days` 只能 7/30；`points.length === trend.days`；日期格式 `YYYY-MM-DD`；计数非负整数；缺字段或类型错抛 `STATS_RESPONSE_INVALID`（沿用现有 `invalid()`）。`generation_gates` 的 `gate/label` 为字符串、`count` 非负整数。

### 5.2 视图 `frontend/src/views/QuestionStatsView.vue`

- 新增 `days = ref<7 | 30>(7)` 与 `.stats-window-switch`（`role="group"`、`aria-label="统计窗口"`，两按钮 7 天 / 30 天，`aria-pressed`，放在工具栏课程选择旁）。切换即调用 `loadStats(selectedSubjectId, days)`，丢弃过期响应（沿用 `statsSerial`）；切换课程保留当前窗口；`loading` 时不卸旧数据（沿用现有行为）。
- **趋势面板**（放在 KPI 之后、分布之前，`<section class="kb-card stats-panel stats-trend">`）：
  - 标题「近 7 天趋势 / 近 30 天趋势」，副文说明口径：「按北京时间自然日统计；新增题目为全部来源；审核处理含通过、驳回与停用」。
  - 顶部一句结论：`本窗口新增 {N} 题、审核处理 {M} 题；当前待公共化 {pending_public} 题`，其中 `N = Σ new_questions`、`M = Σ(review_passed + review_rejected)`。
  - 图形（原生 SVG，不引图表库，遵守「图形优先」）：分组柱状图，每日三柱 `new_questions` / `review_passed` / `review_rejected`；下方第二组小图或同图例区分「反馈」`new_feedback` / `resolved_feedback`。简化实现：**两张并排迷你柱图**（审核：三柱；反馈：两柱），共用横轴日期标签（7 天全标，30 天每 5 天标一个），高度按各自最大值归一（最大为 0 时柱高 0）；`aria-label` 给出序列名，柱 `<title>` 给「{date} {指标名} {count}」；图例用小色块 + 文字。
  - 空数据（所有计数为 0）：不画空柱，显示一行「窗口内暂无新增题目或审核记录」。
- **生成拦截分布**（紧随趋势面板或与趋势同面板右侧）：标题「生成拦截分布」，副文「窗口内被拦截题目按拦截关卡统计」。按 `generation_gates` 中 `count > 0` 的项绘制横向条形（复用 `.stats-bar-list` 样式），每行「关卡标签 · {count} 题 · {占比}%」；全部为 0 显示「窗口内暂无被拦截题目」。底部小字：模型调用 / 格式校验 / 查重 / 答案自检 / 评分卡 / 生成超时。
- **反馈 Top 10 钻取**：每个 `stats-top-item` 的题干改为 `RouterLink`（`:to="{ path: '/admin/review', query: { question_id: item.question_id } }"`），并在项尾加 `.stats-top-item__link`「查看审核详情 →」（同一目标，`aria-label` 含题干摘要）；`li` 保持 `ol` 语义。样式上链接色用主色、hover 下划线，不改变卡片结构。
- **考点排序**：在 `.stats-kp-controls` 增加排序 `<select aria-label="考点排序">`：`catalog`（目录顺序，默认）/ `count_asc`（题数从少到多）/ `count_desc`（题数从多到少）。排序在过滤后、分页前进行；`count_asc` 相同时按目录顺序稳定排序；切换时 `kpPage = 1`。不得改变后端返回顺序语义。
- 不改 KPI 四卡；不新增导出按钮。

## 6. 前端：管理首页待办卡

### 6.1 数据加载 `frontend/src/views/AdminHomeView.vue`

- 保持现有 `Promise.allSettled` 结构，新增：
  - `listAdminPresetPapers({ page: 1, size: 1, status: "maintenance" })` → `maintenanceCount`（失败为 `null`）。
  - 现有 `activeSubjects` 的 `getQuestionStats` 全部成功时，同时累加 `pendingFeedbackCount = Σ overview.pending_feedback`；任一失败或课程列表失败为 `null`；无启用课程时为 `0`。
  - 三项待办失败独立显示「—」，互不影响。

### 6.2 布局与交互

- 顶部在标题下渲染 `.admin-todo`（`aria-label="待办事项"`，标题行「待办事项」+ 副文「按先后顺序处理」）：
  - 三张 `.admin-todo-card`（整卡 `RouterLink`，白底细边框、圆角 12px、hover 边框主色，不做多余阴影与渐变）：
    1. 待审核题目：数字 `pendingReviewCount ?? "—"`，副文 `复核池 {revisionCount ?? "—"} 道`，链接 `/admin/review`，CTA「去审核 →」。
    2. 待处理反馈：数字 `pendingFeedbackCount ?? "—"`，副文「有效题目上的待处理反馈」，链接 `/admin/review?queue=revision`，CTA「去处理 →」。
    3. 维护中预置卷：数字 `maintenanceCount ?? "—"`，副文「已上架后进入维护的预置卷」，链接 `/admin/preset-papers?status=maintenance`，CTA「去查看 →」。
  - 数字为 `0` 时卡片加 `.admin-todo-card--clear` 并在数字旁显示小标签「已清空」；`null` 时不显示该标签。
- 下方 `.admin-stats` 精简为 3 张概览卡：知识体系（考点数 + 启用课程数）、题库总量（`questionTotal`，副文 待公共化 `pendingPublic`）、预置练习卷（`presetTotal`，副文 四类卷种统一维护）。移除原「待审核题目」概览卡。
- 箭头与图标沿用现有内联 SVG 风格；不加 Emoji。

## 7. 前端：审核页与预置卷页读取 Query

### 7.1 `frontend/src/api/review.ts` 与 `frontend/src/stores/review.ts`

- `ReviewFilters` 增加可选 `question_id?: string`；`queryString` 已按非空值拼接，不需要改。
- `useReviewStore` 新增状态 `pinnedQuestionId: string | null`（默认 `null`）与 actions：
  - `async openQuestion(questionId: string)`：重置 `selected/current/feedbacks/notice`，以 `listReviewQueue({ ...emptyFilters("pending"), question_id: questionId })` 拉取；成功时 `items = result.items`、`total = result.total`、`counts = result.counts`；若命中题目则取 `first = result.items[0]`，`pinnedQuestionId = questionId`、`queue = first.status === "suspended" ? "revision" : "pending"`，并调用 `select(first)` 载入详情与反馈（此时筛选栏保持空）；未命中 `pinnedQuestionId = null`、`current = null`，`error = "未找到该题目或题目已删除"`。
  - `async clearPinned()`：`pinnedQuestionId = null`，按当前队列 `load(1)`。
  - 现有 `switchQueue` / `load` / `resolve` 等成功后若存在 `pinnedQuestionId`，先清空 `pinnedQuestionId`（避免刷新后仍标记定位）。`select` 用户手动切换题目时不影响 `pinnedQuestionId`（单题直达模式下列表只有一题）。`openQuestion` 走 `listSerial` 竞态规则，与 `load` 相同。
- `frontend/src/views/ReviewView.vue`：
  - `useRoute`；`onMounted` 改为：读 `route.query.question_id`（字符串且 UUID 正则匹配）→ `await store.openQuestion(id)`；否则 `route.query.queue === "revision"` → `await store.switchQueue("revision")`；否则 `await store.initialize()`。
  - 在 tab 下方渲染定位条（`store.pinnedQuestionId` 存在时）：`.review-pinned`「正在查看指定题目：来自题库统计的反馈热点」+ 按钮「返回队列」调用 `store.clearPinned()`。
  - 列表区域在 `pinnedQuestionId` 存在时标题改为「指定题目」、隐藏批量操作条（`store.queue === 'pending' && !store.pinnedQuestionId`）；`ReviewQueueTable` 仍接收单项列表与当前 queue（分页不出问题）。
- `frontend/src/views/PresetManagementView.vue`：`useRoute`；初始化 `status` 时读取 `route.query.status`（仅接受 `draft|published|maintenance|offline`，否则空串）。不引入双向同步；侧栏跳转后 URL 清除由后续导航自然发生。

## 8. 后端：AI 助手纯文本直出与提示词 v2

### 8.1 `backend/app/application/assistant_service.py` `_run_model_turn`

`if not tool_calls:` 分支替换为：

```python
text = result.text.strip()
if text:
    assistant_content = text[:4000]
elif not drafts:
    drafts.append(_result_draft(
        tool_name="none",
        status=ToolStatus.REFUSED,
        refusal_reason=RefusalReason.NO_TOOL.value,
        message=FALLBACK_MESSAGE,
        alternatives=_ALTERNATIVES,
    ))
    assistant_content = FALLBACK_MESSAGE
    fallback = True
else:
    assistant_content = FALLBACK_MESSAGE
    fallback = True
break
```

- 效果：无卡直出文本（`tool_calls=[]`、`done.fallback=false`）；模型调用失败、未知工具、参数非法、确认绕过等分支不变；已有读工具结果时仍「有文本用文本，空则兜底」。
- 空文本 / 纯空白走原兜底；`refusal_reason=no_tool` 保留给「模型什么都没说」的退化场景（前端 `AssistantToolCard` 对 `refused` 卡的处理不变）。
- `assistant_content` 仍经 `split_message_chunks` 发送 `message_delta`，前端流式回显与落库都不需要改协议。

### 8.2 提示词 `backend/app/application/assistant_prompts.py`

- `ASSISTANT_SYSTEM_PROMPT_VERSION = "assistant.system.v2"`。
- 约束第 1 条改为：
  `1. 可以在课程学习范围内直接用简洁文本回答（如功能介绍、概念解释、学习建议）；需要查询个人数据或执行操作时必须调用白名单工具；不回答课程学习范围之外的问题，不编造题目、成绩或结果。`
- 新增约束条目（编号顺延，原 2~5 条内容不变）：
  `6. 回答使用简洁 Markdown 排版（小标题、列表、行内代码、代码块、表格），不要输出 HTML 或脚本。`
- 工具说明与课程目录段落保持原样（`_kp_catalog` 依赖 `- 课程代码：{code}；` 行格式，禁止改动该行）。

### 8.3 确定性假 LLM `backend/app/infrastructure/deterministic_llm.py`

- 在 `_assistant_result` 取到 `user_text` 后、现有意图匹配之前加入帮助类分支：命中下列任一短语（大小写不敏感）时返回多级 Markdown 文本且 `tool_calls=()`：
  `"你能做什么"`、`"你可以帮我做什么"`、`"可以帮我做什么"`、`"能帮我做什么"`、`"你能帮我什么"`、`"有什么功能"`、`"怎么用"`。
- 返回文本固定包含：`## 我可以帮你`、一段说明、无序列表 5 项（**查询学习情况**、**讲解题目**、**梳理知识点**、**制定学习计划**、**生成练习与组卷**），每项后带一行说明，并含一处行内代码 `` `word` `` 或 `` `pdf` `` 与一个 `### 怎么开始` 小标题和有序列表。不暴露内部工具名。
- 该分支放在 `if "讲解" in user_text ...` 等工具意图之前，避免「怎么用」误伤其它意图（短语本身不含工具关键词；「讲解/解释」「生成/组卷」等检查保持在其后）。
- 其它无意图匹配场景仍返回 `("", ())`，走兜底不变。

## 9. 前端：助手 Markdown 渲染

### 9.1 渲染器 `frontend/src/utils/markdown.ts`

- 导出 `renderMarkdown(source: string): string`；纯函数、无副作用、无依赖。
- 处理流程：
  1. `String(source ?? "")`，`\r\n?` 归一为 `\n`；整体先 `escapeHtml`（`& < > " '`）。
  2. 块级扫描（行状态机）：围栏代码块 ```` ```lang ````（代码内不再解析，语言标签只保留 `[a-zA-Z0-9+#._-]` 并在 `data-lang` 属性输出）→ `<pre class="md-code"><code>…</code></pre>`；标题 `#`~`####` → `<h1..h4>`；分隔线 `--- / *** / ___` → `<hr>`；引用 `>` 连续行 → `<blockquote><p>…</p></blockquote>`；无序列表 `- * +` → `<ul><li>…</li></ul>`；有序列表 `1.`/`1)` → `<ol><li>…</li></ol>`；表格（表头行 + 下一行 `| --- | --- |` 分隔行 + 数据行，单元格 trim，列数按表头对齐补齐/截断，不含分隔行的 `|` 行按普通段落）→ `<table class="md-table">`；其余连续非空行为段落 `<p>…</p>`，段内换行输出 `<br>`。
  3. 行内解析（针对非代码块文本）：先用占位符抽取行内代码 `` `…` ``（内容已转义，不再解析），再解析 Markdown 链接 `[文字](url)`（URL 仅允许 `http://`、`https://`、`mailto:`，去掉首尾空白与控制字符，非法则退化为原文本；输出 `target="_blank" rel="noopener noreferrer"`；文字递归做内联解析），再按顺序替换 `**粗体**` / `__粗体__` → `<strong>`，`*斜体*` / `_斜体_` → `<em>`（单词内下划线不误伤：要求两侧非字母数字或空白边界可接受，单测覆盖 `snake_case` 不被斜体化），`~~删除线~~` → `<del>`，最后还原行内代码占位符为 `<code>…</code>`。
  4. 所有进入 HTML 的用户文本只经过 `escapeHtml`；渲染器自身只输出上述白名单标签与固定属性；不输出任何 `on*` 属性、`style`、`javascript:` 链接或原始 HTML。输入 `<script>alert(1)</script>`、`<img onerror=...>`、`[x](javascript:alert(1))` 必须按文本转义/退化输出。
- 空输入返回 `""`。

### 9.2 组件 `frontend/src/components/AssistantMarkdown.vue`

- Props `content: string`；`const html = computed(() => renderMarkdown(props.content))`；模板 `<div class="assistant-md" v-html="html"></div>`。不做 `watch`、不引入 `nextTick` 逻辑。
- `frontend/src/views/AssistantView.vue`：
  - 历史消息的 assistant 气泡内替换 `{{ message.content }}` 为 `<AssistantMarkdown :content="message.content" />`；
  - 流式 pending 的 assistant 气泡内替换 `{{ pending.assistantContent }}` 为 `<AssistantMarkdown :content="pending.assistantContent" />`；
  - 用户气泡保持纯文本插值（`white-space: pre-wrap` 保留换行）。
- 样式加入 `frontend/src/styles/redesign.css`：
  - `.assistant-bubble--assistant .assistant-md { white-space: normal; line-height: 1.7; overflow-wrap: anywhere; }`
  - `.assistant-md > :first-child { margin-top: 0 }`、`> :last-child { margin-bottom: 0 }`；`p` 间距 0.5em；`h1~h4` 字号 1.05em/1em、加粗、上下间距 0.6em/0.3em；`ul/ol` 左内边距 1.2em、`li` 间距 0.2em；`code` 浅灰底圆角 4px、等宽字体；`pre.md-code` 深色/浅灰底（与现有配色一致）、`overflow-x: auto`、内边距 10px；`blockquote` 左边框 3px、浅色文字；`table.md-table` 细边框、`th` 浅底、单元格内边距 4px 8px、`display: block; overflow-x: auto` 防窄屏溢出；`a` 主色、`hr` 细线；不用大圆角与阴影。

## 10. 教师端展望文档

新增 `docs/教师端_未来展望.md`（约 1 页）：

- 现状定位：教师端是需求冻结的预留角色，不进入本期实现。
- 两项展望：① 教师布置预置卷（选卷、截止时间、查看完成率）；② 班级掌握度热力图（按知识点 × 班级聚合掌握度，定位共性薄弱点）。
- 每项写清：复用现有能力（预置卷、掌握度滑窗、学情报告聚合）、需补的数据（班级/选课关系）、答辩口径一句话。

## 11. 测试计划

后端（pytest）：

- `tests/unit/test_question_stats.py`：标签与排序（`generate_gate_label` 未知值/空值、`GENERATE_GATE_ORDER`）。
- `tests/integration/test_question_stats_api.py`：默认 7 天、`days=30`、非法 `days` 422；趋势补零与长度；北京时间日界（UTC 前一天 16:30 计入北京当天）；新增题目/审核通过/驳回/反馈新增与处理分类正确；课程隔离；`generation_gates` 按 gate 分组且只统计窗口内本课程生成任务；课程不存在 404。
- `tests/integration/test_review_store.py` / 审核 API 测试（按现有文件结构追加）：`question_id` 直达 active 题成功、revision 题成功、删除/未知题空列表、不带 `question_id` 行为不变、`counts` 为全量。
- `tests/unit/test_assistant.py`：`build_system_prompt` 版本 v2 与两条新约束文本；现有断言同步。
- `tests/integration/test_assistant_api.py`：自定义假 provider（现有测试如何注入就如何用）返回纯文本无工具 → 响应 `assistant_content` 为该文本、`tool_calls` 为空、`fallback=false`；返回空白文本 → 仍出 `refused/no_tool` 卡与 `FALLBACK_MESSAGE`；确定性假 LLM「你可以帮我做什么」→ 返回包含 `## 我可以帮你` 的文本、无卡。

前端（Vitest）：

- `src/utils/markdown.test.ts`（新增）：标题/粗斜体/删除线/行内代码/代码块/列表/引用/表格/链接/换行；`javascript:` 与 `<script>`、`<img onerror>` 被拦截或转义；`snake_case` 不被斜体化；空输入。
- `src/components/AssistantMarkdown.test.ts`（新增）：渲染出 `strong`/`ul`/`pre code`，`v-html` 不执行脚本标签。
- `src/views/AssistantView.test.ts`：助手气泡渲染 Markdown、用户气泡不解析；流式 pending 渲染 Markdown。
- `src/api/questionStats.test.ts`：新字段解析、缺字段/长度不符/非法 days 抛 `STATS_RESPONSE_INVALID`、`getQuestionStats(id, 30)` URL 含 `days=30`。
- `src/views/QuestionStatsView.test.ts`：切换 7/30 触发二次请求、趋势结论行与生成拦截条形渲染、Top 10 链接指向 `/admin/review?question_id=`、考点排序切换与分页复位。
- `src/views/AdminHomeView.test.ts`：三张待办卡数字与链接、0 显示「已清空」、失败显示「—」、概览卡只剩 3 张。
- `src/views/ReviewView.test.ts`：`?question_id=` 打开单题与定位条、返回队列；`?queue=revision` 初始进入复核池；`src/views/PresetManagementView.test.ts`：`?status=maintenance` 初始筛选。
- `src/stores/review.test.ts`（若存在则更新，否则加入 store 测试）。

E2E（Chromium，串行）：

- `frontend/e2e/assistant.spec.ts`：新增「你可以帮我做什么」用例：无 `refused` 卡、助手气泡内 `.assistant-md strong` 与列表可见。现有用例适配（若气泡结构断言变化）。
- `frontend/e2e/admin-insight.spec.ts`（新增）：管理员访问统计页 → 看到趋势面板与 7/30 切换（切换后结论行更新）→ 点击 Top 10「查看审核详情」跳到 `/admin/review?question_id=` 并出现定位条与题干 → 返回队列；回到管理首页看到三张待办卡（待审核/待处理反馈/维护中预置卷）。
- `frontend/e2e/question-review.spec.ts`：若改动影响原断言同步；`preset-paper.spec.ts` 不变。

## 12. 文档同步与验收

- `docs/需求规格说明书.md`：M1/M3 相关 FR 说明补趋势、单题直达、管理首页待办（如 FR 编号内的描述有涉及）。
- `docs/UI视觉规范.md`：补充趋势面板、待办卡、助手 Markdown 排版、定位条样式约定与新测试基线。
- `docs/开发交接文档.md`：§5 功能补本轮、§9.2 路由 query 约定、§15 新增坑（如 `task_steps` gate 口径、`white-space` 继承、vitest jsdom 对 SSR 无影响等）、基线数字更新。
- `README.md`：测试基线与能力一句话更新。
- `docs/reviews/2026-12-30-admin-insight-assistant-md-review.md`、`.workbuddy/memory/MEMORY.md` 与当日日志追加、SDD 账本 `progress.md`。
- 验收：后端 pytest 全量 + ruff + mypy 通过；前端 `vitest run` 全量 + `type-check` + `build` 通过；E2E 全量通过；`.local/run/processes.json` 恢复；工作区仅剩用户未跟踪目录。
