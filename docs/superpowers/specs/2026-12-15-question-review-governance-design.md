# 题目公共化审核与复核池设计

日期：2026-12-15

## 1. 背景与目标

生成管线已经把通过全部质量闸门的题目以 `auto_passed + private` 原子写入。题目当前只对生成者本人可见，尚缺从“个人可用”沉淀为“公共资产”的人工审核链路，也没有管理员主动停用和恢复复核能力。

本阶段交付完整的题目治理纵切：

1. 管理员处理首次待公共化队列；
2. 直接公共化、修改后公共化或驳回；
3. 管理员主动停用题目并进入独立复核池；
4. 在复核池恢复原态、修改后恢复原态或废弃；
5. 批量公共化/驳回、版本乐观锁与统一审计；
6. 严格遵循现有原型的 `/admin/review` 管理页面。

核心目标：未公共化题只属于生成者本人；通过人工确认后才进入共享题库；并发审核不会静默覆盖；任何状态恢复都不能绕过公共化准入；历史练习快照不被审核修改影响。

## 2. 范围与非目标

### 2.1 本阶段包含

- `GET /api/v1/admin/review-queue` 待公共化与复核池队列；
- `POST /api/v1/admin/review/{id}/resolve` 单题审核与复核；
- `POST /api/v1/admin/review/resolve` 批量公共化或驳回；
- `POST /api/v1/admin/questions/{id}/suspend` 管理员主动停用；
- 管理员修改题目内容时复用领域 Schema 校验；
- 状态、可见域、版本号、内容校验、审计与并发控制；
- `/admin/review` 列表、详情、编辑、筛选、批量操作与键盘流；
- 后端 PostgreSQL 集成测试、前端组件测试与 Chromium E2E。

### 2.2 本阶段不包含

- 学生反馈提交、计数和自动停用；
- 手动重判作答、掌握度重算；
- 公共题库组卷、推荐、变式或预置卷；
- 题目物理删除、修改历史版本正文；
- 跨课程/跨考点修改题目归属；
- 新建审核表、消息队列、通知系统或数据库迁移；
- 教师独立角色，仍使用现有 `admin` 角色。

## 3. 约束与不变量

- 所有治理接口只允许 `admin`；学生得到现有 `403 ADMIN_REQUIRED`。
- 不改写 `ExerciseItemRecord.snapshot`；历史练习始终展示作答当时版本。
- `auto_passed` 必须为 `private`，`active` 必须为 `public`；`generating` 与 `discarded` 不可恢复。
- 被停用题进入 `suspended` 前必须同时保存 `previous_status` 与 `previous_visibility`。
- 恢复只能按保存的原态返回：`auto_passed + private` 或 `active + public`；数据不满足时必须拒绝，不得默认公共化。
- 每个修改状态的审核动作必须在单事务内更新题目、版本、前态字段和 `audit_logs`。
- 请求携带的 `version` 与数据库不一致时统一返回 `409 REVIEW_CONFLICT`，不覆盖其他管理员结果。
- 编辑后正文必须重新通过现有题目领域校验；不允许补丁绕过四项单选、唯一答案或宽度限制。
- 编辑不得改变 `owner_id`、`subject_id`、状态、可见域、版本、质量分和来源字段；这些字段不在补丁白名单。
- 队列响应属于管理端，可返回答案、解析与评分；题目正文和审计内容不记录 HTTP 认证信息、Prompt 或密钥。
- 页面延续白底、浅灰背景、`#4f46e5` 主色、56px 顶栏和现有卡片/按钮体系，不新增前端依赖。

## 4. 方案选择

### 方案 1：完整题目治理纵切（已选择）

一次完成待公共化、批量审核、主动停用、复核恢复与页面。

- 优点：形成真实可用的题库准入闭环，后续反馈模块可直接调用同一停用能力。
- 代价：状态机、编辑校验、并发和页面交互需要一起验证。
- 选择理由：当前题目数据已具备全部治理字段，继续拆分会让管理端无法看到完整流程。

### 方案 2：只做待公共化队列

- 优点：实现量较小。
- 代价：复核池和原态恢复仍为空，后续引入反馈时还要重新设计接口。
- 未选择理由：不能完成既定 Day 10 验收范围。

### 方案 3：只做后端 API

- 优点：便于单独验证状态机。
- 代价：管理员没有审核工具，无法完成“生成 → 即时可用 → 公共化”演示。
- 未选择理由：无法形成可交付纵切。

## 5. 状态机

### 5.1 待公共化队列

