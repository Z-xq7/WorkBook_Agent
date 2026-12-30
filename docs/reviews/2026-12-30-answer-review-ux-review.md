# 作答与复习体验改造 + AI 助手五项能力 独立审查与验收记录

- 日期：2026-12-30
- 分支：`codex/answer-review-ux`（基线 `c60fb3a`，设计 `273fdba`，计划 `05696b8`）
- 审查方式：只读复核分支差异、逐任务核对设计口径、全量回归与真实端到端验收
- 设计：`docs/superpowers/specs/2026-12-30-answer-review-ux-design.md`
- 计划：`docs/superpowers/plans/2026-12-30-answer-review-ux.md`

## 1. 变更范围与提交

- `dff4e0c`（Task 1）新增 `ConfirmDialog.vue`，替换作答页提交未答/放弃、错题本移出、生成任务取消的原生确认框，未答弹窗列出题号；
- `4d49451`（Task 2）迁移 `0020_exercise_mode`、`domain/exercise_mode.py`、`exercises.mode` 与 `PUT /exercises/{id}/mode`；
- `6e88c48` / `987db5c`（Task 3）`check_item` 单题判定事务与 `_apply_objective_answer` 共用落库，整卷提交跳过已判定题，放弃被拒，详情返回 `check_result`，接口 `POST /exercises/{id}/items/{item_id}/check`；
- `1eac326`（Task 4）前端练习模式：store `setMode`/`checkCurrent`、作答页模式开关/提交本题/判定结果块/锁定/缺口横幅收紧、`utils/answerFormat.ts` 抽取、主观题新文案；
- `d61ef93`（Task 5）错题列表 `exercise_id`、`resolve_mode(item_answered=...)`、错题卡片与今日复习结果接入 `QuestionTutor`；
- `10238ae`（Task 6）`referenceGradeCopy` 口径文案接入作答页/结果页/错题复习结果，补齐测试夹具；
- `25012b4`（Task 7，含 `deterministic_llm.py` 路由）`learning_plan` 纯函数与四项新只读工具、`query_learning_state.report`、提示词与确定性路由；
- `47fae4c`（Task 8）助手前端类型/卡片/快捷提问/副标题与样式，卡片附带 `preset_papers`/`wrong_items` 别名；
- Task 9–10 文档、E2E 与审查（本记录，见 `git log` 尾部提交）。

## 2. 设计口径复核

| 设计点 | 复核结果 |
|---|---|
| 单题判定幂等与并发 | `_owned_locked` 行锁串行；已有 `AnswerRecord` 直接返回首次结果，不重复写记录/错题/掌握度；集成测试覆盖重复提交不同答案 |
| 单题判定立即入账 | `check_item` 与整卷提交共用 `_apply_objective_answer` 的字段与时间口径；集成测试覆盖作答记录、错题本、掌握度历史与归因 |
| 整卷提交不重复计分 | `submit` 预取 `AnswerRecord`，已有记录只累加 `is_correct` 并跳过；测试以不同载荷答案提交，结果仍取首次判定且记录总数不变 |
| 放弃限制 | 任一条目存在作答记录即 409「已有单题判定记录，不能放弃练习」；未判定练习仍可放弃；前端按钮禁用并显示说明 |
| 详情恢复 | 仅 ongoing 客观题且已有记录时覆盖 `draft_answer`、返回 `check_result`；已提交详情不返回 `check_result` |
| 题内提示规则 | `resolve_mode(exercise_status, *, item_answered=False)` 已答或已提交为 `explain`，进行中未答为 `hint`，`preparing`/`abandoned` 仍 `TutorNotAvailable`；错题卡片随时挂载、今日复习提交后挂载 |
| 错题额度 | 沿用所属练习 `tutor_exercise_limit`，不新增表或额度维度（已在设计 §5.2 写明取舍） |
| 主观题口径 | 三个常量原文进入作答页、结果页与错题复习结果；保留评分理由/要点命中/参考达标标签 |
| 缺口横幅 | 仅 `shortfall>0`、活动补题、补题提示/错误/轮询失败时渲染；正常补齐卷不渲染（原单测已改为断言不渲染） |
| 助手五项能力 | 10 个白名单工具与 Schema 一致；`plan_learning` 纯函数覆盖到期优先/轮转/复盘/无数据兜底；`explain_knowledge_point` 检索证据（失败降级为空）并记 `explain` 用量；`list_preset_papers` 只走上架货架；`search_wrong_questions` 卡片与摘要不含答案/解析；`report` 段与学情报告同口径 |

## 3. 审查中发现并处理的问题

