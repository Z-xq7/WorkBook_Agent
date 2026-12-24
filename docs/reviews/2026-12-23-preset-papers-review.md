# 预置练习册模块审查报告

日期：2026-12-23

审查范围：`codex/preset-papers` 分支自 `master`（`12640ab`）起的全部变更，包括提交 `6bda3ef`、`81c3d34`、`ff1920f`、`3da64a5`、`15ca0b3` 与审查修复提交：预置卷领域规则与单元测试、三表迁移 `0011_preset_papers`、练习快照复用与 attempt 回写、持久化存储（书架、详情、开练幂等、有效性修复、管理端 CRUD/校验/上架/下架/复制）、HTTP 接口与管理端候选查询、前端书架/详情/管理列表/编排页/作答来源标签、端到端用例，以及设计、README、交接文档同步。

## 审查结论

- 结论：**修复后通过**，可以快进合并到 `master`。
- 独立只读审查结论为“修复后合并”：无 P0，发现 2 项 P1、6 项 P2 及 1 项设计内部口径矛盾。2 项 P1 已补代码与测试，6 项 P2 与设计口径已全部处理并补测。
- 修复后全量验证：后端 `pytest -q` 492 passed、Ruff 通过、mypy 通过（115 个源文件）；前端 Vitest 42 个文件 208 项通过、type-check 通过、生产构建通过；浏览器端到端 14 项通过（`npx playwright test --trace off`）。
- 本模块新增迁移 `0011_preset_papers`（三张新表，独立迁移测试覆盖升级/降级/再升级往返）；预置卷开练不调用模型；未触碰 `docs/imports/`，无密钥或 `.local/` 被跟踪。

## 设计一致性逐项核对