队列只包含 `status=auto_passed` 且 `visibility=private` 的未删除题。

| 当前状态 | 动作 | 修改正文 | 结果状态 | 前态字段 |
|---|---|---:|---|---|
| `auto_passed/private` | `publish` | 否 | `active/public` | 清空 |
| `auto_passed/private` | `edit_publish` | 是 | `active/public` | 清空 |
| `auto_passed/private` | `reject` | 否 | `discarded/private` | 清空 |

三种动作均要求请求版本等于当前版本，并递增版本号。直接公共化不修改正文、解析或评分，只改变准入状态。

### 5.2 主动停用

管理员可将 `auto_passed/private` 或 `active/public` 的题目标记为 `suspended`。

- 同一事务保存 `previous_status`、`previous_visibility`；
- `visibility` 设为 `private`，使共享题立即退出其他学生的新组卷与查询；
- 版本递增；
- 已停用、已废弃或生成中的题返回 `409 QUESTION_STATE_INVALID`；
- 原因只写入审计 `after.reason`，不扩展题目表。

### 5.3 复核池

复核池只包含 `status=suspended` 的题。

| 保存的原态 | 动作 | 修改正文 | 结果状态 |
|---|---|---:|---|
| `auto_passed/private` | `restore` | 否 | `auto_passed/private` |
| `auto_passed/private` | `edit_restore` | 是 | `auto_passed/private` |
| `active/public` | `restore` | 否 | `active/public` |
| `active/public` | `edit_restore` | 是 | `active/public` |
| 任意合法前态 | `discard` | 否 | `discarded/private` |

成功恢复或废弃后清空前态字段并递增版本。若前态字段缺失或组合不合法，停止事务并返回 `409 QUESTION_STATE_INVALID`，不猜测恢复目标。

## 6. 后端设计

### 6.1 队列查询

`GET /api/v1/admin/review-queue`

查询参数：

- `queue=pending|revision`，默认 `pending`；
- `subject_id`、`knowledge_point_id`、`type`、`model`、`task_id`；
- `page` 默认 1，`size` 默认 20、最大 100；
- 可选 `sort=quality_desc|oldest|newest`，默认 `quality_desc`。

默认按 `quality_score DESC NULLS LAST`、`created_at DESC`、`id DESC` 稳定排序。`task_id` 通过 `task_steps.detail.question_id` 与 `persisting/passed` 步骤关联，不新增冗余列。筛选只影响列表与总数，不改变队列定义。

响应：

```json
{
  "items": [
    {
      "id": "uuid",
      "type": "single_choice",
      "stem": "题干",
      "options": [{"key": "A", "text": "选项内容"}],
      "answer": {"correct_keys": ["A"]},
      "analysis": "解析",
      "error_cause_hint": "错因提示",
      "difficulty": "basic",
      "bloom_level": "understand",
      "self_assessed_difficulty": "basic",
      "subject": {"id": "uuid", "code": "python", "name": "Python 程序设计"},
      "knowledge_points": [
        {"id": "uuid", "code": "loops.break", "name": "break 语句", "is_primary": true}
      ],
      "status": "auto_passed",
      "visibility": "private",
      "version": 1,
      "owner_id": "uuid",
      "quality_score": 4.5,
      "quality_detail": {"answer_correctness": 4.6, "solvability": 4.4, "kp_hit": 4.5},
      "source_model": "deepseek-flash",
      "previous_status": null,
      "previous_visibility": null,
      "created_at": "ISO8601",
      "updated_at": "ISO8601"
    }
  ],
  "total": 1,
  "page": 1,
  "size": 20,
  "counts": {"pending": 18, "revision": 2}
}
```

`counts` 不受筛选影响，表示两个工作区的全局积压。

### 6.2 单题审核

`POST /api/v1/admin/review/{question_id}/resolve`

```json
{
  "version": 1,
  "action": "publish | edit_publish | reject | restore | edit_restore | discard",
  "patch": {
    "stem": "修改后的题干",
    "options": [{"key": "A", "text": "选项"}],
    "answer": {"correct_keys": ["A"]},
    "analysis": "修改后的解析",
    "error_cause_hint": "错因提示",
    "difficulty": "basic",
    "bloom_level": "understand",
    "self_assessed_difficulty": "basic"
  },
  "reason": "可选说明，最多 500 字"
}
```

