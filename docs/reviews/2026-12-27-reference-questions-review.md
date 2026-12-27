# 简答题与代码编写题支持独立审查与验证记录

日期：2026-12-27

范围：`docs/superpowers/specs/2026-12-27-reference-questions-design.md` 与 `docs/superpowers/plans/2026-12-27-reference-questions.md` 全量实现；分支 `codex/reference-questions`。

## 1. 审查方式

- 实现完成后由独立只读审查者通读设计、计划、迁移、后端领域/应用/存储/接口、前端 API/页面/组件/样式、测试与 E2E 脚本，不修改文件、不运行测试与服务；实现者按审查意见逐项修复并补充测试。
- 审查重点：迁移与模型约束、参考评分领域规则与严格解析、服务端 Embedding/LLM 重试与用量、Worker 领取/僵尸恢复/完成事务与幂等、提交与空作答语义、结果查询与重试权限、错题复习同步评分与 503 半状态、掌握度/归因/学习报告统计口径、导出领域/模板/DOCX/校验器、七题型全模块接入、前端轮询竞态与可访问性、测试覆盖与设计一致性。
- 实现阶段自查另修复：导出校验器对代码编写题答案卷仅统计 `参考代码：` 与 `参考要点：` 导致的“答案卷信息不完整”误报，改为按题项类型统计答案标记并禁止题目卷泄露参考要点/参考代码；补齐参考答案在预置卷/组卷页签的“AI 参考评分”提示标签与错题卡片的参考要点/代码块展示。

## 2. 审查结论

独立审查指出 **1 项高严重度问题、3 项中严重度问题**与 7 项低/记录项；高严重度问题与全部中严重度问题已修复并补充测试，低严重度项按下列处置落实或记录接受。审查确认无权限隔离、SQL 注入、XSS、迁移升降级、导出校验与前后端口径类未处理缺陷。修复后建议合并。

## 3. 问题处置表

| 严重度 | 问题 | 处置 |
|---|---|---|
| 高 | AI 助手 `generate_exercise` 默认题量 5 或 6 时把总题量均分给七种题型会产生 0 题题型，原样传入生成任务触发 `GenerationCountNotSupported`，工具必然失败，确认卡还会显示“简答题 0 题” | 在 `app/domain/assistant.py` 新增纯函数 `exercise_question_counts`，按固定顺序分配并省略 0 题题型；`assistant_service.py` 改用它；新增单元测试（总数 5/6/7/10、显式单题型与双题型）与集成测试 `test_generate_exercise_small_total_omits_zero_count_types`（确认卡与任务参数均无 0 题题型且确认成功） |
| 中 | `SqlAlchemyReferenceGradeStore.complete` 先把评分行改为 `completed`，随后在作答/题项缺失时直接 `return False`，事务正常提交留下“completed 但无分数/无副作用”的半状态 | 调整顺序：先锁定并校验评分行、作答记录与题项，任一缺失直接返回后再写入完成状态与副作用；在僵尸恢复/幂等集成测试中验证重复完成返回 `False` 且 `correct_count`、作答分数、预置卷统计不变 |
| 中 | 参考评分题提交时写入的 `is_correct=false` 占位会被掌握度滑窗读取；默认配置关闭时待评分/失败记录永远不会修正，污染后续客观题的 `window_rate`（同类问题也存在于归因近期正确率与掌握度概览 `answered_count`） | 新增共享 SQL 过滤 `app/infrastructure/scored_answers.py::scored_answer_filter()`（非参考评分题、评分完成、或无评分记录的空作答），统一用于掌握度 `_window_rate`、掌握度概览统计、归因近期作答与学习报告；新增集成测试 `test_pending_reference_answers_do_not_pollute_mastery_window_or_attribution`，构造“待评分参考题 + 客观题 + 空作答主观题”断言滑窗与归因只纳入已评分客观题与空作答错题 |
| 中 | 测试缺口：僵尸恢复、完成幂等、预置卷开练统计联动、LLM 非法输出二次调用、Embedding 失败路径、助手小题量 | 在 `tests/integration/test_reference_grading_api.py` 新增 4 项集成测试：非法 JSON 重试一次后完成（共 3 次调用、两题均 completed 且分数为 2/4）、Embedding 永久失败标记 failed 且不写错题/掌握度/正确数、僵尸记录 `attempts<2` 回退 `pending` 并完成 / `attempts>=2` 置 `failed`、预置卷 `preset_paper_attempts.correct_count/correct_rate(0.5)` 随完成更新与 `exercise_items.is_correct` 回写、重复 `complete` 幂等；另新增 `test_pending_reference_answers_do_not_pollute_mastery_window_or_attribution` 与助手小题量单测/集成测试 |
| 低 | Worker 僵尸阈值 180 秒与设计/计划 120 秒不一致 | 统一为 180 秒（覆盖单次 45 秒超时与最多两次调用），同步设计 §6.2 并说明理由 |
| 低 | 超时失败文案 `AI 参考评分超时，请稍后重试` 与通用失败文案不一致 | 删除 `TIMEOUT_MESSAGE`，僵尸超时与调用失败统一落 `AI 参考评分暂时不可用，请稍后重试`，结果页只展示通用文案 |
| 低 | Worker 完成评分只更新 `answer_records.is_correct/score`，未同步 `exercise_items.is_correct` | `complete` 同步写入 `item.is_correct = outcome.passed`；僵尸恢复集成测试断言该字段为 `true` |
| 低 | 结果页正确率分母为 `total − pending − failed`，与“共 Y 题”并列时存在“1/1 100% 但共 2 题”的歧义 | 保留“已评分题口径”（待评分/失败不判错也不进分母），存在未评分题时结果标题改为“答对 X 题 · 已评分 G 题 / 共 Y 题”，并同步设计 §7.1/§12.3 与 README；新增结果页断言 |
| 低 | 轮询最多 40 次、失败后不自动续排与“直到无待评分”文字略有差异 | 保留上限 40 次（约 60 秒）与失败转手动刷新，作为避免后台故障时无限轮询的产品取舍；同步设计 §12.3 与 README；重试成功后先清理旧轮询定时器再立即刷新，避免重试与定时轮询重叠 |
| 低 | 错题本卡片对参考评分题仅显示拼接的“参考要点：…；参考答案：…”纯文本，代码非等宽块 | 错题卡 `details` 改为结构化展示：`参考要点`列表 + 参考代码等宽块（`pre.result-code-block`）或参考答案文本；更新 `WrongReviewView.test.ts` 与 `e2e/reference-questions.spec.ts` |
| 低 | `ReviewEditDialog` 对非参考且非单选的客观题（多选/判断/填空/代码填空）仍沿用 A–D 单选编辑表单 | 该限制在本次变更前已存在，且设计风险表明确“其他题型行为不变，避免回归”；本次仅新增参考评分题专属编辑分支，后端 `ReviewPatch`/领域校验对不匹配的答案结构一律拒绝。记录为后续独立改进项，不扩大本次范围 |
| 低 | `attempt_models.py` 末尾重复 `ATTEMPT_METADATA = Base.metadata`；权重掌握度测试注释与断言不一致 | 删除重复定义；修正测试注释为“权重 0.5 折算后约 0.6（保留 3 位小数）” |

