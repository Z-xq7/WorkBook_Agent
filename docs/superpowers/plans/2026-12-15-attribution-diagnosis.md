# 错因诊断与前序归因实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付基于双阈值、分层掌握度、知识图谱直接前驱与近期作答证据的确定性错因诊断，并在练习、复习和错题本中展示。

**Architecture:** 纯领域规则决定结论；应用服务编排；PostgreSQL 存储加载当前掌握度、直接前驱和最近 5 次作答。正式提交与复习完成在同一事务内写入现有 `answer_records.attribution` JSONB，历史记录提供所有者手动重算。

**Tech Stack:** Python、FastAPI、SQLAlchemy Async、PostgreSQL、Vue 3、TypeScript、Vitest、Playwright。

**Spec:** `docs/superpowers/specs/2026-12-15-attribution-diagnosis-design.md`

## Global Constraints

- Native 本地开发，不使用 Docker；测试使用真实 PostgreSQL 测试库。
- 所有代码注释、文档和用户文案使用汉字。
- 干预阈值固定 `0.60`，只判断是否需要干预。
- 归因阈值固定 `0.40`，只在当前掌握度低于 `0.40` 时比较直接前驱，并要求疑似前驱也低于 `0.40`。
- `[0.40, 0.60)` 必须判为 `self_weak`，不得比较前驱。
- 当前掌握度达到 `0.60` 判为 `not_triggered`；缺少当前掌握度才是 `insufficient_data`。
- 当前低于 `0.40` 且没有直接前驱时，判为 `self_weak`，不得判为前驱薄弱或证据不足。
- 只检查 `kp_relations` 的直接前驱，不递归传递闭包。
- 前驱无同层掌握度时按允许层次汇总，缺失层用 `0.30`，并标记 `mastery_degraded=true`。
- 诊断只写 `answer_records.attribution`，不得修改掌握度、错题状态、复习计划或变式目标。
- 结果 JSON 版本固定 `1`，阈值以对象保存且不混淆。
- 今日复习响应提交前不得返回本次诊断或答案。
- 每任务测试先行、整体回归、静态检查、中文审查后提交。
- 保留用户未跟踪目录 `docs/imports/`，不得修改或提交。

## Review Focus

1. **双阈值混用**：0.4—0.6 掌握度必须需要干预但不比较前驱；0.6 边界不得误判薄弱。
2. **无前驱与缺数据**：当前低于 0.4 但没有前驱应是 `self_weak`；只有当前掌握度缺失才是 `insufficient_data`。
3. **前驱降级汇总**：前驱缺少同层掌握度时，必须按全部允许层次与 0.30 初值汇总并标记降级。
4. **事务快照与历史重算**：正式提交/复习必须读到本次更新后的掌握度；历史重算有所有者和行锁，不改业务状态。
5. **读取性能与信息泄露**：错题列表不得 N+1，今日复习不得提前暴露诊断、答案或解析。

---

## 文件结构

- Create `backend/app/domain/attribution.py`：结论、证据、双阈值规则和中文原因模板。
- Create `backend/tests/unit/test_attribution.py`。
- Create `backend/app/application/attribution_ports.py`：状态输入、决策视图与存储协议。
- Create `backend/app/application/attribution_service.py`：诊断用例与 JSON 序列化。
- Create `backend/app/infrastructure/attribution_store.py`：固定次数查询掌握度、直接前驱和近期作答。
- Create `backend/tests/integration/test_attribution_store.py`。
- Modify `backend/app/infrastructure/exercise_store.py`：正式提交写入归因、结果读取。
- Modify `backend/app/infrastructure/wrong_review_store.py`：错题列表/复习完成与历史重算。
- Modify `backend/app/application/exercise_ports.py`、`interfaces/http/exercise_schemas.py`。
- Modify `backend/app/interfaces/http/wrong_review.py`：诊断接口。
- Modify `backend/tests/integration/test_generation_api.py` 既有错题流程或新增 API 用例。
- Create `frontend/src/api/attribution.ts`。
- Create `frontend/src/components/attribution/AttributionPanel.vue`。
- Modify `frontend/src/api/wrongReview.ts`、`exercises.ts`、`generation.ts`。
- Modify `frontend/src/views/WrongReviewView.vue`、`ExerciseResultView.vue`。
- Create `frontend/src/components/attribution/AttributionPanel.test.ts`。
- Modify `frontend/src/views/WrongReviewView.test.ts`、`ExerciseResultView` 测试或新建。
- Create `frontend/e2e/attribution-diagnosis.spec.ts`。
- Modify `README.md`。
- Create `docs/reviews/2026-12-15-attribution-diagnosis-review.md`。

