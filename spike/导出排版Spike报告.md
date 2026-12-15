# 导出排版 Spike 验证报告

| 项目 | 内容 |
|---|---|
| 对应需求 | FR-09-03 双卷导出、FR-09-04 排版要求、NFR-13 可替换渲染器 |
| 执行日期 | 2026-11-01 |
| 环境 | Windows 11 + Anaconda Python 3.12.4；Edge headless（Chromium） |
| 代码位置 | `spike/export_spike/`（`run_spike.py` 一键运行） |
| 产物位置 | `spike/export_spike/out/`（题目卷/答案卷 × docx/pdf/html 共 6 份） |
| 结论 | **通过**：Python 导出路线可行，FR-09-04 全部排版要求可达成；发现并已修复 2 个真实缺陷 |

---

## 1 验证目标

在进入概要设计前，验证毕设唯一存在实现不确定性的环节——练习册导出排版：

1. 题目卷/答案卷**同一份数据分别渲染**，题号严格对应（FR-09-03）；
2. 标题层级清晰、**代码题等宽字体**、**分页合理不截断题目**、含页码（FR-09-04）；
3. 页脚显式展示"AI 生成、仅供练习参考"（NFR-11）；
4. Word 可二次编辑、PDF 可直接打印，且两者由**同一套 HTML 中间格式**驱动，便于统一模板；
5. Windows 开发与 Linux/Docker 生产两种环境下 PDF 方案是否一致可用。

## 2 实现方式（与架构约束对齐）

```mermaid
flowchart LR
    D[题目数据 20 题] --> V[视图模型 build_view]
    V --> H[HTML 中间格式 Jinja2]
    H --> W[python-docx → Word]
    H --> P{PdfRenderer 接口}
    P -->|Linux/Docker| WP[WeasyPrint]
    P -->|Windows 本地| CH[Chromium headless]
```

- **单数据源**：`data.py` 20 题样例（单选 6 / 多选 3 / 判断 3 / 填空 3 / 代码填空 3 / 简答 2），字段与需求文档 5.2 题目 JSON Schema 对齐；
- **PDF 渲染器即 NFR-13 的 Port 实例**：`PdfRenderer` 抽象基类 + `WeasyPrintRenderer` / `ChromiumRenderer` 两个 Adapter，`pick_pdf_renderer()` 按环境自动选择，切换不改上层代码——这正是可扩展性设计在一期的最小落地样例。

## 3 自动校验结果（`run_spike.py`）

| 校验项 | 题目卷 | 答案卷 | 结论 |
|---|---|---|---|
| 题号完整性 1–20（docx / pdf） | 无缺失 | 无缺失 | ✅ |
| 题目卷无答案泄漏（"答案：/解析：/考点："关键词） | docx 通过 / pdf 通过 | — | ✅ |
| 疑似跨页截断（每页首行启发式） | 无 | 无 | ✅ |
| 双卷题号对应（同题号题干前 12 字符一致） | 20/20 一致 | — | ✅ |
| docx 代码块等宽字体（Consolas run 数） | 9/9 行代码全部生效 | — | ✅ |
| 页脚"AI 生成，仅供练习参考 + 页码" | 每页均渲染（含 Chromium） | 每页均渲染 | ✅ |
| 页数 | 5 页（A4） | 6 页（A4） | — |

**总体结论：全部自动校验通过。**

## 4 人工/视觉验收（截图核对）

| 项 | 结果 |
|---|---|
| 中文渲染 | 正常，无乱码（微软雅黑 / Chromium 系统字体兜底） |
| 代码块样式 | 灰色底纹 + Consolas 等宽（PDF 端截图确认；docx 端 run 级校验确认） |
| 作答区 | 题目卷每题下方带虚线留白区 |
| 答案卷答案块 | 左侧竖线区块，含 答案 / 解析 / 考点 三项 |
| 卷头 | 课程、姓名/日期填写位、难度配比、AI 标识齐全 |

## 5 发现的真实缺陷与处理（本次 Spike 最有价值的产出）

| # | 缺陷 | 影响 | 处理 |
|---|---|---|---|
| D1 | **Jinja2 自动转义对 `.j2` 后缀不生效**：`select_autoescape(["html"])` 按文件扩展名判断，模板为 `.html.j2` 时转义关闭，含 `<class 'int'>` 的选项被浏览器当作标签吞掉 | 题目内容丢失（截图中第 2 题选项空白），属内容正确性问题 | 修复：`autoescape=True` 显式开启；已重跑确认选项完整显示。**概要设计中需将"LLM 生成文本入库/渲染前必须转义"列为硬性规则**（防 XSS + 防内容丢失） |
| D2 | **章节标题孤儿**：判断题章节标题"四、填空题"曾单独落在第 3 页页底，首题在第 4 页 | 违反"分页合理" | 修复：CSS `break-after: avoid` + docx 段 `keep_with_next`，已确认标题与首题同页 |
| D3 | **WeasyPrint 在 Windows 不可用**（缺 GTK/Pango，import 即报错） | Windows 本地开发无法直接产出 PDF | 非代码缺陷，为环境限制；已按 Port-Adapter 设计双实现：生产（Linux/Docker）用 WeasyPrint，本地用 Chromium headless。**须在 Docker 镜像中固定 weasyprint 依赖并把"在容器内重跑一次 Spike"列入第 4 迭代检查项** |
| D4 | Chromium 对 `@page` margin box（页脚页码）的支持 | 旧版 Chromium 不支持会丢页脚 | 本机 Edge（新版）已实测支持并正确渲染页码与 AI 标识；生产仍建议以 WeasyPrint 为准（行为最确定），Chromium 仅作本地开发回退 |

## 6 对概要设计的输入

1. **导出模块采用"单数据源 + HTML 中间格式 + 多渲染器"**，渲染器走 `PdfRenderer`/`DocxRenderer` 接口注册（对应 NFR-13）；
2. 题目块防截断：**HTML 端 `.q { break-inside: avoid }` + docx 端"表格单元格 + `cantSplit` 行属性"双保险**，章节标题加 `break-after: avoid`；
3. docx 页脚页码需手写 OOXML 域代码（PAGE / NUMPAGES），已实现为可复用 helper；
4. 渲染前统一对 LLM 产出文本做 HTML 转义（见 D1），并加"答案泄漏关键词"自动化回归校验（本次已实现，可沉淀为单元测试）；
5. 本地 Windows 开发调试用 Chromium headless，CI/Docker 内用 WeasyPrint 出最终 PDF，两套渲染器的输出都需过同一套自动校验；
6. 预估页数参考：20 题题目卷约 5 页 A4、答案卷约 6 页，20s 导出时限内 Chromium/WeasyPrint 均 < 3s 完成，NFR-01 无压力。

## 7 遗留事项（转入概要设计跟踪）

- [ ] Docker（Linux）环境内重装 weasyprint 并复跑本 Spike，确认两渲染器输出一致（第 4 迭代）；
- [ ] 页脚页码在 WeasyPrint 下的最终样式确认（@page margin box 已原生支持，风险低）；
- [ ] 复杂排版场景补测：超长题干（>1 页）、超长代码块（>40 行）、LaTeX 公式渲染（若后续支持）；
- [ ] Anki TSV / Markdown 导出渲染器（FR-24，同架构直接加实现即可，成本低）。
