from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.application.auth_ports import (
    AuthenticationFailure,
    AuthenticationRateLimited,
)
from app.application.auth_service import AuthService
from app.domain.accounts import User
from app.interfaces.http.dependencies import (
    get_auth_service,
    get_current_user,
)
from app.interfaces.http.errors import ApiError
from app.interfaces.http.schemas import (
    LoginRequest,
    LoginResponse,
    UserResponse,
)

router = APIRouter()


@router.post("/auth/login", response_model=LoginResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> LoginResponse:
    source_ip = request.client.host if request.client is not None else "unknown"
    try:
        result = await service.login(
            payload.login,
            payload.password,
            source_ip,
            request.state.trace_id,
        )
    except (AuthenticationFailure, AuthenticationRateLimited) as error:
        status_code = 429 if isinstance(error, AuthenticationRateLimited) else 401
        raise ApiError(status_code, error.code, error.message) from error

    settings = request.app.state.settings
    response.set_cookie(
        key="refresh_token",
        value=result.refresh_token,
        max_age=settings.refresh_token_ttl_days * 86_400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api/v1/auth",
    )
    return LoginResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        user=UserResponse.from_user(result.user),
    )


@router.get("/me", response_model=UserResponse)
async def me(
    user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    return UserResponse.from_user(user)