## 统一接口

```python
# domain/attribution.py
INTERVENTION_THRESHOLD = 0.60
ATTRIBUTION_THRESHOLD = 0.40

class AttributionConclusion(StrEnum):
    PREREQUISITE_WEAK = "prerequisite_weak"
    SELF_WEAK = "self_weak"
    INSUFFICIENT_DATA = "insufficient_data"
    NOT_TRIGGERED = "not_triggered"

class EvidenceRole(StrEnum):
    CURRENT = "current"
    PREREQUISITE = "prerequisite"

@dataclass(frozen=True, slots=True)
class AttributionEvidence:
    kp_id: UUID
    kp_name: str
    role: EvidenceRole
    bloom_level: str
    mastery: float | None
    mastery_degraded: bool
    recent_accuracy: float | None
    recent_sample_count: int
    relation_strength: float | None

@dataclass(frozen=True, slots=True)
class AttributionDecision:
    conclusion: AttributionConclusion
    suspect_kp_id: UUID | None
    current_kp_id: UUID
    bloom_level: str
    intervention_threshold: float
    attribution_threshold: float
    reason: str
    evidence: tuple[AttributionEvidence, ...]

def decide_attribution(
    *,
    current: AttributionEvidence,
    predecessors: tuple[AttributionEvidence, ...],
    intervention_threshold: float = INTERVENTION_THRESHOLD,
    attribution_threshold: float = ATTRIBUTION_THRESHOLD,
) -> AttributionDecision: ...
```

```python
# application/attribution_ports.py
@dataclass(frozen=True, slots=True)
class AttributionPointState:
    kp_id: UUID
    kp_name: str
    mastery: float | None
    mastery_degraded: bool
    recent_accuracy: float | None
    recent_sample_count: int
    relation_strength: float | None = None

@dataclass(frozen=True, slots=True)
class AttributionContext:
    current: AttributionPointState
    predecessors: tuple[AttributionPointState, ...]

class AttributionStore(Protocol):
    async def load_context(
        self,
        *,
        user_id: UUID,
        current_kp_id: UUID,
        bloom_level: str,
        recent_limit: int,
    ) -> AttributionContext: ...

class AttributionService:
    async def diagnose(
        self,
        *,
        user_id: UUID,
        current_kp_id: UUID,
        bloom_level: str,
        intervention_threshold: float = 0.60,
        attribution_threshold: float = 0.40,
    ) -> dict[str, object]: ...

def serialize_attribution(
    decision: AttributionDecision,
    computed_at: datetime,
) -> dict[str, object]: ...
```

```ts
// frontend/src/api/attribution.ts
export interface AttributionEvidence { ... }
export interface AttributionResult {
  version: 1;
  conclusion: "prerequisite_weak" | "self_weak" | "insufficient_data" | "not_triggered";
  suspect_kp_id: string | null;
  current_kp_id: string;
  bloom_level: string;
  thresholds: { intervention: number; attribution: number };
  reason: string;
  computed_at: string;
  evidence: AttributionEvidence[];
}
```

## 执行前准备

```powershell
git switch -c codex/attribution-diagnosis
```

---

### Task 1：双阈值纯规则与证据生成

**Files:**
- Create: `backend/app/domain/attribution.py`
- Create: `backend/tests/unit/test_attribution.py`

**Interfaces:**
- Produces: “统一接口”中的领域枚举、证据、决策、阈值常量和 `decide_attribution`。

- [ ] **Step 1：写失败测试**

必须用字面值覆盖双阈值真值表：

