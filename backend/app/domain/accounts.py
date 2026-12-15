from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class Role(StrEnum):
    STUDENT = "student"
    ADMIN = "admin"


class AccountStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"


class InvalidLoginName(ValueError):
    """A login name cannot be normalized into a valid account identifier."""


class InvalidPassword(ValueError):
    """A password does not satisfy the credential length contract."""


class AccountAlreadyExists(Exception):
    """The normalized login name is already assigned."""


@dataclass(frozen=True, slots=True)
class User:
    id: UUID
    login: str
    password_hash: str
    role: Role
    status: AccountStatus


def normalize_login_name(raw: str) -> str:
    normalized = unicodedata.normalize("NFKC", raw).strip().casefold()
    if not normalized or len(normalized) > 254:
        raise InvalidLoginName("登录名长度必须在 1 到 254 个字符之间")
    contains_invalid_character = any(
        unicodedata.category(character) == "Cc" or character.isspace()
        for character in normalized
    )
    if contains_invalid_character:
        raise InvalidLoginName("登录名不能包含空白或控制字符")
    return normalized
