"""用户模型 API Key 的对称加密工具。"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.domain.model_settings import CustomModelUnavailable

_CONTEXT = b"workbook-agent:model-settings:v1:"


def _fernet(settings: Settings) -> Fernet:
    configured = settings.model_settings_encryption_key
    secret = (
        configured.get_secret_value()
        if configured is not None
        else settings.jwt_secret
    )
    key = base64.urlsafe_b64encode(hashlib.sha256(_CONTEXT + secret.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_api_key(settings: Settings, api_key: str) -> bytes:
    return _fernet(settings).encrypt(api_key.encode("utf-8"))


def decrypt_api_key(settings: Settings, ciphertext: bytes) -> str:
    try:
        return _fernet(settings).decrypt(bytes(ciphertext)).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError, ValueError):
        raise CustomModelUnavailable("自定义模型配置不可用") from None
