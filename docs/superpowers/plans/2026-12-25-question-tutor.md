# 题内三级提示与追问实施计划

依据 `docs/superpowers/specs/2026-12-25-question-tutor-design.md`，分支 `codex/question-tutor`（自 `master` 拉出）。后端命令在 `backend/` 下执行（`../.venv/Scripts/python.exe -m pytest -q --basetemp=E:/WorkBook_Agent/.local/pytest_full_tmp`、`../.venv/Scripts/python.exe -m ruff check app tests alembic`、`../.venv/Scripts/python.exe -m mypy app`），前端在 `frontend/` 下执行。

## Task 1：领域规则、提示词、确定性假模型与单测
- `app/domain/tutor.py`：提示层级/标签、模式判定、level 校验、次数与追问限制错误类及文案。
- `app/application/tutor_prompts.py`：`TUTOR_PROMPT_VERSION`、`build_tutor_hint_messages`（L1/L2/L3）、`build_tutor_explain_messages`、`build_tutor_ask_messages`、`tutor_context_hash`；hint 模式不拼接答案/解析。
- `app/core/config.py` 与 `.env.example`：`tutor_exercise_limit`、`tutor_followup_limit` 及校验。
- `infrastructure/deterministic_llm.py`：支持 `tutor_hint`/`tutor_explain`/`tutor_ask` 确定性输出且 hint 不含答案。
- `tests/unit/test_tutor.py`：领域规则、提示词答案隔离、上下文哈希、假模型。

## Task 2：迁移、存储与共享保护口径
- `alembic/versions/0015_question_tutor.py`、`infrastructure/tutor_models.py`：`question_tutor_turns` 表、约束、部分唯一索引、降级。
- `infrastructure/tutor_store.py`：练习/题条快照与题目版本读取、回合读写与计数、`ai_response_cache` 读写、`model_usages`/`embedding_usages` 写入（`feature='tutor'`）。
- 共享月度保护：官方成本汇总包含 `feature IN ('assistant','tutor')`。
- `tests/integration/test_tutor_migration.py`：升级/降级/再升级、约束与部分唯一索引、数据保留。

## Task 3：服务、接口与集成测试
- `app/application/tutor_ports.py`、`question_tutor_service.py`：归属/状态/模式校验、咨询锁、级别/次数/追问限制、证据检索、模型解析与保护、缓存、落库、用量；错误类映射。
- `interfaces/http/tutor.py`、`tutor_schemas.py`、`errors.py`、`dependencies.py`：`GET /exercises/{id}/tutor`、`POST /questions/{id}/hint`、`POST /questions/{id}/ask` 与依赖装配。
- `tests/integration/test_tutor_api.py`：状态与归属、L1/L2/L3 解锁与答案伦理、提交后完整讲解、追问限制、每卷次数、缓存命中与版本失效、并发锁、自定义模型/平台保护/失败不扣次、用量记录。

## Task 4：结果条目补充 question_id
- `application/exercise_ports.py`、`infrastructure/exercise_store.py`、`interfaces/http/exercise_schemas.py`：结果题条返回 `question_id`；回归结果接口测试。

## Task 5：前端 API、组件与页面接入
- `frontend/src/api/tutor.ts`、`api/tutor.test.ts`。
- `frontend/src/components/QuestionTutor.vue`、`QuestionTutor.test.ts`：折叠加载、L1-L3、完整讲解、追问历史/输入/上限、错误与模型设置链接、次数显示、AI 标识、IME 组合输入处理。
- `api/exercises.ts`、`views/ExerciseView.vue`、`views/ExerciseResultView.vue` 及对应测试：接入组件、题目切换重置、结果字段兼容。
- `styles/base.css`：响应式样式，1366/375/320 无横向溢出。

## Task 6：E2E、全量回归、审查与文档
- `frontend/e2e/tutor.spec.ts` 或扩展练习 E2E：作答页三级提示与答案不泄露、提交后完整讲解与追问、三档视口。
- 全量后端 `pytest`、ruff、mypy；前端 `npm test -- --run`、`type-check`、`build`；`npx playwright test --trace off`。
- 独立只读审查并修复；`docs/reviews/2026-12-25-question-tutor-review.md`；同步 `README.md`、`docs/开发交接文档.md`、`.workbuddy/memory/2026-12-25.md`；`git diff --check`，确认不暂存 `docs/imports/` 与 `.local/`，提交并 `--ff-only` 合并 `master` 推送。
