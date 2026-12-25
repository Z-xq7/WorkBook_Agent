# 手动组卷与缺口补题审查与验证记录

日期：2026-12-25（设计/计划日期 2026-12-24）
分支：`codex/workbook-manual-supplement`（设计提交 `3cf7c54`、确认 `6a2588e`、计划 `19033e0`，自 `master` `f6d8f72` 拉出）
依据：`docs/superpowers/specs/2026-12-24-workbook-manual-supplement-design.md`、`docs/superpowers/plans/2026-12-24-workbook-manual-supplement.md`

## 1. 独立只读审查结论

独立只读审查通读工作区改动与设计文档，未发现 P0 阻断项；提出 2 项 P1 与 9 项 P2。审查确认以下范围无问题：

- 选择预览与候选查询：`evaluate_selection` 复用、顺序与报告重算、候选可见域（共享 `active + public` 与本人 `auto_passed + private`）、排除已选/近 30 天已答/卷内重复、筛选与分页口径、错误码映射、只读不写库。
- 补题创建：幂等重放/冲突/过期重建、任务行字段、审计与队列位置口径、响应快照、目标考点启用校验、Pydantic 子类覆盖（空 `question_ids` 与简答题型均 422）。
- Worker 回填：普通生成/变式任务的 `finalize_task`/`cancel_task`/`expire_stale_tasks` 行为无回归；补题落题 `seq` 续编、练习状态与题条数更新、生成题 `auto_passed + private`。
- 练习链路：提交/放弃的活动补题守卫与中文提示、草稿保存不受影响、练习详情 `workbook` 块与非 `workbook` 为 `null`。
- 前端与样式：`WorkbookView` 手动操作与候选面板、`ExerciseView` 缺口区与禁用态、320/375/1366 无横向溢出、E2E 断言稳定。

## 2. 问题处置

| 级别 | 发现 | 处置 |
|---|---|---|
| P1 | `create_supplement` 先锁练习行再对活动任务行 `FOR UPDATE`，与 Worker“任务行 → 练习行”的加锁顺序相反，并发补题/落题存在 PostgreSQL 死锁风险 | 移除活动任务查询的行锁（用户级咨询锁已串行化创建，活动任务唯一约束兜底）；设计 §4.5 补充说明；并发同键/不同键与冲突用例回归通过 |
| P1 | 前端轮询仅在终态刷新详情，`succeeded` 变化时不刷新，运行中新题条与缺口不实时更新，偏离设计 §6.2 | `runSupplementPoll` 记录上一次 `succeeded`，变化时 `await refreshDetail()` 再续排轮询；补充 `stores/exercise.test.ts` 断言进度变化刷新、新题合并与题目终态停止 |
| P2 | 前端 `refreshDetail` 无请求序号与当前练习校验，切换练习或并发刷新时旧响应可能污染新练习、回退新题或清掉新练习的活动补题 | 新增 `detailRefreshSerial` 并在 `load`、`refreshDetail` 中递增校验；`startSupplement`/`cancelSupplement`/`runSupplementPoll`/`refreshSupplement` 在 `await` 后校验当前练习 ID；补充“切换练习忽略旧补题响应”测试 |
| P2 | 手动移除题目后候选面板不刷新，在途候选请求可能用旧已选集合覆盖列表 | 选择预览成功后若候选面板打开则递增候选请求序号并结束加载态；`removeItem`/`moveItem` 成功后重新加载第一页候选；补充“候选面板打开时移除后刷新候选”测试 |
| P2 | 补题冲突 409（`SUPPLEMENT_IN_PROGRESS` / `GENERATION_ACTIVE_SCOPE_EXISTS`）只展示错误，不刷新详情接上活动补题 | 两类 409 在错误分支调用 `refreshDetail()`，发现活动补题时同步 `supplementTaskId` 并恢复轮询；补充 store 测试 |
| P2 | 部分成功提示未包含 `error_message` | 轮询终态与历史 `last_supplement` 的部分成功文案追加 `（error_message）`；补充 `ExerciseView` 与 store 测试 |
| P2 | `knowledge_point_counts` 按报告顺序输出，与设计“按首次出现顺序汇总”不一致 | `_summarize_counts` 改为按槽位中首次出现顺序汇总；领域与集成断言同步更新 |
| P2 | 题型轮转仅在 `question_counts` 计数层生效，Worker 仍按题型分组展开，与槽位顺序不一致 | `SupplementPlan` 增加 `question_type_sequence`；补题任务参数携带该序列；`QuestionGenerator._expand_question_types` 支持并校验显式序列（普通任务不传时保持原逻辑）；新增领域单测与 Worker 多考点槽位/题型序列映射测试 |
| P2 | 练习快照缺 `constraints.total_count` 时回退题条数导致误报 `SUPPLEMENT_NOT_NEEDED`；未校验 5—30 范围 | 新增 `_required_snapshot_target_count`：缺失/非整数/越界统一 `409 SUPPLEMENT_UNAVAILABLE`；补集成测试覆盖缺约束与 `total_count=100` |
| P2 | 测试覆盖缺口 | 已补：选择预览余弦相似 422、停用题 409、候选确定性排序（质量/创建时间/难度键）、Worker 部分成功/全失败记录与文案、已落部分题后练习关闭的竞态、多考点重复槽位与题型序列映射、草稿保存守卫、前端轮询进度刷新、切换练习防串包、冲突刷新、卸载清理定时器、移除后候选刷新；计划中的 `test_workbook_supplement_api.py` 实际并入 `test_workbook_manual_api.py` |
| P2 | 提交卫生：工作区存在用户未跟踪 `docs/imports/` | 保持未跟踪，不暂存、不提交，不修改 |

