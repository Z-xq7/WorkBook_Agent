# 2027-01-02 QA 安全加固审查记录（第二十一轮）

依据 QA 反馈的 4 组隐患（M1 / M2 / M4 / M5，编号沿用 QA 原文，无 M3）逐条核验代码后整改。核验结论：4 组问题均真实存在，其中 M5 关于 `.env.example` 的表述有误（文件实际已有 `MODEL_SETTINGS_ENCRYPTION_KEY` 条目），但生产环境未强制、交接文档 §6.3 未列出的问题成立；M2 的部署清单属尚未落地的 Docker Compose 阶段（仓库当前无 `docker-compose.yml` / Nginx 配置），已在交接文档新增 §6.4 作为落地必做项。

## 一、逐项核验与整改

### M1 助手附件在 API 进程内同步解析，阻塞事件循环

- 核验：`backend/app/application/assistant_service.py` 原 `upload_attachment` 在 `async def` 内直接调用同步的 `validate_upload` 与 `parse_document`（PyMuPDF / python-docx），5 MiB 上限、任意登录学生可触发，确认属实；`auth_service._verify_password` 已用 `asyncio.to_thread`，属遗漏。
- 整改：
  - 新增模块级同步函数 `_extract_attachment(filename, media_type, content)`，内部完成校验与解析；`upload_attachment` 通过 `await asyncio.to_thread(_extract_attachment, clean_name, media_type, content)` 调用，校验异常（`DocumentParseError` 等）仍按既有错误映射返回 413/415/422。
  - `domain/assistant.py` 新增 `MAX_ATTACHMENT_PAGES = 100`、`MAX_ATTACHMENT_PARSED_CHARS = 200_000`；`infrastructure/document_parsers.parse_document` 新增仅限关键字的 `max_pages` / `max_chars`（默认 `None` 保持知识库全量解析）。PDF 分支按页提取，页数达上限或字符预算用尽即停止，最后一页按剩余字符截断；DOCX / 文本分支按 `max_chars` 截断；PDF 关闭改为 `try/finally`。入库仍截 `MAX_ATTACHMENT_STORED_CHARS = 20_000`。
- 说明：`MAX_ATTACHMENT_PAGES` 限制页码上限而不限制 `get_text` 单页复杂度，但已把最坏耗时从「页数 × 单页」限定为 100 页 / 20 万字符以内；解析发生在工作线程后不再阻塞健康检查与其他请求。

### M2 登录限流以来源 IP 为键，反向代理后失真为全站共用

- 核验：`interfaces/http/auth.py` 使用 `request.client.host`；`scripts/start-local.ps1` 启动 uvicorn 未带 `--proxy-headers`；仓库无 Docker/Nginx 配置；`auth_policy.SOURCE_IP_RULE` 按 IP 全局 5 次/60 秒且锁 900 秒。即使在开发机直连场景，校园网 NAT 出口多人共享同一公网 IP 时同样会被一人锁死全站，确认属实。
- 整改（产品侧）：
  - `domain/auth_policy.py`：`SOURCE_IP_RULE` 更名为 `SOURCE_ACCOUNT_RULE`（规则数值不变：5 次/60 秒、锁 900 秒），语义改为「同一来源 IP 对同一账号」。
  - `infrastructure/auth_store.py`：`is_locked` 的来源条件限定 `login_name == login` 且 `source_ip == source_ip`；`failure_times` 的来源查询同样按 `(login, source_ip)` 过滤；事务咨询锁键由 `source-ip:{ip}` 改为 `source-account:{ip}:{login}`，不同账号不再互相串行。账号维度跨 IP 的 10 次/小时规则不变（仍只按 `login_name` 查询）。
  - 结果：同一出口 IP 下，对账号 A 的 5 次失败只锁定「该 IP 对账号 A」15 分钟，不再影响同 IP 的其他账号（含正确密码登录）。
- 整改（部署侧，写入交接文档 §6.4）：Nginx `proxy_set_header X-Forwarded-For $remote_addr;`；uvicorn 启动加 `--proxy-headers --forwarded-allow-ips=<nginx 固定地址/网段>`；Compose 固定 Nginx 静态地址。当前 `scripts/start-local.ps1` 为 127.0.0.1 直连开发，不加代理信任参数（避免本地任意进程伪造 `X-Forwarded-For`），生产部署以 §6.4 为准。
- 残留风险（已评估接受）：同账号跨 IP 的 10 次/小时锁定仍可被定向用来锁死某个已知账号（如管理员），但攻击者需要消耗 10 次失败并接受 15 分钟锁定周期，属于防爆破与可用性的经典权衡；一期 ≤20 人规模、管理员账号名称不公开枚举（未知登录名同样进入失败计数并同样返回 429，不泄露账号是否存在），暂不引入指数退避或站内通知（无管理员消息中心），留待二期部署阶段评估。来源规则失去跨账号「喷洒」拦截能力后，单账号仍受 10 次/小时兜底。

### M4 上传大小限制发生在 multipart 已完整落盘之后

