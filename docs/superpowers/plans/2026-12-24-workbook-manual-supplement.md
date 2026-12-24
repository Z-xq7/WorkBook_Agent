# 手动组卷与缺口补题实施计划

依据 `docs/superpowers/specs/2026-12-24-workbook-manual-supplement-design.md`，分支 `codex/workbook-manual-supplement`（自 `master` 拉出）。后端命令在 `backend/` 下执行（`../.venv/Scripts/python.exe -m pytest -q --basetemp=E:/WorkBook_Agent/.local/pytest_full_tmp`、`../.venv/Scripts/python.exe -m ruff check app tests alembic`、`../.venv/Scripts/python.exe -m mypy app`），前端在 `frontend/` 下执行。

## Task 1：领域规则与单测
- `app/domain/paper.py`：新增 `allocated_knowledge_point_ids`（复用 `_build_context` 计算分配考点顺序）与 `is_duplicate_candidate` 公开包装。
- 新建 `app/domain/paper_supplement.py`：`SupplementPointGap`、`SupplementPointCount`、`SupplementPlan`、`SupplementNotNeeded`、`SupplementUnavailable`、`SUPPLEMENT_BLOOM_LEVELS`，`build_supplement_plan`（缺口校验、配额缺口降序轮转槽位、回退轮转、题型轮转、难度最大缺口选择）。
- 单测 `tests/unit/test_workbook_supplement_domain.py`：槽位/题型/难度/回退/异常/重复调用与分配考点顺序、重复判定边界。

## Task 2：应用端口、预览选择与候选查询
- `workbook_ports.py`：`PaperCandidateFilter`、`PaperCandidateItemView`、`PaperCandidatePageView`、`PreviewSelection` 契约；`SupplementInProgress`；补题视图与 `WorkbookSupplementStore` 端口。
- `workbook_service.py`：`preview_selection` 与 `list_candidates` 用例（时钟注入、只读）。
- `workbook_store.py`：`preview_selection`（`evaluate_selection` + 按提交顺序生成预览条目）、`list_candidates`（分配考点过滤、排除已选/卷内重复/近 30 天已答、筛选、确定性排序、分页）。
- `workbook_schemas.py` / `workbooks.py`：预览请求扩展可选 `question_ids`（空列表 422）；`POST /exercises/candidates` 请求/响应与筛选校验。
- 集成测试 `tests/integration/test_workbook_manual_api.py`：选择预览排序/重算/缺口、409/422、空列表与超量、只读；候选列表分配考点、排除规则、可见域、筛选分页排序。

## Task 3：补题任务创建与幂等
- `workbook_store.py`：`create_supplement`（用户级创建咨询锁、幂等记录、练习行锁、活动补题/生成任务冲突、计划构建、目标考点启用校验、`generation_tasks` 写入、审计、队列位置、响应快照回放）。
- 新建 `app/application/workbook_supplement_service.py` 与 `workbook_ports.py` 端口/视图；`workbook_schemas.py` / `workbooks.py` 增加 `POST /api/v1/exercises/{id}/supplement`（202、幂等键必填）；`dependencies.py` 装配；`errors.py` 错误码映射（`SUPPLEMENT_UNAVAILABLE`/`SUPPLEMENT_NOT_NEEDED`/`SUPPLEMENT_IN_PROGRESS`/`SUPPLEMENT_EXERCISE_CLOSED` 任务错误码常量）。
- 集成测试 `tests/integration/test_workbook_supplement_api.py`：状态/越权/缺口/快照异常、幂等重放与冲突、同练习活动补题 409、其他生成任务 409、并发同键/不同键、任务行字段、考点停用、审计、队列。

## Task 4：Worker 补题回填与练习链路
- `generation_store.py`：`load_scope` 保留任务考点顺序与重复；补题标记识别；`persist_accepted_question` 练习非 `ongoing` 抛 `SupplementExerciseClosed`；`finalize_task`/`cancel_task`/`expire_stale_tasks` 补题收尾（不改练习状态、更新 `total_count`、追加 `params_snapshot.supplements`）。
- `generation_ports.py`：`SupplementExerciseClosed`；`generation_worker.py` 捕获并中断收尾。
- `exercise_store.py` / `exercise_ports.py` / `exercise_schemas.py`：提交与放弃的活动补题守卫；练习详情 `workbook` 块（目标、缺口、活动/最近补题）。
- 集成测试：`test_generation_worker.py` 补题成功/部分成功/失败/自定义模型/取消/过期/练习结束后落题/普通任务回归；`test_workbook_supplement_api.py` 或 `test_exercise_attempt_api.py` 补提交放弃互斥与详情块。

## Task 5：前端 API、Store 与页面
- `api/workbooks.ts`：`paperPreview` 支持 `question_ids`；`listWorkbookCandidates`、`createWorkbookSupplement` 与类型。
- `api/generation.ts`：`ExerciseDetail.workbook` 类型。
- `stores/exercise.ts`：`mergeDetail` 增量合并、补题启动/轮询/取消/错误/终态提示、`load` 恢复轮询、定时器清理；补题进行中提交/放弃守卫状态。
- `views/WorkbookView.vue`：上移/下移/移除、添加题目候选面板（筛选/分页/空态/错误重试）、恢复自动组卷、实时更新状态与失败保留、补题提示文案。
- `views/ExerciseView.vue`：题量缺口与补题区（缺口文案、一键补题、进度、取消、上次结果提示、错误、提交/放弃禁用提示）。
- `styles/base.css` 响应式样式；`api/workbooks.test.ts`、`WorkbookView.test.ts`、`ExerciseView.test.ts`（及 store 测试）覆盖新增交互。

## Task 6：E2E、全量回归与审查
- `frontend/e2e/workbook.spec.ts` 扩展或新增 `workbook-supplement.spec.ts`：手动调序/移除/添加、缺口补题完成追加并提交、补题中提交禁用、三档视口无溢出。
- 全量：后端 `pytest -q`（自定义 `--basetemp`）、`ruff check app tests alembic`、`mypy app`；前端 `npm test -- --run`、`type-check`、`build`；`npx playwright test --trace off`。
- 独立只读审查差异、修复并补测；`docs/reviews/2026-12-24-workbook-manual-supplement-review.md`；同步 `README.md`、`docs/开发交接文档.md`、`.workbuddy/memory/2026-12-24.md`；`git diff --check`，确认无密钥与 `.local/`，提交并 `--ff-only` 合并 `master` 推送。
