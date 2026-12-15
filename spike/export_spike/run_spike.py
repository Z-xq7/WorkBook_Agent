"""导出排版 Spike 一键运行脚本。

产出：题目卷 / 答案卷 各一份 Word(.docx) 与 PDF(.pdf)，外加 HTML 中间格式，
并自动执行 FR-09-03/FR-09-04 的可自动化校验项。

用法：
    python run_spike.py
"""

import os
import re
import sys

from docx import Document
from pypdf import PdfReader

from data import build_paper
from renderers import export_docx, pick_pdf_renderer, render_html

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
DATE_TAG = "2026-11-01"


def _out(name: str) -> str:
    os.makedirs(OUT_DIR, exist_ok=True)
    return os.path.join(OUT_DIR, name)


def _docx_text(path: str) -> str:
    doc = Document(path)
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


def _pdf_pages(path: str) -> list:
    reader = PdfReader(path)
    return [(page.extract_text() or "") for page in reader.pages]


def _check_numbers(text: str, expected: int) -> list:
    found = set()
    for m in re.finditer(r"第\s*(\d+)\s*题", text):
        found.add(int(m.group(1)))
    return [n for n in range(1, expected + 1) if n not in found]


def _check_q_text(docx_path: str) -> tuple:
    """题目卷不得出现答案/解析/考点。"""
    text = _docx_text(docx_path)
    leaks = [kw for kw in ("答案：", "解析：", "考点：") if kw in text]
    return leaks


def _check_pagination(pages: list) -> list:
    """启发式：除首页外，每页首行应为章节标题或题号行，否则判定为疑似跨页截断。

    注意：@page 页脚由 Chromium 渲染在页首（提取文本时排在最前），需先剔除页脚行。
    """
    footer_pat = re.compile(r"^第\s*\d+\s*页\s*/\s*共\s*\d+\s*页")
    suspects = []
    for i, text in enumerate(pages[1:], start=2):
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        lines = [ln for ln in lines if not footer_pat.match(ln)]
        if not lines:
            continue
        first = lines[0]
        ok = bool(re.match(r"^第\s*\d+\s*题", first)) or bool(re.match(r"^[一二三四五六]、", first))
        if not ok:
            suspects.append((i, first[:40]))
    return suspects


def main() -> int:
    paper = build_paper()
    n = paper["meta"]["question_count"]
    renderer = pick_pdf_renderer()
    print(f"[render] PDF 渲染器：{renderer.name}")

    results = []
    for kind, with_answer in (("题目卷", False), ("答案卷", True)):
        base = f"{kind}_Python程序设计_{DATE_TAG}"
        html = render_html(paper, with_answer)
        html_path = _out(base + ".html")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html)

        docx_path = _out(base + ".docx")
        export_docx(paper, with_answer, docx_path)

        pdf_path = _out(base + ".pdf")
        renderer.render(html, pdf_path)

        results.append({"kind": kind, "html": html_path, "docx": docx_path, "pdf": pdf_path,
                        "with_answer": with_answer})

    print("\n================ 校验结果 ================")
    all_ok = True

    for r in results:
        print(f"\n--- {r['kind']} ---")
        size_docx = os.path.getsize(r["docx"]) / 1024
        size_pdf = os.path.getsize(r["pdf"]) / 1024
        print(f"文件：docx {size_docx:.1f} KB / pdf {size_pdf:.1f} KB")

        docx_text = _docx_text(r["docx"])
        pdf_text = "\n".join(_pdf_pages(r["pdf"]))

        miss_docx = _check_numbers(docx_text, n)
        miss_pdf = _check_numbers(pdf_text, n)
        print(f"题号完整性 1..{n}：docx 缺失 {miss_docx or '无'}；pdf 缺失 {miss_pdf or '无'}")
        if miss_docx or miss_pdf:
            all_ok = False

        if not r["with_answer"]:
            leaks = _check_q_text(r["docx"])
            pdf_leaks = [kw for kw in ("答案：", "解析：", "考点：") if kw in pdf_text]
            print(f"题目卷无答案泄漏：docx {leaks or '通过'}；pdf {pdf_leaks or '通过'}")
            if leaks or pdf_leaks:
                all_ok = False

        pages = _pdf_pages(r["pdf"])
        print(f"PDF 页数：{len(pages)}")
        suspects = _check_pagination(pages)
        print(f"疑似跨页截断：{suspects if suspects else '无'}")
        if suspects:
            all_ok = False

    # 题号对应关系：同一题号在两卷中的题干必须一致
    print("\n--- 双卷题号对应 ---")
    q_text = _docx_text(results[0]["docx"])
    a_text = _docx_text(results[1]["docx"])
    mismatch = []
    for i in range(1, n + 1):
        pat = re.compile(rf"第\s*{i}\s*题")
        mq, ma = pat.search(q_text), pat.search(a_text)
        if not mq or not ma:
            mismatch.append(i)
            continue
        sq = q_text[mq.end(): mq.end() + 40]
        sa = a_text[ma.end(): ma.end() + 40]
        if sq[:12] != sa[:12]:
            mismatch.append(i)
    print(f"题干不一致的题号：{mismatch or '无（全部对应）'}")
    if mismatch:
        all_ok = False

    # 代码块等宽字体（docx 可查，pdf 需目视）
    doc = Document(results[0]["docx"])
    paragraphs = list(doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                paragraphs.extend(cell.paragraphs)
    mono = [run.font.name for p in paragraphs for run in p.runs if run.font.name == "Consolas"]
    code_lines = sum(1 for q in build_paper()["questions"] if q.code for _ in q.code.split("\n"))
    print(f"\ndocx 代码块等宽字体(Consolas) run 数：{len(mono)}（样例共 {code_lines} 行代码）")
    if len(mono) < code_lines:
        all_ok = False

    print("\n输出目录：" + OUT_DIR)
    print("总体结论：" + ("全部自动校验通过" if all_ok else "存在未通过项，见上"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