| 设计要求 | 实现与证据 | 结论 |
|---|---|---|
| 数据模型与迁移（4） | `0011_preset_papers` 建 `preset_papers`、`preset_paper_items`、`preset_paper_attempts` 及全部检查约束、外键、唯一约束与索引；`downgrade` 逆序删除；新增 `backend/tests/integration/test_preset_paper_migration.py` 断言升级后表/索引/约束存在、降级到 `0010_variant_parent` 仅移除三表相关对象且既有表保留、再升级恢复（审查 P1 补测） | 符合 |
| 卷种与配置（5.1） | 四类卷种字段组合、默认题量 15/20/15/30、默认时长题量×2、配比 0–100 合计 100、模拟卷固定 50/35/15、题量 5–30、时长 1–600、排序 0–9999；非法配置返回 `422 PRESET_PAPER_SCOPE_INVALID`/`VALIDATION_ERROR` | 符合 |
| 范围解析（5.2） | 课程、章节、考点必须存在、启用且归属课程；章节卷取章节下启用考点；范围失效由管理端保存/更新/复制返回 `422 PRESET_PAPER_SCOPE_INVALID`，发布以校验报告 `scope_unavailable` 体现（审查后统一口径与实现）；学生详情/开练修复后转 `maintenance` 或报 `409 PRESET_PAPER_UNAVAILABLE` | 符合（审查后统一设计口径） |
| 内容校验（5.3） | 纯计算领域函数 `validate_preset_paper`：题量、覆盖（考点专项 80%、章节全考点、题型专练一致、模拟卷无额外约束）、难度偏差 ≤0.10、卷内去重（同 ID/哈希/余弦 0.85）、可用性（存在/删除/课程/题型/非共享/版本/缺少主考点，审查后新增 `primary_kp_missing`）、范围；`issues` 顺序与固定中文文案；单元测试覆盖边界 | 符合（审查后新增缺少主考点原因） |
| 有效性修复与自动替换（5.4） | `_repair_locked` 行锁下加载范围、条目与题目状态；范围失效标记不替换；失效题按同主考点同难度从批量候选池选替换并写 `add_way='replaced'`；无候选或范围失效时已上架卷转 `maintenance`；版本、`last_validated_at`、审计 `auto_replace` 与 `validate`；修复在事务提交后由外层决定抛 409/422（审查 P2-6 后 `_create_exercise_locked` 不再事务内抛错） | 符合（审查后修复提交回滚缺陷） |
| 混合追加薄弱题（5.5） | `append_weak_count` 0–10 默认 5；`>0` 复用 `load_paper_data` + `build_paper(prerequisite_links={}, existing_candidates=...)`，排除预置题与重复/相似候选，`type_drill` 限定同题型；预置题在前、追加题标 `personal_weak`；`mode=hybrid/preset`；追加数不足按实际落库；单元与集成测试覆盖 | 符合 |
| 开练快照与幂等（5.6） | 操作 `preset_paper.start`，请求哈希规范化 `paper_id` 与 `append_weak_count`；咨询锁 + 幂等记录行锁 + 卷行锁；同键同哈希重放首次快照、不同哈希 409、过期覆盖；`201` 响应字段完整；快照新增 `paper_source`（`preset`/`personal_weak`），练习 `source=preset_paper`、`offline_mode=true`、`kp_scope_hash=NULL`；无新模型调用 | 符合 |
| 提交回写与进度（5.7） | `submit` 同事务按 `exercise_id` 回写 attempt 的 `correct_count`、`correct_rate`（审查 P2-3 改为 `ROUND_HALF_UP` 四舍五入到三位小数）、`duration_ms`、`finished_at`；`abandon` 不回写；书架/详情按 `attempt_count`、`completed`、`latest_attempt`、`latest_score`、`active_exercise_id` 聚合；列表固定 3 次查询；前端进度文案支持“已放弃”（审查 P2-5） | 符合（审查后修复舍入与已放弃展示） |
| 管理端接口（6.2） | 创建草稿、详情、更新（已上架 409；版本冲突 409；保留原题版本与 `add_way`）、删除（已上架或已有 attempt 409）、复制（审查 P1 补锁定与范围校验，无效 422 `PRESET_PAPER_SCOPE_INVALID`；默认追加“（副本）”并截断 128）、发布（版本校验→修复→校验通过才发布，否则提交修复后 422 `PRESET_PAPER_INVALID`）、下架、校验（200 返回报告与修复计数）、审计；`/admin/questions` 仅五种客观题枚举筛选（审查 P2-8 非法值 422） | 符合（审查后补复制校验与枚举校验） |
| 错误码与详情字段（6.3、6.4） | `errors.py` 注册全部预置卷异常映射与 `details.question_ids`/`details.issues`；`ExerciseItemView` 增加可选 `paper_source`；`dependencies.py` 工厂与 `app.py` 路由注册；错误码表与设计 6.4 一致（审查后统一范围失效在保存/更新/复制与发布两种口径） | 符合（审查后统一设计口径） |
| 前端书架与详情（7.2、7.3） | `/preset-papers` 加载/失败/空态、课程/卷种/难度/搜索筛选与分页、卡片元数据/进度/入口；`/preset-papers/:id` 元数据、范围标签、题目预览（不含答案解析）、修复提示、追加开关与题量校验、幂等键按条件变化轮换/失败复用/`PRESET_PAPER_UNAVAILABLE` 重载、成功跳转；进度支持进行中/已完成/已放弃/尚未练习；单测与 E2E 覆盖三档视口无溢出 | 符合（审查后补已放弃展示） |
| 管理列表与编排页（7.4、7.5） | `/admin/preset-papers` 筛选、卡片、校验/上架/下架/复制/删除及确认；`/new` 与 `/:id` 元数据表单、卷种条件、候选筛选分页、已选排序/移除、保存/更新、校验并更新、版本冲突重载、已上架只读提示与复制改卷；审查 P2-4 原因枚举中文映射、P2-7 编辑态 touched 初始化/切换清空隐藏字段/校验覆盖前确认 | 符合（审查后修复交互问题） |
| 作答来源标签（7.6） | `ExerciseView.vue` 在 `paper_source` 存在时显示“预置题”/“个人薄弱题”，非预置卷为空不显示；类型与单测、E2E 覆盖 | 符合 |
| 样式与响应式（7.7） | 样式追加在既有 CSS 变量体系，`@media (max-width: 960px/680px)` 单列/换行；Playwright 在 1366/375/320 三档断言 `scrollWidth <= innerWidth` | 符合 |
| 测试与验收（8） | 单元 `test_preset.py`、集成 `test_preset_paper_api.py` 与迁移测试、前端各视图/API/工具单测、E2E `preset-paper.spec.ts`（题型专练 100/0/0 校验通过上架→学生书架筛选/详情→混合追加 5 题→逐题来源标签→提交成绩→历史→书架进度→三档视口无溢出）；全量回归与迁移往返通过 | 符合 |
| 依赖与规范 | 注释、文档、用户文案为简体中文；功能名称与文案尽量不含“与/和/及、”；不调用模型、无新依赖；`git diff --check` 干净 | 符合 |

