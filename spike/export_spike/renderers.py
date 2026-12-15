"""三种渲染器：HTML（中间格式）、Word（python-docx）、PDF（可插拔后端）。

设计意图（对应需求文档 NFR-13）：
- HTML 是唯一中间格式，Word/PDF/浏览器预览共用同一份模板与样式；
- PDF 渲染器定义为接口，一期在 Linux/Docker 用 WeasyPrint，Windows 本地开发回退到
  Chromium(Edge/Chrome) headless，切换实现不改上层代码。
"""

import os
import shutil
import subprocess
import tempfile
from abc import ABC, abstractmethod

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from jinja2 import Environment, FileSystemLoader

from data import DIFFICULTY_LABEL, QTYPE_LABEL

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")

_TYPE_ORDER = [
    ("single_choice", "一、单项选择题"),
    ("multiple_choice", "二、多项选择题"),
    ("judge", "三、判断题"),
    ("fill_blank", "四、填空题"),
    ("code_fill", "五、代码填空题"),
    ("short_answer", "六、简答题"),
]


# ---------------------------------------------------------------- 视图模型

def _answer_text(q) -> str:
    if q.qtype in ("single_choice", "multiple_choice"):
        keys = q.answer.get("correct_keys", [])
        return "、".join(keys)
    if q.qtype == "judge":
        return "正确" if q.answer.get("judge_value") else "错误"
    if q.qtype in ("fill_blank", "code_fill"):
        blanks = q.answer.get("blank_answers", [])
        parts = []
        for i, equivalents in enumerate(blanks, 1):
            parts.append(f"第{i}空：" + " / ".join(equivalents))
        return "；".join(parts)
    if q.qtype == "short_answer":
        return "参考答案要点 —— " + "；".join(q.answer.get("reference_points", []))
    return ""


def build_view(paper: dict, with_answer: bool) -> dict:
    """按题型分组并计算连续题号，题目卷与答案卷共用同一编号逻辑。"""
    questions = paper["questions"]
    view_qs = []
    for idx, q in enumerate(questions, 1):
        view_qs.append({
            "index": idx,
            "qtype": q.qtype,
            "type_label": QTYPE_LABEL[q.qtype],
            "difficulty_label": DIFFICULTY_LABEL[q.difficulty],
            "stem": q.stem,
            "code": q.code,
            "options": [{"key": o.key, "text": o.text} for o in q.options],
            "analysis": q.analysis,
            "kp_codes": q.kp_codes,
            "answer_text": _answer_text(q),
        })

    groups = []
    cursor = 1
    for qtype, label in _TYPE_ORDER:
        picked = [q for q in view_qs if q["qtype"] == qtype]
        if not picked:
            continue
        groups.append({"label": label, "start_index": cursor, "questions": picked})
        cursor += len(picked)

    return {"meta": paper["meta"], "with_answer": with_answer, "groups": groups, "flat": view_qs}


# ---------------------------------------------------------------- HTML

def render_html(paper: dict, with_answer: bool) -> str:
    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=True,  # .j2 后缀下 select_autoescape 不生效，必须显式开启（含 <class> 等字符的题干依赖它）
    )
    tpl = env.get_template("workbook.html.j2")
    return tpl.render(**build_view(paper, with_answer))


# ---------------------------------------------------------------- PDF 渲染器

class PdfRenderer(ABC):
    name = "base"

    @abstractmethod
    def available(self) -> bool:
        ...

    @abstractmethod
    def render(self, html: str, out_path: str) -> None:
        ...


class WeasyPrintRenderer(PdfRenderer):
    """生产环境方案（Linux / Docker）：原生、无浏览器依赖、支持 @page 页脚页码。"""

    name = "weasyprint"

    def available(self) -> bool:
        try:
            import weasyprint  # noqa: F401
            return True
        except Exception:
            return False

    def render(self, html: str, out_path: str) -> None:
        from weasyprint import HTML
        HTML(string=html, base_url=TEMPLATE_DIR).write_pdf(out_path)