```python
assert decide(current(0.60), ()).conclusion is AttributionConclusion.NOT_TRIGGERED
assert decide(current(0.59), ()).conclusion is AttributionConclusion.SELF_WEAK
assert decide(current(0.40), ()).conclusion is AttributionConclusion.SELF_WEAK
assert decide(current(0.39), ()).conclusion is AttributionConclusion.SELF_WEAK
assert decide(
    current(0.39),
    (predecessor(0.35),),
).conclusion is AttributionConclusion.PREREQUISITE_WEAK
assert decide(
    current(0.59),
    (predecessor(0.35),),
).conclusion is AttributionConclusion.SELF_WEAK
```

继续覆盖：

- 当前 `0.39`、前驱 `0.40`：当前薄弱；
- 当前 `0.39`、前驱 `0.38` 和 `0.20`：选 `0.20`；
- 前驱并列掌握度时按关系强度、再按 ID 稳定；
- 当前 `None`：证据不足；
- 无前驱：当前薄弱；
- 四类中文原因模板；
- 证据顺序稳定。

- [ ] **Step 2：运行红灯**

Run: `..\.venv\Scripts\python.exe -m pytest tests/unit/test_attribution.py -q`

Expected: 模块不存在。

- [ ] **Step 3：实现纯规则**

遵循设计第 4.2—4.5 节。领域文件不得导入 SQLAlchemy、FastAPI 或 LLM SDK。近期正确率与关系强度不得改变阈值结论。

- [ ] **Step 4：验证**

Run: `..\.venv\Scripts\python.exe -m pytest tests/unit/test_attribution.py -q`

Run: `..\.venv\Scripts\ruff.exe check app/domain/attribution.py tests/unit/test_attribution.py`

Run: `..\.venv\Scripts\mypy.exe app`

Expected: 全部通过。

- [ ] **Step 5：提交**

```bash
git add backend/app/domain/attribution.py backend/tests/unit/test_attribution.py
git commit -m "feat: 增加双阈值归因领域规则"
```

---

### Task 2：归因上下文查询与应用服务

**Files:**
- Create: `backend/app/application/attribution_ports.py`
- Create: `backend/app/application/attribution_service.py`
- Create: `backend/app/infrastructure/attribution_store.py`
- Create: `backend/tests/integration/test_attribution_store.py`

**Interfaces:**
- Consumes: Task 1 的 `decide_attribution` 与证据类型。
- Produces: “统一接口”中的 `AttributionPointState`、`AttributionContext`、`AttributionStore.load_context`、`AttributionService.diagnose`、`serialize_attribution`。

- [ ] **Step 1：写数据库失败测试**

使用真实 PostgreSQL 构造：

```text
基础前驱 A ──0.90──> 当前考点 B
薄弱前驱 C ──0.80──> 当前考点 B
```

断言：

- 当前 B 同层掌握度 `0.280`；A `0.550`；C `0.350`；
- B 最近 5 次正式作答对错按时间倒序，正确率字面值正确；
- 返回前驱按关系强度降序、ID 升序；
- C 没有同层掌握度时，用 C 全部允许层次与 `0.30` 初值汇总，结果标记 `mastery_degraded=true`；
- 非正式记录不进入正式作答正确率；
- 查询执行固定次数，不随前驱数量增加逐项查询。

另写服务测试：

- B `0.28`、C `0.35`：`prerequisite_weak`，suspect 为 C；
- B `0.55`：`self_weak`，不比较前驱；
- B `0.60`：`not_triggered`；
- B 没有掌握度：`insufficient_data`；
- 序列化 JSON 精确含 `version=1`、两个阈值对象、原因、时间和证据；
- 相同数据重复诊断除 `computed_at` 外完全一致。

- [ ] **Step 2：运行红灯**

Run: `..\.venv\Scripts\python.exe -m pytest tests/integration/test_attribution_store.py -q`

Expected: 应用或存储模块不存在。

- [ ] **Step 3：实现上下文加载**

`SqlAlchemyAttributionStore.load_context` 使用当前会话，固定查询：

1. 当前考点名称、允许层次和当前同层掌握度；
2. 当前考点全部直接前驱、关系强度及这些前驱的掌握度记录；
3. 当前与直接前驱最近 `recent_limit=5` 条正式作答记录。