- `patch` 只允许 `edit_publish` 与 `edit_restore`；其他动作传非空补丁返回 `422 REVIEW_PATCH_INVALID`。
- 编辑动作必须提供完整可验证的题目补丁，不能只改变状态或版本字段。
- 补丁与当前完整题目合并为 `GeneratedQuestion` 并运行 Pydantic、选项数量、唯一答案、考点码与主考点校验；内容不合法返回 `422 QUESTION_VALIDATION_FAILED`。
- 编辑更新正文、规范化题干哈希和 `updated_at`；原向量因正文可能变化而清空模型与维度字段，避免后续语义去重继续使用旧向量。题目仍可立即按状态规则使用，精确去重继续有效。
- 非编辑动作忽略或拒绝质量字段，任何动作都不能修改主体元数据。
- 成功响应返回 `id`、`status`、`visibility`、`version`、`updated_at`。

### 6.3 批量审核

`POST /api/v1/admin/review/resolve`

```json
{
  "action": "publish | reject",
  "items": [{"id": "uuid", "version": 1}, {"id": "uuid", "version": 3}],
  "reason": "可选批次说明"
}
```

批量仅支持待公共化队列的无编辑动作，最多 100 项。每项使用独立短事务，因此部分成功可以如实返回：

```json
{
  "resolved": [{"id": "uuid", "status": "active", "visibility": "public", "version": 2}],
  "conflicts": [{"id": "uuid", "code": "REVIEW_CONFLICT", "current_version": 4}],
  "unavailable": [{"id": "uuid", "code": "QUESTION_STATE_INVALID"}]
}
```

不存在的 ID 归入 `unavailable` 的 `QUESTION_NOT_FOUND`，不泄露其历史。只有成功改变状态的项目写审计；冲突和不可用项没有状态变化，不伪造审计记录。响应本身不伪装成整批原子事务。

### 6.4 主动停用

`POST /api/v1/admin/questions/{question_id}/suspend`

```json
{"version": 2, "reason": "人工发现答案有误"}
```

只允许管理员、只允许 `auto_passed/private` 或 `active/public`。成功返回新状态与版本；失败使用 `REVIEW_CONFLICT`、`QUESTION_STATE_INVALID` 或 `QUESTION_NOT_FOUND`。

### 6.5 事务与审计

所有单题写操作按以下顺序：

1. 开启事务；
2. `SELECT ... FOR UPDATE` 按 ID 读取未删除题目；
3. 校验允许的状态、可见域和版本；
4. 编辑动作执行领域校验；
5. 保存正文、状态、可见域、版本和前态字段；
6. 写入 `audit_logs(action="question.<action>", target_type="question", target_id, before, after)`；
7. 提交。

审计 `before/after` 包含状态、可见域、版本及实际变化字段；`reason` 只保存为清理后的纯文本，不下发到学生接口。失败事务不产生审计记录。

### 6.6 模块边界

- `application/review_ports.py`：审核命令、队列查询、结果与稳定异常；
- `application/review_service.py`：状态转换、白名单补丁、乐观锁和审计意图；
- `infrastructure/review_store.py`：行锁、筛选、队列映射与原子写入；
- `interfaces/http/review.py` 与 `review_schemas.py`：管理员依赖、参数和错误映射；
- 复用现有题目模型、`GeneratedQuestion` 校验、`audit_logs` 和分页约定，不建立新表。

## 7. 前端设计

### 7.1 `/admin/review` 页面

```text
题目审核
人工确认只决定是否进入共享题库，不影响生成者当前练习。

[待公共化 18] [复核池 2]
筛选：课程 / 考点 / 题型 / 模型 / 批次 / 排序
批量操作：已选 3 题  [批量公共化] [批量驳回]

┌──────────────────────────────┐ ┌──────────────────────┐
│ □ 题干摘要 · 考点 · 质量分    │ │ 题目详情              │
│   版本 · 来源 · 状态          │ │ 题干/选项/答案/解析    │
│   查看 / 编辑                 │ │ 评分、版本、审计摘要   │
└──────────────────────────────┘ │ [公共化] [修改后公共化]│
                                 │ [驳回] [主动停用]      │
                                 └──────────────────────┘
```