class ChromiumRenderer(PdfRenderer):
    """Windows 本地回退方案：调用 Edge / Chrome headless 打印 PDF。

    已知限制：Chromium 不支持 CSS @page 边距盒（margin box），页脚页码不会渲染；
    分页控制（break-inside: avoid）、等宽字体、中文渲染均正常。
    """

    name = "chromium-headless"

    CANDIDATES = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]

    def __init__(self):
        self.browser = next((p for p in self.CANDIDATES if os.path.exists(p)), None)

    def available(self) -> bool:
        return self.browser is not None

    def render(self, html: str, out_path: str) -> None:
        tmp_dir = tempfile.mkdtemp(prefix="wb_pdf_")
        html_path = os.path.join(tmp_dir, "paper.html")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html)
        url = "file:///" + html_path.replace("\\", "/")
        cmd = [
            self.browser, "--headless=new", "--disable-gpu",
            "--no-pdf-header-footer", "--run-all-compositor-stages-before-draw",
            "--virtual-time-budget=5000",
            f"--print-to-pdf={os.path.abspath(out_path)}", url,
        ]
        subprocess.run(cmd, check=True, timeout=120,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        shutil.rmtree(tmp_dir, ignore_errors=True)


def pick_pdf_renderer() -> PdfRenderer:
    for renderer in (WeasyPrintRenderer(), ChromiumRenderer()):
        if renderer.available():
            return renderer
    raise RuntimeError("无可用 PDF 渲染器：WeasyPrint(GTK) 与 Chromium 均不可用")


# ---------------------------------------------------------------- Word

def _set_cell_borders_none(cell):
    tcPr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "none")
        borders.append(el)
    tcPr.append(borders)


def _set_row_cant_split(row):
    """禁止表格行跨页拆分 —— 保证题目块不被截断。"""
    trPr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    trPr.append(cant_split)


def _set_paragraph_shading(paragraph, hex_fill="F4F4F4"):
    pPr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), hex_fill)
    pPr.append(shd)


def _set_paragraph_bottom_border(paragraph):
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "999999")
    pBdr.append(bottom)
    pPr.append(pBdr)


def _add_field(paragraph, instr: str):
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr_el = OxmlElement("w:instrText")
    instr_el.set(qn("xml:space"), "preserve")
    instr_el.text = instr
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr_el)
    run._r.append(end)


def _add_footer(section, notice: str):
    footer = section.footer
    p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(f"{notice} · 第 ")
    r.font.size = Pt(8.5)
    r.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
    _add_field(p, "PAGE")
    r2 = p.add_run(" 页 / 共 ")
    r2.font.size = Pt(8.5)
    r2.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
    _add_field(p, "NUMPAGES")
    r3 = p.add_run(" 页")
    r3.font.size = Pt(8.5)
    r3.font.color.rgb = RGBColor(0x66, 0x66, 0x66)


def _style_base(document):
    style = document.styles["Normal"]
    style.font.name = "Microsoft YaHei"
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    for section in document.sections:
        section.top_margin = Cm(2.0)
        section.bottom_margin = Cm(2.0)
        section.left_margin = Cm(2.2)
        section.right_margin = Cm(2.2)


def _add_code_paragraph(cell, code: str):
    lines = code.split("\n")
    for i, line in enumerate(lines):
        p = cell.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.line_spacing = 1.15
        _set_paragraph_shading(p)
        run = p.add_run(line if line else " ")
        run.font.name = "Consolas"
        run.font.size = Pt(9.5)
        if i == len(lines) - 1:
            p.paragraph_format.space_after = Pt(4)