掌握度已存 `numeric(4,3)`，返回三位小数。当前缺少同层记录时 `mastery=None`。前驱缺少同层记录时才计算降级汇总；已有同层记录不标记降级。

近期正确率使用 `AnswerRecord.is_correct` 和真实作答时间倒序；同一时间用 ID 倒序。查询只使用题目在该知识点的 `question_kp` 关联。

- [ ] **Step 4：实现服务与序列化**

`AttributionService.diagnose` 把应用状态转成领域证据并调用 `decide_attribution`。序列化结构严格匹配设计第 5 节，小数最多三位。

- [ ] **Step 5：验证**

Run: `..\.venv\Scripts\python.exe -m pytest tests/unit/test_attribution.py tests/integration/test_attribution_store.py -q`

Run: `..\.venv\Scripts\ruff.exe check app/application/attribution_ports.py app/application/attribution_service.py app/infrastructure/attribution_store.py tests/integration/test_attribution_store.py`

Run: `..\.venv\Scripts\mypy.exe app`

Expected: 全部通过。

- [ ] **Step 6：提交**

```bash
git add backend/app/application/attribution_ports.py backend/app/application/attribution_service.py backend/app/infrastructure/attribution_store.py backend/tests/integration/test_attribution_store.py
git commit -m "feat: 查询归因证据并生成诊断"
```

---

### Task 3：事务集成、读取与历史重算 API

**Files:**
- Modify: `backend/app/infrastructure/exercise_store.py`
- Modify: `backend/app/infrastructure/wrong_review_store.py`
- Modify: `backend/app/application/exercise_ports.py`
- Modify: `backend/app/interfaces/http/exercise_schemas.py`
- Modify: `backend/app/interfaces/http/wrong_review.py`
- Modify: `backend/tests/integration/test_generation_api.py`
- Create: `backend/tests/integration/test_attribution_api.py`

**Interfaces:**
- Consumes: Task 2 的 `AttributionService.diagnose` 与 JSON 结构。
- Produces: 正式练习/复习写入；错题、结果、复习完成响应；`POST /api/v1/wrong-questions/{wrong_id}/diagnose`。

- [ ] **Step 1：写失败 API/事务测试**

覆盖：

- 正式提交后，每个 `AnswerRecord.attribution` 非空，主考点和该题 Bloom 层正确；
- 提交响应中 `attribution` 仍不会出现在今日复习等未作答响应；
- 正式练习结果 `GET /exercises/{id}/result` 每题返回归因；
- 错题列表返回最近错误作答的归因，列表 SQL 查询次数不因错题数增加；
- 复习完成保存 `is_review=true` 记录归因并在完成响应返回；
- 历史 `attribution=NULL` 错题调用 `POST /wrong-questions/{id}/diagnose` 成功写回并返回；
- 跨用户诊断 404，且不修改答案；
- 历史重算锁定 AnswerRecord，连续两次结果除时间外一致；
- 重算前后 `masteries`、`mastery_history`、错题状态、复习计划均不变；
- 缺少主考点关系的异常旧题返回 `insufficient_data`，不报 500；
- 代理对 `0.6`、`0.4` 阈值只通过真实规则产生，不在接口重复实现。

- [ ] **Step 2：运行红灯**

Run: `..\.venv\Scripts\python.exe -m pytest tests/integration/test_attribution_api.py -q`

Expected: 字段、接口和落库不存在。

- [ ] **Step 3：正式练习事务集成**

在每题掌握度全部更新后调用诊断，写入当前 `AnswerRecord.attribution`。改变 `ExerciseResultItemView` 增加 `attribution: dict[str, object] | None`，结果响应直接带回。

今日复习响应和草稿接口不得新增归因字段。

- [ ] **Step 4：复习、错题与历史重算**

- `finish_review` 在掌握度循环后诊断并写入本次答案，响应增加 `attribution`；
- `_wrong_view` 增加 `attribution=answer.attribution`；
- 实现 `WrongReviewStore.diagnose(wrong_id,user_id)`：所有者校验、锁定最近错误答案、解析题目主考点和 Bloom、调用服务、写回同一 JSON；
- HTTP 增加 `POST /wrong-questions/{wrong_id}/diagnose`，跨用户 404；
- 缺少主考点时写结构化 `insufficient_data`，不影响错题查看。

