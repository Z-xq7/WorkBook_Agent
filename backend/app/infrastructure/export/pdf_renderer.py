"""PDF 渲染器端口实现（WeasyPrint 与 Chromium 无头回退）。"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path

from app.core.config import Settings

DEFAULT_RENDER_TIMEOUT_SECONDS = 60
CHROMIUM_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)
CHROMIUM_EXECUTABLES: tuple[str, ...] = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
)


class PdfRenderer(ABC):
    name = "base"

    @abstractmethod
    def available(self) -> bool:
        """当前环境是否可用。"""

    @abstractmethod
    def render(self, html: str) -> bytes:
        """把 HTML 中间格式渲染为 PDF 字节。"""


class WeasyPrintPdfRenderer(PdfRenderer):
    name = "weasyprint"

    def available(self) -> bool:
        try:
            import weasyprint  # noqa: F401
        except Exception:
            return False
        return True

    def render(self, html: str) -> bytes:
        from weasyprint import HTML

        rendered = HTML(string=html).write_pdf()
        if not isinstance(rendered, bytes):
            raise RuntimeError("PDF 渲染未返回字节")
        return rendered


class ChromiumPdfRenderer(PdfRenderer):
    name = "chromium-headless"

    def __init__(self, browser_path: str | None = None) -> None:
        self._configured_path = browser_path

    def find_browser(self) -> str | None:
        if self._configured_path:
            configured = Path(self._configured_path).expanduser()
            if configured.is_file():
                return str(configured)
        for candidate in CHROMIUM_CANDIDATES:
            if os.path.isfile(candidate):
                return candidate
        for executable in CHROMIUM_EXECUTABLES:
            resolved = shutil.which(executable)
            if resolved:
                return resolved
        return None

    def available(self) -> bool:
        return self.find_browser() is not None

    def render(self, html: str) -> bytes:
        browser = self.find_browser()
        if browser is None:
            raise RuntimeError("Chromium PDF 渲染器不可用")
        with tempfile.TemporaryDirectory(prefix="workbook_pdf_") as temp_dir:
            temp_path = Path(temp_dir)
            html_path = temp_path / "paper.html"
            pdf_path = temp_path / "paper.pdf"
            html_path.write_text(html, encoding="utf-8")
            command = [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                "--run-all-compositor-stages-before-draw",
                "--virtual-time-budget=5000",
                f"--print-to-pdf={pdf_path}",
                html_path.as_uri(),
            ]
            try:
                subprocess.run(
                    command,
                    check=True,
                    timeout=DEFAULT_RENDER_TIMEOUT_SECONDS,
                    capture_output=True,
                )
            except subprocess.TimeoutExpired as error:
                raise RuntimeError("PDF 渲染超时") from error
            except (OSError, subprocess.CalledProcessError) as error:
                raise RuntimeError("PDF 渲染失败") from error
            if not pdf_path.is_file():
                raise RuntimeError("PDF 渲染未生成文件")
            content = pdf_path.read_bytes()
            if not content:
                raise RuntimeError("PDF 渲染结果为空")
            return content


def create_pdf_renderer(settings: Settings) -> PdfRenderer | None:
    candidates: tuple[PdfRenderer, ...] = (
        WeasyPrintPdfRenderer(),
        ChromiumPdfRenderer(settings.export_browser_path),
    )
    for renderer in candidates:
        if renderer.available():
            return renderer
    return None
