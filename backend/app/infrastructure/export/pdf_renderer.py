"""PDF 渲染器端口实现（WeasyPrint 与 Chromium 无头回退）。"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from abc import ABC, abstractmethod
from pathlib import Path

from app.core.config import Settings

DEFAULT_RENDER_TIMEOUT_SECONDS = 60
PDF_POLL_INTERVAL_SECONDS = 0.05
PDF_STABLE_READS = 2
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
    """无头 Chromium 渲染器。

    Windows 上浏览器启动器可能提前返回、由后台进程稍后写入 PDF，
    因此进程返回后需在超时预算内等待文件出现且大小稳定；
    单个浏览器失败时按候选顺序继续尝试下一个。
    """

    name = "chromium-headless"

    def __init__(
        self,
        browser_path: str | None = None,
        *,
        timeout_seconds: float = DEFAULT_RENDER_TIMEOUT_SECONDS,
        poll_interval: float = PDF_POLL_INTERVAL_SECONDS,
    ) -> None:
        self._configured_path = browser_path
        self._timeout_seconds = timeout_seconds
        self._poll_interval = poll_interval

    def find_browsers(self) -> list[str]:
        browsers: list[str] = []

        def add(path: str | None) -> None:
            if path and path not in browsers:
                browsers.append(path)

        if self._configured_path:
            configured = Path(self._configured_path).expanduser()
            if configured.is_file():
                add(str(configured))
        for candidate in CHROMIUM_CANDIDATES:
            if os.path.isfile(candidate):
                add(candidate)
        for executable in CHROMIUM_EXECUTABLES:
            add(shutil.which(executable))
        return browsers

    def find_browser(self) -> str | None:
        browsers = self.find_browsers()
        return browsers[0] if browsers else None

    def available(self) -> bool:
        return self.find_browser() is not None

    def render(self, html: str) -> bytes:
        browsers = self.find_browsers()
        if not browsers:
            raise RuntimeError("Chromium PDF 渲染器不可用")
        last_error: RuntimeError | None = None
        for browser in browsers:
            try:
                return self._render_with_browser(browser, html)
            except RuntimeError as error:
                last_error = error
        if last_error is not None:
            raise last_error
        raise RuntimeError("PDF 渲染失败")

    def _render_with_browser(self, browser: str, html: str) -> bytes:
        temp_dir = tempfile.mkdtemp(prefix="workbook_pdf_")
        try:
            temp_path = Path(temp_dir)
            profile_dir = temp_path / "profile"
            profile_dir.mkdir()
            html_path = temp_path / "paper.html"
            pdf_path = temp_path / "paper.pdf"
            html_path.write_text(html, encoding="utf-8")
            command = [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                "--no-first-run",
                "--no-default-browser-check",
                f"--user-data-dir={profile_dir}",
                "--run-all-compositor-stages-before-draw",
                "--virtual-time-budget=5000",
                f"--print-to-pdf={pdf_path}",
                html_path.as_uri(),
            ]
            deadline = time.monotonic() + self._timeout_seconds
            try:
                self._run_command(command, max(0.01, deadline - time.monotonic()))
            except subprocess.TimeoutExpired as error:
                raise RuntimeError("PDF 渲染超时") from error
            except (OSError, subprocess.CalledProcessError) as error:
                raise RuntimeError("PDF 渲染失败") from error
            return _wait_for_pdf(pdf_path, deadline, self._poll_interval)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def _run_command(self, command: list[str], timeout: float) -> None:
        subprocess.run(
            command,
            check=True,
            timeout=timeout,
            capture_output=True,
        )


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size if path.is_file() else 0
    except OSError:
        return 0


def _wait_for_pdf(path: Path, deadline: float, poll_interval: float) -> bytes:
    """在超时预算内等待 PDF 出现且连续两次大小稳定。"""
    last_size = 0
    stable_reads = 0
    while True:
        size = _file_size(path)
        if size > 0 and size == last_size:
            stable_reads += 1
        else:
            stable_reads = 1 if size > 0 else 0
        last_size = size
        if stable_reads >= PDF_STABLE_READS:
            try:
                content = path.read_bytes()
            except OSError:
                content = b""
            if content:
                return content
            stable_reads = 0
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(poll_interval, remaining))
    if not path.is_file():
        raise RuntimeError("PDF 渲染未生成文件")
    try:
        content = path.read_bytes()
    except OSError as error:
        raise RuntimeError("PDF 渲染未生成文件") from error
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
