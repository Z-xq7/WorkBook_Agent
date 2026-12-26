# 用户设置与个人数据模块设计

日期：2026-12-26

状态：已确认并已实现（2026-12-26 用户确认四项方向：头像入口顶栏＋侧栏双入口、不做深色模式、绑定邮箱为不发验证码的联系邮箱、数据导出 JSON＋30 天注销冷静期并在到期后由 Worker 自动清理；独立审查问题已修复，见 `docs/reviews/2026-12-26-user-settings-review.md`）

依据：`docs/需求规格说明书.md`（FR-01-03、FR-01-05、FR-23）、`docs/UI视觉规范.md`、`docs/开发交接文档.md`。

## 1. 目标与已确认决策

为学生与管理员提供可自主配置的个人资料、账号安全、学习偏好、通知提醒、数据导出与注销能力，并在全站右上角与侧栏用户卡提供头像菜单入口。

| 编号 | 决策 | 说明 |
|---|---|---|
| C1 | 顶栏＋侧栏双入口 | 内容区顶部新增轻量顶栏（反馈铃铛＋头像），点击头像弹出账号菜单；侧栏底部用户卡头像也打开同一菜单，侧栏“退出”文字按钮保留。不实现无后端数据支持的顶栏搜索框、连续学习天数与演示账号文案 |
| C2 | 不做深色模式 | 账号菜单不放“外观/深色模式”项；遵守《UI视觉规范》“不新增第二套主题”，不出现不可用的假开关 |
| C3 | 绑定邮箱为联系邮箱 | 仅做格式校验与全站唯一（不区分大小写），登录态下保存；不发验证码、不作为登录凭据、不引入邮件依赖。界面明确说明“仅作联系邮箱，不作为登录凭据” |
| C4 | JSON 导出＋30 天注销冷静期 | 一键下载本人学习数据 JSON（不含密码、密钥、会话）；注销申请需当前密码，提交后立即撤销全部登录会话并退出，30 天内重新登录可撤销；到期由 Worker 自动清理个人学习数据并停用匿名化账号 |

## 2. 非目标

- 不做头像文件上传（头像按显示名首字生成，沿用现有头像圆样式）；
- 不做深色主题、浏览器系统通知、邮件/短信推送（每日提醒只在首页按偏好显示站内提示）；
- 不做“立即清空学习数据（保留账号）”按钮；数据清除统一走 30 天注销冷静期；
- 不修改 `users.login`，不支持修改登录账号或邮箱登录；管理员账号不支持自助注销（接口返回 403）；
- 不把偏好接入复习间隔序列、组卷难度配比、题内助手模型等其余参数；本期偏好仅接入智能出题/自动组卷初始值、导出格式初始勾选与首页目标/提醒/反馈通知展示；
- 不新增前端依赖，不修改 `docs/imports/` 与 `前端概念稿/`。

## 3. 数据模型（迁移 `0017_user_settings`）

新表 `user_settings`（每个用户至多一行，首次写入时惰性创建；无行等价默认值）：

| 列 | 类型 | 约束 |
|---|---|---|
| `user_id` | UUID | 主键，外键 `users.id ON DELETE CASCADE` |
| `nickname` | varchar(32) | 可空；空表示使用默认显示名（登录名 `@` 前部分） |
| `gender` | varchar(16) | 非空默认 `unspecified`，`CHECK IN ('unspecified','male','female','other')` |
| `age` | smallint | 可空，`CHECK (age IS NULL OR age BETWEEN 10 AND 100)` |
| `email` | varchar(254) | 可空，统一小写存储 |
| `student_no` | varchar(32) | 可空 |
| `preferences` | jsonb | 非空默认 `{}`，存完整已归一化偏好对象 |
| `deletion_requested_at` | timestamptz | 可空 |
| `deletion_scheduled_at` | timestamptz | 可空，与上一列同为 NULL 或同为非 NULL（`CHECK` 成对） |
| `created_at` / `updated_at` | timestamptz | 非空默认 `now()` |

