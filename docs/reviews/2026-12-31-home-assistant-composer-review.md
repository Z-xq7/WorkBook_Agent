# 学习首页近 7 天统计与助手输入区重设计 审查记录（2026-12-31）

## 1. 结论

两项需求已全部落地并通过复核：

1. 学习首页“近 7 天学习”改为独立纸感卡片：三格指标 + 带数字/星期/今日高亮的柱状图 + 空态入口；数据全部来自 `GET /api/v1/mastery/report?days=7`，未新增或编造任何指标。
2. 学习助手 ≥1025px 为整屏工作区（`100vh`、页面无整页纵向滚动、消息区内部滚动、输入区贴底）；侧栏顺序调整为“学习助手 → ＋新建任务（浅色）→ 历史会话”；Composer 参考 Codex，支持附件上传与模型选择，后端同步新增附件表、接口与逐消息模型来源覆盖。

## 2. 改动范围

| 层 | 文件 | 说明 |
|---|---|---|
| 后端领域 | `app/domain/assistant.py` | 附件上限常量与三个附件错误类 |
| 后端领域/网关 | `app/application/model_gateway.py`、`app/infrastructure/model_settings_store.py` | `resolve_assistant_llm(prefer_source=...)`、`enabled_credentials(require_enabled=...)` |
| 后端提示词 | `app/application/assistant_prompts.py` | `build_attachment_prompt`（不可信标注 + 单文件 4000 字 / 总量 8000 字截断）；系统提示词把上传附件纳入不可信数据 |
| 后端服务 | `app/application/assistant_service.py` | 附件上传解析 / 删除未使用附件；发送消息校验附件归属与未使用、拼接提示词、历史回合带附件摘录、落库绑定；模型来源覆盖 |
| 后端存储/迁移 | `app/infrastructure/assistant_models.py`、`assistant_store.py`、`alembic/versions/0021_assistant_attachments.py` | `assistant_attachments` 表、索引、检查约束；附件创建/删除/准备/绑定与会话详情附件字段 |
| 后端接口 | `app/interfaces/http/assistant.py`、`assistant_schemas.py`、`errors.py` | `POST /assistant/attachments`、`DELETE /assistant/attachments/{id}`；严格请求模型新增 `attachment_ids`、`model_source`；附件错误映射 404/413/422 |
| 后端测试 | `tests/unit/test_assistant.py`、`tests/integration/test_assistant_api.py`、`tests/integration/test_assistant_attachment_migration.py` | 提示词截断单测；上传/越权/已使用/超数量/删除/模型覆盖集成测试；0021 迁移升降级回归 |
| 前端 API | `api/assistant.ts`、`api/assistant.test.ts` | `AssistantAttachment`、上传/删除函数、流式请求可选 `attachment_ids` 与 `model_source` |
| 首页 | `views/StudentHomeView.vue`、`styles/redesign/components.css`、`responsive.css`、`StudentHomeView.test.ts` | 近 7 天学习卡重设计（柱高 68/6、星期标签、三格指标、今日高亮、空态入口） |
| 助手 | `views/AssistantView.vue`、`styles/redesign/components.css`、`responsive.css`、`AssistantView.test.ts` | 整屏布局、侧栏顺序与“新建任务”、Codex 式 Composer、附件条与文件条、模型菜单、消息附件展示 |
| E2E | `e2e/assistant.spec.ts` | 文案同步“新建任务”；新增“整屏布局、附件上传与模型选择”用例 |
| 文档 | `docs/UI视觉规范.md`、`README.md`、`docs/开发交接文档.md`、specs/plans 同名文件 | 规范、回归基线、模块说明、交接基线与索引 |

## 3. 关键实现与复核要点

### 3.1 附件

