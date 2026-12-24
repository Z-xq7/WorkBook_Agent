# Word/PDF 双卷导出模块审查报告

日期：2026-12-24

审查范围：`codex/double-volume-export` 分支自 `master`（`f7f6d01`）起的全部变更，包括提交 `eb5578a`、`c707332` 及审查修复提交：迁移 `0012_workbook_exports`、导出领域视图与答案格式化、HTML/Word/PDF 渲染与产物校验、预置卷/练习快照冻结、导出记录存储与幂等/重试、导出 Worker、HTTP 接口与鉴权下载、`/workbooks` 导出记录页、预置卷详情/练习结果/练习历史的导出入口、单元测试、集成测试、迁移测试、端到端用例，以及设计、README、交接文档同步。

## 审查结论

- 结论：**修复后通过**，可以快进合并到 `master`。
- 独立只读审查结论为“修复后合并”：发现 1 项 P0、2 项 P1、3 项 P2，均成立并已修复补测。
- 修复后最终验证：后端 `pytest -q` 511 passed、`ruff check app tests alembic` 通过、`mypy app` 通过（128 个源文件）；前端 Vitest 44 个文件 230 项通过、`type-check`、`build` 通过（CSS 97.36 kB、JS 401.89 kB）；Playwright `npx playwright test --trace off` 15 passed；迁移升级/降级/再升级往返通过。
- 新增迁移 `0012_workbook_exports`（`workbooks`、`workbook_files` 两张新表）；导出链路不调用模型，后端新增 `jinja2` 依赖，无新增前端依赖；未触碰 `docs/imports/`，无密钥或 `.local/` 被跟踪。

## 设计一致性逐项核对