索引：唯一索引 `uq_user_settings_email_lower`（表达式 `lower(email)`，`WHERE email IS NOT NULL`）；部分索引 `ix_user_settings_deletion_due`（`deletion_scheduled_at`，`WHERE deletion_requested_at IS NOT NULL`）。

降级迁移只删除 `user_settings` 表及索引，不触碰其它业务表。

## 4. 领域规则

### 4.1 资料（`app.domain.user_settings`）

| 字段 | 规则 | 错误码 |
|---|---|---|
| `nickname` | 去首尾空白；空串/纯空白归一为 `null`；1–20 个字符、不得含控制字符 | `USER_PROFILE_INVALID` (422)，`details.field="nickname"` |
| `gender` | 四选一：`unspecified` / `male` / `female` / `other` | 同上 `gender` |
| `age` | 整数或 `null`，10–100 | 同上 `age` |
| `email` | 去空白后转小写；长度 ≤254；格式 `本地部分@域名`，域名含至少一个点，不允许空白/控制字符；空串归一为 `null` | 同上 `email` |
| `student_no` | 去首尾空白；空串归一为 `null`；1–32 个字符，仅 `A–Z a–z 0–9 _ -` | 同上 `student_no` |

- 显示名 `display_name = nickname ?? (login 的 @ 前缀，若为空则 login)`。
- 邮箱跨账号唯一（大小写不敏感）：冲突返回 `409 EMAIL_ALREADY_IN_USE`（“该邮箱已被其他账号绑定”），不区分占用者。
- 资料保存为整体替换（`PUT`），资料校验失败不写入任何字段。

### 4.2 学习偏好与通知

偏好对象固定 7 个字段，缺失或非法均拒绝：

| 字段 | 默认 | 规则 |
|---|---|---|
| `daily_goal` | `15` | 整数 5–50（首页“每日目标”提示） |
| `default_question_count` | `15` | 整数 5–20（智能出题默认题量、自动组卷默认总题量） |
| `default_difficulty` | `auto` | `auto` / `basic` / `intermediate` / `advanced` |
| `default_export_formats` | `["docx","pdf"]` | 非空、无重复，仅 `docx` 与 `pdf`，按 `docx`、`pdf` 顺序归一 |
| `feedback_notice_enabled` | `true` | 布尔；关闭后首页不展示反馈处理结果通知卡，`/feedback` 页与未读计数不变 |
| `daily_reminder_enabled` | `false` | 布尔 |
| `daily_reminder_time` | `null` | `null` 或 `HH:MM`（00:00–23:59，两位补零归一）；启用每日提醒时必须非空 |

- 非法偏好返回 `422 USER_PREFERENCES_INVALID`，`details.field` 指向字段；整对象原子替换。
- 时间按北京时间解释（前端以本地时间/`Asia/Shanghai` 判断是否到点）。

### 4.3 密码修改

- 新密码沿用账号密码规则：12–256 个字符；新旧相同返回 `422 PASSWORD_UNCHANGED`。
- 当前密码校验失败返回 `400 CURRENT_PASSWORD_INVALID`（不使用 401，避免前端误判登录过期）；不记录登录失败锁定，仅记录安全事件 `password_change_failed`。
- 成功后更新 `users.password_hash` 与 `updated_at`，同一事务内撤销该用户全部未撤销的 refresh session（原因 `password_changed`），记录安全事件 `password_changed`；返回 `204`。前端随后清除本地登录态并跳转登录页提示使用新密码登录。

### 4.4 注销与清理