- 顶栏为管理员增加“题目审核”；学生路由不可进入。
- 两个标签严格分离待公共化与复核池，切换时清空旧筛选/选择/详情，避免操作错对象。
- 列表展示质量分、题干摘要、主考点、题型、模型、版本、状态与时间；移动端转为卡片。
- 详情抽屉显示完整题干、选项、答案、解析、评分和当前状态；待公共化显示三种初审动作，复核池显示恢复、修改后恢复、废弃。
- 编辑弹窗只编辑第 6.2 节字段，提交完整表单；客户端先校验必填和四个选项，服务端仍是最终权威。
- 批量选择只允许待公共化标签下的 `auto_passed` 项，支持全选当前页；返回后逐项显示成功、冲突和不可用数量，并刷新队列。
- `409 REVIEW_CONFLICT` 显示“题目已被其他管理员处理，已刷新最新版本”，刷新当前项；`422` 保留在表单内显示字段问题。
- 复核池同时显示“将恢复为：个人可用”或“将恢复为：公共可用”，不展示模糊的“已恢复”。

### 7.2 键盘审核流与可访问性

- 当焦点不在输入框、弹窗或按钮时：`J/K` 移动到下/上一题，`E` 打开编辑，`A` 公共化/恢复当前题，`X` 驳回/废弃当前题。
- 快捷键区有可见说明；危险动作前有明确确认；输入框获得焦点时不触发快捷键。
- 所有复选框、标签页和按钮有可读名称；详情与编辑弹窗提供焦点进入、`Escape` 关闭和关闭后焦点返回。
- 1366px 两栏，820px 以下单列，375px/320px 无横向溢出，按钮触控高度不少于 44px。
- 复用现有基础样式与设计 token，不复制原型代码、不新增主题或第三方依赖。

## 8. 错误与并发

- `REVIEW_CONFLICT`：版本与当前行不一致，409；
- `QUESTION_STATE_INVALID`：动作不适用于当前状态或前态组合非法，409；
- `QUESTION_NOT_FOUND`：不存在、已删除或队列动作不可见，404；
- `REVIEW_PATCH_INVALID`：编辑动作缺少补丁或补丁包含禁止字段，422；
- `QUESTION_VALIDATION_FAILED`：题目内容未通过领域校验，422；
- `ADMIN_REQUIRED`：非管理员，403。

两个管理员同时以相同版本操作时，只允许先提交事务者成功；后提交者在行锁释放后读取新版本并得到冲突。批量各题互相独立，不用一个长事务包住整批。

## 9. 测试与验收

### 9.1 后端测试

- 待公共化与复核池定义、质量分排序、筛选分页和全局计数；
- `publish`、`edit_publish`、`reject` 的完整字段结果与前态清理；
- `suspend` 保存原态、退出公共池；`restore`、`edit_restore`、`discard` 恢复正确；
- 缺失或非法前态拒绝恢复，私有题不得变为 `active/public`；
- 版本一致成功、陈旧版本 409；两个并发事务只有一方成功；
- 编辑白名单、禁止修改归属/状态/版本、领域非法选项与答案被拒绝；
- 编辑递增版本、更新规范化哈希并清空旧向量；
- 单题所有状态变化写 `audit_logs`，失败与冲突不写；学生 403；
- 批量部分成功、冲突、不可用回执，每项事务独立；
- 历史 `exercise_items.snapshot` 在编辑后保持不变，其他学生只看到 `active/public`。
- 共享候选查询允许其他学生匹配 `active/public`，绝不匹配 `auto_passed/private`；本阶段不新增学生浏览公共题库页面。

### 9.2 前端与浏览器测试

- 标签页分离、筛选请求、选择清理、质量分展示、空状态；
- 详情动作随状态变化，冲突刷新，非法编辑字段提示；
- 批量选择仅含当前页待公共化题，显示部分失败回执；
- 键盘 J/K/A/X/E、输入中不触发、确认弹窗与 Escape；
- Chromium 真实 API 完成“生成题 → 待公共化 → 修改后公共化 → 主动停用 → 复核池恢复”，共享/私有可见域与历史练习快照不变由 PostgreSQL 集成测试验证；
- 1366px 与 375px 截图、320px 溢出、焦点与触控检查；
- 后端全量 pytest、Ruff、mypy；前端全量单测、类型检查、构建和现有 E2E 全部回归。

成功标准：管理员通过页面即可安全完成公共化与复核全部动作；两个工作区不混淆；并发不覆盖；任何审核修改都不污染历史练习，且学生端仍严格隔离私有题。

已知取舍：编辑会清除旧向量以保证后续去重不继续使用过期内容；本阶段不增加编辑后的同步 Embedding 或后台重建任务，精确去重仍立即生效，语义向量由后续索引维护能力补算。

## 10. 交付

- 治理领域用例、仓储、管理员 API 与完整后端测试；
- `/admin/review` 管理页面、导航、组件与浏览器测试；
- README 与中文审查报告；
- 按任务提交并快进合并到 `master`。
