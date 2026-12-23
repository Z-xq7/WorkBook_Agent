# 预置练习册实施计划

日期：2026-12-23

依据：`docs/superpowers/specs/2026-12-23-preset-papers-design.md`（已确认）。

分支：`codex/preset-papers`（从 `master` 拉出）。

## Task 1：领域规则与单元测试

1. 新建 `backend/app/domain/preset.py`：
   - 枚举：`PresetKind`、`PresetStatus`、`PresetItemAddWay`、`PresetPaperSource`、`AvailabilityReason`、`ScopeInvalidReason`。
   - 异常：`PresetPaperNotFound`、`PresetPaperUnavailable`、`PresetPaperVersionConflict`、`PresetPaperStateInvalid`、`PresetPaperInUse`、`PresetPaperScopeInvalid`、`PresetPaperItemInvalid`、`PresetPaperInvalid`。
   - 常量：卷种默认题量/时长、题量/时长/排序范围、默认配比、追加题上限。
   - 规则函数：`resolve_target_count`、`default_est_minutes`、`validate_difficulty_ratio`、`validate_kind_fields`、`dominant_difficulty`、`validate_append_count`。
   - 校验报告：`PresetPaperConfig`、`PresetValidationItem`、`PresetQuestionState`、`PresetScopeState`、`PresetIssue`、`PresetValidationReport`、`validate_preset_paper(...)`（题量、覆盖、配比、去重、可用性、范围与固定文案/顺序）。
   - 自动替换：`ReplacementTarget`、`ReplacementCandidate`、`choose_replacement(...)`、`same_question_content(...)`（ID/哈希/0.85 余弦）。
   - 追加题：`append_mode(requested, appended)`、`split_item_sources(...)` 等纯辅助。
2. 修改 `backend/app/domain/paper.py`：`build_paper` 增加可选 `existing_candidates: Sequence[PaperCandidate] = ()`，`_SelectionState` 复用现有去重判定对既有预置题去重（默认空参不改变既有行为）。
3. 新建 `backend/tests/unit/test_preset.py`，先写失败测试再实现，覆盖：
   - 卷种字段组合合法/非法、默认题量/时长、配比合计/模拟卷固定、`dominant_difficulty` 并列规则；
   - 校验报告：题量不符、考点专项 80% 边界、章节缺失名单、题型专练混题、难度偏差 0.10 边界、重复（同 ID/哈希/0.85/0.8499）、六类可用性原因、范围失效、issues 顺序与固定文案；
   - 替换选择排序/排除已用/去重/同考点同难度/无候选；
   - `build_paper` 的 `existing_candidates` 去重与默认行为不变；
   - 追加模式与来源统计。

验证：`pytest tests/unit/test_preset.py -q`、`ruff`、`mypy`。

## Task 2：持久化、快照共享与练习链路接入

1. 新建迁移 `backend/alembic/versions/0011_preset_papers.py`（`down_revision = "0010_variant_parent"`）：按设计 §4 建 `preset_papers`、`preset_paper_items`、`preset_paper_attempts` 与全部约束/索引；`downgrade` 逆序删除。
2. 新建 `backend/app/infrastructure/preset_models.py`：三张表 ORM。
3. 新建 `backend/app/infrastructure/exercise_snapshot.py`：抽出 `QuestionSnapshotMeta`、`OBJECTIVE_QUESTION_TYPES`、`DEFAULT_DISCLAIMER`、`build_item_snapshot(meta, *, paper_source=None)`；`workbook_store.py` 改为复用，行为不变。
4. `exercise_ports.py`/`exercise_schemas.py`/`exercise_store.py`：
   - `ExerciseItemView` 与响应新增可选 `paper_source`，`_map_item` 从快照读取；
   - `submit` 事务末尾按 `exercise_id` 回写 `preset_paper_attempts`（`correct_count/correct_rate/duration_ms/finished_at`），无记录跳过，`abandon` 不回写。