- 保留期固定 30 天（`deletion_scheduled_at = deletion_requested_at + 30 天`）。
- 申请：`POST /api/v1/me/deletion` 需当前密码 + 学生角色；密码错误返回 `400 CURRENT_PASSWORD_INVALID`；管理员返回 `403 ADMIN_DELETION_FORBIDDEN`。首次申请写入两时间戳、撤销全部 refresh session、记录 `account_deletion_requested`；已处于待注销时校验密码后幂等返回当前状态，不延长保留期、不改首次申请时间。
- 撤销：`POST /api/v1/me/deletion/cancel`（登录态即可）清空两时间戳并记录 `account_deletion_cancelled`；未申请时幂等返回当前状态。
- 待注销期间账号仍可登录（`status` 保持 `active`），前端登录后展示待注销提示条与“撤销注销”按钮。
- 到期清理由 Worker 新增清理循环执行（默认每 60 秒扫描一次，单次最多 20 个，`FOR UPDATE SKIP LOCKED` 逐个事务处理；单账号失败只记录错误不影响其它账号）：
  - 清理该用户个人设置、refresh session、自定义模型设置、练习/题项/作答记录/草稿、错题/复习计划、掌握度与历史、题目反馈、AI 助手会话/消息/工具调用、题内提示回合、导出记录/文件索引（并尽力删除本地存储导出文件）、幂等记录、生成任务与步骤；
  - 删除该用户 `visibility='private'` 且无他人引用、无子题引用的自有题目；保留已进入共享题库（`public`）或仍被他人数据引用的题目，归属指向墓碑账号；
  - `users` 行保留为墓碑：`login` 改为唯一占位 `deleted-{user_id_hex}`，`password_hash` 改为不可验证占位（`!disabled`），`status='disabled'`；`user_settings` 行删除；
  - 该用户相关安全事件（`user_id` 匹配或 `login_name` 等于原登录名，含历史上 `user_id IS NULL` 的登录失败事件）均清空 `login_name`，随后记录 `account_purged`（`user_id` 指向墓碑，`login_name` 为空）。
- 因注销账号无法再次登录，登录失败不视为账号存在性泄露。

## 5. 接口契约

统一前缀 `/api/v1`，全部要求登录（未登录 401）。请求体 `extra="forbid"`，类型非法返回既有 `422 VALIDATION_ERROR`。

### 5.1 `GET /api/v1/me/settings` → 200

```json
{
  "account": { "login": "student@example.com", "role": "student" },
  "profile": {
    "nickname": null,
    "display_name": "student",
    "gender": "unspecified",
    "age": null,
    "email": null,
    "student_no": null
  },
  "preferences": {
    "daily_goal": 15,
    "default_question_count": 15,
    "default_difficulty": "auto",
    "default_export_formats": ["docx", "pdf"],
    "feedback_notice_enabled": true,
    "daily_reminder_enabled": false,
    "daily_reminder_time": null
  },
  "deletion": null
}
```

`deletion` 为 `null` 或 `{ "requested_at": ISO8601, "scheduled_at": ISO8601 }`。无 `user_settings` 行时返回全部默认值。

### 5.2 `PUT /api/v1/me/profile`

请求：`{ "nickname": str|null, "gender": str, "age": int|null, "email": str|null, "student_no": str|null }`（五个字段均必填，空值显式传 `null`）。成功返回 5.1 完整视图；校验错误 422 上述码；邮箱冲突 409 `EMAIL_ALREADY_IN_USE`。不要求密码。

### 5.3 `PUT /api/v1/me/preferences`

请求：4.2 的 7 个字段全部必填。成功返回 5.1 完整视图；非法 422 `USER_PREFERENCES_INVALID`。

### 5.4 `POST /api/v1/me/password`

请求：`{ "current_password": str, "new_password": str }`。成功 `204` 无响应体；错误见 4.3。

### 5.5 `GET /api/v1/me/export` → 200 附件

- 响应头：`Content-Type: application/json; charset=utf-8`、`Content-Disposition: attachment; filename="workbook-data-{YYYYMMDD}.json"`（北京时间日期）、`Cache-Control: no-store`。
- 响应体为 UTF-8 JSON（`ensure_ascii=False`），字段：
  - `exported_at`（UTC ISO8601）、`account`（`login`、`role`、`created_at`）、`profile`、`preferences`、`deletion_*` 状态；
  - `exercises`（含 `items` 快照与每项作答记录摘要）、`answer_drafts`、`answer_records`（含归因）、`wrong_questions`、`review_plans`、`masteries`、`mastery_history`（含关联题目/数据）；
  - `question_feedbacks`、`assistant_conversations`（含消息，工具调用参数/结果）、`tutor_turns`、`workbook_exports`（元数据，不含文件二进制）、`model_settings`（仅 `scope`、`enabled`、`api_base`、`model`、`last_tested_at`，不含密钥密文与明文）、`preset_paper_attempts`。
