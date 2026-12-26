# 用户设置与个人数据独立审查与验证记录

日期：2026-12-26

范围：`docs/superpowers/specs/2026-12-26-user-settings-design.md` 全量实现；分支 `codex/user-settings`。

## 1. 审查方式

- 实现完成后由独立只读审查者对后端领域/应用/存储/接口/Worker、前端 API/store/菜单/设置页/偏好接入、测试与 E2E 做逐项审查，不修改文件、不执行写库命令。
- 对照设计文档核对接口契约、错误码、权限、导出脱敏、注销清理顺序与锁序、前端竞态与响应式；审查结论返回后由实现者修复并补充测试。

## 2. 审查结论

**修复后可合并**：核心接口契约、权限与幂等、导出脱敏、注销清理顺序、墓碑不可登录与三档响应式均符合设计；审查发现 1 个高关注并发问题、若干中低问题，均已修复并补测试。

## 3. 问题处置表

| 严重度 | 问题 | 处置 |
|---|---|---|
| 高/中 | `userSettings` store 的 `reset()` 不作废在途 `load`，退出/换号后旧账号慢响应可覆盖新账号状态 | `load` 引入递增 `loadSerial` 代际号，`reset` 递增并清空任务；过期响应不写状态也不清当前 `loading/loadTask`；`stores/userSettings.test.ts` 新增跨账号竞态用例 |
| 中 | `validate_preferences` 对缺失字段补默认值，与设计“固定 7 字段、缺失或非法均拒绝”不一致 | 领域 `validate_preferences` 改为严格校验必填与未知字段；新增 `resolve_preferences` 仅用于读取已落库 JSON 回落默认值；单测同步改为验证缺失拒绝与读取回落 |
| 中 | 注销清理只按 `user_id` 匿名化安全事件，历史上 `user_id IS NULL` 且 `login_name` 等于原登录名的失败登录事件仍保留账号标识 | 清理时按 `or_(user_id 匹配, login_name 等于原登录名)` 清空 `login_name`；集成测试种子新增 `user_id=None` 的同登录名事件并断言清理后无残留 |
| 中 | 注销清理锁序为先 `user_settings` 后 `users`，与保存/撤销的“先 `users` 后 `user_settings`”相反，存在死锁可能 | 清理改为先锁 `users` 行，再以 `FOR UPDATE SKIP LOCKED` 锁定到期 `user_settings` 行并重查到期条件，保持统一锁序 |
| 中/低 | 清理直接删除全部私有题目，若题目公开后被他人引用再转私有会被无级联外键阻塞导致账号清理失败 | 改为仅删除无引用私有题（`exercise_items/answer_records/question_feedbacks/wrong_questions/question_tutor_turns/preset_paper_items/子题` 均无引用时才删除）；保留题归属墓碑账号 |
| 中 | `GenerationForm` 单一 `defaultsTouched` 使用户只改难度后题量偏好不再应用 | 拆分为 `countDefaultsTouched` 与 `difficultyDefaultsTouched`，两类偏好独立应用；新增单测验证只改难度仍应用题量偏好 |
| 中 | 设置页保存个人资料会覆盖尚未保存的邮箱输入 | 新增 `emailTouched`，保存资料仅在邮箱未编辑时同步邮箱输入；单测验证草稿保留 |
| 中/低 | 学习偏好与通知提醒分别保存同一偏好对象，快速连续提交可能后写覆盖 | 两个提交动作共享互斥守卫，任一保存中同时禁用两个保存按钮且忽略另一提交；单测验证并发提交只调用一次接口 |
| 低 | 首页提醒 computed 只依赖偏好，页面长时间停留跨过提醒时间不会自动出现 | 增加 30 秒时钟 tick（卸载清理），computed 读取响应式时间；单测用假时钟推进验证到点后显示提醒 |
| 低 | 待注销横幅容器 `role="status"` 内嵌按钮，可访问性角色不当 | 角色移到文本 `<p role="status">`，容器不再声明状态角色 |
| 低 | 账号菜单 `role="menu"` 但无方向键导航 | 支持 `ArrowDown/ArrowUp/Home/End` 在可用菜单项间移动焦点；单测覆盖 |
| 低（记录） | 导出包含 `question_feedbacks.resolved_by`、`model_settings` 时间戳与 `preset_paper_attempts` | 均为本人相关数据且不含密钥、密码、会话令牌或他人数据，`resolved_by` 只是内部 UUID；按设计保留 |
| 低（残留） | 清理在途生成/导出任务未单独等待 Worker 完成；E2E 若被强制超时中断，`finally` 可能因请求上下文关闭而无法恢复共享测试账号 | 30 天保留期下为低概率场景，关联任务表已纳入清理；E2E 正常与断言失败路径均通过 `finally` 恢复资料/偏好/密码/注销状态，本次稳定通过。记录为后续可加强项 |