def export_docx(paper: dict, with_answer: bool, out_path: str) -> None:
    view = build_view(paper, with_answer)
    meta = view["meta"]
    doc = Document()
    _style_base(doc)
    _add_footer(doc.sections[0], meta["ai_notice"])

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    tr = title.add_run(meta["paper_title"])
    tr.font.size = Pt(16)
    tr.bold = True

    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sr = sub.add_run(f"{'答案卷（含答案与解析）' if with_answer else '题目卷（请在作答区作答）'} · 共 {meta['question_count']} 题")
    sr.font.size = Pt(9.5)
    sr.font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    head = doc.add_table(rows=2, cols=3)
    head.style = "Table Grid"
    head.alignment = WD_TABLE_ALIGNMENT.CENTER
    cells = head.rows[0].cells
    cells[0].text = f"课程：{meta['subject_name']}"
    cells[1].text = f"姓名：{meta['student_name'] or '____________'}"
    cells[2].text = f"日期：{meta['date'] or '____________'}"
    cell_line = head.rows[1].cells
    merged = cell_line[0].merge(cell_line[2])
    merged.text = f"难度配比：{meta['difficulty_mix']} · 本卷内容由 AI 生成，{meta['ai_notice']}"

    for group in view["groups"]:
        st = doc.add_paragraph()
        st.paragraph_format.space_before = Pt(10)
        st.paragraph_format.space_after = Pt(4)
        st.paragraph_format.keep_with_next = True  # 章节标题不得与首题分离（防页底孤儿标题）
        strun = st.add_run(f"{group['label']}（共 {len(group['questions'])} 题）")
        strun.font.size = Pt(12)
        strun.bold = True

        for q in group["questions"]:
            block = doc.add_table(rows=1, cols=1)
            block.style = "Table Grid"
            _set_row_cant_split(block.rows[0])
            cell = block.rows[0].cells[0]
            _set_cell_borders_none(cell)
            cell.width = Cm(16.6)

            head_p = cell.paragraphs[0]
            head_p.paragraph_format.space_after = Pt(2)
            hr = head_p.add_run(f"第 {q['index']} 题")
            hr.bold = True
            hr.font.size = Pt(10.5)
            tag = head_p.add_run(f"  [{q['type_label']} · {q['difficulty_label']}]")
            tag.font.size = Pt(8.5)
            tag.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

            stem_p = cell.add_paragraph()
            stem_p.paragraph_format.space_after = Pt(2)
            stem_p.paragraph_format.line_spacing = 1.4
            stem_p.add_run(q["stem"])

            if q["code"]:
                _add_code_paragraph(cell, q["code"])

            for opt in q["options"]:
                op = cell.add_paragraph()
                op.paragraph_format.left_indent = Cm(0.8)
                op.paragraph_format.space_after = Pt(0)
                op.paragraph_format.line_spacing = 1.3
                op.add_run(f"{opt['key']}. {opt['text']}")

            if with_answer:
                ap = cell.add_paragraph()
                ap.paragraph_format.space_before = Pt(3)
                ap.paragraph_format.space_after = Pt(0)
                ar = ap.add_run("答案：")
                ar.bold = True
                ar.font.size = Pt(10)
                ap.add_run(q["answer_text"]).font.size = Pt(10)

                anp = cell.add_paragraph()
                anp.paragraph_format.space_after = Pt(0)
                anr = anp.add_run("解析：")
                anr.bold = True
                anr.font.size = Pt(10)
                anp.add_run(q["analysis"]).font.size = Pt(10)

                kp = cell.add_paragraph()
                kp.paragraph_format.space_after = Pt(2)
                kr = kp.add_run("考点：" + " / ".join(q["kp_codes"]))
                kr.font.size = Pt(8.5)
                kr.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
            else:
                for _ in range(2):
                    sp = cell.add_paragraph()
                    sp.paragraph_format.space_before = Pt(6)
                    sp.paragraph_format.space_after = Pt(0)
                    sp.add_run("　")
                    _set_paragraph_bottom_border(sp)

    foot = doc.add_paragraph()
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    foot.paragraph_format.space_before = Pt(12)
    fr = foot.add_run(f"{meta['ai_notice']} · 题目卷与答案卷题号严格对应")
    fr.font.size = Pt(8.5)
    fr.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

    doc.save(out_path)
