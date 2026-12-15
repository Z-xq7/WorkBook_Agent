from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.auth_ports import (
    Clock,
    ExpiredAccessToken,
    InvalidAccessToken,
    MissingAccessToken,
)
from app.application.auth_service import AuthService
from app.core.security import PasswordHasher
from app.domain.accounts import User
from app.infrastructure.auth_store import SqlAlchemyAuthStore
from app.infrastructure.token_issuer import JwtAccessTokens
from app.interfaces.http.errors import ApiError


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session


def get_auth_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuthService:
    clock: Clock = request.app.state.clock
    return AuthService(
        store=SqlAlchemyAuthStore(session),
        passwords=PasswordHasher(),
        tokens=JwtAccessTokens(request.app.state.settings, clock),
        clock=clock,
    )


def get_refresh_cookie(request: Request) -> str | None:
    values: list[str] = []
    for header in request.headers.getlist("cookie"):
        for part in header.split(";"):
            name, separator, value = part.strip().partition("=")
            if separator and name == "refresh_token":
                values.append(value)
    return values[0] if len(values) == 1 else None


async def get_current_user(
    request: Request,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> User:
    authorization = request.headers.get("Authorization", "")
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token:
        raise ApiError(401, MissingAccessToken.code, MissingAccessToken.message)
    try:
        return await service.current_user(token)
    except ExpiredAccessToken as error:
        raise ApiError(401, error.code, error.message) from error
    except InvalidAccessToken as error:
        raise ApiError(401, error.code, error.message) from error
