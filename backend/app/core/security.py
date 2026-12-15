from __future__ import annotations

from argon2 import PasswordHasher as Argon2PasswordHasher
from argon2 import Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.domain.accounts import InvalidPassword

_DUMMY_HASH = Argon2PasswordHasher(type=Type.ID).hash("not-a-real-account-password")


class PasswordHasher:
    def __init__(self) -> None:
        self._inner = Argon2PasswordHasher(type=Type.ID)

    @staticmethod
    def _validate(password: str) -> None:
        if not 12 <= len(password) <= 256:
            raise InvalidPassword("密码长度必须在 12 到 256 个字符之间")

    def hash(self, password: str) -> str:
        self._validate(password)
        return self._inner.hash(password)

    def verify(self, encoded_hash: str, password: str) -> bool:
        if not 12 <= len(password) <= 256:
            return False
        try:
            return self._inner.verify(encoded_hash, password)
        except (InvalidHashError, VerificationError, VerifyMismatchError):
            return False

    def verify_unknown(self, password: str) -> bool:
        return self.verify(_DUMMY_HASH, password)