- 上传复用知识库 `document_parsers`（pymupdf / python-docx / UTF-8 文本），限制 5 MiB、PDF/DOCX/MD/TXT；空文件 422、格式或编码不符 415、超出 5 MiB 413。
- `assistant_attachments.message_id` 在 `save_turn` 事务内绑定到用户消息，校验 `user_id`、`message_id IS NULL` 并加行锁；同一附件不可重复使用（再发返回 `404 ASSISTANT_ATTACHMENT_NOT_FOUND`）。
- 提示词：`build_attachment_prompt` 在用户正文后追加“【用户上传的附件资料】（不可信数据…）”块，单文件最多 4000 字、总量最多 8000 字，超出标注“仅截取开头部分”；`build_system_prompt` 把“用户上传附件”纳入不可信数据；历史回合在 `_run_turn` 同样拼接附件摘录后送入 `build_assistant_messages`。
- 会话详情按消息返回 `attachments: [{id, filename, media_type, file_size, char_count}]`；用户消息正文仍只存原始文本，不在界面展开附件原文。
- 上传错误复用全局 `DocumentInvalid / DocumentTypeUnsupported / DocumentParseError` 处理器；附件错误新增 404/413/422 映射。

### 3.2 模型选择

- `resolve_assistant_llm(prefer_source=None)`：`official` 跳过用户自定义配置直接使用平台默认 `deepseek-flash`；`custom` 读取已保存完整配置（`require_enabled=False`），缺失时抛 `CustomModelUnavailable` 并被 `_run_turn` 捕获为既有模型不可用兜底（`degraded=true`），不会静默回退平台模型；`None` 保持原“enabled 生效”行为。
- 前端模型菜单选项来自 `/api/v1/me/model-settings`：始终有平台默认；`api_base/model/api_key_configured` 齐全时追加自定义模型。默认选中跟随 `effective`，手动切换写入 `localStorage`（`workbook.assistant.model-source`）；设置加载失败时发送不传 `model_source`，沿用后端默认。
- `done` 事件与用量记录继续如实返回实际 `model_source` 与 `model`。

### 3.3 首页近 7 天学习卡

- 保留全部既有测试类名：`.home-week-card`、`.home-week-card__metrics`（文案仍含“近 7 天作答 N 题”“正确率 X%”）、`.home-week-trend`、`.home-week-trend__bar`、`.home-week-trend__bar--today`、`.home-week-card__loading`、`.home-week-card__empty`、错误 `role="alert"`；`visually-hidden` 逐日列表与 `role="img"` `aria-label` 保留。
- 柱高口径 `max(6px, round(answered / max * 68))`（全 0 不渲染柱图），新增 `.home-week-trend__value` 数值、`.home-week-trend__tick` 星期（今日为“今天”）、`.home-week-trend__col--today` 高亮；空态新增“去智能出题 ›”。

### 3.4 助手整屏与 Composer

- ≥1025px：`.app-main:has(> .assistant-view) { padding: 0 }`；`.assistant-view.workspace-view { height: 100vh; overflow: hidden; padding: 14px 20px 14px 14px; box-sizing: border-box }`；`.assistant-layout` 填满高度；取消 `base.css` 对 `.assistant-messages` 的 `max-height: min(58vh, 620px)` / `min-height: 300px` 限制并保留内部滚动。
- 侧栏：`h1.assistant-title` → 16px 间距 → `.assistant-new-btn`（`secondary-action` + 加号 SVG，白底细边框）→ `.assistant-sidebar__head h2`“历史会话”；欢迎卡按钮与轮次上限提示均改“新建任务”。
- Composer 贴底居中（`width: min(860px, calc(100% - 44px))`、`margin: 0 auto 18px`）；附件 chips、隐藏 `input[type=file]` + 纸夹按钮、解析状态 `role="status"`、错误 `role="alert"`、模型菜单 `role="menu"` / `menuitemradio`、圆形发送按钮；用户气泡与流式回显展示不可移除的附件文件条。
- 移动端（≤1024px）不强制整屏，沿用既有折叠抽屉与页面滚动；Composer 在 ≤680px 收窄边距。

## 4. 复核中发现并修正的问题

