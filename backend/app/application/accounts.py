from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import uuid4

from app.core.security import PasswordHasher
from app.domain.accounts import (
    AccountStatus,
    InvalidLoginName,
    InvalidPassword,
    Role,
    User,
    normalize_login_name,
)


class AccountStore(Protocol):
    async def create(self, user: User) -> User: ...

    async def get_by_login(self, login: str) -> User | None: ...


@dataclass(frozen=True, slots=True)
class CreateAccount:
    login: str
    role: Role
    password: str


class AccountService:
    def __init__(self, store: AccountStore, passwords: PasswordHasher) -> None:
        self._store = store
        self._passwords = passwords

    async def create_account(self, command: CreateAccount) -> User:
        try:
            login = normalize_login_name(command.login)
        except InvalidLoginName as error:
            raise InvalidLoginName("登录名格式无效") from error
        try:
            password_hash = self._passwords.hash(command.password)
        except InvalidPassword as error:
            raise InvalidPassword("密码格式无效") from error
        user = User(
            id=uuid4(),
            login=login,
            password_hash=password_hash,
            role=command.role,
            status=AccountStatus.ACTIVE,
        )
        return await self._store.create(user)

    async def find_user(self, login: str) -> User | None:
        try:
            normalized = normalize_login_name(login)
        except InvalidLoginName:
            return None
        return await self._store.get_by_login(normalized)