## 4. 审查确认无问题的关键项

- **迁移**：`0018_reference_grading` 升降级对称，`questions` 与 `preset_papers` 约束与原迁移 0005/0011 兼容；`reference_grades` 约束、外键级联与索引完整。
- **领域规则**：严格 JSON 解析拒绝浮点/布尔/越界/额外字段/空理由；余弦相似度对零向量安全；阈值命中用未舍入值、展示值 3 位 `ROUND_HALF_UP`；`score/5` 3 位小数、`>=3` 达标。
- **事务与并发**：领取、完成、超时恢复、重试重置、错题复习写入均使用行锁或 `FOR UPDATE SKIP LOCKED`；提交幂等重放不重复建评分行；失败/待评分不写错题、掌握度与归因；错题复习同步评分在事务外调用模型，失败 503 不消费幂等键。
- **全模块接入**：七题型固定顺序与领域常量替换覆盖自动组卷/手动增改/补题/预置卷/推荐/变式/AI 助手/审核；既有客观题回归断言保留并全部通过。
- **导出**：HTML/DOCX 题目卷主观题留作答区；答案卷输出参考要点列表、参考答案/参考代码（等宽字体）与解析/考点；DOCX 校验器按题项类型校验答案标记；题目卷不包含答案、解析、考点、参考要点或参考代码。
- **前端**：轮询 `serial` 丢弃旧响应、卸载清理定时器、草稿 `text.trim()` 判定已答、代码编写题 `spellcheck=false` 与不执行代码说明、错题复习与审核参考评分题渲染/编辑、无金额/免费/付费文案，统一“AI 参考评分，非教师评分”；样式使用 `minmax(0,1fr)`、`overflow-x:auto` 与断点降级，1366/375/320 无横向溢出。
- **范围**：不执行学生代码、不做沙箱/判题机、不做教师评分与人工改分；未触碰 `docs/imports/` 与 `前端概念稿/`。

## 5. 最终验证结果

- 后端静态：`ruff check app tests alembic` 通过；`mypy app` 通过（192 个源文件）。
- 后端全量：`pytest tests -q --basetemp=.../full_final2` **822 项通过**（853.66s；含新增领域、迁移与集成测试）。
- 前端：`npm run build`（含 `vue-tsc --noEmit`）通过；Vitest 73 个文件 / 480 项通过；新增 `ExerciseResultReferenceView.test.ts` 6 项并扩展作答页/错题复习/生成表单/审核编辑与详情测试。
- Chromium E2E：24 项全部通过（2.6 分钟；独立端口 `5273/8100` 与测试库运行，结束后恢复 `.local/run/processes.json` 并删除临时备用配置与测试产物）；新增 `e2e/reference-questions.spec.ts` 覆盖生成七题型中的参考评分题→作答→提交→结果页轮询到 AI 参考评分（4/5 达标与 2/5 待加强）→错题本结构化展示参考要点与代码块→管理员审核队列按题型筛选并打开参考评分题详情，以及 1366/375/320 三档视口无横向溢出。
- `git diff --check` 通过；`docs/imports/`、`前端概念稿/`、`.local/` 未暂存。