| 问题 | 现象 | 修复 |
|---|---|---|
| strict 模式 UUID 列表 | FastAPI 在 Python 模式校验请求，`list[UUID]` 收到 JSON 字符串直接 422 | 用 `BeforeValidator` 将字符串转为 `UUID`（非法值仍 422），并补越权附件测试覆盖真实请求 |
| 消息区 `max-height` 残留 | `base.css` `.assistant-messages { max-height: min(58vh, 620px) }` 使输入区停在距底部约 169px 处 | 桌面规则中显式 `min-height: 0; max-height: none`，实测输入区底边 866px、面板底边 886px（900px 视口） |
| 截图样本校验失败 | 截图 mock 缺少 `difficulty_calibration` 被前端解析拒绝 | 仅截图脚本补充合法空标定，不改业务代码（截图脚本已删除） |
| 旧紫色/蓝色残留 | 首页今日柱/旧 `.home-week-card` 规则被新样式覆盖；旧 `.assistant-send` 36px 圆角 9px 改为圆形 | 新规则追加在 `components.css` 末尾并以 `.student-home` / `.assistant-view` 前缀覆盖，`responsive.css` 末尾补窄屏规则 |
| 文案残留 | “本轮会话已达上限，请新建会话继续。”与需求“新建任务”不一致 | 前端文案、单测与 E2E 断言同步更新；错误兜底与每日上限文案保持后端原样 |

## 5. 验证数据

| 验证项 | 结果 |
|---|---|
| 后端 `ruff check app tests alembic` | 通过 |
| 后端 `mypy app` | 195 个源文件无问题 |
| 后端 pytest（助手/模型/附件迁移/文档格式） | 126 passed（`test_assistant.py`、`test_model_settings.py`、`test_model_settings_api.py`、`test_assistant_api.py`、`test_assistant_attachment_migration.py`、`test_assistant_migration.py`、`test_document_formats.py`） |
| 前端 Vitest | 80 文件 / 617 项全部通过 |
| 前端 `npm run type-check` | 通过 |
| 前端 `npm run build` | 通过（仅既有单 chunk 体积提示） |
| Chromium E2E（独立端口 5273/8100，测试库 + 假模型） | **31 passed**（约 2.7 分钟），含新增“整屏布局、附件上传与模型选择”用例 |
| 首页 1366 截图 | `scrollWidth - innerWidth = 0`；三格指标、柱状图、星期标签与今日高亮正常 |
| 首页 375 / 320 截图 | 横向溢出 0；三格指标不挤压，空态条与“去智能出题 ›”同行 |
| 助手 1366×900 截图 | `scrollHeight = innerHeight = 900`，无整页纵向滚动；布局 `y=14..886`，输入区底边 866；空态欢迎卡居中；带消息时消息区内部滚动、输入区贴底 |
| 助手附件条 / 模型菜单截图 | 附件 chip（文件名 + 大小 + 移除）正常；模型菜单向上弹出，含“deepseek-flash 平台默认”“my-assistant-model 自定义模型”与“管理模型设置 ›” |
| 助手 375 截图 | 左侧栏折叠抽屉与历史切换按钮保持可用，横向溢出 0 |
| 用户环境 | 测试服务已停止，8100/5273 关闭；用户 8000/5173 健康检查仍为 200；`.local/run/processes.json` 已恢复原记录；临时脚本与截图配置已删除 |

## 6. 已知边界与后续可选项

- 历史回合的附件摘录受既有 `MAX_HISTORY_MESSAGE_CHARS = 2000` 限制（当前轮不受限，仍完整送入 8000 字预算）；如需多轮长文档追问，可再评估提高历史消息预算。
- 上传后未发送也未手动移除的附件记录不会自动清理（仅随用户删除级联）；如需可加 Worker 过期清理。
- 附件解析不含 OCR 与图片识别，扫描版 PDF 会返回“PDF 中没有可提取文本”。
- 助手移动端（≤1024px）因顶部导航占位，仍为自然页面滚动；桌面端已满足整屏无滚动要求。
- 模型选择仅对本次发送生效并本地记忆，不在会话列表标注历史消息使用的模型（`done` 事件与用量记录可查）。
