# 学情看板补全（FR-10）独立审查与验证记录

日期：2026-12-26

范围：`docs/superpowers/specs/2026-12-26-learning-report-design.md` 全量实现；分支 `codex/learning-report`。

## 1. 审查方式

- 实现完成后由独立只读审查者通读设计、计划、后端领域/应用/存储/接口、前端 API/解析器/页面/样式与测试、E2E 脚本，不修改文件、不跑集成测试（当时测试库被全量回归占用）；实现者按审查意见修复并补充测试。
- 审查重点：指标口径与北京时间边界、只读与本人隔离、SQL 分组与快照回退、前端严格解析是否误拒/漏拒、竞态与可访问性、测试覆盖缺口、文档一致性与范围边界。

## 2. 审查结论

**无高严重度问题，建议合并**；发现 2 项中等问题与 6 项低/记录项，已按下列处置处理，未发现指标口径、权限隔离或 XSS/注入类缺陷。

## 3. 问题处置表

| 严重度 | 问题 | 处置 |
|---|---|---|
| 中 | 切换 7/30 天与切换课程时整个看板主体（含时间范围按钮）被卸载，按钮随报告消失造成页面跳动与键盘焦点丢失，且不符合“加载中禁用”的设计意图 | 将课程下拉与“近 7 天/近 30 天”按钮组移到看板标题行 `.learning-board__controls` 固定渲染；加载中 `:disabled` 禁用按钮但不卸载；看板主体单独显示加载态；同步设计 §5.2/§5.3、`MasteryView.test.ts` 禁用态与切换用例、`UI视觉规范.md` |
| 中 | 集成测试缺少“快照 `self_assessed_difficulty` 优先于 `answer_records.difficulty`”的数据，SQL `CASE` 分支写反时仍会全绿；也缺仅 `removed` 错题、省略 `days` 默认 30、停用课程可查的接口级用例 | 新增集成用例 `test_report_prefers_snapshot_self_difficulty_and_handles_edge_cases`：构造“记录难度 basic、快照 advanced”的作答断言归入 advanced；仅一条 `removed` 错题断言消化率 `null`；不传 `days` 断言默认 30 与趋势 30 点；停用课程返回零值与空比率；集成文件现 4 项 |
| 低 | 标定偏差卡底部说明缺“，不参与对外验收。”；页面按 3 位小数展示与设计示例 0.09/0.03 不一致 | 补齐副说明；页面 `deviationText` 固定 2 位小数展示（接口与领域计算仍保留 3 位），更新组件单测断言 |
| 低 | E2E 使用共享学生账号且不清理新建课程/作答，与设计“自清理或独立账号恢复”的表述不符 | 评估后沿用共享账号（与其他既有 E2E 一致）：不改动账号资料/偏好故无需恢复；每次运行新建唯一课程，指标采用作答前后差值断言，并通过课程过滤得到精确的 5 题结果，受历史数据影响小；同步设计 §6.2 表述 |
| 低 | 设计风险表称回退列 `answer_records.difficulty`“DB 已约束三档枚举”，实际该列无 CHECK（约束在 `questions`），运行时无影响 | 更正设计 §7 措辞为“写入链路保证三档且存储层按三档过滤兜底，本期不加迁移” |
| 低 | 四条聚合 SQL 顺序执行（READ COMMITTED），恰在查询间隙提交作答时累计/趋势/标定可能瞬时不自洽 | 接受为低概率观测误差，不引入事务隔离级别或 CTE 复杂度；登记为设计 §7 风险项 |
| 低 | `frontend/playwright.alt.config.ts` 为并行运行 E2E 的临时辅助文件 | 已删除，不随本次提交 |
| 低 | 文档同步尚未完成 | 已更新 `README.md`、`docs/开发交接文档.md`、`docs/UI视觉规范.md`、本审查记录与 `.workbuddy/memory/` |

## 4. 审查确认无问题的关键项

- **口径**：北京时间按日切分（`date(timezone('Asia/Shanghai', created_at))`）；窗口 `[today-(days-1), today]` 上下界为北京时间自然日换算 UTC 的半开区间；累计类与窗口类口径分离；`window_answered` 与趋势同源；错题消化率 `mastered/(active+mastered)`、`removed` 不进分母、分母 0 为 `null`；标定目标 0.85/0.65/0.45、偏差以未舍入实测值计算、按作答加权、`Decimal` `ROUND_HALF_UP` 保留 3 位、无样本档为 `null`；审查者按种子数据手算全部期望值与实现一致。
- **权限与只读**：所有聚合均带 `user_id` 过滤；课程过滤统一走 `questions.subject_id`；未登录 401、学生与管理员的本人数据隔离、课程不存在 404 `SUBJECT_NOT_FOUND`、非法参数 422；不写库、不调用模型、不写审计/用量、无新迁移、响应 `no-store` 由全局中间件覆盖。
- **SQL**：`CASE` 与 `GROUP BY` 表达式文本一致；`FILTER`、`count(distinct date(...))`、JSONB `->>` 正常；空数据无除零/NaN；路由 `/mastery/report` 不与 `/mastery/{id}/history` 冲突；快照字段由 `build_item_snapshot` 写入顶层 `self_assessed_difficulty`，路径有效。
- **前端解析器**：与接口契约逐项对齐，不会误拒后端合法响应；对缺字段、越界比例、负计数、`correct > answered`、汇总不一致、tier 顺序错误均抛 `502 REPORT_RESPONSE_INVALID`。
- **组件与可访问性**：`reportSerial` 正确丢弃过期响应与过期错误；概览与看板独立加载/错误/重试；空态与“—”占位、`aria-pressed`、`role="group"`、`role="img"`、`<title>` 与 `visually-hidden` 列表齐全；无金额/余额/免费/付费文案；CSS 使用 `minmax(0,1fr)`、`flex-wrap`、`max-width:100%`，无固定宽度溢出源；未触碰 `docs/imports/`、`前端概念稿/`。

## 5. 最终验证结果

- 后端全量 `pytest -q --basetemp=.../learning_full`：**780 项通过**（822.20s；含新增 6 项领域单测与 3 项集成用例）；`ruff check app tests alembic` 通过；`mypy app` 183 个源文件通过。
- 审查修复后新增 1 项集成用例（快照优先/仅 removed/默认 30 天/停用课程），定向运行 `tests/unit/test_learning_report.py` + `tests/integration/test_learning_report_api.py`：**10 项通过**（6 单测 + 4 集成，11.68s）；应用代码未再改动，累计后端测试 781 项。
- 前端 Vitest：**72 个文件、463 项通过**（新增 `api/mastery.test.ts` 9 项、`views/MasteryView.test.ts` 10 项，其中 4 项为原有用例保留并适配 RouterLink stub，共新增 15 项）；`npm run type-check` 通过；`npm run build` 通过（CSS 319.60 kB、JS 625.46 kB，仅 Vite 既有单 chunk 提示）。
- Playwright Chromium E2E：**23 项通过**（2.7 分钟；独立端口 5273/8100 与测试库运行，含新增 `e2e/learning-report.spec.ts`；未触碰用户 5173/8000 手动服务，结束后恢复 `.local/run/processes.json` 并删除临时备用配置与测试产物）。新增用例覆盖：API 与界面指标一致、趋势点数量与 30/7 天刻度、难度标定卡、课程过滤、时间范围切换、错题本与薄弱点推荐入口跳转、1366/375/320 三档视口无横向溢出。
- `git diff --check` 通过；`docs/imports/`、`前端概念稿/`、`.local/` 未暂存。
