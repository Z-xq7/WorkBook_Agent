# 实体关系图（ER）整理稿——绘图依据

---

## 一、核心实体集（19 个）

按业务域分组：

| 业务域 | 实体（中文 / 表名） |
|---|---|
| 知识体系 | 课程 Subject、章节 Chapter、知识点 KnowledgePoint、图谱关系 KPRelation、课程资源 Document |
| 账号权限 | 用户 User、课程订阅 CourseSubscription |
| 题库 | 题目 Question、题目考点 QuestionKp、题目反馈 QuestionFeedback |
| 练习作答 | 练习 Exercise、练习条目 ExerciseItem、作答记录 AnswerRecord |
| 学情 | 掌握度 Mastery、错题 WrongQuestion、复习计划 ReviewPlan |
| 导出/预置/审计 | 练习册 Workbook、预置卷 PresetPaper、审计日志 AuditLog |

---

## 二、实体属性（逐实体，含主键/外键/约束）

### 1. 课程 Subject（subjects）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| code | | 课程编号 |
| name | | 课程名称 |
| status | | 启用状态 |
| created_at / updated_at / created_by / is_deleted | | 审计字段 |

### 2. 章节 Chapter（chapters）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| subject_id | FK | 所属课程 |
| name | | 章节名称 |
| order | | 章内排序 |
| status | | 状态 |

### 3. 知识点 KnowledgePoint（knowledge_points）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| chapter_id | FK | 所属章节 |
| code | | 考点编号 |
| name | | 考点名称 |
| bloom_levels | | 允许的布鲁姆层次集合 JSONB（remember/understand/apply/analyze，1–2 个） |
| ref_difficulty | | 参考难度 |
| status | | 状态 |

### 4. 图谱关系 KPRelation（kp_relations）—— 知识点自关联邻接表
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| kp_id | FK | 后继考点（出边起点），指向 KnowledgePoint |
| prerequisite_kp_id | FK | 先修考点（边终点），指向 KnowledgePoint |
| strength | | 关系强度 0.0–1.0，默认 1.0 |
| created_by / created_at | | 审计 |
| 约束 | | `UNIQUE(kp_id, prerequisite_kp_id)` 防重；`CHECK(kp_id <> prerequisite_kp_id)` 禁自环；跨节点成环由应用层 DFS 检测。DAG 无环。 |

### 5. 课程资源 Document（documents）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| subject_id | FK | 所属课程 |
| file_name | | 文件名 |
| doc_type | | 资源类型 |
| parse_status | | 解析状态 |
| 备注 | | 物理上另有 `document_chunks` 分块表承载 RAG 切片 |

### 6. 用户 User（users）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| account | | 登录账号 |
| password_hash | | 密码哈希 |
| nickname | | 昵称 |
| role | | 角色：student / teacher / admin |
| status | | 账号状态 |
| created_at | | |

### 7. 课程订阅 CourseSubscription（course_subscriptions）—— User 与 Subject 的 M:N 关联实体
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| user_id | FK | 订阅用户 |
| subject_id | FK | 被订阅课程 |
| target_date | | 目标日期 |
| target_mastery | | 目标掌握度 |

### 8. 题目 Question（questions）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| subject_id | FK | 所属课程 |
| type | | 题型（6 类） |
| stem | | 题干 |
| options | | 选项 JSONB |
| answer | | 标准答案 JSONB |
| analysis | | 解析 |
| difficulty | | 难度（三档） |
| bloom_level | | 认知层次 remember/understand/apply/analyze |
| self_assessed_difficulty | | 学生自评难度 |
| payload | | 题型差异化字段 JSONB |
| owner_id | FK | 归属用户（与可见性正交） |
| visibility | | private（仅 owner）/ public（共享题库） |
| source | | ai / human / import |
| source_model | | 生成模型标识 |
| quality_score | | 质量分（阈值 4.0） |
| quality_detail | | 三维质量明细 JSONB |
| status | | 五态：generating / auto_passed / active / suspended / discarded |
| version | | 版本号，默认 1 |
| embedding | | 向量 vector(1024)，HNSW 索引，用于语义去重 |
| is_deleted / created_at / updated_at / created_by | | 审计 |

### 9. 题目考点 QuestionKp（question_kp）—— Question 与 KnowledgePoint 的 M:N 中间表
| 属性 | 标识 | 说明 |
|---|---|---|
| question_id | FK,PK | 联合主键一部分，级联删除 |
| kp_id | FK,PK | 联合主键一部分，级联删除 |