## 4. 审查指出的测试缺口与补齐

| 缺口 | 补齐情况 |
|---|---|
| store 在途请求跨账号竞态 | `stores/userSettings.test.ts` 新增旧请求延迟返回、reset 后加载新账号并确认旧响应被丢弃 |
| 偏好缺失字段与已落库读取回落 | `tests/unit/test_user_settings.py` 调整为缺失字段拒绝、`resolve_preferences` 回落已验证 |
| 安全事件匿名化覆盖 `user_id IS NULL` | `test_due_account_purge_removes_learning_data_and_tombstones_user` 增加同登录名空 `user_id` 事件并在清理后校验零残留 |
| 清理锁序与多到期账号限流 | 锁序由存储实现固定并在集成清理用例跑通；多到期扫描范围由 `UserPurgeService` 限流与失败隔离单测覆盖，未单独构造并发死锁测试（设计上用户行锁串行化同一账号） |
| 偏好独立应用、邮箱草稿保留、偏好保存互斥、首页提醒跨时间刷新、菜单键盘导航 | 分别在 `GenerationForm.test.ts`、`UserSettingsView.test.ts`、`StudentHomeView.test.ts`、`UserMenuPanel.test.ts` 新增用例 |
| 其余核心契约（默认值、资料/偏好校验与持久化、邮箱唯一、改密与全端会话失效、导出脱敏与唯一归属、注销/撤销/幂等/管理员限制、迁移升降级） | 均由 `test_user_settings_api.py`（9 项）、`test_user_settings_migration.py`、`test_user_settings.py`（34 项）、`test_user_purge_service.py`（2 项）及前端用户设置相关测试覆盖 |

## 5. 最终验证结果

- 后端全量 `pytest -q --basetemp=E:/WorkBook_Agent/.local/pytest_full_tmp/us_full2`：**771 项通过**（689.48s，含新增单元/集成/迁移测试）；`ruff check app tests alembic` 通过；`mypy app` 检查 177 个源文件通过。
- 前端 Vitest：**71 个文件、448 项通过**（新增 `api/userSettings.test.ts` 3 项、`stores/userSettings.test.ts` 6 项、`components/UserMenuPanel.test.ts` 5 项、`views/UserSettingsView.test.ts` 11 项，并补充首页/出题/组卷/练习报告/预置卷详情偏好、路由标题与日期格式化测试）。
- 前端 `npm run type-check` 通过；`npm run build` 通过（CSS 315.16 kB、JS 613.56 kB；仍为 Vite 既有单 chunk 体积提示）。
- Playwright Chromium E2E：**22 项通过**（独立端口 5273/8100 与测试库运行，含新增 `user-settings.spec.ts` 2 项覆盖学生完整流程与管理员限制；未触碰用户占用 5173/8000 的手动服务，测试结束仅关闭本次启动进程并恢复原进程记录）。
- 迁移测试 `test_user_settings_migration.py` 验证升级、降级、再升级、唯一邮箱（大小写不敏感）、性别/年龄检查约束与注销时间成对约束。
- 浏览器核验：1366/375/320 三档下个人设置页与账号菜单无横向溢出（菜单宽度 300px；375 视口 x=65、320 视口 x=14 且均在视口内），实际截图已人工查看桌面设置页、桌面菜单、移动端设置页与移动端菜单。
- 未跟踪目录 `docs/imports/` 与 `前端概念稿/` 未修改、未暂存；临时 `frontend/playwright.alt.config.ts` 已删除。
