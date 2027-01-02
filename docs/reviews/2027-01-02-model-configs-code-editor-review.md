# 第十九轮审查记录：多模型配置与用途分配、代码编辑器与设置页间距（2027-01-02）

## 范围

分支 `codex/model-multi-config-code-editor`（代码提交 `3836365`，基于第十八轮合并提交 `3e80f44`）。按用户本轮反馈修改（分支 `codex/model-multi-config-code-editor`，基于第十八轮合并提交 `3e80f44`）：

1. 模型设置页：由「题目生成 / 学习助手各配置一条」改为「接入自己的 API Key，最多 10 个模型配置，再为题目生成与学习助手分别分配使用哪个模型」。
2. 个人设置「数据与隐私」：「当前密码」输入框与「申请注销账号」按钮重叠/贴边 → 按钮下移留出间距。
3. 练习作答页代码题输入：补行号、Python 代码高亮、Tab 缩进、加大输入区高度、替换右侧滚动条样式。
4. 学习助手单会话 5 轮限制：**本轮只给方案，不改代码**（见交付说明）。

本轮包含数据库迁移 `0024_user_model_configs`（`user_models` + `user_model_assignments`，替换 `user_model_settings`），无 Python 后端接口之外的其它破坏性变更；用户前端与助手/题内追问的模型解析逻辑同步改为按用途分配。

## 设计与实现要点

| 块 | 实现 |
|---|---|
| 数据模型 / 迁移 | `0024_user_model_configs.py`：新建 `user_models`（id、user_id、name≤40、api_base≤255、model≤64、api_key_ciphertext 非空、last_tested_at、created_at、updated_at、名称长度检查、user_id+created_at 索引）与 `user_model_assignments`（user_id 主键、generation_model_id / assistant_model_id 可空外键 ON DELETE SET NULL、updated_at）；升级时把旧 `user_model_settings` 中字段齐全的配置迁入 `user_models`（沿用原 id，名称按作用域为「题目生成模型 / 学习助手模型」），旧行 `enabled=true` 的写入对应用途分配，随后删除旧表；降级重建旧表并按用途分配回填启用的行（新建 id，完成依赖先建表再导数据）。 |
| 领域 | `domain/model_settings.py`：`MAX_USER_MODELS=10`、`normalize_config_name`（1—40 字符、拒绝控制字符）；新增 `ModelConfigNotFound`（`MODEL_CONFIG_NOT_FOUND`）、`ModelConfigView`、`ModelAssignmentView`、`ModelSettingsView`（`models/limit/defaults/assignments`）；移除旧的 `ModelSettingView`。 |
| 服务 | `application/model_settings_service.py`：`get_settings`、`get_assignment_view`、`create_model`（全套校验 + 数量上限 + 配置名不区分大小写唯一 + 加密）、`update_model`（可选字段，留空保持；改名重名检查排除自身；变更地址/模型名/密钥重置测试标记）、`delete_model`（同时把指向它的用途置空）、`set_assignment`（`model_id` 必须属于本人，保存后重新读取模型记录构造视图）、`test_connection`（按配置 ID；保留每分钟限流与确定性假模型）。 |
| 存储 | `model_settings_store.py` 重写为 `SqlAlchemyUserModelStore`：`list_models`、`get_model(user_id, model_id)`、`count_models`、`create_model`、`update_model`、`delete_model`（锁配置行与分配行，清理分配引用）、`mark_model_tested`、`get_assignment`、`save_assignment`（upsert，只更新对应 scope 列）、`assigned_model` / `assigned_credentials`（按用途取模型 + 解密）、测试用量统计与写入。 |
| 模型解析 | `model_gateway.py`：`resolve_generation_llm` 读取 generation 分配的凭据；`resolve_assistant_llm` 在 `prefer_source=official` 时走平台默认，否则读取 assistant 分配凭据（`prefer_source=custom` 且未分配仍抛 `CustomModelUnavailable`）；`assistant_service._generation_model_choice` 改用 `get_assignment_view`。助手消息 `model_source`（official/custom）协议不变，题内追问、参考评分自动沿用新解析。 |
| HTTP 接口 | `model_settings.py` 前缀 `/me`：`GET /me/models`、`POST /me/models`（201）、`PUT /me/models/{id}`、`DELETE /me/models/{id}`（204）、`POST /me/models/{id}/test`、`PUT /me/model-assignments/{scope}`；`ModelConfigCreateRequest/UpdateRequest` 严格校验（`extra=forbid`、`strict=True`、长度与控制字符），`ModelAssignmentUpdateRequest` 允许 `model_id: UUID \| None`；`ModelConfigNotFound` 映射 404。 |
| 用户导出 / 注销 | `user_export_store.py` 导出 `model_settings`（id/name/api_base/model/时间，不含密钥或 `api_key` 字段）与 `model_assignments`（generation/assistant 的模型 id 或 null）；`user_purge_store.py` 先删分配再删模型配置。 |
| 模型设置页 | `ModelSettingsView.vue` 重写为「模型用途分配」卡（两个 select，切换即乐观保存、失败回滚并提示；显示当前模型与已保存状态）+「我的模型」卡（计数 `N / 10`、添加按钮达上限禁用并提示、空态、卡片列出名称/用途标签/模型名/接口地址/密钥已保存/最近测试时间/测试连接/编辑/删除行内二次确认）+ 添加/编辑表单（名称、接口地址、模型名、API Key 密码框与显隐；编辑时密钥留空保持）。失败按消息映射字段并设置 `aria-invalid`；最近测试时间按北京时间显示。 |
| 模型设置样式 | `styles/redesign/pages.css` 追加 `.model-assignment-*`、`.model-library-*`、`.model-config-*` 与表单样式；卡片网格 `repeat(auto-fill, minmax(320px, 1fr))`，`≤720px` 单列、分配行单列。 |
| 助手模型菜单 | `AssistantView.vue` 改读 `/me/models` 的 `assignments.assistant` 与 `defaults.assistant`：分配有效为 custom 时菜单才出现自定义项（label 为 `effective_model`），否则仅平台默认并提示去配置；模板文案保持“管理模型设置 / 配置自定义模型”。 |
| 代码编辑器 | 新增 `components/CodeEditor.vue`：透明 textarea 叠加高亮层与行号列；Python 关键字 / 常量 / 内置函数 / 字符串 / 注释 / 数字分色；`Tab` 插入 4 空格、`Shift+Tab` 按行去掉 1—4 个前导空格、选区跨行时逐行缩进/反缩进；粘贴的 Tab 在展示层按 4 列展开；滚动同步高亮与行号；`aria-label` 放在 textarea，`variant` 控制 360px / 138px，保留 `input-class` 透传 `exercise-code-editor` / `exercise-code-input`；占位文案由组件绘制（非 textarea placeholder），禁用时只读且不响应 Tab。 |
| 作答页接入 | `ExerciseView.vue`：代码填空与代码编写题 textarea 替换为 `CodeEditor`（`:model-value` + `@update:model-value`，key 绑定题目/空序号），保留原类名与 `aria-label`；样式见 `redesign.css` 末尾 `.code-editor*`（含 10px 细圆角深色滚动条）。 |
| 个人设置间距 | `pages.css` 追加 `.settings-danger-zone > .settings-field { margin-bottom: 12px; }` 与 `.settings-danger-zone > .settings-actions { margin-top: 12px; }`。 |