## 独立审查发现与处理

独立审查者只读检查了设计文档、实施计划与分支差异，未修改文件、未重跑测试。

| 级别 | 发现 | 处理 |
|---|---|---|
| P1 | `preset_paper_store.py` 的 `copy` 未使用行锁且未校验范围，违反设计 5.2“复制遇到范围失效返回 422 `PRESET_PAPER_SCOPE_INVALID`” | `copy` 改为 `_lock_paper` 并调用 `_load_scope_for_record`，范围无效抛 `PresetPaperScopeInvalid`（固定中文文案）；新增集成测试 `test_copy_rejects_invalid_scope` 覆盖停用考点与停用章节后复制返回 422 及文案；同步设计 5.2 与 6.4 |
| P1 | 缺少 `0011_preset_papers` 迁移的独立测试，交接 10.1 与设计 8.5 要求升级/降级/再升级往返 | 新增 `backend/tests/integration/test_preset_paper_migration.py`：升级 `head` 断言三表、五个显式索引与关键约束存在；降级到 `0010_variant_parent` 断言三表/索引/约束移除且既有表仍在；再次升级 `head` 断言恢复 |
| P2 | `exercise_store.submit` 的 `round(Decimal(...), 3)` 为 `ROUND_HALF_EVEN`，与设计 5.7“四舍五入”不符（如 `1/16` 得 `0.062`） | 领域层新增 `attempt_correct_rate(correct, item_count)`，使用 `Decimal.quantize(..., ROUND_HALF_UP)`；`submit` 改为调用该函数；单测覆盖 `0/5`、`3/5`、`1/16→0.063`、`1/3`、`2/3`、`5/5` 与非法入参；同步设计 5.7 文案 |
| P2 | 编排页校验报告直接展示 `high_similarity`、`deleted` 等内部枚举，违反“以中文展示内部枚举”约定 | `presetDisplay.ts` 新增 `presetDuplicateReasonLabel` 与 `presetAvailabilityReasonLabel` 中文映射（含 `primary_kp_missing`），编排页改用映射函数；更新原单测断言并新增 `presetDisplay.test.ts` 覆盖标签与回退文案 |
| P2 | 书架/详情进度未处理“放弃练习”，设计 5.7 要求显示“已放弃” | `presetProgressText` 在无进行中、未完成且 `latest_attempt.exercise_status='abandoned'` 时返回“已放弃”；新增工具单测与书架单测 `最新练习已放弃且未完成时显示已放弃`；同步设计 7.2 |
| P2 | 开练在事务内遇到题目明细或主考点缺失直接抛 `PresetPaperUnavailable`，会回滚 `_repair_locked` 的替换/下架；同时 `availability_reason` 未把缺主考点判为不可用 | 领域层新增 `AvailabilityReason.PRIMARY_KP_MISSING`（label“题目缺少主考点”），`availability_reason` 在版本检查后判定主考点关联缺失；校验报告与自动替换据此识别失效题并转 `maintenance`；`_create_exercise_locked` 改为返回 `None` 而非在事务内抛错，`start` 提交后再抛 409。新增单测原因用例与集成测试 `test_missing_primary_kp_is_unavailable_and_keeps_repair`（已上架卷开练 409 后行状态为 `maintenance`、版本递增、无 attempt；草稿校验返回对应不可用文案）；同步设计 5.3、5.4 |
| P2 | 编排页编辑已有卷时 `targetTouched`/`estTouched` 固定为 true，切换卷种不回填默认题量；切换课程/卷种不清空被隐藏的章节/考点/题型；校验并更新覆盖未保存改动无提示 | `applyDetail` 重置 touched 标志；`onKindChange` 按新卷种清空不适用的考点/章节/题型，`onSubjectChange` 清空章节/考点及候选考点筛选；新增基于表单快照的 `hasLocalChanges`，校验并更新前 `window.confirm` 确认覆盖。新增编排页单测覆盖编辑态切换课程/卷种后的提交载荷与确认分支；同步设计 7.5 |
| P2 | `/api/v1/admin/questions` 的 `question_type` 接受任意字符串，非法值返回 200 空集 | 接口参数改为五客观题字面量类型 `ObjectiveQuestionType`，非法值由 FastAPI 返回 `422 VALIDATION_ERROR`；集成测试补充 `short_answer` 与 `bogus` 返回 422 断言；同步设计 6.2 |
| 设计口径 | 设计 5.2 写“保存/更新/复制/发布遇到范围失效返回 `422 PRESET_PAPER_SCOPE_INVALID`”，与 6.2 发布流程及 6.4 错误码表“发布未通过校验统一 `422 PRESET_PAPER_INVALID`（`details.issues`）”矛盾 | 统一为：保存、更新、复制范围失效返回 `422 PRESET_PAPER_SCOPE_INVALID`；发布时范围失效按校验问题 `scope_unavailable` 处理，提交修复后返回 `422 PRESET_PAPER_INVALID`（`details.issues`）。实现与既有测试按 6.2，已同步设计 5.2 与 6.4 |

