# 简答题与代码编写题实施计划

日期：2026-12-27

设计依据：`docs/superpowers/specs/2026-12-27-reference-questions-design.md`（已确认）。

分支：`codex/reference-questions`（基于 `master` 1ff0da7）。

## 实施顺序

1. **领域层**：统一 `ALL_QUESTION_TYPES`/`REFERENCE_QUESTION_TYPES` 与题型标签；`QuestionType.CODING`；`QuestionAnswer.reference_answer` 与两类题型校验；新增 `domain/reference_grade.py`（分数、相似度、命中、输出解析）；掌握度 `weight`；更新单测。
2. **迁移与模型**：`0018_reference_grading`（`reference_grades` 表、`questions`/`preset_papers` 题型约束）；`attempt_models.ReferenceGradeRecord`；用户导出/清理；迁移测试。
3. **生成链路**：生成/自检/变式提示词与版本；题型顺序与错误文案；确定性假模型两种题型与 `reference_grade` 特征；生成候选/任务校验；Prompt 单测。
4. **参考评分服务与 Worker**：`reference_grade_service.py`（Embedding 要点命中 + LLM 严格解析 + 用量记录）、`reference_grade_worker.py`、`reference_grade_store.py`（领取、僵尸恢复、完成副作用：正确数/预置开练/错题/掌握度权重/归因、失败/重试/计数）；`app/worker.py` 接入；Worker 单测与集成测试。
5. **作答与结果接口**：`ExerciseStore.submit` 主观题分流、空作答处理、pending 队列、结果 `reference_grade`/计数、重试接口、依赖注入配置；错题复习主观题同步评分（预检 + 事务外评分 + 最终事务）；错误映射；集成测试。
6. **全模块接入**：自动组卷与手动增改/补题、预置卷编排/题型专练/开练与开练统计、推荐 10 题配比、变式支持 7 种、AI 助手 7 种题型与检索；对应单测/集成测试更新。
7. **学情与统计**：学情看板排除 pending/failed 参考评分、纳入 completed/空作答；题库统计标签；用户导出/注销测试。
8. **双卷导出**：快照校验、视图字段、HTML/PDF 模板、DOCX 渲染；单元与集成测试。
9. **前端**：生成表单、作答页、结果页轮询与重试、错题复习/错题卡、审核详情/编辑/筛选、组卷/预置卷选项、助手确认卡、API 类型与标签、样式；Vitest 单测；E2E 与 1366/375/320 视口核验。
10. **回归与收尾**：后端全量 pytest/ruff/mypy；前端 test/type-check/build；E2E；独立只读审查并修复；同步 README、开发交接文档、UI 视觉规范、审查记录与记忆；提交并快进合并 `master`，尝试推送。

## 验证基线

- 后端：`../.venv/Scripts/python.exe -m pytest -q`、`ruff check app tests alembic`、`mypy app`；
- 前端：`npm test -- --run`、`npm run type-check`、`npm run build`、Chromium E2E；
- 迁移：升级/降级/再升级测试；本地开发库需执行 `alembic upgrade head`。