## 审查发现与处理

| 序号 | 发现 | 处理 |
|---|---|---|
| 1 | 旧表 `user_model_settings` 的主键/唯一约束及 `scope` 语义无法承载「多配置 + 两用途可指向同一配置」，且 `enabled` 开关与“分配”语义重叠 | 改为 `user_models`（配置集合，上限 10）与 `user_model_assignments`（每用户一行、两列可空外键（`ON DELETE SET NULL`））；迁移把旧配置按作用域命名为默认名称并保留原密钥密文，旧启用作用域写入对应分配；降级按分配回填旧表启用行。迁移测试覆盖升级/降级/再升级与数据迁移（含未启用配置只保留为模型、不自动分配）。 |
| 2 | 迁移中用 SQLAlchemy ORM 插入分配行若先于模型行会触发外键；测试种子 `session.add_all` 也按表名/元数据顺序插入了分配行导致 `ForeignKeyViolationError`（`test_user_settings_api` 导出/注销、Worker 与题内追问种子） | 测试种子统一改为先 `add` 模型并 `flush()`，再 `add` 分配行；迁移代码按先模型后分配顺序插入并通过迁移往返测试。 |
| 3 | `set_assignment` 初次实现先读取模型对象、再调用 `save_assignment`（内部 `_end_read_transaction` 回滚使 ORM 对象过期），随后构造视图访问属性触发 `MissingGreenlet` | 保存分配后再按 `model_id` 重新读取模型记录构建 `ModelAssignmentView`；模型设置集成测试覆盖两次分配、单独改一项、删除被分配模型后自动恢复平台默认。 |
| 4 | 删除正在被某用途使用的模型后，若只清前端状态会留下悬空分配 | 后端 `delete_model` 在事务内同时置空该用户分配行中的对应列（数据库外键亦为 `SET NULL`），前端删除后重新拉取设置；集成测试断言删除后对应用途为 `official`、`model_id=null`。 |
| 5 | 前端用途分配若等接口返回再改下拉框，慢网下会出现“已选但未生效”的滞后感；若失败仅提示不恢复，界面会与后端不一致 | 采用乐观更新 + 失败回滚到 `previous` 分配，并在下拉行内显示错误；成功以服务端返回的 `ModelAssignmentView` 覆盖；单测覆盖切换、恢复平台默认与失败回滚断言。 |
| 6 | 助手模型菜单原按 `api_base/model/key` 是否齐全判定自定义可用；改为分配制后若仍按旧字段会与实际生效模型不一致 | `AssistantView` 仅以 `assignments.assistant.effective === "custom"` 判定自定义可用，平台默认模型名取 `defaults.assistant`；分配被清空或模型删除后菜单自动回落到仅平台默认并把本地选择切回 official。 |
| 7 | 模型设置页若在编辑/测试/删除后直接改本地 `models` 数组，用途下拉的模型名显示会与新名称不一致 | 添加、编辑、测试成功、删除成功后统一重新请求 `GET /me/models` 刷新整个设置（测试仍然保留当前卡片的测试状态提示）；单元测试断言调用次数与视图更新。 |
| 8 | `last_tested_at` 若直接截取 ISO 字符串会把 UTC 时间当本地时间显示 | 用既有的 `beijingDateKey` + `formatBeijingClock` 转为北京时间 `YYYY-MM-DD HH:mm`，单测按 `2026-12-24T00:01:00Z → 2026-12-24 08:01` 断言。 |
| 9 | 旧版 `CodeEditor` 方案中若只把 textarea 改成透明叠层，legacy/base 的 `.exercise-code-input { ... !important }` 与 `.exercise-subjective textarea`（边框、背景、字号、行高）会覆盖或错位 | 以 `.code-editor .code-editor__input` 两类选择器 + 必要 `!important` 统一透明背景/无边框/13px 行高 22px/等宽字体/`min-height: 0`；高亮层 `.code-editor__code` 与行号 `.code-editor__lineno` 使用同一 22px 行高和 12px 14px 内边距；单测断言 token 分类、Tab/Shift+Tab、多行选区、占位与滚动偏移，真实浏览器 E2E 断言行号、高亮、高度与 Tab 追加 4 空格。 |
| 10 | 代码编辑器若把 Tab 默认行为放行会移走焦点；若在 `Tab` 时用 `v-model` 异步更新再设光标会错位 | 阻止默认行为后同步写入 `element.value` 并 `emit`，在 `nextTick` 里重新聚焦并恢复 `selectionStart/End`（多行缩进/反缩进分别按首行与总移除量计算）；禁用态直接跳过处理。 |
| 11 | 代码编辑器保留原 textarea 类名与无障碍标签，但原测试用 `textarea.exercise-code-editor[aria-label=...]` 与 E2E `getByLabel("代码编写题作答")`；若把 aria-label 挂在组件根 div 上会找不到 textarea | `CodeEditor` 用 `label` prop 并渲染在内部 textarea 的 `aria-label`；组件根只承担样式与点击聚焦；E2E 与 33 项作答页单测保持通过。 |
| 12 | 个人设置注销密码框与按钮在实测中底边与顶边刚好相接（0px，视觉叠边），且不同字体回退下可能看似重叠 | `.settings-danger-zone` 的直接子字段加 12px 下边距、直接子操作行加 12px 上边距（不作用于确认框内部操作）；E2E 与截图核对密码框底到按钮顶 12px。 |
| 13 | 旧测试与文档仍大量引用 `/me/model-settings`、两作用域 JSON、`ModelSettingView`、`UserModelSettingRecord` | 后端 4 个测试文件、前端 API/视图/助手单测与 E2E、README / UI 规范 / 需求规格 / 交接文档同步更新；旧接口与旧迁移表结构仅保留在迁移历史与历史审查文档中。 |
| 14 | 模型配置上限 10 只在按钮禁用层面处理可被直接调用接口绕过 | 后端 `create_model` 在事务前统计当前数量并拒绝第 11 个（`422 MODEL_SETTINGS_INVALID`，消息含上限 10）；集成测试创建 10 个后验证第 11 个失败；前端达上限同时禁用按钮并显示提示。 |
| 15 | 新增模型配置字段名为空、重名（含大小写差异）或更新为他人模型应有明确错误 | 服务端 `normalize_config_name` 校验、`_ensure_unique_name` 不区分大小写并支持排除自身；集成测试覆盖空名、超长、控制字符、重复名（含 `MAIN` 与 `main` 场景）及重名更新；跨用户读取/更新/删除/测试/分配均 404。 |

