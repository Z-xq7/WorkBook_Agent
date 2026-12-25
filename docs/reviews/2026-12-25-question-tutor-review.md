# 题内三级提示与追问审查与验证记录

日期：2026-12-25
分支：`codex/question-tutor`（设计/计划提交 `d9dffa6`，自 `master` 拉出）
依据：`docs/superpowers/specs/2026-12-25-question-tutor-design.md`、`docs/superpowers/plans/2026-12-25-question-tutor.md`

## 1. 独立只读审查结论

独立只读审查通读分支改动、设计与仓库约定，未发现阻断级问题（答案泄露、越权、密钥泄露、费用展示等均未发现），但提出 1 项高风险、6 项中风险与 2 项低风险。审查确认以下方面无问题：

- 答案伦理：`build_tutor_hint_messages` 与 `hint` 模式 `build_tutor_ask_messages` 均不拼接 `answer`/`analysis`；进行中练习响应、落库回合与 Prompt 单测均断言不含答案/解析标记；他人练习/题目统一 404 隐藏；
- 次数、并发与保护：每卷 10 次与每题 5 轮口径、重复查看已解锁内容不扣次、三级顺序解锁与跳级拒绝、会话级 `pg_try_advisory_lock` 覆盖“计数→模型→落库”并在 `finally` 释放、缓存命中不写模型用量、失败不写记录、月度官方成本汇总包含 `feature IN ('assistant','tutor')`、自定义模型不受保护限制；
- 接口与迁移：严格 Schema、错误码映射、`ResolvedLlm.close()` 在 `finally` 调用、`0015_question_tutor` 升级/降级/再升级与部分唯一索引、既有 `ai_response_cache` 的 `kind/level` 约束兼容；
- 前端其他方面：不出现金额/余额/免费/付费文案；IME 组合输入、回车发送、错误保留输入与已解锁内容、重试/加载/折叠状态、CSS `min-width:0` 与 `overflow-wrap`、680/420 断点适配未发现明显横向溢出。

## 2. 问题处置

| 级别 | 发现 | 处置 |
|---|---|---|
| 高 | `question_version` 取 `questions.version`，旧练习快照与新修订题目新快照可能同为版本 2；`context_hash` 不含快照内容，导致跨练习串用 `ai_response_cache` | `TutorRepository._build_detail` 生成规范化内容摘要 `context_digest`，`TutorContext` 增加字段；`tutor_context_hash` 纳入 `question_digest`（缺省兼容旧调用并补单测）；设计文档 §3.3/§8 同步；新增“修订后旧快照与新建练习同版本不串用缓存、快照内容优先于题库”集成测试 |
| 中 | `tutor_store` 过滤 `KnowledgePointRecord.is_active`，与设计“考点启用/停用均不限制”冲突，停用考点导致证据降级 | 移除 `is_active` 过滤；测试改为“停用考点仍返回证据”，另用快照引用不存在的考点编码验证降级为空证据 |
| 中 | `abandoned`/`preparing` 且无题条时先报 `TUTOR_QUESTION_NOT_FOUND` 而非 `TUTOR_NOT_AVAILABLE` | `load_context` 在归属校验后立即 `resolve_mode(exercise.status)` 拒绝不支持状态；补充 `preparing` 的 GET/ask 409 与无题条 `abandoned` 409 断言 |
| 中 | 快照字段为空字符串时用 `or` 回退到题库当前内容，违反“题目内容一律取快照” | `_snapshot_text` 改为字段存在且为字符串即采用（包括空串），仅缺失/类型不符时回退；新增快照 `analysis=""` 时完整讲解不回退题库修订的测试 |
| 中 | 追问 `max_length=200` 在 `strip()` 前执行，首尾带空白但正文 200 字被 422 拒绝 | `TutorAskRequest` 改为字段校验器内去空白后检查 1—200 字；补边界用例（去空白后 200 字通过校验，因未解锁提示返回 409） |
| 中 | 结果页多题各挂载一个面板，固定 `id="question-tutor-panel"` 导致重复 DOM id 与 `aria-controls` 指向错误 | 面板 ID 按 `questionId` 生成（`question-tutor-panel-${questionId}`），按钮 `aria-controls` 同步绑定；补单测断言 |
| 中 | 测试缺口：并发仅手工持锁、未测 `provider.chat` 失败/空输出、未测快照优先与模式切换、未测追问缓存命中 | 新增真实并发（首请求阻塞在生成阶段，第二请求 409 TUTOR_BUSY）、`LlmServiceError` 与空输出（`status='failed'`、错误码 `LLM_FAILURE`/`EMPTY_RESPONSE`、不写回合不扣次、固定中文文案）、提交后模式切换保留提示历史（hint→explain→ask）、追问缓存跨练习命中不新增用量；迁移测试补 `explain` 唯一约束、非 ask 行 `user_content` 非空与负 token 检查；前端补完整讲解直显、次数上限错误后同步状态、第 5 轮追问后动态禁用、唯一 id |
| 低 | 业务上限/模式变化错误后前端状态陈旧（多标签页提交或次数耗尽仍可重复点击），`result.mode` 与本地模式不一致时停留旧模式 | 增加 `STALE_STATE_CODES`（次数/追问/层级/未解锁错误）触发静默同步服务端状态并保留错误与输入；提示/追问返回模式与本地不一致时改为重新加载状态；补状态同步单测 |
| 低 | 模型返回空文本时先按 `status='success'` 记录用量，再抛“提示生成失败”，与固定文案口径不一致 | 空文本改记 `status='failed'`、`error_code='EMPTY_RESPONSE'`；自定义模型返回 `MODEL_UNAVAILABLE_MESSAGE`，其他模型返回 `MODEL_FAILURE_MESSAGE`；删除不再使用的 `GENERATION_FAILED_MESSAGE` 并补集成断言 |

