from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.application.knowledge_ports import (
    KnowledgeCycleDetected,
    KnowledgeParentInactive,
    KnowledgeRecordConflict,
    KnowledgeRecordNotFound,
    KnowledgeRelationConflict,
)
from app.domain.knowledge import InvalidKnowledgeValue

logger = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> JSONResponse:
    content: dict[str, object] = {
        "code": code,
        "message": message,
        "trace_id": request.state.trace_id,
    }
    if details is not None:
        content["details"] = details
    return JSONResponse(
        status_code=status_code,
        content=content,
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, error: ApiError) -> JSONResponse:
        return error_response(
            request,
            error.status_code,
            error.code,
            error.message,
            error.details,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, _error: RequestValidationError
    ) -> JSONResponse:
        return error_response(request, 422, "VALIDATION_ERROR", "请求参数无效")

    @app.exception_handler(InvalidKnowledgeValue)
    async def handle_invalid_knowledge(
        request: Request, error: InvalidKnowledgeValue
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(KnowledgeRecordConflict)
    async def handle_knowledge_conflict(
        request: Request, error: KnowledgeRecordConflict
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(KnowledgeParentInactive)
    async def handle_inactive_parent(
        request: Request, error: KnowledgeParentInactive
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(KnowledgeRelationConflict)
    async def handle_relation_conflict(
        request: Request, error: KnowledgeRelationConflict
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(KnowledgeCycleDetected)
    async def handle_cycle(request: Request, error: KnowledgeCycleDetected) -> JSONResponse:
        return error_response(
            request,
            409,
            error.code,
            error.message,
            {"cycle": list(error.cycle)},
        )

    @app.exception_handler(KnowledgeRecordNotFound)
    async def handle_knowledge_not_found(
        request: Request, error: KnowledgeRecordNotFound
    ) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, error: StarletteHTTPException) -> JSONResponse:
        if error.status_code == 404:
            return error_response(request, 404, "NOT_FOUND", "请求的资源不存在")
        if error.status_code == 405:
            return error_response(request, 405, "METHOD_NOT_ALLOWED", "请求方法不受支持")
        return error_response(request, error.status_code, "HTTP_ERROR", "请求未能完成")

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, error: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled request error",
            extra={"trace_id": request.state.trace_id},
            exc_info=error,
        )
        return error_response(request, 500, "INTERNAL_ERROR", "服务内部发生错误")