## 保留项（按用户决策/范围）

- 学习助手单会话 5 轮上限本轮未改，方案见交付说明（第 4 点等待确认后再实现）。
- 模型设置仍只针对 OpenAI 兼容的 HTTPS 接口，不引入价格、余额、付费展示或价格字段；Embedding 始终平台固定。
- 题目生成没有单次按模型名切换入口（按用途分配决定）；学习助手仍保留每轮 `model_source`（平台默认 / 已分配自定义）二选一。
- 代码编辑器不执行代码、不做自动补全 / 括号配对 / 多语言高亮（一期课程 Python）；错题复习页的代码作答仍沿用原 textarea（本轮按用户仅指“练习作答页”）。
- 个人设置其他分区与桌宠、学情、首页等未改动。

## 验证结果

| 检查 | 结果 |
|---|---|
| 后端定向（`test_model_settings.py` + `test_model_settings_api.py` + `test_model_configs_migration.py`） | **54 passed in 20.65s**（领域名称/视图单测、接口默认态 / 添加校验 / 密钥保护 / 更新分配与 10 上限 / 测试连接 / 用户隔离 / 越权 404、0024 升级降级与旧数据迁移） |
| 后端定向（`test_assistant_api.py`、`test_user_settings_api.py`、`test_generation_worker.py` 与 `test_tutor_api.py` 模型相关用例） | 全部通过（改用 `/me/models` + `/me/model-assignments/{scope}` 与 `UserModelRecord` / `UserModelAssignmentRecord` 种子） |
| 后端全量 `pytest -q`（`PYTEST_DEBUG_TEMPROOT=.local/pytest-temproot-r19full`） | **921 passed in 916.63s（15 分 16 秒）**；较上轮 918 增加 3 项（模型名称单测、模型设置接口重写新增用例、迁移测试） |
| `ruff check app tests alembic` / `mypy app` | All checks passed! / Success: no issues found in 207 source files |
| 前端全量 Vitest | **93 个文件 / 807 项 passed**（较上轮 92/800 增加 1 文件 7 项：新增 `CodeEditor.test.ts` 5 项，重写 `ModelSettingsView.test.ts` 8 项，更新 `modelSettings.test.ts` 与 `AssistantView.test.ts`） |
| `npm run type-check` / `npm run build` | 通过 / 构建成功（入口 `index-Cc53D8Q2.js` 210.04 kB / gzip 76.55 kB；样式 `index-DVKnFBYZ.css` 497.95 kB / gzip 81.61 kB） |
| Chromium E2E（`.local/playwright-alt.config.cjs` 5273/8100 + 测试库 + 假 Embedding/LLM，`--trace off` + 新输出目录，`processes.json` 前后备份恢复） | **35 项分三段全部通过**：A 12 passed / B 11 passed / C 12 passed（1.3m）；`assistant.spec.ts` 模型设置改为添加 2 个配置 → 分配题目生成/学习助手 → 助手模型按钮跟随学习助手分配 → 恢复平台默认 → 行内确认删除；`reference-questions.spec.ts` 代码编写题断言行号、`if / return / True / 1` 高亮、编辑器高度 ≥320px、占位隐藏与 Tab 追加 4 空格；`user-settings.spec.ts` 断言注销密码框底到「申请注销账号」顶间距 ≥10px |
| 视觉与实测 | 截图 `.local/visual-review/model-settings-r19-1536.png`、`model-settings-r19-1366.png`、`model-settings-r19-edit-1366.png`、`model-settings-r19-375.png`、`settings-privacy-r19-1366.png`、`code-editor-r19-1366.png`、`code-editor-r19-375.png`；个人设置注销密码框与按钮间距实测 12px；模型设置页与代码编辑器在 1366/375 无横向溢出 |