## 3. 修复后新增/加强的验证

- 后端单元：`test_tutor.py` 8 项（提示层级与锁定/耗尽、hint/explain/ask 提示词答案隔离、上下文哈希含 `question_digest`、确定性假模型输出、配置边界）。
- 后端集成：`test_tutor_api.py` 15 项（归属与模式/状态优先级 409、参数严格校验与追问首尾空白 200 字边界、L1—L3 顺序解锁与复用不扣次、追问 5 轮上限、每卷 10 次上限、提交后完整讲解与缓存复用、简化快照/版本/快照摘要缓存隔离、追问缓存命中不新增用量、真实并发 TUTOR_BUSY、手工持锁 TUTOR_BUSY、自定义模型与平台月度保护、模型解析失败/调用失败/空输出不扣次并记录用量、停用考点保留证据、缺失考点降级、提交后 hint→explain 模式切换并保留提示、结果接口 `question_id`）。
- 后端迁移：`test_tutor_migration.py` 1 项（`0014→0015` 建表与降级再升级、hint/explain/ask 部分唯一索引、kind/mode/level/turn 与 `user_content`、token 非负检查、数据保留）。
- 前端单测：`api/tutor.test.ts` 4 项（路径/方法/请求体与结构校验失败）；`components/QuestionTutor.test.ts` 15 项（折叠按需加载与重试、L1—L3 与全部解锁、证据与缓存标签、完整讲解直显与生成、追问锁定/空输入/IME/回车发送、5 轮上限动态禁用、次数用尽、保护/模型错误设置链接与输入保留、普通错误无链接、生成中文案、唯一面板 id、次数上限错误后同步状态）；`ExerciseView.test.ts` 与 `ExerciseResultView.test.ts` 扩展挂载、题目切换重置与 `question_id` 传递。
- E2E：`frontend/e2e/tutor.spec.ts` 1 项（生成 5 题练习 → 展开题内提示 → L1/L2/L3 与追问无答案/解析泄露且次数递减 → 三档视口无横向溢出 → 提交 → 结果页完整讲解与追问 → 三档视口无横向溢出）。

## 4. 最终验证结果

- 后端 `pytest -q --basetemp=E:/WorkBook_Agent/.local/pytest_full_tmp/tutor_full_final`：**686 项通过**（新增 24 项：领域单测 8、接口集成 15、迁移 1；其余为既有基线回归）；
- 后端 `ruff check app tests alembic`：通过；
- 后端 `mypy app`：153 个源文件通过；
- 前端 `npm test -- --run`：54 个文件、**318 项通过**；
- 前端 `npm run type-check` / `npm run build`：通过（CSS 118.43 kB、JS 475.06 kB）；
- 前端 `npx playwright test --trace off`：**18 项通过**（新增题内提示 E2E 1 项，其余 17 项基线回归通过）；
- 迁移 `0015_question_tutor` 升级/降级/再升级与约束测试通过。

## 5. 已知取舍与后续

- 每卷次数按 `question_tutor_turns` 行数统计：同一用户同一练习内提示、完整讲解与追问共享 10 次；命中全局缓存的新请求仍落回合并计 1 次（重复查看已解锁内容不计次），与设计 C2 一致。
- 平台月度保护复用 AI 助手阈值与固定文案；自定义模型不参与保护，但失败与空输出返回 `TUTOR_MODEL_UNAVAILABLE` 且不扣次数。
- 题内提示内容不做人工审核或缓存管理页面；错题本、复习页不接独立入口；不做 SSE 流式与简答题提示，与设计非目标一致。
- 个别网关/模型返回空白文本被按失败计用量并提示固定文案，不写回合、不扣次数。
- `docs/imports/` 为用户本地目录，全程未暂存、未修改、未提交；`.local/` 未纳入版本控制。