- [ ] **Step 5：验证**

Run: `..\.venv\Scripts\python.exe -m pytest tests/unit/test_attribution.py tests/integration/test_attribution_store.py tests/integration/test_attribution_api.py tests/integration/test_generation_api.py -q`

Run: `..\.venv\Scripts\ruff.exe check app tests/integration/test_attribution_api.py`

Run: `..\.venv\Scripts\mypy.exe app`

Expected: 全部通过，既有练习/错题接口回归不变。

- [ ] **Step 6：提交**

```bash
git add backend/app/infrastructure/exercise_store.py backend/app/infrastructure/wrong_review_store.py backend/app/application/exercise_ports.py backend/app/interfaces/http/exercise_schemas.py backend/app/interfaces/http/wrong_review.py backend/tests/integration/test_attribution_api.py backend/tests/integration/test_generation_api.py
git commit -m "feat: 在作答和错题流程中保存并返回归因"
```

---

### Task 4：前端诊断组件与三处展示

**Files:**
- Create: `frontend/src/api/attribution.ts`
- Create: `frontend/src/components/attribution/AttributionPanel.vue`
- Modify: `frontend/src/api/wrongReview.ts`
- Modify: `frontend/src/api/exercises.ts`
- Modify: `frontend/src/api/generation.ts`
- Modify: `frontend/src/views/WrongReviewView.vue`
- Modify: `frontend/src/views/ExerciseResultView.vue`
- Create: `frontend/src/components/attribution/AttributionPanel.test.ts`
- Modify: `frontend/src/views/WrongReviewView.test.ts`
- Create: `frontend/src/views/ExerciseResultView.test.ts`

**Interfaces:**
- Consumes: Task 3 的 `attribution` 字段与诊断 POST。
- Produces: `AttributionPanel`、`diagnoseWrong(wrongId)` 和三处一致展示。

- [ ] **Step 1：写前端失败测试**

组件测试断言四类结论：

```ts
prerequisite_weak -> "疑似前驱薄弱" + "建议先补前驱"
self_weak -> "当前考点薄弱"
insufficient_data -> "证据不足"
not_triggered -> "无需触发归因"
```

同时覆盖：

- 0.6 干预阈值与 0.4 归因阈值分别显示；
- 证据展开后显示考点、角色、Bloom、掌握度、近期正确率、关系强度、降级标记；
- `attribution=null` 显示“尚未诊断”和“立即诊断”；
- 点击诊断中禁用、双击只调用一次、失败保留旧结果并显示错误；
- 练习结果和今日复习结果只有提交后才渲染诊断；
- 错题卡诊断成功后更新当前卡片，不重载整页。

API 测试断言：

```ts
await diagnoseWrong("wrong-1");
expect(apiClient.request).toHaveBeenCalledWith(
  "/wrong-questions/wrong-1/diagnose",
  { method: "POST" },
);
```

- [ ] **Step 2：运行红灯**

Run: `npm test -- --run src/components/attribution/AttributionPanel.test.ts src/views/WrongReviewView.test.ts src/views/ExerciseResultView.test.ts`

Expected: 组件、类型或字段不存在。

- [ ] **Step 3：实现 API 与组件**

`AttributionPanel.vue` 只负责展示、证据展开、结论样式和 `diagnose` 事件，不直接请求接口。沿用白卡片、轻边框、单一主色；移动端证据改为单列，按钮与错误满足 44px 触控与 `aria-live`。

- [ ] **Step 4：接入页面**

- 错题卡传入 `item.attribution`；为 null 时在确认后调用 `diagnoseWrong` 并更新该卡片；
- 练习结果项传入请求结果的 `attribution`；
- 今日复习完成结果使用 `ReviewResult.attribution`；
- 前端类型补齐两个阈值、版本、原因、时间和证据；
- 不改变已有变式按钮与前驱展示语义，不新增自动跳转练习。