| 设计要求 | 实现与证据 | 结论 |
|---|---|---|
| 数据模型与迁移（3.1、3.2） | `0012_workbook_exports` 建 `workbooks`、`workbook_files` 及检查约束、外键、`task_id` 唯一、`(workbook_id, kind, format)` 唯一、三组索引；`downgrade` 仅移除两表与索引；`test_workbook_export_migration.py` 覆盖升级、降级到 `0011_preset_papers`、再升级及约束检查 | 符合 |
| 快照结构（3.3） | `domain/export.py` 校验五种客观题、选项、答案、难度、Bloom、考点；判断题兼容真实“正确/错误”选项与测试夹具 T/F（审查 P0 后修正）；答案文本、主考点前置去重、难度配比、控制字符清理、文件名清理截断；接口不返回 `snapshot` | 符合（审查后修复） |
| 复用任务表与隔离（3.4） | 导出使用 `task_type='export'`、`task_group='export'`、`progress`、`result`；`generation_store` 查询、领取、取消、心跳/完成、过期、队列位置与并发计数均限定 `generate/variant`；静态与集成用例验证导出任务不出现在生成接口、不被生成 Worker 领取 | 符合（审查后补队列位置过滤） |
| 预置卷题源（4.1） | `freeze_export_snapshot` 行锁卷、`_repair_locked`、提交后不可用返回 `409 PRESET_PAPER_UNAVAILABLE`；内容非法映射 `409 WORKBOOK_SOURCE_INVALID`（审查 P2 后拆分）；快照冻结修复后题目；学生入口复用发布校验修复结果 | 符合（审查后修复错误码折叠） |
| 已提交练习题源（4.2） | 仅本人 `submitted` 可导出；`preparing/ongoing/abandoned` 返回 `409 WORKBOOK_SOURCE_INVALID`；冻结 `exercise_items.snapshot`，题库后续修改/删除不影响导出；标题优先 `paper_title`，否则 `{课程名}练习册`；难度按实际题数；来源标签 `preset/personal_weak` | 符合 |
| 创建幂等与活动限制（4.3） | 操作 `workbook.export`、24 小时、规范化 JSON 请求哈希；用户级咨询锁 + 幂等键锁 + 行锁；同键同请求重放、不同请求 409、过期覆盖；活动任务检查 + 部分唯一索引兜底；并发/重复创建与重试稳定返回 409 | 符合（审查后补用户锁） |
| 单一视图与答案格式（5.1） | 两卷共享题号编排 1..N；题目卷视图不含答案/解析/考点；答案卷格式化单选/多选、判断、填空/代码填空等价答案；来源标签与考点顺序 | 符合 |
| HTML/Word/PDF 渲染（5.2-5.4） | 模板强制 `autoescape=True`，A4/@page 页脚、防截断样式、代码等宽；Word 微软雅黑、Consolas 灰底、`cantSplit`、PAGE/NUMPAGES 域；PDF 优先 WeasyPrint、Chromium 回退、`EXPORT_BROWSER_PATH` 可配置；真实 Chromium 输出通过校验 | 符合 |
| 产物校验与原子写盘（5.5） | 内存生成并校验可打开性、标题/题号/AI 提示、题目卷无答案关键词、答案卷逐题答案/解析/考点、Word 等宽与防截断、页脚域；全部通过才写对象存储，单事务插入文件索引并置成功；失败清理已写键；校验前空白归一化避免长标题换行误判（审查 P1 后修复） | 符合（审查后修复） |
| 文件名与下载响应（5.6） | 中文文件名 `{题目卷或答案卷}_{课程名}_{北京日期}_{ID前8位}.{ext}`；下载响应 `Content-Type`、`Content-Disposition`（ASCII + `filename*`）、`Content-Length`、`private, no-store`、`nosniff`；集成与 E2E 验证 | 符合 |
| Worker 与重试（6） | `run_export_worker` 作为 `app.worker` 第三条并发循环；领取 `SKIP LOCKED`、心跳、`timeout_at` 过期扫描、失败/超时消息、重试复用同记录同任务；心跳异常继续运行、丢权不删除固定键（审查 P2 后修复） | 符合（审查后修复） |
| HTTP 接口与错误（7） | 预置卷导出别名、统一创建、列表、详情、下载、重试；鉴权与归属校验；错误码按 7.2 映射；`formats` 非空子集校验 | 符合 |
| 前端记录页与入口（8） | `/workbooks` 加载/失败/空态、状态/进度/替换提示、已完成文件按实际项下载、失败重试、1.5 秒轮询且防重叠/卸载清理、分页；预置详情与结果页格式勾选/至少一种/幂等键换键与复用/错误提示/成功跳转；历史仅已提交行导出；导航与路由需登录 | 符合 |
| 响应式与可访问性 | 三档视口无横向溢出由 E2E 断言；错误/状态使用 `role=alert`/`role=status`；导出按钮提交中禁用；样式沿用既有变量体系 | 符合 |
| 测试与验收（9） | 单元 `test_export.py`、`test_export_render.py`；集成 `test_workbook_export_api.py`（7 个场景）；迁移 `test_workbook_export_migration.py`；前端 API/HTTP/三视图/导出记录页/路由测试；E2E `export.spec.ts`；全量回归与构建通过 | 符合 |

## 独立审查发现与处理

独立审查者只读检查分支差异、设计与计划，未修改文件、未重跑测试。

