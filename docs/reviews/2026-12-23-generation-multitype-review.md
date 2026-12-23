# 生成模块多题型与题量补全审查报告

日期：2026-12-23

审查范围：`codex/generation-multitype` 分支，自基线 `5f3f8af` 起的全部变更，包括生成提示词与目标题型展开、仓储与接口的题型题量校验、前端生成表单与作答页多题型适配、确定性假模型测试适配、端到端用例，以及相关文档同步。

## 审查结论

- 结论：**通过**，可以快进合并到 `master`。
- 独立审查者给出的初始结论为“有条件通过”：P0 1 项（提交内代码填空提示词示例与单测断言不一致）在审查期间已由工作区修复，随后提交；P1 无；P2 4 项已全部处理。
- 后端全量测试、静态检查与类型检查通过；前端单测、类型检查与构建通过；浏览器端到端 11 项通过；真实 DeepSeek Flash 15 题混合冒烟完成并如实记录。
- 本阶段未新增数据库迁移（`questions.type` 检查约束与判分链路已支持五种客观题）；未引入 `deepseek-flash` 之外的模型。

## 设计一致性逐项核对

| 设计要求 | 实现与证据 | 结论 |
|---|---|---|
| `question_counts` 支持五种客观题 | `generation_store._prepare_command`、`generation_ports`、`generation_schemas` 与前端 `OBJECTIVE_QUESTION_TYPES` 一致 | 符合 |
| 单题型 1–20、总量 5–20 | 仓储层校验单题型整数 1–20（拒绝布尔）、总和 5–20；Pydantic 拦截非整数、空字典、缺字段 | 符合 |
| 非法输入返回专用错误码与文案 | 题型非五种返回 `GENERATION_TYPE_NOT_SUPPORTED`，数量越界返回 `GENERATION_COUNT_NOT_SUPPORTED`，结构错误返回 `VALIDATION_ERROR` | 符合 |
| 题型展开固定顺序 | `single_choice → multiple_choice → judge → fill_blank → code_fill`，与仓储参数顺序、前端提交顺序一致；旧单选任务兼容解析 | 符合 |
| 单题题型与目标不一致按结构失败重试 | 模型输出 `type` 与目标题型不符时按结构失败重试最多 3 次，仍失败记单题失败；变式反馈仍为“与原题一致” | 符合 |
| 提示词版本与五题型规则 | `generation.objective.v3` 按题型生成规则与输出示例；`selfcheck.v2` 增加五题型核对要点；评分卡保持 `scorecard.v1` 与 4.0 阈值 | 符合 |
| 前端生成表单 | 默认单选 15 题、其余 0；五行 0–20 输入与合计提示；合计或单项不合法时禁用提交；只提交大于 0 的题型 | 符合 |
| 作答页多题型 | 题型标签中文化；代码填空使用等宽多行 `textarea`，填空保持单行输入；`blanks` 提交结构不变 | 符合 |
| 窄屏无横向溢出 | 修复完成页题干预设超宽时的网格溢出；混合题型端到端用例补充 1366/375/320 表单与 375/320 作答页断言 | 符合 |
| 幂等与请求哈希 | 请求哈希覆盖完整 `question_counts`；同键不同配比返回 `409 IDEMPOTENCY_KEY_CONFLICT` | 符合 |
| 约束与依赖 | 仅 `deepseek-flash`；注释与文案中文；不触碰 `docs/imports/`；未新增迁移 | 符合 |

## 独立审查发现与处理

独立审查者只读检查了设计文档、实施计划与 `git diff master...HEAD`，运行了 `git diff --check` 与 `git status --short`，未修改任何文件。

| 级别 | 发现 | 处理 |
|---|---|---|
| P0 | 代码填空输出示例题干只有 1 个 `____`，`blank_answers` 却给 2 组，且单测断言与实现不一致 | 已改为单组 `[["1","int('1')"]]`，新增 `test_fill_prompt_example_blank_count_matches_answers` 参数化用例验证填空/代码填空示例空格数与答案组数一致 |
| P2 | `GenerationForm.vue` 使用 `generation-form-row--single` 但样式未定义，难度行桌面端只占半宽 | 已补 `.generation-form-row--single { grid-template-columns: minmax(0, 1fr); }` |
| P2 | 缺少总量 20 与单题型 20 被接受的上界正向用例 | API 新增 `test_accepts_lower_and_upper_bound_question_totals`（5 与 20 均 202，校验参数与目标题量）；仓储新增 20 题接受断言 |
| P2 | 填空/代码填空规则未写“每空至少两个等价写法（如有）”与建议 1–4 空，与设计风险应对不一致 | 已在 `_TYPE_RULES` 补齐该表述与 1–4 空建议 |
| P2 | `_expand_question_types` 未校验单题型 ≤20，异常任务若 target 与配比同时超过 20 会被展开 | 已补充 `count > 20` 拒绝并新增 `test_single_type_over_twenty_is_rejected_even_when_total_matches` |

