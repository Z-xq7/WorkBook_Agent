# 用户偏好扩展（P1/P2/P8）独立审查与验证记录

日期：2026-12-28

范围：分支 `codex/user-preferences-extensions`，在个人设置中新增三项用户自主配置（复用 `user_settings.preferences` JSONB，无数据库迁移；按用户要求本次不单独撰写设计文档）：

- P1 参考评分题计入掌握度：偏好 `reference_mastery_enabled`（默认开启），贯穿提交空作答、Worker 异步完成、错题复习同步评分三处；关闭时仍进入错题本、复习计划与学情报告；只影响后续评分不回溯；不做权重用户可调（权重仍固定取 `MASTERY_SHORT_ANSWER_WEIGHT`，默认 0.5）。
- P2 智能出题默认题型配比：偏好 `default_question_type_counts`（`null` 或七题型完整整数映射，单项 0–20、合计 5–20），仅用于预填智能出题表单 `GenerationForm.vue`，不影响自动组卷默认总题量（`WorkbookView.vue` 仍使用 `default_question_count`）。
- P8 错题到期提醒：偏好 `review_due_notice_enabled`（默认开启），今日有到期待复习错题时首页顶部展示错题到期提醒条并链接 `/wrong`，到达每日提醒时间时每日提醒条优先引导复习错题。

## 1. 审查方式

- 实现完成后由独立只读审查者执行 `git status` / `git diff` 并逐文件审阅后端领域、存储、Worker、服务、接口 Schema、依赖注入、配置与前端 API、Store、设置页、生成表单、首页、样式与测试，不修改文件、不运行测试。
- 审查重点：P1 三处链路偏好一致性与平台配置回退、掌握度是否回溯、事务与锁边界（`session.begin()` 冲突、行锁顺序）、关闭开关时错题/复习/学情报告口径与待评分占位污染；P2 前后端严格校验一致性、旧落库 JSONB 缺字段兼容、学习偏好/通知两分区保存互不覆盖、`countDefaultsTouched` 与用户编辑保护、自动组卷隔离；P8 数据来源（`todayReviews` 到期复习项）、路由、重复提醒与窄屏溢出；接口全量替换兼容与导出内容。

## 2. 审查结论

独立审查结论为 **未发现阻断或高严重度问题**，核心链路、事务边界与兼容性正确；提出 4 项低严重度问题与 3 项建议。实现者已修复全部低严重度问题并落实低成本建议，补充集成与组件测试后重跑全量验证。未处理的契约性与后续项均在下表说明理由。

## 3. 问题与建议处置表

| 严重度 | 问题或建议 | 处置 |
|---|---|---|
| 低 | 权重 `MASTERY_SHORT_ANSWER_WEIGHT=0` 时，`complete` 与错题复习均跳过掌握度写入，但提交空作答分支仍会调用 `apply_answer(weight=0)`，产生前后值相同的掌握度与历史噪音 | 已修复：`SqlAlchemyExerciseStore.submit` 条件改为 `reference_mastery_enabled and mastery_short_answer_weight > 0`，三处一致；新增集成测试 `test_reference_mastery_zero_weight_skips_all_paths` 覆盖提交与 Worker 完成路径 |
| 低 | 首页错题到期提醒未判断 `userSettings.loaded`：若今日复习接口先于偏好返回，已关闭开关的用户会短暂看到提醒条闪现 | 已修复：`reviewDueNotice` 增加 `userSettings.loaded` 前置条件；新增 Vitest 用例 `does not flash the review due notice before preferences are loaded` |
| 低 | 设置页参考评分掌握度说明硬编码“50% 权重”，若平台调整 `MASTERY_SHORT_ANSWER_WEIGHT` 则文案失实 | 已修复：改为“按平台配置的折算权重（默认 50%）”，既不硬编码唯一数值又保留默认量级说明 |
| 低 | `PUT /api/v1/me/preferences` 新增 3 个必填字段，部署后未刷新的旧版浏览器标签页直接保存会返回 422 | 维持既有全量替换契约（原有 7 字段同样全部必填且严格拒绝缺失/未知字段，前后端均按完整对象提交）；刷新页面后即加载新版前端。已在 README 与交接文档明确“10 字段全量必填（PUT 整体替换）”，并由严格校验集成测试覆盖缺字段 422 |
| 建议 | 错题复习引导链接落在 `/wrong` 默认错题本标签，用户需再点一次开始复习 | 保持与首页既有“今日复习”卡 CTA 一致（均链接 `/wrong`），不在本次扩大 `WrongReviewView` 标签路由改造范围，记录为后续体验优化 |
| 建议 | 七题型数量输入缺少合计提示关联与 `aria-invalid`；小屏下七项输入单列偏长 | 已落实：输入框绑定 `aria-describedby="settings-type-counts-total-hint"` 与 `:aria-invalid`（合计提示 `<p>` 增加对应 id，未启用配比时输入禁用且不标红）；`@media (max-width: 680px)` 下 `.settings-type-count-grid` 显式保持 `repeat(2, minmax(0, 1fr))` 两列，320px 可用宽度下每列仍充足 |
| 建议 | 补充非空题型配比导出断言、平台 env 默认回退集成测试 | 已落实：`test_export_endpoint_defaults_headers_and_event` 增加保存非空配比后导出 JSON 断言（含两个布尔开关）；新增 `test_reference_mastery_platform_default_false_applies_before_user_saves` 验证 `MASTERY_INCLUDE_SHORT_ANSWER=false` 且用户未落库偏好时提交与 Worker 完成均不写掌握度 |