- 绝不包含：`password_hash`、refresh token/会话、API Key（明文或密文）、安全事件、其他用户数据。
- 记录安全事件 `data_exported`。

### 5.6 `POST /api/v1/me/deletion` 与 `POST /api/v1/me/deletion/cancel`

- 申请请求：`{ "password": str }`，成功 200 返回 5.1 完整视图（`deletion` 非空）；错误见 4.4。
- 撤销请求无请求体，成功 200 返回 5.1 完整视图（`deletion: null`）。
- 两个接口均自然幂等；申请成功会撤销全部登录会话，当前 access token 也随之失效。

### 5.7 错误码汇总

| HTTP | code | 触发 |
|---|---|---|
| 400 | `CURRENT_PASSWORD_INVALID` | 修改密码/申请注销时当前密码错误 |
| 403 | `ADMIN_DELETION_FORBIDDEN` | 管理员申请注销 |
| 409 | `EMAIL_ALREADY_IN_USE` | 绑定邮箱与其他账号重复 |
| 422 | `USER_PROFILE_INVALID` | 资料字段不合法（`details.field`） |
| 422 | `USER_PREFERENCES_INVALID` | 偏好字段不合法（`details.field`） |
| 422 | `PASSWORD_UNCHANGED` | 新密码与当前密码相同 |
| 422 | `INVALID_PASSWORD` | 新密码不满足 12–256 字符 |

## 6. 前端设计

### 6.1 账号菜单与入口

- `AppShell.vue`：`.app-stage` 顶部新增 `.shell-topbar`（仅登录后渲染），右侧依次为：
  - 铃铛链接 `RouterLink` 到 `/feedback`，`aria-label="我的反馈"`，线性铃铛 SVG；
  - 头像按钮 `.avatar-shell`（显示名/昵称首字大写），`aria-haspopup="menu"`、`aria-expanded`、`aria-label="打开账号菜单"`。
- 侧栏用户卡名称改为 `display_name`（设置加载前退回登录名前缀）；头像改为同一菜单的第二个触发按钮；原“退出”按钮保留。
- `UserMenuPanel.vue`（新组件）浮层卡片（桌面右上角固定定位，≤760px 适应视口宽度、不横向溢出）：
  - 顶部：头像圆、显示名、副行 `角色标签 · 登录账号`（或已绑定邮箱）；
  - 三格快捷入口：**我的组卷** → `/workbooks`、**错题本** → `/wrong`、**学情报告** → `/mastery`，各带线性 SVG 图标；
  - 列表行：**个人设置** → `/settings`；管理员额外显示 **管理端** → `/admin`；底部 **退出登录**（红色文字按钮）沿用现有退出流程；
  - 不放“外观/深色模式”；不出现概念稿中的演示课程/学期、火焰天数。
- 交互：点击触发按钮切换；`Esc`、点击外部、路由变化关闭；打开后焦点进入菜单，关闭后回到触发按钮；菜单内链接按正常导航工作。`role="menu"` / `role="menuitem"`（退出为 `menuitem` 按钮）。
- 待注销提示条：设置已加载且 `deletion` 非空时，在 `.shell-topbar` 下方显示 `.account-pending-banner`（说明“账号将于 YYYY-MM-DD 清理，期间可撤销”）与“撤销注销”按钮，调用撤销接口并更新提示。

### 6.2 个人设置页 `/settings`（`UserSettingsView.vue`，`ROUTE_TITLES.settings="个人设置"`）

