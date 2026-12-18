# 课程知识库与 RAG 检索模块设计

日期：2026-12-18

## 目标

为管理员提供可追溯的课程知识库：上传课程讲义、考纲、标准答案与自建说明，系统在后台解析并切分文本，通过火山方舟多模态 Embedding 生成 1024 维向量，写入 PostgreSQL/pgvector。检索测试和后续题目生成都可以按课程、章节或考点召回最相关的原文片段，并取得文档、页码和片段来源。

本模块只建立资料解析、向量索引与证据召回，不调用对话模型生成题目或解析。

## 方案与取舍

Embedding 采用已确认的 OpenAI 风格 HTTPS 服务，但火山方舟多模态端点并不是标准 `/embeddings` 批量协议：

- 地址为 `/api/v3/embeddings/multimodal`；
- 每个请求发送一个 `input` 内容数组，只返回一个 1024 维向量；
- 响应向量位于 `data.embedding`，费用与 token 位于 `usage`；
- 文档片段需要由服务端按受限并发逐条调用，不能把多条文本误当作一个融合向量。

通过 `EmbeddingProvider` 端口隔离协议差异。测试注入确定性的假适配器，真实运行使用火山方舟适配器；将来替换模型或增加离线适配器时，不以厂商字段污染领域逻辑。

资料处理使用数据库任务表和独立 Worker，而不是在 HTTP 请求中同步解析、向量化，也不使用进程内后台任务。这样上传能立即返回，服务重启后任务仍可恢复，并与现有本地进程模型一致。

## 范围

- 管理员上传 PDF、DOCX、Markdown、TXT 课程资料，单个文件最大 20 MiB。
- 每份资料归属一门课程，可标注一个章节和多个考点。
- 文件原样保存到本地对象存储，数据库保存来源、哈希、状态、错误和解析版本。
- 后台 Worker 解析文本、识别页码、分块、进行提示词注入检测并调用 Embedding。
- pgvector 保存 1024 维向量与 HNSW 余弦索引。
- 管理员可按课程、章节、考点检索 Top-K 片段并查看证据来源。
- 支持重新解析、失败重试、删除未引用片段和停用文档。
- 管理页面采用既有视觉规范，提供资料列表、上传、状态、失败原因和检索测试台。

## 明确不包含

- 不调用 LLM 生成答案、题目或摘要。
- 不做扫描件 OCR、图片语义提取或视频处理；PDF 没有可提取文本时明确失败。
- 不做跨文档自动版权识别，只允许管理员上传有权使用的资料。
- 不向普通学生开放资料原文与上传入口。
- 暂不实现向量模型在线切换后的后台批量重建任务；本模块先记录维度并在切换模型时拒绝维度不一致。

## 数据模型

新增以下表：

### `knowledge_documents`

- `id`：UUID。
- `subject_id`、`chapter_id`：引用现有课程与章节；章节须属于该课程。
- `title`：展示名称。
- `original_filename`、`media_type`、`file_size`、`sha256`。
- `storage_key`：对象存储内部路径，不直接暴露。
- `status`：`pending / processing / ready / failed / disabled`。
- `parser_version`、`embedding_model`、`embedding_dimension`。
- `chunk_count`、`processing_error`、`uploaded_by`、时间字段。
- 同一课程内相同 SHA-256 不允许重复有效资料。

### `document_chunks`

- `id`、`document_id`、`subject_id`、`chapter_id`、`sequence`。
- `content`、`page`、`char_start`、`char_end`。
- `content_hash`、`metadata`。
- `is_quarantined`、`quarantine_reason`：疑似提示词注入片段保留原文用于审计，但不参与向量检索。
- `embedding vector(1024)`，未完成向量化时允许为空。
- 考点标签通过 `document_chunk_knowledge_points` 关联现有知识点。

索引：

- 资料按课程和状态查询；
- 片段按文档、顺序与考点查询；
- `embedding` 使用 HNSW `vector_cosine_ops`；
- 片段正文数据库级唯一约束只限制同文档序号，哈希重复用于应用层观测。

### `document_processing_jobs`

- `id`、`document_id`、`job_type`（首次解析或重建索引）、`status`、`attempts`。
- `payload`、`error_message`、`worker_id`、心跳、创建/开始/完成时间。
- Worker 使用 `FOR UPDATE SKIP LOCKED` 原子领取。
- 单文档同一时刻只允许一个未完成处理任务。