| 级别 | 发现 | 处理 |
|---|---|---|
| P0 | `domain/export.py` 拒绝判断题携带真实选项 `正确/错误`（生成题快照即如此），导致判断题练习冻结返回 `409 WORKBOOK_SOURCE_INVALID`、预置卷返回 `409 PRESET_PAPER_UNAVAILABLE` | `_validate_options` 允许判断题为空或固定 `正确/错误`、兼容既有 T/F 夹具并拒绝其他选项；新增单测覆盖两种标准选项及非法选项；`test_export_render.py` 现有判断题渲染校验继续通过 |
| P1 | PDF 产物校验按连续子串比对标题，长标题换行后提取文本含换行，合法 PDF 被误判“缺少标题” | 校验前将文本、标题、AI 提示、题号与答案标记统一去除空白后比对，答案标记计数同步基于归一化文本；新增长标题真实 Chromium PDF 校验用例 |
| P1 | 重试未加用户级锁且未捕获活动唯一索引冲突，并发重试或重试与新建并发会返回 500，而非 409 `EXPORT_ACTIVE_EXISTS` / `WORKBOOK_STATE_INVALID` | 创建与重试均先取用户级事务咨询锁；重试捕获 `IntegrityError` 映射 `EXPORT_ACTIVE_EXISTS`；新增并发双重重试集成用例，断言返回 `[202, 409]` 且无 500 |
| P2 | 生成队列位置子查询漏 `task_type` 过滤，pending 导出任务会抬高生成任务位置 | `_queue_state` 的 pending 统计加入 `task_type IN ('generate','variant')` |
| P2 | 导出 Worker 心跳遇普通异常永久退出，长任务可能被误判超时；丢失所有权时删除共享固定键，可能误删重试成功后新任务产物 | 心跳普通异常记录后继续下一周期；丢权路径不再删除固定键，渲染完成与写盘前增加丢权检查，仅在仍持有任务所有权时清理已写键 |
| P2 | 预置卷快照内容非法也折叠为 `None`，被映射为 `409 PRESET_PAPER_UNAVAILABLE`，与非法内容语义不符 | `freeze_export_snapshot` 区分不可用与内容非法：修复/不可用提交后返回 `None`，内容非法在事务提交后抛 `WorkbookSourceInvalid`（`409 WORKBOOK_SOURCE_INVALID`）；新增集成用例验证不创建导出记录 |

## 补测与自测记录

1. 新增判断题真实选项单测、长标题 PDF 校验单测、PDF 渲染器工厂优先级单测、Word 40 行代码完整性断言、迁移 `ck_workbooks_replaced_count` 约束断言。
2. 集成测试补齐：未完成下载 `409 EXPORT_NOT_READY`、未请求格式文件 `404 WORKBOOK_FILE_NOT_FOUND`、非本人重试 404、预置卷不存在 404、已放弃练习 409、过期幂等键覆盖、列表跨用户隔离、预置卷非法快照错误码、并发重试状态机。
3. 前端补齐：HTTP 下载鉴权/401 刷新/文件名解析/错误转换；导出 API 路径/头/体；导出记录页加载/失败/空态/替换提示/下载/重试/轮询停止/卸载清理/分页；预置详情与结果页格式校验、幂等键复用与换键、失败提示与跳转；历史页仅已提交行导出与幂等键复用；路由需登录。
4. 导出记录页在轮询失败且已有旧记录时提供“重新加载”；格式变更时清理旧导出错误提示。
5. 最终提交前 `git diff --check` 干净，工作区仅保留未跟踪 `docs/imports/`。

## 验证矩阵

以下结果来自最终提交状态的新鲜执行：

- 后端全量测试：`511 passed`（`python -m pytest -q`，包含迁移往返）。
- 后端静态检查：`ruff check app tests alembic` 通过。
- 后端类型检查：`mypy app` 通过（128 个源文件）。
- 前端单元测试：`230 passed`，44 个测试文件。
- 前端类型检查：`npm run type-check` 通过。
- 前端生产构建：`npm run build` 通过（CSS 97.36 kB、JS 401.89 kB）。
- 浏览器端到端：`15 passed`（`npx playwright test --trace off`）；`export.spec.ts` 覆盖预置卷详情双格式导出、等待 Worker 完成、四份文件下载（题目卷/答案卷 Word/PDF 文件名与非空校验）、结果页仅 Word 导出、历史页已提交行导出创建记录，以及导出记录页 1366/375/320 三档视口无横向溢出。
- 迁移专项：`0012_workbook_exports` 升级、降级到 `0011_preset_papers` 仅删除两表相关对象、再升级恢复；全量测试中再次通过。

## 已知范围与限制