- 页面头部：`h1`“个人设置” + 一行副标题；主体 `.settings-layout`（左 216px 粘性分组导航，右分区卡片；≤900px 单列，导航变横向可滚动胶囊）。
- 加载：页面挂载调用 `GET /me/settings`，加载中显示“正在加载个人设置…”，失败显示 `role="alert"` 错误与“重试”；加载成功后才渲染各分区。
- 分区（全部可见，左侧导航点击滚动定位并高亮）：
  1. **个人资料**：头像预览（显示名首字）+ 说明“按显示名首字生成”；昵称（maxlength 20，占位默认显示名）、性别下拉、年龄（可选，10–100）、学号（可选，≤32）；保存按钮“保存资料”，保存中禁用；成功 `role="status"`“资料已保存”，失败 `role="alert"` 展示接口 message；成功后同步全局 `userSettings` store，使顶栏/菜单立即更新。
  2. **账号与安全**：只读登录账号；绑定邮箱输入 + “保存邮箱” + 已有邮箱时“解除绑定”（提交 `email: null`），说明“仅作联系邮箱，不作为登录凭据，无需验证码”；邮箱格式错误由接口 422 展示；成功后提示“邮箱已保存/已解除绑定”。修改密码表单：当前密码、新密码（提示 12–256 位）、确认新密码；前端校验两次一致与非空，失败 `role="alert"`；提交中禁用；成功调用 `auth.logout()` 清理本地态后设置 `auth.notice="密码已修改，请重新登录"` 并 `router.replace("/login")`。
  3. **学习偏好**：每日目标题量（5–50）、默认出题题量（5–20）、默认难度（自动/基础/提高/进阶）、默认导出格式复选（Word / PDF，至少一项）；说明各偏好生效位置；保存按钮“保存学习偏好”，成功/失败提示同上。
  4. **通知提醒**：复选“在首页展示反馈处理结果通知”（说明关闭后 `/feedback` 仍保留全部反馈与未读）；复选“开启每日练习提醒”+ 时间输入 `type=time`（未勾选时禁用）；保存按钮“保存通知设置”；校验开启时必须填写时间。
  5. **数据与隐私**：
     - 导出：说明导出范围，按钮“导出我的数据（JSON）”，点击调用 `apiClient.download("/me/export")` 并 `triggerBlobDownload`；成功提示“已开始下载学习数据”，失败 `role="alert"`；
     - 注销：学生显示说明与当前密码输入 + “申请注销账号”主危险按钮；点击后展开二次确认区（文案“确认提交注销申请？提交后立即退出登录，30 天内重新登录可撤销。”+“确认注销”与“暂不注销”按钮）；确认后成功即置 `auth.notice="注销申请已提交，30 天内重新登录可撤销"`、`auth.logout()` 并跳转 `/login`；错误保持表单并展示 `role="alert"`。`deletion` 非空时显示清理日期与“撤销注销申请”按钮（成功提示“已撤销注销申请”）。管理员显示“管理员账号不支持自助注销”。
- 所有按钮在请求中禁用并显示进行中文案；每处异步操作均有 `try/catch/finally`。

### 6.3 偏好在其他页面的生效

新增 Pinia `stores/userSettings.ts`：保存 `settings`、`preferences`（未加载时使用与后端一致默认值）、`loaded/loading/error`；`load(force=false)` 在 `AppShell` 登录后调用一次；提供 `updateProfile/updatePreferences/changePassword/exportData/requestDeletion/cancelDeletion` 包装 API 并同步状态。退出/换账号后由下一次 AppShell 挂载 `load(true)` 刷新。