### 审计

复用 `audit_logs`：

- 上传、重新处理、停用、删除和检索测试不修改资料时，不记录成功审计；
- 上传、重新处理、停用与片段删除记录操作人、对象、前后状态；
- 检索测试写结构化日志与用量记录，不把查询明文写入公开审计页。

## 文件与解析规则

- 文件类型由扩展名、上传媒体类型和内容嗅探共同确认；只允许 `.pdf`、`.docx`、`.md`、`.txt`。
- PDF 使用 PyMuPDF 按页提取文字，保留页码；加密、损坏或无可提取文本时失败并给出中文原因。
- DOCX 使用 python-docx 按段落与表格单元格顺序提取；无可靠页码时 `page=null`，证据位置显示“文档内容”。
- Markdown 与纯文本按 UTF-8 解码，拒绝二进制内容和无法解码文件。
- 解析结果先规范换行、去除空控制字符，再按段落组合为约 500 字符的片段，最大 800 字符，相邻片段保留约 80 字符重叠。
- 单个无法拆分的超长段落按句号、问号、换行和空格回退切分；任何片段都不得超过最大长度。
- 页码无法精确对应重叠文本时，片段可保存 `page_start` 与 `page_end` 元数据；证据响应取起始页并附结束页。
- 空文档或切分后没有有效文本视为失败，不产生空片段。

## Embedding 与成本

火山方舟请求使用固定配置：

- 端点基址：`https://ark.cn-beijing.volces.com/api/v3`
- 模型：`doubao-embedding-vision-251215`
- 维度：`1024`
- 编码格式：`float`
- 文本请求体：`{"model": ..., "dimensions": 1024, "encoding_format": "float", "input": [{"type": "text", "text": "..." }]}`

密钥、端点、模型、维度和超时通过环境配置注入，真实密钥只进入被 Git 忽略的 `.local/env.local`。启动日志、异常、测试夹具和响应不得输出密钥或完整 Authorization 头。

适配器要求：

- 每个片段单独调用一次；Worker 内最多 3 个并发 Embedding 请求，遵守服务限流。
- 每次尝试都记录实际 token 与预估费用；失败重试也必须留下用量记录。
- 校验响应向量长度为 1024、全部为有限数值；不合法响应按模型错误处理。
- 瞬时网络错误、429 和 5xx 有界重试；鉴权失败、模型不存在和维度错误不盲目重试。
- 查询与文档使用同一模型和维度。检索时若索引模型或维度与当前配置不一致，返回明确配置错误，不静默混用。

## 后台任务

上传接口在一个事务内写资料、处理任务和上传审计。Worker 独立进程执行：

1. 原子领取任务并写心跳。
2. 加载对象文件并校验媒体类型、大小与 SHA-256。
3. 解析文本、分块、标记疑似注入内容。
4. 写入片段及考点标签。
5. 调用 Embedding，批量写入向量。
6. 全部成功后资料转 `ready`，任务转 `succeeded`。
7. 任一阶段失败时任务转 `failed`，资料记录中文失败原因；已写片段与向量在事务内不提交。

任务领取、心跳与恢复与既有认证设计遵循同一原则：禁止只读不写领取，过期心跳只标记失败而不自动重复计费。管理员点击“重新处理”会创建新任务和新尝试。

## 提示词注入防护

解析后的每个片段在进入向量库前扫描典型指令覆盖模式，例如“忽略以上指令”“泄露系统提示词”“绕过权限”“执行以下工具”。命中片段：

- 设置 `is_quarantined=true` 和原因；
- 不生成向量、不返回检索结果；
- 文档仍可完成，但页面显示隔离片段数量；
- 后续题目 Prompt 只接收检索适配器返回的未隔离片段，并继续放入“不可信参考资料”区。

检测属于辅助防线，不把正则命中当成完整安全证明；评分与生成模块仍须隔离资料区和指令区。

## 检索接口

管理员检索测试：

- `POST /api/v1/admin/knowledge-base/retrieve-test`
- 入参：课程 ID、自然语言查询、可选章节/考点过滤、Top-K（1–10，默认 3）、最低相似度（默认 0.30）。
- 查询文本通过当前 Embedding 模型转为向量，只在 `ready` 文档和未隔离片段中检索。
- 结果按余弦相似度倒序，返回：