| # | 发现 | 处理 |
|---|---|---|
| 1 | `tests/integration/test_wrong_review_migration.py` 在迁移到 `0008` 的旧 schema 上通过 ORM 插入 `ExerciseRecord`，ORM 新增 `mode` 列后报「列 mode 不存在」（全量 pytest 首轮 1 项失败） | 该测试改为显式列清单的原生 `INSERT`（不含 `mode`），升级到 head 后既有断言不变；单独重跑与全量重跑均通过 |
| 2 | 全量 pytest 首轮 `test_worker_polls_job_and_stops_gracefully` 2 秒超时（上一轮同样在重负载下偶发） | 单独重跑通过；属既有环境负载偶发，非本轮改动引入（对 `app.worker` 无改动） |
| 3 | `practice-mode.spec.ts` 用 `.exercise-check-result details` 匹配到解析折叠区与归因证据两个 `<details>`；结果摘要断言误写为「2 / 5」（实际只答对第 1 题） | 定位器改为 `.exercise-check-result__analysis`，结果断言改为 `1 / 5`；重跑通过 |
| 4 | `ExerciseView.test.ts` / `stores/exercise.test.ts` 共享夹具对象被前一用例写入 `check_result` 导致后续用例无「提交本题」 | 各用例改为浅拷贝 items 后挂载/加载，隔离测试夹具 |
| 5 | `VariantGenerationDialog.test.ts` 的 `WrongQuestion` 夹具缺新增必填 `exercise_id`，`vue-tsc` 报错 | 补 `exercise_id: "exercise-1"` |
| 6 | 结果为 ongoing 已判定题锁定后，`QuestionTutor` 仍以旧数据展示 | `ExerciseView` 将 `QuestionTutor` 的 key 改为 `${current.id}-${checkedResult ? "checked" : "pending"}`，判定后组件重建并按完整讲解重新加载 |
| 7 | 计划摘要构造使用 `**dict` 与 `dict[str, object]` 导致 mypy 报 `PlanDay` 参数类型不兼容 | 改为显式 `day/date/label` 关键字构造，mypy strict 通过（195 源文件） |
| 8 | 全量 E2E 首轮 6 项失败：`feedback`/`learning-report`/`tutor`/`wrong-review`/`generation` 仍使用 `page.once("dialog")` 等待原生确认框（现为站内 `ConfirmDialog`），`reference-questions` 仍断言旧的主观题提示文案 | 5 个 spec 改为点击站内弹窗按钮（提交整卷按是否存在未答弹窗自适应点击「仍要提交」；取消生成点「取消任务」；移出错题本点「移出错题本」），`reference-questions` 文案断言更新为新口径；管理端 `feedback`/`question-review` 的原生确认保持不动；全量重跑 28 项通过 |

## 4. 已知取舍与边界

- 单题判定成功后该题不可修改，且整卷不可放弃（与「判定即入账」一致）；活动补题期间允许切换模式但拒绝判定与整卷提交；主观题仅在整卷提交后由 Worker 参考评分，练习模式下不显示「提交本题」。
- 今日复习提交前不提供题内提示，避免泄露标准答案；错题卡片与作答页共享该练习提示额度（默认 10 次）。
- 助手 `explain_knowledge_point` 每次调用都走模型并用 `explain` 记录用量，未做额外缓存（与 `explain_question` 的缓存表不同，卡片不返回 `cached`）；`search_wrong_questions` 仅按题干关键词与课程/考点/错因筛选，不返回答案与解析。
- 管理端三个页面（审核、预置卷管理、预置卷编排）仍使用原生确认框，按设计不在本轮范围。
- `preset_paper_list` / `wrong_list` 卡片在 `items` 之外额外携带 `preset_papers` / `wrong_items` 别名字段，便于前端类型化渲染（不改变原 `items`/`total`/`empty_message` 契约）。

## 5. 验证结果（2026-12-30）

| 检查 | 命令 | 结果 |
|---|---|---|
| 后端全量 | `cd backend && ..\.venv\Scripts\python.exe -m pytest -q` | **872 passed**（892.04s，约 14 分 52 秒） |
| 后端静态检查 | `ruff check app tests alembic`；`mypy app` | 通过；195 个源文件通过 |
| 前端单测 | `cd frontend && npx vitest run` | 76 个文件 / 553 项通过 |
| 前端类型与构建 | `npm run type-check`；`npm run build` | 通过（仅既有单 chunk 体积提示） |
| Chromium E2E | `npx playwright test --trace off --output=test-results-e2e-20261230` | **28 passed**（3.6 分钟） |

补充数据点：
- 后端本轮新增/更新的定向测试：`tests/unit/test_learning_plan.py` 5 项、`tests/unit/test_assistant.py` 47 项（含白名单 10 工具、新参数校验与确定性路由）、`tests/unit/test_tutor.py` 8 项、`tests/integration/test_exercise_mode_migration.py` 1 项、`tests/integration/test_exercise_mode_api.py` 2 项、`tests/integration/test_practice_mode_api.py` 4 项（单题判定/整卷提交/放弃/模式/补题中/错题列表 `exercise_id`/题内提示已作答规则）、`tests/integration/test_assistant_api.py` 新增「计划与考点讲解」「预置卷与错题筛选」2 项并更新学情段断言；
- 前端本轮新增 `ConfirmDialog.test.ts` 5 项、`answerFormat.test.ts` 3 项；`ExerciseView.test.ts` 26 项、`stores/exercise.test.ts` 11 项、`WrongReviewView.test.ts` 26 项、`ExerciseResultView.test.ts` 8 项、`AssistantToolCard.test.ts` 15 项、`AssistantView.test.ts` 9 项；
- E2E 新增 `e2e/practice-mode.spec.ts`（练习模式逐题判定、答错默认展开解析、375px 无横向溢出、刷新恢复、考试模式切换、未答确认弹窗、整卷提交结果），`e2e/assistant.spec.ts` 新增「AI 学习助手生成一周学习计划卡片」，`e2e/exercise.spec.ts` 改用站内确认弹窗并断言未答题号列表；全量 28 项通过。

## 6. 结论

设计口径全部落地，发现的问题均已修复或确认属环境偶发；全量后端、前端与端到端回归通过，可快进合并到 `master`（`git push origin master` 需在沙箱外执行）。