### 10. 题目反馈 QuestionFeedback（question_feedbacks）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| question_id | FK | 被反馈题目 |
| user_id | FK | 反馈提交人 |
| feedback_type | | 反馈类型 |
| content | | 反馈说明 |
| handle_status | | 处理状态 |

### 11. 练习 Exercise（exercises）—— 一次练习会话
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| user_id | FK | 发起用户 |
| subject_id | FK | 所属课程 |
| source | | 来源：generation / wrong_review / workbook / variant |
| params_snapshot | | 入参快照 JSONB |
| status | | ongoing / submitted / abandoned |
| total_count | | 总题数 |
| correct_count | | 正确数 |
| started_at / submitted_at | | 时间 |
| offline_mode | | 是否离线模式 |

### 12. 练习条目 ExerciseItem（exercise_items）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| exercise_id | FK | 所属练习，级联删除 |
| question_id | FK | 引用题目 |
| snapshot | | 题目当时版本快照 JSONB（题干/选项/答案） |
| seq | | 练习内排序 |
| answer | | 本题作答 JSONB |
| is_correct | | 对错 |
| error_cause | | 错因 |
| duration_ms | | 耗时（毫秒） |

### 13. 作答记录 AnswerRecord（answer_records）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| user_id | FK | 作答用户 |
| question_id | FK | 被作答题目 |
| exercise_item_id | FK | 对应练习条目 |
| answer | | 作答内容 JSONB |
| is_correct | | 对错 |
| error_cause | | 错因 |
| difficulty | | 难度（与题目一致） |
| bloom_level | | 认知层次（决定更新哪个层次掌握度） |
| attribution | | 前序归因结果 JSONB，异步回填 |
| is_review | | 是否复习作答 |
| duration_ms | | 耗时 |
| created_at | | |

### 14. 掌握度 Mastery（masteries）
| 属性 | 标识 | 说明 |
|---|---|---|
| （物理 id） | | UUID，物理表自带 |
| user_id | FK,逻辑PK | 三元组主键之一 |
| kp_id | FK,逻辑PK | 三元组主键之一 |
| bloom_level | 逻辑PK | 三元组主键之一（分层掌握度） |
| value | | 掌握度值，默认 0.300，边界 0.05–0.95 |
| window_rate | | 该层次滑窗正确率 |
| version | | 乐观锁版本，更新 `WHERE version=:v`，冲突重试 3 次 |
| updated_at | | |
| 约束 | | `UNIQUE(user_id, kp_id, bloom_level)`；**逻辑主键是三元组而非自增 id** |

### 15. 错题 WrongQuestion（wrong_questions）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| user_id | FK | 所属用户 |
| question_id | FK | 错题 |
| wrong_count | | 错误次数，默认 1 |
| error_cause | | 错因 |
| interval_round | | 间隔轮次，默认 0 |
| status | | active / mastered / removed |
| last_wrong_at | | 最近错误时间 |
| 约束 | | `UNIQUE(user_id, question_id)` |

### 16. 复习计划 ReviewPlan（review_plans）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| user_id | FK | 用户 |
| wrong_question_id | FK | 对应错题，级联删除 |
| round | | 复习轮次 |
| plan_date | | 计划日期 |
| status | | pending 等 |
| finished_at | | 完成时间 |
| 约束 | | `UNIQUE(wrong_question_id, round)` |

### 17. 练习册 Workbook（workbooks）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| user_id | FK | 导出用户 |
| subject_id | FK | 所属课程 |
| strategy | | 组卷策略 |
| constraints | | 约束条件 JSONB |
| item_ids | | 包含条目 JSONB |
| task_id | FK | 关联生成任务 |
| offline_mode | | 离线模式 |
| created_at | | |
| 备注 | | 另有 `workbook_files`：kind(question/answer)、format(docx/pdf/anki/markdown)、storage_key、size_bytes、expires_at |

### 18. 预置卷 PresetPaper（preset_papers）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| subject_id | FK | 所属课程 |
| title | | 标题 |
| kind | | 卷种：kp_drill / chapter / type_drill / mock |
| kp_codes | | 考点编号集合 JSONB |
| target_count | | 目标题量 |
| difficulty_ratio | | 难度配比 JSONB，默认 50/35/15 |
| est_minutes | | 预计时长 |
| intro | | 卷说明 |
| status | | draft / published / maintenance / offline |
| version | | 版本 |
| sort_no | | 排序 |
| last_validated_at | | 最近校验时间 |
| created_at / updated_at | | |
| 备注 | | 另有 `preset_paper_items`（M:N 中间表，含 question_version、seq、add_way）、`preset_paper_attempts`（作答记录） |