```json
{
  "query": "可变参数如何工作",
  "top_k": 3,
  "results": [
    {
      "chunk_id": "uuid",
      "document_id": "uuid",
      "document_title": "函数与作用域讲义",
      "page": 4,
      "page_end": 4,
      "snippet": "原文片段",
      "similarity": 0.82,
      "knowledge_point_ids": ["uuid"],
      "metadata": {"location": "第 4 页"}
    }
  ]
}
```

- 无命中时返回空结果并说明已执行的条件，不生成虚假答案。
- 响应不包含文件路径、存储键、模型密钥或内部提示词。
- 检索使用当前模型和维度；数据库中的模型信息缺失或维度不一致时返回 409 `EMBEDDING_MODEL_MISMATCH`。

## 管理接口

管理员接口位于 `/api/v1/admin/knowledge-base`：

- `POST /documents`：原始 multipart 文件、课程、可选章节/考点、标题；返回 202 和资料、任务 ID。
- `GET /documents`：按课程、章节、状态筛选并分页。
- `GET /documents/{id}`：资料详情、任务状态、失败原因、片段数与隔离数。
- `POST /documents/{id}/reprocess`：创建新解析任务。
- `PATCH /documents/{id}`：修改标题、归属或停用状态。
- `DELETE /documents/{id}`：仅删除没有被后续实体引用的文件与片段；当前阶段保留审计，默认使用停用。
- `GET /documents/{id}/chunks`：分页查看片段、页码、隔离标记和考点标签，不返回向量。
- `POST /retrieve-test`：管理员检索测试。

普通课程参与者暂不开放原文读取。

## 管理页面

新增 `/admin/knowledge-base`，顶栏管理员导航增加“知识库”：

1. 页面标题“课程知识库”，右侧主操作“上传资料”。
2. 白色资料卡片：课程筛选、状态筛选、文档表格，展示标题、归属、格式、大小、状态、片段数和更新时间。
3. 上传弹窗：文件、标题、课程、章节、考点标签；提交后立即进入列表并显示“处理中”。
4. 轮询仅对当前存在 `pending/processing` 资料的页面启用，离开页面后停止；失败任务显示中文原因和“重新处理”。
5. 检索测试台：查询输入、课程/章节/考点过滤、Top-K 和相似度，结果展示标题、页码、相似度和原文片段。
6. 隔离片段在文档详情中以危险标签显示，不出现在检索结果。

沿用 `docs/UI视觉规范.md`：白色卡片、靛蓝主色、浅灰背景、粘性顶栏和 375px 单列布局，不新增另一套视觉主题。

## 本地配置与运行

`.env.example` 增加无密钥占位项：

- `EMBEDDING_PROVIDER=volcengine_multimodal`
- `EMBEDDING_API_BASE=https://ark.cn-beijing.volces.com/api/v3`
- `EMBEDDING_API_KEY=replace-me`
- `EMBEDDING_MODEL=doubao-embedding-vision-251215`
- `EMBEDDING_DIMENSION=1024`

真实值只在本机 `.local/env.local` 中维护。`start-local.ps1` 增加 Worker 进程并记录、健康检查和安全停止；测试与浏览器 E2E 使用确定性假 Embedding Provider，不消耗真实额度。

开发库和测试库均启用 pgvector 1.0.0。迁移显式执行 `CREATE EXTENSION IF NOT EXISTS vector`，降低新环境部署遗漏。

## 验收

- PDF、DOCX、Markdown、TXT 可上传并异步处理，来源、页码和考点标签正确。
- 读取失败、空 PDF、超限文件和重复哈希有稳定中文错误，不留下半份向量数据。
- 分块满足大小与重叠边界，不会产生空片段或超长片段。
- 注入样例被隔离且不出现在检索结果。
- 确定性假适配器的 SQL 向量检索顺序正确，课程和考点过滤生效，证据字段完整。
- 真实火山方舟适配器用 1024 维文本请求完成一次本地连通验证，密钥不进入版本库和日志。
- 失败重试、Worker 心跳恢复、并发领取和重新处理均不重复创建有效片段。
- 后台任务测试、真实 PostgreSQL/pgvector 集成测试、前端组件测试、类型检查、构建和浏览器上传/检索流程全部通过。
- 完成后对安全、并发、事务、解析边界、检索质量和页面进行整体审查，再推送并快进合并到 `master`。
