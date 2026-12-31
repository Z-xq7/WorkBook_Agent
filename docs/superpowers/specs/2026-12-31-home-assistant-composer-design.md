# 学习首页近 7 天统计与学习助手输入区重设计（2026-12-31）

## 背景

前端问题清单第二轮精修后有 2 处体验问题待解决：

1. 学习首页“近 7 天”统计卡与页面背景融合、层级弱、柱子无数字无星期，看不出每天练了多少，也不够显眼。
2. 学习助手页面不是整屏工作区：整页出现纵向滚动条，输入框悬在中部、下方留出大块空白；输入区缺少 Codex 式的附件与模型入口；“新建会话”按钮为蓝色主按钮、位置在“历史会话”标题下、与“学习助手”标题距离偏小。

## 方案

### 1. 学习首页：近 7 天学习卡重设计

- 独立纸感卡片 `.home-week-card`：白底纸面、16px 圆角、细边框，头部为柱状图图标 + “近 7 天学习”标题 + 副标题“每天一点积累，变化看得见”，右侧“查看学情报告 ›”。
- 三格指标 `.home-week-card__metrics`（保留测试依赖类名）：近 7 天作答（`summary.window_answered` 题）、正确率（`summary.window_correct_rate`，空为 `—`）、练习天数（`summary.practice_days / 7 天`）。
- 柱状图区 `.home-week-chart`：7 列网格，柱高 `max(6px, round(answered / max * 68))`；柱顶显示作答数（0 弱化），柱下显示星期（今天显示“今天”），今日列浅钴蓝底 + 钴蓝柱；每列 `title` 给出日期、作答数与正确率。
- 空状态 `.home-week-empty`：无作答时仍展示三格指标，下方虚线空态条“近 7 天还没有作答记录”+“去智能出题 ›”。
- 保留 `role="img"` + `aria-label` 与 `.visually-hidden` 逐日列表；加载中、失败重试、跨日刷新逻辑不变。不新增数据源，不编造柱高或指标。

### 2. 学习助手：整屏布局 + 侧栏顺序 + Codex 式输入区

- 整屏（≥1025px）：`.app-main:has(> .assistant-view)` 去内边距；`.assistant-view.workspace-view` 高度 `100vh`、`overflow: hidden`、`box-sizing: border-box`；`.assistant-layout` 填满 16px 圆角面板；消息区取消 `base.css` 的 `max-height: min(58vh, 620px)` 限制并内部滚动，输入区贴底（`margin: 0 auto 18px`，居中 `width: min(860px, calc(100% - 44px))`）。≤1024px 沿用折叠抽屉与页面滚动。
- 侧栏顺序与样式：`学习助手` → 16px 间距 → 浅色次按钮“＋ 新建任务”（`.assistant-new-btn`，白底细边框 + 加号图标）→ “历史会话”小标题 → 会话列表；文案“新建会话”统一改“新建任务”，空态欢迎按钮与轮次上限提示同步。
- Composer 采用 Codex 式大圆角框：顶部附件条（文件图标、文件名、大小、移除按钮），中间多行文本域（`min-height: 44px`、上限 160px），底部左侧纸夹按钮（`aria-label="添加文件"`）+ 字数/解析状态，右侧模型选择按钮 + 圆形发送按钮。
- 用户消息气泡上方显示不可移除的附件文件条，历史消息与流式回显一致。

### 3. 助手附件（前后端）

- 迁移 `0021_assistant_attachments` 新增 `assistant_attachments` 表：`id`、`user_id`（CASCADE）、`message_id`（可空，绑定消息后写入）、`filename`、`media_type`、`file_size`、`char_count`、`content_text`、`created_at`；索引 `(user_id, created_at)` 与 `(message_id)`，检查约束 `file_size >= 0`、`char_count >= 0`。
- 接口：
  - `POST /api/v1/assistant/attachments`（multipart `file`）：复用知识库文档解析器，支持 PDF / DOCX / Markdown / TXT；单文件 ≤ 5 MiB（`413 ASSISTANT_ATTACHMENT_TOO_LARGE`）、空文件/格式不符沿用 `422 DOCUMENT_INVALID` / `415 DOCUMENT_TYPE_UNSUPPORTED`；提取文本保留前 20000 字；返回 `{id, filename, media_type, file_size, char_count, preview}`。
  - `DELETE /api/v1/assistant/attachments/{id}`：仅允许删除本人尚未绑定消息的附件（204；否则 404）。
- 发送消息 `AssistantMessageRequest` 增加严格字段 `attachment_ids: list[UUID]`（≤3）与 `model_source: Literal["official","custom"] | None`；strict 模式通过 `BeforeValidator` 接受 JSON 中的 UUID 字符串。
- 发送时校验附件属于本人且未被使用（否则 `404 ASSISTANT_ATTACHMENT_NOT_FOUND`），把摘录以不可信数据块拼入用户消息提示词（单文件 ≤ 4000 字、总计 ≤ 8000 字），历史回合同样带附件摘录；用户消息正文仍保存原始文本，`GET /conversations/{id}` 返回每条消息的 `attachments` 列表。系统提示词把“用户上传附件”纳入不可信数据范围。
- 标题取用户文本；未使用附件可删除；已绑定附件不可重复使用；会话/消息删除时附件随外键级联清理。

### 4. 模型选择

- `resolve_assistant_llm(prefer_source=...)`：`official` 强制平台默认 `deepseek-flash`；`custom` 读取已保存的完整自定义配置（不受 `enabled` 开关限制），缺少配置时抛 `CustomModelUnavailable` 并走既有“模型不可用”兜底；不传时沿用 `enabled` 决定。`done` 事件与用量记录仍如实返回实际 `model_source` 与 `model`。
- 前端读取 `/api/v1/me/model-settings`：始终提供“平台默认 · deepseek-flash”；`api_base`、`model`、`api_key_configured` 齐全时追加“自定义模型 · {model}”。默认选中跟随 `effective`，切换后写入 `localStorage` 记忆；无自定义模型时只显示平台默认与“配置自定义模型 ›”入口（`/settings/model`）。发送时携带 `model_source`，设置加载失败时不传字段沿用后端默认。

## 边界与兼容

- 现有 `AssistantMessageRequest` 仅含 `content` 的调用保持兼容（新字段均有默认值）。
- 附件按钮与文件输入隐藏控件、模型菜单均提供中文 `aria-label`；错误使用 `role="alert"`，上传状态使用 `role="status"`。
- `assistant.system.v2` 只追加“用户上传附件”不可信说明，不改变工具定义与工具行为。