### 19. 审计日志 AuditLog（audit_logs）
| 属性 | 标识 | 说明 |
|---|---|---|
| id | PK | UUID |
| actor_id | FK | 操作人 |
| action | | 动作（review.publish / config.update / kp.relation.add 等） |
| target_type | | 对象类型：question / config / kp_relation / user |
| target_id | | 对象标识 |
| before / after | | 变更前后 JSONB |
| created_at | | |

---

## 三、实体之间的联系

### 3.1 联系总览（物理外键层面 28 条）

ER 图以鸦脚表达：单杠为「1」、鸦脚为「N」，并配文字基数。下表「父端(1) → 子端(N)」。

| # | 父端（1） | 子端（N） | 基数 | 联系含义 |
|---|---|---|---|---|
| 1 | Subject | Chapter | 1:N | 课程包含章节 |
| 2 | Chapter | KnowledgePoint | 1:N | 章节包含考点 |
| 3 | KnowledgePoint | KPRelation | 1:N | 考点的后继出边 |
| 4 | KnowledgePoint | KPRelation | 1:N（反向引用） | 作为先修被指向（同一自关联的入边） |
| 5 | Subject | Document | 1:N | 课程拥有资源 |
| 6 | Subject | CourseSubscription | 1:N | 课程被订阅 |
| 7 | User | CourseSubscription | 1:N | 用户发起订阅 |
| 8 | Question | QuestionKp | 1:N | 题目关联考点记录 |
| 9 | KnowledgePoint | QuestionKp | 1:N | 考点被题目关联 |
| 10 | User | Question | 1:N | 用户拥有题目（owner） |
| 11 | Question | QuestionFeedback | 1:N | 题目收到反馈 |
| 12 | User | QuestionFeedback | 1:N | 用户提交反馈 |
| 13 | User | Exercise | 1:N | 用户发起练习 |
| 14 | Subject | Exercise | 1:N | 练习归属课程 |
| 15 | Exercise | ExerciseItem | 1:N | 练习包含条目 |
| 16 | Question | ExerciseItem | 1:N | 题目被条目引用（快照来源） |
| 17 | ExerciseItem | AnswerRecord | 1:N | 条目产生作答记录 |
| 18 | Question | AnswerRecord | 1:N | 题目被作答 |
| 19 | User | Mastery | 1:N | 用户拥有掌握度记录 |
| 20 | KnowledgePoint | Mastery | 1:N | 考点被分层评估 |
| 21 | User | WrongQuestion | 1:N | 用户归集错题 |
| 22 | Question | WrongQuestion | 1:N | 题目进入错题 |
| 23 | WrongQuestion | ReviewPlan | 1:N | 错题安排复习计划 |
| 24 | User | Workbook | 1:N | 用户导出练习册 |
| 25 | Subject | PresetPaper | 1:N | 预置卷归属课程 |
| 26 | User | PresetPaper | 1:N | 用户管理预置卷 |
| 27 | User | AuditLog | 1:N | 用户操作留痕 |
| 28 | PresetPaper | Question | M:N | 预置卷选用题目（经卷内条目中间表） |

### 3.2 多对多联系（M:N）——逻辑上共 3 组，均经中间表落地

| M:N 联系 | 中间表（关联实体） | 说明 |
|---|---|---|
| User M:N Subject | CourseSubscription | 一个用户订阅多门课，一门课被多用户订阅；中间表带目标日期/目标掌握度 |
| Question M:N KnowledgePoint | QuestionKp | 一道题可考多个考点，一个考点出现在多道题；联合主键 |
| PresetPaper M:N Question | PresetPaperItem | 一卷含多题、一题可入多卷；带题目版本、序号、加入方式 |

> 画图处理：M:N 不直接连两实体，而是画出中间表，拆成两个 1:N（QuestionKp、CourseSubscription 已在 19 核心实体中；PresetPaperItem 属物理表，可用 28 号 M:N 标注或补实体）。

### 3.3 一对一联系（1:1）

- **19 个核心实体之间没有强制的 1:1 联系。**
- 最接近的是 ExerciseItem 与 AnswerRecord：业务上一个练习条目对应一条最终作答，但因允许重答、复习重作产生多条记录，建模为 1:N，不按 1:1 处理。

### 3.4 自关联（特殊）

- **KPRelation 是 KnowledgePoint 的自关联邻接表**：`kp_id` 与 `prerequisite_kp_id` 均外键指向 KnowledgePoint，构成有向无环图（DAG）的先修边。这是全图唯一的自反关系，需在图上明确两个外键都指向同一实体。