## 4. 独立审查确认无问题的关键项

- **P1 回退与不回溯**：三处均通过 `load_user_preferences` / `reference_mastery_default` 读取用户偏好；未建记录、旧 JSONB 缺字段经 `resolve_preferences` 合并 `defaults`，JSONB 数据异常捕获 `UserSettingsError` 回落平台默认（`MASTERY_INCLUDE_SHORT_ANSWER`，现默认 `true`）。`WrongReviewStore.reference_mastery_enabled` 在独立短事务内读取，前后 `precheck_review_finish` 与 `finish_review` 各自提交事务，不存在嵌套 `session.begin()` 冲突。切换开关只写 `preferences` JSONB，不重算历史掌握度；关闭开关时错题本、复习计划与学情报告照常统计，`scored_answer_filter` 保证待评分/失败占位不污染掌握度滑窗与归因。
- **P2 校验与边界**：后端 `_preference_type_counts`（拒绝 bool、非整数、未知/缺失题型键、单项越界与合计非 5–20）与前端 `parseTypeCounts` 一致；`resolve_preferences` 对旧 JSONB 缺该项回落 `null`。设置页学习偏好保存与通知保存分别携带另一分区服务端已保存值，不冲掉另一分区未保存表单输入。`GenerationForm.vue` 在未手动改题量时按配比预填、手动改后不再覆盖；自动组卷、薄弱点推荐与后端组卷逻辑均不读取该配比。
- **P8 数据来源与展示**：`todayReviewCount` 来自 `todayReviews()`（`pending` 且 `due_date <= today`，含逾期积压，与首页“今日复习”卡同源），关闭开关或数量为 0 时不显示顶部提醒条且每日提醒条恢复原“去智能出题”文案；`.home-review-notice` 使用 `flex-wrap`、`min-width:0` 与 `overflow-wrap:anywhere`，1366/375/320 无横向溢出。
- **导出与迁移**：`export_data` 直接序列化 `preferences.to_dict()`，自动包含三个新字段；仅复用既有 JSONB 列，无 Alembic 迁移。

## 5. 验证结果

- Ruff：`ruff check app tests alembic` 通过；mypy：`mypy app` 通过（192 个源文件）。
- 前端 Vitest：73 个测试文件、488 项全部通过；`npm run type-check` 与 `npm run build` 通过（仅既有单 chunk 体积提示）。
- 后端全量 pytest：**832 passed**（776.60s）。首轮全量曾为 829 passed / 3 failed（2 项新测试对 frozen `Settings` 直接 `setattr` 的写法错误已改用 `model_copy(update=...)`，另 1 项既有 `test_worker_polls_job_and_stops_gracefully` 的 2 秒停机偶发超时亦在本轮全量通过）；修正后最终完整全量轮次 832 项零失败。
- Chromium E2E：**24 passed**（2.6m，标准 `playwright.config.ts` 5173/8000 端口连接独立测试库；其中首轮 24 项报错均为沙箱单轮 50 文件删除阈值拦截 Playwright trace 临时文件清理所致，非业务断言失败，改用 `--trace off` 加全新输出目录后 24 项全过）。此前一次 23/24 中 AI 助手解析失败系测试库残留集成测试考点污染共享测试库所致；测试库重建 `vector` 扩展并完整迁移 `0018` 后，该用例本轮已正常通过。
- `git diff --check`：通过；未触碰、未提交 `docs/imports/` 与 `前端概念稿/`；助手创建的临时 alt 端口配置已清理（测试产物目录已加入 `.gitignore`），`.local/run/processes.json` 已恢复为用户原始状态。