审查者因只读限制未执行的验证（pytest、ruff、mypy、前端测试、构建、Playwright、真实模型冒烟）已由本次作者完整执行，结果见下方验证矩阵。

## 过程中自测修复

1. **确定性假模型混合题型语义去重误判**：不同题型的假模型题干高度相似，触发语义去重导致混合任务缺题；已按题型与题目序号生成差异化题干（含摘要片段），仅影响测试/开发用假模型，`test_question_generation`、`test_generation_worker` 等回归通过。
2. **375px 横向溢出**：完成页 `.ready-question-list` 与错题页列表的隐式网格轨道被长题干（含不可断行的英文摘要）撑宽。已为列表容器设置 `grid-template-columns: minmax(0, 1fr)`，为 `.ready-question` / `.attribution-panel` 补 `min-width: 0`，并为题干与诊断文本补 `overflow-wrap: anywhere`，同步加固作答页、结果页、变式弹窗、审核详情的题干换行。

## 真实 DeepSeek Flash 冒烟

- 环境：本机开发库 `workbook_agent_dev`，真实 DeepSeek Flash（模型 `deepseek-flash`）与真实豆包 Embedding，后端与独立 Worker 通过 `.local/env.local` 启动。
- 请求：课程「Python 程序设计」，考点「for 循环与遍历」「break、continue 与循环 else」，题型配比单选 3 / 多选 3 / 判断 3 / 填空 3 / 代码填空 3（共 15 题），难度自动，认知层次留空由考点默认决定。
- 结果：任务 `partially_succeeded`，成功 12 题、失败 3 题，题量目标与练习实际题量一致为 12。
- 成功题型分布：单选 3、多选 2、判断 3、填空 2、代码填空 2。
- 失败明细：`GENERATION_SCHEMA_FAILED` 1 题（第 6 题，多选，模型输出未通过结构校验）；`GENERATION_SELFCHECK_FAILED` 2 题（第 12 题填空、第 14 题代码填空，答案自检未通过）。
- 耗时：任务创建至终态约 47.6 秒（15 题目标，未改默认超时）。
- 用量：输入 Token 33960、输出 Token 9889、缓存命中输入 Token 9728；`model_usages` 记录模型均为 `deepseek-flash`；提示词版本 `generation.objective.v3` / `selfcheck.v2` / `scorecard.v1`。
- 费用：本地 `LLM_INPUT_PRICE_YUAN_PER_MILLION` / `LLM_OUTPUT_PRICE_YUAN_PER_MILLION` 仍为 `0`，任务 `cost_yuan` 记录为 `0.0`，不代表模型免费（沿用既有已知限制，按账号实际价格更新环境变量即可，无需改代码）。
- 质量说明：15 题中 3 题被自动质量闸门拦截（20%），未产生残题，任务按部分成功收口；真实模型输出波动由 Schema、去重、自检、评分卡与单题失败隔离兜底，未放宽阈值。

## 验证矩阵

以下结果来自最终提交状态（`6c4d904`）的新鲜执行：

- 后端全量测试：`401 passed`，命令 `python -m pytest -q`。
- 后端静态检查：`ruff check app tests alembic` 通过。
- 后端类型检查：`mypy app` 通过，检查 94 个源文件。
- 前端单元测试：`125 passed`，共 32 个测试文件。
- 前端类型检查：`npm run type-check` 通过。
- 前端生产构建：`npm run build` 通过。
- 浏览器端到端：`11 passed`，覆盖五题型混合生成与作答、三档视口无横向溢出。
- 真实模型冒烟：15 题五题型混合任务 12 题成功、3 题按闸门拒绝，47.6 秒终态。
- 本地服务：冒烟脚本在结束时已终止后端与 Worker，无残留进程。

## 已知范围与限制

- 按既有约定仍为 Native 本地开发，不含 Docker Compose 部署。
- 真实冒烟每批 15 题约 2 成题目会被自动校验拒绝，任务以 12 题部分成功收口；这是质量闸门正常取舍，不是缺题 Bug。
- 真实模型费用单价在本地环境未配置（为 0），费用统计需另行配置单价后才具备金额意义。
- 新题型在真实答题链路的等价答案覆盖仍依赖模型输出质量，自检与后续题目反馈继续兜底。
- 薄弱点推荐模块尚未开发，下一步按流程先修订推荐设计文档（去掉 10 题单卡特例，复用本次生成口径）再实施。

## 合并建议

无未解决的 P0 或 P1 问题，P2 全部处理完毕。建议将 `codex/generation-multitype` 提交推送后以快进方式合并到 `master`，保持工作区干净（仅保留未跟踪且约定不触碰的 `docs/imports/`）。
