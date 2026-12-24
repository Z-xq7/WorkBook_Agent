"""用户自定义模型配置的领域规则。"""

from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from urllib.parse import urlsplit

MODEL_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,63}$")
_LOCAL_SUFFIXES = (".local", ".internal", ".localhost", ".localdomain")


class ModelScope(StrEnum):
    GENERATION = "generation"
    ASSISTANT = "assistant"


class ModelSource(StrEnum):
    OFFICIAL = "official"
    CUSTOM = "custom"


class ModelSettingsInvalid(Exception):
    code = "MODEL_SETTINGS_INVALID"


class ModelSettingsIncomplete(Exception):
    code = "MODEL_SETTINGS_INCOMPLETE"


class ModelTestRateLimited(Exception):
    code = "MODEL_TEST_RATE_LIMITED"


class CustomModelUnavailable(Exception):
    code = "CUSTOM_MODEL_UNAVAILABLE"


@dataclass(frozen=True, slots=True)
class ModelSettingView:
    scope: ModelScope
    enabled: bool
    api_base: str | None
    model: str | None
    api_key_configured: bool
    last_tested_at: datetime | None
    updated_at: datetime | None
    effective: ModelSource
    effective_model: str

    def to_dict(self) -> dict[str, object]:
        return {
            "scope": self.scope.value,
            "enabled": self.enabled,
            "api_base": self.api_base,
            "model": self.model,
            "api_key_configured": self.api_key_configured,
            "last_tested_at": (
                self.last_tested_at.isoformat() if self.last_tested_at is not None else None
            ),
            "updated_at": (
                self.updated_at.isoformat() if self.updated_at is not None else None
            ),
            "effective": self.effective.value,
            "effective_model": self.effective_model,
        }


def normalize_api_base(value: str) -> str:
    clean = value.strip().rstrip("/")
    if not clean:
        raise ModelSettingsInvalid("接口地址不能为空")
    if len(clean) > 255:
        raise ModelSettingsInvalid("接口地址不能超过 255 个字符")
    if any(character.isspace() or ord(character) < 32 for character in clean):
        raise ModelSettingsInvalid("接口地址包含无效字符")
    try:
        parsed = urlsplit(clean)
    except ValueError:
        raise ModelSettingsInvalid("接口地址格式无效") from None
    if parsed.scheme.lower() != "https":
        raise ModelSettingsInvalid("接口地址必须使用 HTTPS")
    if parsed.username is not None or parsed.password is not None:
        raise ModelSettingsInvalid("接口地址不能包含用户名或密码")
    if parsed.query or parsed.fragment or "?" in clean or "#" in clean:
        raise ModelSettingsInvalid("接口地址不能包含查询参数或片段")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ModelSettingsInvalid("接口地址缺少主机名")
    try:
        port = parsed.port
    except ValueError:
        raise ModelSettingsInvalid("接口地址端口无效") from None
    if port is not None and not 1 <= port <= 65535:
        raise ModelSettingsInvalid("接口地址端口无效")
    _validate_host(host)
    path = parsed.path.rstrip("/")
    if path and not re.fullmatch(r"(/[A-Za-z0-9._~-]+)+", path):
        raise ModelSettingsInvalid("接口地址路径格式无效")
    return f"https://{parsed.netloc.lower()}{path}"


def _validate_host(host: str) -> None:
    if host.endswith(".") or ".." in host:
        raise ModelSettingsInvalid("接口地址主机名格式无效")
    if host == "localhost" or host.endswith(_LOCAL_SUFFIXES):
        raise ModelSettingsInvalid("接口地址不能指向本机或内网主机")
    try:
        literal = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        literal = None
    if literal is not None:
        raise ModelSettingsInvalid("接口地址必须使用公网域名，不能直接填写 IP 地址")
    if "." not in host:
        raise ModelSettingsInvalid("接口地址必须使用公网域名")
    if not re.fullmatch(r"[a-z0-9.-]+", host) or ".." in host:
        raise ModelSettingsInvalid("接口地址主机名格式无效")


def validate_public_host(host: str) -> None:
    """解析域名并拒绝内网、回环、链路本地与保留地址。"""

    host = host.strip().lower().rstrip(".")
    if not host:
        raise ModelSettingsInvalid("接口地址缺少主机名")
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        raise ModelSettingsInvalid("无法解析模型服务域名") from None
    if not addresses:
        raise ModelSettingsInvalid("无法解析模型服务域名")
    for entry in addresses:
        address = entry[4][0]
        try:
            ip = ipaddress.ip_address(str(address).split("%", 1)[0])
        except ValueError:
            raise ModelSettingsInvalid("接口地址解析结果无效") from None
        if not ip.is_global:
            raise ModelSettingsInvalid("接口地址不能指向内网、回环或保留地址")


def normalize_model_name(value: str) -> str:
    clean = value.strip()
    if not clean:
        raise ModelSettingsInvalid("模型名不能为空")
    if not MODEL_NAME_PATTERN.fullmatch(clean):
        raise ModelSettingsInvalid("模型名只能包含字母、数字、点、下划线、冒号、斜线与连字符")
    return clean


def normalize_api_key(value: str) -> str:
    clean = value.strip()
    if not clean:
        raise ModelSettingsInvalid("API Key 不能为空")
    if len(clean) > 512:
        raise ModelSettingsInvalid("API Key 不能超过 512 个字符")
    if any(ord(character) < 32 or character.isspace() for character in clean):
        raise ModelSettingsInvalid("API Key 包含无效字符")
    return clean


def validate_scope(value: str) -> ModelScope:
    try:
        return ModelScope(value)
    except ValueError:
        raise ModelSettingsInvalid("模型配置作用域无效") from None
