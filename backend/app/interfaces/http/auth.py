from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.application.auth_ports import (
    AuthenticationFailure,
    AuthenticationRateLimited,
    RefreshInvalid,
)
from app.application.auth_service import AuthService
from app.domain.accounts import User
from app.interfaces.http.dependencies import (
    get_auth_service,
    get_current_user,
    get_refresh_cookie,
)
from app.interfaces.http.errors import ApiError, error_response
from app.interfaces.http.schemas import (
    LOGIN_BODY_LIMIT,
    LoginRequest,
    LoginResponse,
    UserResponse,
)

router = APIRouter()


async def _read_login_request(request: Request) -> LoginRequest:
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > LOGIN_BODY_LIMIT:
            raise ApiError(413, "REQUEST_TOO_LARGE", "请求内容过大")
    try:
        payload = json.loads(body.decode("utf-8"))
        return LoginRequest.model_validate(payload)
    except (json.JSONDecodeError, UnicodeDecodeError, ValidationError) as error:
        raise ApiError(422, "VALIDATION_ERROR", "请求参数无效") from error


def _set_refresh_cookie(response: Response, request: Request, value: str) -> None:
    settings = request.app.state.settings
    response.set_cookie(
        key="refresh_token",
        value=value,
        max_age=settings.refresh_token_ttl_days * 86_400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response: Response, request: Request) -> None:
    settings = request.app.state.settings
    response.delete_cookie(
        key="refresh_token",
        path="/api/v1/auth",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


@router.post("/auth/login", response_model=LoginResponse)
async def login(
    request: Request,
    response: Response,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> LoginResponse:
    payload = await _read_login_request(request)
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

    _set_refresh_cookie(response, request, result.refresh_token)
    return LoginResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        user=UserResponse.from_user(result.user),
    )


@router.post("/auth/refresh", response_model=LoginResponse)
async def refresh_tokens(
    request: Request,
    response: Response,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> LoginResponse | JSONResponse:
    try:
        result = await service.refresh(get_refresh_cookie(request), request.state.trace_id)
    except RefreshInvalid as error:
        error_body = error_response(request, 401, error.code, error.message)
        _clear_refresh_cookie(error_body, request)
        return error_body

    _set_refresh_cookie(response, request, result.refresh_token)
    return LoginResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        user=UserResponse.from_user(result.user),
    )


@router.post("/auth/logout", status_code=204)
async def logout(
    request: Request,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> Response:
    await service.logout(get_refresh_cookie(request), request.state.trace_id)
    response = Response(status_code=204)
    _clear_refresh_cookie(response, request)
    return response


@router.get("/me", response_model=UserResponse)
async def me(
    user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    return UserResponse.from_user(user)
