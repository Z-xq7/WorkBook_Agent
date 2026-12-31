# 学习首页近 7 天统计与学习助手输入区重设计 实施计划

**分支**：`codex/home-stats-assistant-composer`（从 `master` 切出，完成后 `--ff-only` 合并）

## 任务 1：后端附件与模型来源覆盖

1. `domain/assistant.py`：新增附件常量（数量 3、单文件 5 MiB、存储 20000 字）与 `AssistantAttachmentNotFound / AssistantAttachmentLimitReached / AssistantAttachmentTooLarge`。
2. `infrastructure/assistant_models.py` + 迁移 `0021_assistant_attachments.py`：新增附件表与索引/约束。
3. `infrastructure/assistant_store.py`：附件创建、删除未使用附件、发送前准备校验、`save_turn` 绑定 `message_id`、会话详情与历史上下文返回附件。
4. `application/assistant_prompts.py`：`build_attachment_prompt`（不可信标注 + 单文件/总量截断）；系统提示词补充附件不可信。
5. `application/model_gateway.py` + `infrastructure/model_settings_store.py`：`resolve_assistant_llm(prefer_source=...)` 与 `enabled_credentials(require_enabled=...)`。
6. `application/assistant_service.py`：`upload_attachment`、`delete_pending_attachment`、`send_message` 接收 `attachment_ids` / `model_source` 并在提示词与落库中生效。
7. `interfaces/http/assistant.py`、`assistant_schemas.py`、`errors.py`：上传/删除端点、严格请求字段、错误映射。

## 任务 2：学习首页近 7 天学习卡

1. `views/StudentHomeView.vue`：柱高常量 68/6、星期标签、三格指标、带数值与今日高亮的柱状图、空态入口；保留测试类名与无障碍输出。
2. `styles/redesign/components.css` + `responsive.css`：独立卡片、指标格、图表面板与窄屏适配。
3. 更新 `views/StudentHomeView.test.ts` 并补充星期/指标断言。

## 任务 3：学习助手整屏布局、侧栏与 Composer

1. `views/AssistantView.vue`：整屏结构、侧栏“学习助手 → ＋新建任务 → 历史会话”、附件上传/移除与文件条、模型选择器、消息附件展示、发送参数。
2. `api/assistant.ts`：附件接口、流式请求的 `attachment_ids` / `model_source`。
3. `styles/redesign/components.css` + `responsive.css`：整屏工作区、消息区取消 max-height、贴底居中 Composer、附件与模型菜单样式。
4. 更新 `views/AssistantView.test.ts` 与 `api/assistant.test.ts`，新增附件/模型选择用例。

## 任务 4：测试、文档与合并

1. 后端：`ruff check`、`mypy app`、助手/模型设置/迁移测试（含新增集成测试与迁移回归）。
2. 前端：`npm test -- --run`、`type-check`、`build`。
3. E2E：更新助手文案断言，新增“整屏布局 + 附件上传 + 模型选择”用例，全量 Chromium E2E 通过。
4. 截图核对 1366/375/320 无横向溢出，助手 1366×900 无整页纵向滚动、输入区贴底。
5. 同步 `docs/UI视觉规范.md`、`README.md`、`docs/开发交接文档.md`，写审查记录，合并 `master` 并推送。