验证：既有练习与自动组卷测试保持通过；迁移 `upgrade head`/`downgrade -1` 往返。

## Task 3：应用层、存储与 HTTP 接口

1. 新建 `backend/app/application/preset_paper_ports.py`：异常与视图/DTO（书架、详情、开练、管理端、校验报告、候选题）+ `PresetPaperStore` 协议。
2. 新建 `backend/app/application/preset_paper_service.py`：时钟注入、开练请求哈希（`paper_id` + `append_weak_count` 规范化 SHA-256）。
3. 新建 `backend/app/infrastructure/preset_paper_store.py`：
   - 范围解析与失效原因；有效性修复（行锁、批量候选、提交后抛错、审计 `auto_replace`、版本递增、已上架转 `maintenance`）；
   - 书架列表固定 3 次查询 + 详情/进度聚合；
   - 开练：咨询锁、幂等重放/冲突/过期覆盖、修复、纯预置/混合追加（复用 `load_paper_data` + `build_paper`，`prerequisite_links={}`，预置题去重与近 30 天排除）、落库 `exercises`/`exercise_items`/`preset_paper_attempts`/`idempotency_records`；
   - 管理端：创建/详情/更新（版本保留条目）/删除/复制/上架/下架/校验/审计、候选题查询。
4. 新建 `backend/app/interfaces/http/preset_paper_schemas.py`、`preset_papers.py`（学生 + 管理端 + `/admin/questions`，`/admin/questions` 独立 router 避免前缀冲突）。
5. 接线：`errors.py` 异常映射（含 `details.question_ids`、`details.issues`）、`dependencies.py` 工厂、`app.py` 注册路由。
6. 新建 `backend/tests/integration/test_preset_paper_api.py`，先写失败测试再实现，覆盖设计 §8.2 全部场景：管理 CRUD/校验/上架/复制/删除/审计、书架筛选/分页/进度/不可见、开练幂等/并发/纯预置/混合追加/提交回写、有效性修复与自动下架提交持久化、候选题查询、查询次数。

验证：本文件测试、既有测试、`ruff`、`mypy`。

## Task 4：前端页面与单元测试

1. 新建 `frontend/src/api/presetPapers.ts` 与 `presetPapers.test.ts`。
2. 新增视图：`PresetShelfView.vue`（书架）、`PresetPaperDetailView.vue`（详情/开练）、`PresetManagementView.vue`（管理列表）、`PresetPaperEditorView.vue`（新建/编辑/候选/排序/保存/校验），各配 `*.test.ts`。
3. 路由、导航、首页入口：`router/index.ts`（学生 2 条 + 管理 3 条）、`AppShell.vue`、`StudentHomeView.vue`、`AdminHomeView.vue`、`router/index.test.ts`。
4. 作答页来源标签：`api/generation.ts` 的 `ExerciseItem` 增加 `paper_source?: string | null`，`ExerciseView.vue` 显示“预置题 / 个人薄弱题”，`ExerciseView.test.ts` 补测。
5. `frontend/src/styles/base.css` 追加预置练习册样式（1366/375/320 无横向溢出）。

验证：`npm test -- --run`、`npm run type-check`、`npm run build`。

## Task 5：端到端、回归、独立审查与合并

1. 新建 `frontend/e2e/preset-paper.spec.ts`：管理端编排题型专练（100/0/0）→ 校验通过 → 上架；学生书架/详情 → 混合追加开练 → 标签 → 提交 → 成绩/历史/书架进度；三档视口无溢出。
2. 全量回归：后端 `pytest -q`、`ruff`、`mypy`；前端 `type-check`、`build`、Vitest；`npx playwright test --trace off`。
3. 独立只读审查分支差异并处理发现（P1 补测）；写 `docs/reviews/2026-12-23-preset-papers-review.md`。
4. 同步 `README.md`、`docs/开发交接文档.md`、`.workbuddy/memory/2026-12-23.md`。
5. `git diff --check`、确认无密钥/`.local/` 跟踪；快进合并 `master` 并推送。
