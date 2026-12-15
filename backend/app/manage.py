from __future__ import annotations

import argparse
import asyncio
import getpass
import os
from collections.abc import Sequence

from app.application.accounts import AccountService, CreateAccount
from app.core.config import ConfigurationError, Settings
from app.core.db import create_engine, create_session_factory
from app.core.security import PasswordHasher
from app.domain.accounts import (
    AccountAlreadyExists,
    InvalidLoginName,
    InvalidPassword,
    Role,
)
from app.infrastructure.db import SqlAlchemyAccountStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.manage")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-account")
    create.add_argument("--role", choices=[role.value for role in Role], required=True)
    create.add_argument("--login", required=True)
    return parser


async def _create_account(login: str, role: Role, password: str) -> str:
    settings = Settings.load()
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    try:
        async with sessions() as session:
            service = AccountService(SqlAlchemyAccountStore(session), PasswordHasher())
            user = await service.create_account(CreateAccount(login, role, password))
            return f"Account created: {user.login} ({user.role.value})"
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    if arguments.command != "create-account":
        return 2
    password = os.getenv("ACCOUNT_PASSWORD") or getpass.getpass("Account password: ")
    try:
        message = asyncio.run(_create_account(arguments.login, Role(arguments.role), password))
    except (AccountAlreadyExists, ConfigurationError, InvalidLoginName, InvalidPassword) as error:
        print(f"Account creation failed: {type(error).__name__}")
        return 1
    print(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
