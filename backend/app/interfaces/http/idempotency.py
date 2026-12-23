"""写接口幂等键的共享校验。"""

from __future__ import annotations

import re

from app.interfaces.http.errors import ApiError

IDEMPOTENCY_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def require_idempotency_key(value: str | None) -> str:
    if value is None:
        raise ApiError(400, "IDEMPOTENCY_KEY_REQUIRED", "请求必须提供 Idempotency-Key")
    if not IDEMPOTENCY_PATTERN.fullmatch(value):
        raise ApiError(
            400,
            "IDEMPOTENCY_KEY_INVALID",
            "Idempotency-Key 必须是 16 到 64 位字母、数字、下划线或连字符",
        )
    return value
