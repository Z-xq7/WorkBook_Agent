from __future__ import annotations

import json

import pytest
from fastapi import FastAPI

from app.application.knowledge_base_ports import MAX_DOCUMENT_BYTES
from app.core.config import Settings
from app.domain.assistant import MAX_ATTACHMENT_BYTES
from app.interfaces.http.app import create_app
from app.interfaces.http.schemas import MULTIPART_OVERHEAD_BYTES


async def _call(
    app: FastAPI,
    path: str,
    *,
    method: str = "POST",
    content_length: int | None = None,
) -> tuple[int, dict[str, object]]:
    headers: list[tuple[bytes, bytes]] = [
        (b"host", b"testserver"),
    ]
    if content_length is not None:
        headers.append((b"content-length", str(content_length).encode("ascii")))
    status = 0
    body = bytearray()

    async def receive() -> dict[str, object]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, object]) -> None:
        nonlocal status
        if message["type"] == "http.response.start":
            status = int(str(message["status"]))
        elif message["type"] == "http.response.body":
            body.extend(bytes(message.get("body", b"")))

    scope: dict[str, object] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 52000),
        "server": ("testserver", 80),
    }
    await app(scope, receive, send)  # type: ignore[arg-type]
    return status, json.loads(body.decode("utf-8"))


@pytest.fixture
async def limit_app():
    app = create_app(Settings.load())
    yield app
    await app.state.engine.dispose()


async def test_assistant_attachment_body_is_rejected_before_multipart_parsing(
    limit_app: FastAPI,
) -> None:
    status, body = await _call(
        limit_app,
        "/api/v1/assistant/attachments",
        content_length=MAX_ATTACHMENT_BYTES + MULTIPART_OVERHEAD_BYTES + 1,
    )
    assert status == 413
    assert body["code"] == "ASSISTANT_ATTACHMENT_TOO_LARGE"
    assert "5 MiB" in str(body["message"])
    assert body["trace_id"]


async def test_knowledge_base_upload_body_is_rejected_before_multipart_parsing(
    limit_app: FastAPI,
) -> None:
    status, body = await _call(
        limit_app,
        "/api/v1/admin/knowledge-base/documents",
        content_length=MAX_DOCUMENT_BYTES + MULTIPART_OVERHEAD_BYTES + 1,
    )
    assert status == 413
    assert body["code"] == "DOCUMENT_TOO_LARGE"
    assert "20 MiB" in str(body["message"])


async def test_upload_without_content_length_is_rejected(limit_app: FastAPI) -> None:
    status, body = await _call(
        limit_app,
        "/api/v1/assistant/attachments",
        content_length=None,
    )
    assert status == 411
    assert body["code"] == "LENGTH_REQUIRED"


async def test_get_without_content_length_is_not_treated_as_upload(
    limit_app: FastAPI,
) -> None:
    status, _ = await _call(
        limit_app,
        "/api/v1/admin/knowledge-base/documents",
        method="GET",
        content_length=None,
    )
    assert status == 401


async def test_unrelated_paths_are_not_affected_by_upload_limits(
    limit_app: FastAPI,
) -> None:
    status, body = await _call(
        limit_app,
        "/healthz",
        method="GET",
        content_length=MAX_DOCUMENT_BYTES * 2,
    )
    assert status == 200
    assert body["status"] == "ok"
