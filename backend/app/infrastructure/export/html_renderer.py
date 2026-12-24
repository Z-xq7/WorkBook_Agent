"""HTML 中间格式渲染。"""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from app.domain.export import ExportView

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
_ENVIRONMENT = Environment(
    loader=FileSystemLoader(TEMPLATE_DIR),
    autoescape=True,
    trim_blocks=True,
    lstrip_blocks=True,
)


def render_html(view: ExportView) -> str:
    template = _ENVIRONMENT.get_template("workbook.html.j2")
    return template.render(meta=view.meta, items=view.items)
