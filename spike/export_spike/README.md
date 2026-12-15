# 导出排版 Spike

验证需求文档 FR-09-03 / FR-09-04 的可行性：同一份题目数据 → HTML 中间格式 → Word（python-docx）与 PDF（可插拔渲染器）双输出，题目卷/答案卷分离。

## 目录

```
data.py                    样例数据（20 题，6 种题型，对齐需求文档 5.2 Schema）
templates/workbook.html.j2 HTML 中间格式模板（题目卷/答案卷共用）
renderers.py               三套渲染器：HTML / Word(python-docx) / PDF(WeasyPrint | Chromium)
run_spike.py               一键运行 + 自动校验（题号、答案泄漏、分页、字体、双卷对应）
out/                       输出产物
```

## 运行

```bash
python run_spike.py
# 依赖：python-docx, jinja2, pypdf
# Windows 下 PDF 自动回退到 Edge/Chrome headless；
# Linux/Docker 下 pip install weasyprint 后自动使用 WeasyPrint。
```

## 结论摘要（详见 docs/spike/导出排版Spike报告.md）

- python-docx + Chromium-headless 在本机全部校验通过；
- WeasyPrint 在 Windows 不可用（缺 GTK），生产部署必须在 Linux/Docker 内使用——已按 Port-Adapter 设计好可插拔渲染器；
- 发现并已修复 2 个真实缺陷：Jinja2 自动转义对 `.j2` 后缀不生效导致 `<class>` 被吞；章节标题可能孤儿在页底（break-after: avoid 解决）。
