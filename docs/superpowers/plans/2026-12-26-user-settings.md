# 用户设置与个人数据实施计划

依据 `docs/superpowers/specs/2026-12-26-user-settings-design.md`，分支 `codex/user-settings`（自 `master` 拉出）。

后端命令在 `backend/`：`../.venv/Scripts/python.exe -m pytest ... --basetemp=E:/WorkBook_Agent/.local/pytest_full_tmp/<name>`、`../.venv/Scripts/python.exe -m ruff check app tests alembic`、`../.venv/Scripts/python.exe -m mypy app`。前端在 `frontend/`：`npm test -- --run`、`npm run type-check`、`npm run build`、`npx playwright test --trace off`。

## Task 1：后端领域与单测
- `domain/user_settings.py`：`Gender`、`ExportFormat`、默认偏好、`UserProfile`、`UserPreferences`、`validate_profile`、`validate_preferences`、`default_display_name`、`deletion_deadline`、异常（`InvalidProfileField`、`InvalidPreferenceField`、`InvalidPassword`）。
- `tests/unit/test_user_settings.py`：边界、归一、默认值、时间、显示名。

## Task 2：迁移与存储
- `alembic/versions/0017_user_settings.py`、`infrastructure/user_settings_models.py`。
- `infrastructure/user_settings_store.py`：快照读取（join users 取 login/created_at）、资料/偏好 upsert、邮箱冲突识别、密码更新、会话撤销、删除申请/撤销、安全事件、到期扫描。
- `infrastructure/user_export_store.py`：本人数据聚合导出；到期清理（删除个人数据、私有题目、匿名化停用）。
- `tests/integration/test_user_settings_migration.py`：升级/降级/再升级、约束、唯一邮箱。

## Task 3：服务、接口与集成测试
- `application/user_settings_ports.py`、`user_settings_service.py`、`user_purge_service.py`、`user_purge_worker.py`。
- `interfaces/http/user_settings_schemas.py`、`user_settings.py`；`dependencies.py`、`app.py`、`errors.py` 接入；`worker.py` 加入清理循环。
- `tests/integration/test_user_settings_api.py`：设置读取、资料/偏好校验与持久化、邮箱唯一、改密与会话失效、导出、注销/撤销/管理员限制、清理服务（到期前/到期/幂等/保留公开题/墓碑不可登录）。
- 定向运行 + ruff + mypy。

## Task 4：前端 API、状态与菜单
- `api/userSettings.ts` + `api/userSettings.test.ts`。
- `stores/userSettings.ts` + `stores/userSettings.test.ts`。
- `components/UserMenuPanel.vue` + 测试；`AppShell.vue`（顶栏、铃铛、头像按钮、侧栏头像触发、待注销提示条）；`router` 加 `/settings` 与标题。
- `styles/redesign.css` 新增样式段落；1366/375/320 检查。

## Task 5：个人设置页
- `views/UserSettingsView.vue` + 测试：五个分区、加载/重试、保存与错误、改密跳转、导出下载、注销二次确认/撤销、管理员提示。
- 偏好接入：`GenerationForm.vue`、`WorkbookView.vue`、`ExerciseResultView.vue`、`PresetPaperDetailView.vue`、`StudentHomeView.vue` 及对应测试。

## Task 6：全量回归、审查与文档
- 新增 `frontend/e2e/user-settings.spec.ts`；跑全量 Vitest、type-check、build、后端 pytest/ruff/mypy、全量 E2E；三档视口截图核验。
- 独立只读审查并修复，写 `docs/reviews/2026-12-26-user-settings-review.md`；同步 `README.md`、`docs/开发交接文档.md`、`docs/UI视觉规范.md`、`.workbuddy/memory/2026-12-26.md`。
- `git diff --check`，不暂存 `docs/imports/`、`前端概念稿/`、`.local/`；提交 `feat: 实现用户设置与个人数据模块`，`--ff-only` 合并 `master` 并尝试推送。