- 按设计 §1.2 不包含：Anki TSV/Markdown、HMAC 免登录短链、导出取消、文件自动过期清理、同参数 10 分钟复用、AI 补齐缺口、简答题与手动调整自动组卷。
- 预置卷导出前先执行有效性修复；修复结果提交后再决定是否创建导出记录。无可用替换导致转 `maintenance` 时返回 `PRESET_PAPER_UNAVAILABLE`，不产生导出记录。
- Linux/Docker 生产路径使用 WeasyPrint 仍需在部署阶段安装系统依赖后复测；当前 Windows 本地以无头 Edge/Chrome 完成真实 PDF 验证。
- Worker 心跳异常持续场景与写盘部分失败清理已有实现，自动化以集成成功/失败/超时/重试用例覆盖主链路，极端并发故障注入留待部署演练扩展。

## 合并建议

无未解决的 P0、P1、P2 问题。建议提交审查修复、审查记录与文档同步后，以快进方式将 `codex/double-volume-export` 合并到 `master` 并推送，保持工作区干净（仅保留未跟踪 `docs/imports/`）。

## 用户复核发现与修复（合并后）

用户检查合并后的实现，整理 3 项疑似问题。逐项核对代码与实测后确认均为真实缺陷，已在分支 `codex/export-fixes` 修复并补测：

| 级别 | 发现问题 | 核实与修复 |
|---|---|---|
| P0 | `pdf_renderer.py` 在 `subprocess.run` 返回后立即判断 `pdf_path.is_file()`；Windows 浏览器启动器可能提前退出、后台进程延迟写盘，导致合法 PDF 被误判“未生成文件”，PDF 导出整体失败；临时目录清理还可能因进程占用抛 `PermissionError` | `ChromiumPdfRenderer` 为每次渲染创建独立临时 `--user-data-dir` profile；子进程返回后在剩余超时预算内每 50 毫秒轮询 PDF，文件存在、大小大于 0 且连续两次大小稳定后才读取；按候选顺序逐个尝试浏览器，单个失败自动回退下一个；临时目录清理 `ignore_errors=True` 容忍占用错误。新增 4 个单测：模拟启动器提前返回、后台线程 150 毫秒后写 PDF 仍成功并校验 `--user-data-dir` 与 `--no-first-run`；首选浏览器失败后回退次选；文件始终不出现时在超时预算内失败；清理抛 `PermissionError` 时仍返回产物 |
| P2 | `frontend/src/utils/download.ts` 在 `anchor.click()` 后同步 `URL.revokeObjectURL`，Firefox/Safari 或慢设备可能取消下载或得到空文件 | 改为点击后延迟 1000 毫秒回收 object URL；新增 `download.test.ts` 断言点击后未同步回收、999 毫秒仍未回收、1000 毫秒后回收 |
| P2 | `PresetPaperDetailView.vue` 导出遇 `PRESET_PAPER_UNAVAILABLE` 后先写 `exportError` 再重载详情；重载返回 404 时进入加载失败态，原具体提示被通用加载错误覆盖；同文件还重复注册了两次相同的格式监听 | 抽出 `reloadAfterUnavailable`：重载失败时把原始不可用提示与“请返回预置书架刷新。”写入页面错误提示，不被覆盖；开练入口同样处理；删除重复 `watch`。新增 2 个测试覆盖导出/开练重载失败时保留原始提示 |

同步文档：`README.md`、`docs/开发交接文档.md`、`docs/superpowers/specs/2026-12-24-double-volume-export-design.md` 更新 PDF 渲染等待与回退、Blob URL 延迟回收、不可用提示保留口径。

验证结果（修复后重新执行）：

- 后端 `pytest -q`：515 passed（新增 4 项）；`ruff check app tests alembic` 通过；`mypy app` 128 个源文件通过；
- 前端 `npm test -- --run`：45 个文件、233 项通过（新增 1 个文件 3 项）；`npm run type-check`、`npm run build` 通过（CSS 97.36 kB、JS 402.06 kB）；
- Playwright `npx playwright test --trace off`：15 passed；
- 针对 `PDF` 的真实无头 Edge 渲染用例与延迟写盘、回退、超时、清理容忍单测全部通过；工作区仅保留未跟踪 `docs/imports/`。