- [ ] **Step 5：验证**

Run: `npm test -- --run src/components/attribution/AttributionPanel.test.ts src/views/WrongReviewView.test.ts src/views/ExerciseResultView.test.ts src/api/wrongReview.test.ts`

Run: `npm run type-check`

Run: `npm run build`

Expected: 全部通过。

- [ ] **Step 6：提交**

```bash
git add frontend/src/api/attribution.ts frontend/src/components/attribution/AttributionPanel.vue frontend/src/api/wrongReview.ts frontend/src/api/exercises.ts frontend/src/api/generation.ts frontend/src/views/WrongReviewView.vue frontend/src/views/ExerciseResultView.vue frontend/src/components/attribution/AttributionPanel.test.ts frontend/src/views/WrongReviewView.test.ts frontend/src/views/ExerciseResultView.test.ts frontend/src/styles/base.css
git commit -m "feat: 展示错因诊断与前序证据"
```

---

### Task 5：浏览器闭环、文档、审查与合并

**Files:**
- Create: `frontend/e2e/attribution-diagnosis.spec.ts`
- Modify: `README.md`
- Create: `docs/reviews/2026-12-15-attribution-diagnosis-review.md`

**Interfaces:**
- Consumes: Tasks 1—4 的完整用户路径。

- [ ] **Step 1：写浏览器失败测试**

使用真实 PostgreSQL、假 LLM 和浏览器：

1. 通过 `0.6` 与 `0.4` 两套构造数据分别验证“无需干预”“需要干预但当前薄弱”“前驱薄弱”；
2. 在错题卡看到诊断原因和证据；
3. 清空或构造历史空归因，点击“立即诊断”，刷新后保留；
4. 练习结果页看到诊断；今日复习提交前看不到；
5. 375px、320px 无横向溢出，阈值 0.6 与 0.4 文案同时可辨。

浏览器测试的数据必须由真实掌握度/图谱/作答记录产生，不允许路由 Mock 诊断结果代替规则。

- [ ] **Step 2：运行红灯**

Run: `npm run e2e -- --project=chromium e2e/attribution-diagnosis.spec.ts`

Expected: UI 或接口不存在；若只出现定位器问题，修正测试直到因功能缺失失败。

- [ ] **Step 3：写文档**

README 增加诊断规则、双阈值区别、自动写入、历史重算、API 与“不改掌握度/不自动补前驱”范围；审查记录记录实际测试数、决策和已知边界，不得沿用旧数量。

- [ ] **Step 4：全量验证**

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\ruff.exe check app tests alembic
..\.venv\Scripts\mypy.exe app

cd ..\frontend
npm test -- --run
npm run type-check
npm run build
npm run e2e -- --project=chromium
```

Expected: 所有命令退出码 0；记录实际数量与耗时。

- [ ] **Step 5：整体审查**

重点复核：

- 0.6 与 0.4 不混用；
- 0.4—0.6 不比前驱；
- 无前驱判当前薄弱；
- 当前掌握度缺失才判证据不足；
- 降级汇总与证据顺序；
- 事务读取最新掌握度；
- 历史重算不改掌握度且所有者隔离；
- 错题列表无 N+1；
- 提交前不泄诊断；
- `docs/imports/` 未进入暂存区。

- [ ] **Step 6：提交、合并与推送**

```bash
git add frontend/e2e/attribution-diagnosis.spec.ts README.md docs/reviews/2026-12-15-attribution-diagnosis-review.md
git commit -m "test: 完成错因诊断浏览器闭环与文档"
git switch master
git merge --ff-only codex/attribution-diagnosis
git push origin master
```

---

## 自审记录

- 设计覆盖：双阈值、四类结论、降级汇总、证据链、事务写入、历史重算、三处展示、文档和浏览器验收均有任务。
- 类型一致：领域、服务、存储、接口和前端均使用“统一接口”的固定名称。
- 审查重点：误用阈值、无前驱、降级汇总、事务快照与重算、N+1 与信息泄露均有权重测试。
- 范围控制：Top 3 推荐、自动补前驱、变式目标切换和管理员独立学生页不在本计划。