- `GenerationForm.vue`：默认难度与默认题量（预填到“单选”数量）读取偏好；用户未手动修改过对应字段且偏好后加载完成时应用一次；加载失败保持现有默认（单选 15、自动）。
- `WorkbookView.vue`：`totalCountInput` 初始取 `default_question_count`（未触碰且偏好后加载时更新）；范围仍 5–30。
- `ExerciseResultView.vue` / `PresetPaperDetailView.vue`：Word/PDF 默认勾选取 `default_export_formats`（未触碰且偏好后加载时更新）。
- `StudentHomeView.vue`：
  - 今日练习计划卡增加“每日目标 {daily_goal} 题”说明；
  - `feedback_notice_enabled=false` 时不渲染反馈处理结果通知卡（请求与未读数据保留）；
  - `daily_reminder_enabled=true` 且当前北京时间已到 `daily_reminder_time` 时，在计划卡附近显示 `.home-reminder` 提醒条（含时间与“去智能出题”链接），未到点不显示；
  - 偏好加载失败静默使用默认值，不阻塞首页其余区块。

### 6.4 样式

在 `frontend/src/styles/redesign.css` 追加“用户设置”段落：`.shell-topbar`、`.avatar-shell`、`.user-menu` 及快捷格/条目/退出、`.account-pending-banner`、`.settings-layout`、`.settings-nav`、`.settings-card`、`.settings-field-grid`、`.settings-danger`、`.home-reminder`；复用现有 `--v3-*` 令牌与按钮/输入框类。1366/375/320 三档无横向溢出；≤760px 菜单宽 `min(320px, calc(100vw - 24px))`、右对齐；手机侧栏保持既有顶部两行结构。

## 7. 测试与验收

- 后端单元：资料校验（昵称边界、性别、年龄边界、邮箱格式/归一、学号字符）、偏好默认值与各字段边界/归一/非法、显示名、注销时间计算。
- 后端集成（真实测试库）：迁移升级/降级/再升级（表、约束、唯一邮箱、成对删除时间）；`GET /me/settings` 默认值；PUT 资料/偏好持久化与校验/邮箱唯一（大小写不敏感）；改密（错误当前密码、新旧相同、成功后旧密码登录失败、新密码可登录、全部会话失效、事件）；导出（各集合归属过滤、不含密码/密钥/他人数据、文件名头、事件）；注销（密码错误、管理员 403、首次/幂等/撤销/待注销仍可登录）；清理服务（删除个人数据、私有题目删除、公开题目保留、用户墓碑不可登录、到期前不清理、重复执行幂等、失败隔离）。
- 前端单测：`api/userSettings.test.ts`（解析与严格枚举、各请求路径、错误透传、下载）；`stores/userSettings.test.ts`；`UserMenuPanel.test.ts`（学生/管理员菜单项、快捷入口、打开关闭与 Esc/外部点击、退出）；`UserSettingsView.test.ts`（加载/重试、五个分区保存成功/失败、修改密码成功跳登录、导出调用、注销二次确认/错误/撤销、管理员提示）；`StudentHomeView.test.ts`（关闭反馈通知、每日提醒到点/未到点/关闭、每日目标文案）；`GenerationForm.test.ts` / `WorkbookView.test.ts` / `ExerciseResultView.test.ts` / `PresetPaperDetailView.test.ts`（偏好预填与失败回退）；路由 `settings` 标题与全部角色可访问。
- E2E 新增 `user-settings.spec.ts`：学生登录 → 顶栏头像打开菜单 → 进入个人设置 → 修改昵称/性别/年龄并保存 → 顶栏显示新昵称 → 绑定邮箱保存 → 保存学习偏好并到智能出题看到默认值与导出格式勾选 → 切换通知并看首页提示 → 下载导出 JSON（核对文件名/关键字段/无密钥）→ 修改密码后以新密码登录 → 提交注销并以原账号在冷静期内重新登录撤销；管理员登录仅见“管理端”入口并在设置页看到注销限制；1366/375/320 三档无横向溢出 + 320px 菜单不溢出。
- 回归：全量后端 pytest、ruff、mypy；前端 Vitest、type-check、build；全量 Chromium E2E；独立只读审查后修复并记录 `docs/reviews/2026-12-26-user-settings-review.md`。

## 8. 文档同步

实施完成后同步 `README.md`、`docs/开发交接文档.md`、`docs/UI视觉规范.md`（账号菜单与设置页段落）、本设计状态与 `.workbuddy/memory/2026-12-26.md`。