## 过程中自测修复

1. **E2E 范围断言修正**：首版端到端用例断言 `type_drill` 范围文案为“全课程”，实际后端返回该课程全部启用考点标签（设计 7.3 即要求最多全部列出）；改为断言两个考点名称标签，重跑通过。
2. **E2E 强断言**：开练响应对 `mode` 与追加数由条件断言收紧为严格断言 `appended_count=5`、`mode=hybrid`、`item_count=10`；用本地 asyncpg 查询确认落库 `correct_count=10`、`correct_rate=1.000`。
3. **迁移测试隔离与 URL 协议**：asyncpg 不接受 `postgresql+asyncpg://`，迁移测试统一转换为 `postgresql://` 连接；沿用 `empty_test_database` 夹具与 `alembic` 子进程迁移方式。
4. **审查修复自测**：新增测试首次运行通过；后端静态检查清理并确认 mypy 115 个源文件无问题；前端新增单测后类型检查、构建与全量 Vitest 通过。

## 验证矩阵

以下结果来自最终提交状态（审查修复与文档同步之后）的新鲜执行：

- 后端全量测试：`492 passed`（`python -m pytest -q`）。
- 后端迁移专项：`test_preset_paper_migration_round_trip` 通过（`upgrade head → downgrade 0010_variant_parent → upgrade head`）。
- 后端静态检查：`ruff check app tests alembic` 通过。
- 后端类型检查：`mypy app` 通过（115 个源文件）。
- 前端单元测试：`208 passed`，共 42 个测试文件。
- 前端类型检查：`npm run type-check` 通过。
- 前端生产构建：`npm run build` 通过（CSS 96.04 kB、JS 389.35 kB）。
- 浏览器端到端：`14 passed`（`npx playwright test --trace off`），其中 `preset-paper.spec.ts` 覆盖管理端新建题型专练（100/0/0，5 题）→ 校验通过 → 返回列表 → 上架；学生端书架筛选与搜索、详情元数据与题目预览（无答案/解析泄露）、追加题量校验、键盘操作、幂等键与开练响应、逐题来源标签、提交成绩、历史来源“预置练习册”、书架已完成进度，以及 1366/375/320 三档视口无横向溢出。
- 工作区：仅保留未跟踪且约定不触碰的 `docs/imports/`。

## 已知范围与限制

- 按既有约定仍为 Native 本地开发，不含 Docker Compose 部署。
- 按设计 §9.1，本期不包含：Word/PDF 双卷导出、一键用 AI 补齐缺口及缺口回写卷内、学生端导出按钮与 `POST /api/v1/preset-papers/{id}/export`（不返回占位成功）、简答题及其他主观题型、手动调整既有自动组卷练习与组卷缺口补题回填、配置中心接入（阈值与默认值固定在领域常量）、预置卷内题目内容编辑（仅引用题目 ID 与版本）。
- 预置卷开练不调用模型；确定性假 LLM 仅用于自动组卷与 E2E 准备候选题，真实模型链路由既有生成模块测试与冒烟覆盖。
- 管理员在自动修复无候选时，失效题保留并在列表/编排页显示问题清单；卷自动转 `maintenance` 后需管理员从共享题库手动补齐并重新发布。

## 合并建议

无未解决的 P0 或 P1 问题，2 项 P1、6 项 P2 与设计口径矛盾均已修复或同步。建议提交审查修复、审查记录与文档同步后，以快进方式将 `codex/preset-papers` 合并到 `master` 并推送，保持工作区干净（仅保留未跟踪的 `docs/imports/`）。