- 核验：FastAPI 在进入处理函数前即解析 `UploadFile`，Starlette 将超过 1 MiB 的文件分段写入临时文件；应用层仅对 `/api/v1/auth/login` 按 `Content-Length` 预检 16 KiB，`_read_upload` / `_read_attachment` 的超限判断发生在解析后，确认属实。
- 整改：`interfaces/http/schemas.py` 定义 `UPLOAD_BODY_LIMITS`（助手附件 5 MiB + 1 MiB multipart 余量 = 6 MiB；知识库资料 20 MiB + 1 MiB = 21 MiB，与 QA 建议的 Nginx 6m / 21m 对齐）；`interfaces/http/app.py` 中间件在路由匹配与 multipart 解析前执行：
  - `POST` 上传路径且 `Content-Length` 超限 → `413`，错误码与路由既有异常一致（`ASSISTANT_ATTACHMENT_TOO_LARGE` / `DOCUMENT_TOO_LARGE`）；
  - `POST` 上传路径缺 `Content-Length` → `411 LENGTH_REQUIRED`（堵住 chunked 无长度头绕过应用层预检）；
  - 仅匹配精确路径 + POST（修复了初版未限方法导致 `GET /api/v1/admin/knowledge-base/documents` 被误判 411 的回归，`test_knowledge_base_api.py` 首跑发现并已修正）；
  - 非法 `Content-Length` 不再 `int()` 抛异常；登录 16 KiB 预检逻辑保留。
- 部署侧：交接文档 §6.4 要求 Nginx 分别设置 `client_max_body_size 6m` / `21m` 作为第二道防线。
- 残留风险：应用层只对带 `Content-Length` 的请求生效；缺少长度头的请求已被 411 拒绝，但若未来放开该限制，仍需依赖 Nginx 请求体上限。Starlette multipart 解析仍无「边读边限」的文件级上限，属于框架层限制，本期以「总请求体 ≤ 6 MiB / 21 MiB」约束。

### M5 自定义模型 API Key 的加密密钥回退到 JWT_SECRET

- 核验：`infrastructure/model_crypto.py` 在 `model_settings_encryption_key` 为空时用 `JWT_SECRET` 经 SHA-256 + 固定上下文派生 Fernet 密钥，确认属实；`.env.example` 实际已有 `MODEL_SETTINGS_ENCRYPTION_KEY`（QA 此点有误），但交接文档 §6.3 未列出、README 仅写「建议填写」、`Settings` 在生产环境未强制，风险成立。
- 整改：`core/config.py` 的 `require_secure_cookies_in_production` 新增 `APP_ENV=production` 且 `model_settings_encryption_key is None` 时抛出校验错误（与 `COOKIE_SECURE`、非假 LLM 同级，`Settings.load()` 报 `ConfigurationError`）；开发/测试环境保持回退 `JWT_SECRET` 派生，不破坏既有本地库密文。`.env.example` 注释改为「生产必须显式配置，否则轮换 `JWT_SECRET` 后旧 Key 无法解密」；README 模型设置段落与交接文档 §6.3 补列该密钥及更换影响；交接文档 §6.3 顺带补列 `ASSISTANT_LLM_API_KEY`。
- 附带修正：`.env.example` 的 `ASSISTANT_MAX_TURNS` 仍为第二十轮前的 5，已改为 50 与代码默认一致（若本地 `.local/env.local` 仍写 5，需用户自行确认是否需要同步，本轮不改用户环境文件）。
- 未做：未改变 `_fernet` 的派生算法与密文格式，已有开发库密文无需迁移。

## 二、测试与验证

新增/调整测试：

| 测试 | 覆盖点 |
|---|---|
| `tests/unit/test_document_formats.py::test_parse_document_stops_at_page_and_character_limits` | PDF 页数上限与字符上限、DOCX/TXT 截断 |
| `tests/integration/test_assistant_api.py::test_attachment_parsing_runs_off_the_event_loop_with_limits` | PDF 附件解析在非事件循环线程执行，且传入 `max_pages` / `max_chars` 上限 |
| `tests/integration/test_auth_login.py::test_ip_pair_failures_do_not_lock_another_account_from_the_same_source` | 同 IP 5 次失败锁学生账号后，同 IP 管理员仍可登录 |
| `tests/unit/test_auth_policy.py` | 常量改名与规则数值保持 |
| `tests/unit/test_request_limits.py`（新增 5 项） | 助手附件 413、知识库资料 413、缺 `Content-Length` 411、GET 列表不误判、非上传路径不受影响 |
| `tests/unit/test_credentials.py::test_production_requires_explicit_model_encryption_key` | 生产环境未配置加密密钥失败、配置 ≥32 字节后通过 |

定向结果：

- `ruff check app tests` 通过；`mypy app` 207 源文件通过；
- 单元组合（`test_auth_policy` / `test_credentials` / `test_document_formats` / `test_request_limits` / `test_assistant`）87 passed，补充 GET 不误判用例后 `test_request_limits.py` 5 passed；
- `test_auth_login.py` 12 passed；`test_assistant_api.py -k attachment` 2 passed；`test_knowledge_base_api.py` 7 passed；`test_request_limits.py` 5 passed。

全量回归与最终验证数据见《开发交接文档》§16 / §17 第二十一轮基线。

## 三、未改动与后续事项

- 无新数据库迁移（最新仍 `0025_assistant_context_summary`），无前端改动。
- Docker Compose / Nginx / API 容器参数尚未落地，§6.4 为落地时必做项；建议实施部署那一轮把三条配置写入 Compose 与 `nginx.conf`，并补一条部署冒烟（经 Nginx 访问时 `/api/v1/auth/login` 失败计数按真实客户端 IP 分桶）。