## 3. 修复后新增/加强的验证

- 后端单元：`test_workbook_supplement_domain.py`（缺口/槽位与首次出现汇总/题型序列/难度选择/异常/重复调用前缀/分配考点顺序/重复判定）。
- 后端集成：`test_workbook_manual_api.py`（手动选择预览与报告重算、候选可见域与筛选分页排序、补题创建/幂等/冲突/并发/队列/审计/详情块/提交放弃互斥与草稿可保存、余弦相似与停用题、目标题量异常）；`test_generation_worker.py`（补题成功追加、取消保留练习、关闭中断、过期扫描、自定义模型、多考点槽位与题型序列、部分成功/全部失败、已落部分题后关闭）。
- 前端单测：`api/workbooks.test.ts`（选择预览、候选查询、补题请求头与路径）；`stores/exercise.test.ts`（自动恢复轮询、进度变化合并、终态收尾、取消防护、轮询失败刷新、失败重试幂等键与确定失败换键、冲突 409 接续、切换练习隔离、提交放弃守卫）；`WorkbookView.test.ts`（调序/移除/失败保留/更新禁用、候选筛选分页重试、达目标禁用与恢复自动、条件变化清理、移除后候选刷新）；`ExerciseView.test.ts`（缺口展示、一键补题、禁用态、失败复用幂等键、取消、历史提示含错误文案、卸载停轮询）。
- E2E：`frontend/e2e/workbook.spec.ts` 新增手动调整与缺口补题用例：仅公开 3 题目标 5 题 → 下移/移除/候选面板添加 → 确认创建按新题序 → 作答页展示缺口 → 一键补题（延迟详情刷新稳定断言补题中提交/放弃禁用）→ 等待追加至 5 题 → 三档视口无横向溢出 → 作答提交并校验结果。

## 4. 最终验证结果

- 后端 `pytest -q --basetemp=E:/WorkBook_Agent/.local/pytest_full_tmp/full_manual2`：**662 项通过**（新增 36 项，`EXIT:0`）；
- 后端 `ruff check app tests alembic`：通过；
- 后端 `mypy app`：145 个源文件通过；
- 前端 `npm test -- --run`：52 个文件、**297 项通过**；
- 前端 `npm run type-check` / `npm run build`：通过（CSS 113.98 kB、JS 460.91 kB）；
- 前端 `npx playwright test --trace off`：**17 项通过**（新增手动组卷与缺口补题 E2E 1 项，其余 16 项基线回归通过）；
- 本模块无新迁移；既有迁移（`0013`/`0014` 等）回归测试通过。

## 5. 已知遗留与后续

- 多次补题仍按首次报告缺口排序分配槽位（不重新计算各考点已补题数）、补题报告快照不重写、补题生成题先以 `auto_passed + private` 进入本卷并进入审核队列，均按设计登记为已知取舍。
- 候选列表与手动预览在单课程题库规模下于 Python 内筛选/排序，题量增大后可下推 SQL；接口契约不变。
- 前驱补强考点并入候选的集成场景由领域 `allocated_knowledge_point_ids` 单测与共享分配函数覆盖，未单独构造归因集成数据；后续可补。
- 题内三级提示独立入口、题目反馈、个人数据导出等仍按 `docs/后续开发实施流程.md` 推进。
- `docs/imports/` 为用户本地文件，始终未暂存、未提交。
