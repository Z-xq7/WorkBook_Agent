from __future__ import annotations

import re
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import text
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from app.application.auth_ports import Clock
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.interfaces.http import (
    admin_usage,
    assistant,
    auth,
    exercises,
    generation,
    knowledge,
    knowledge_base,
    learning_report,
    mastery,
    model_settings,
    preset_papers,
    question_feedback,
    question_stats,
    recommendations,
    review,
    today_plan,
    tutor,
    user_settings,
    workbook_exports,
    workbooks,
    wrong_review,
)
from app.interfaces.http import variants as variants_http
from app.interfaces.http.errors import (
    ApiError,
    error_response,
    install_error_handlers,
)
from app.interfaces.http.schemas import (
    LOGIN_BODY_LIMIT,
    UPLOAD_BODY_LIMITS,
    HealthResponse,
)


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


TRACE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def create_app(
    settings: Settings,
    *,
    clock: Clock | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Personalized Workbook API",
        version="0.1.0",
        docs_url="/api/v1/docs",
        openapi_url="/api/v1/openapi.json",
    )
    engine = create_engine(settings)
    app.state.settings = settings
    app.state.clock = clock or SystemClock()
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)

    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=list(settings.trusted_host_list),
    )

    @app.middleware("http")
    async def trace_and_security_headers(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        supplied = request.headers.get("X-Trace-ID", "")
        request.state.trace_id = supplied if TRACE_PATTERN.fullmatch(supplied) else uuid4().hex
        path = request.url.path
        raw_length = request.headers.get("content-length")
        try:
            content_length = int(raw_length) if raw_length is not None else None
        except ValueError:
            content_length = None
        upload_limit = (
            UPLOAD_BODY_LIMITS.get(path) if request.method == "POST" else None
        )
        response: Response
        if upload_limit is not None and content_length is None:
            response = error_response(
                request, 411, "LENGTH_REQUIRED", "上传请求必须携带 Content-Length"
            )
        elif (
            upload_limit is not None
            and content_length is not None
            and content_length > upload_limit[0]
        ):
            response = error_response(request, 413, upload_limit[1], upload_limit[2])
        elif (
            path == "/api/v1/auth/login"
            and content_length is not None
            and content_length > LOGIN_BODY_LIMIT
        ):
            response = error_response(request, 413, "REQUEST_TOO_LARGE", "请求内容过大")
        else:
            response = await call_next(request)
        response.headers["X-Trace-ID"] = request.state.trace_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if (
            request.url.path.startswith("/api/")
            and "cache-control" not in response.headers
        ):
            response.headers["Cache-Control"] = "no-store"
        return response

    install_error_handlers(app)
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(knowledge.public_router, prefix="/api/v1")
    app.include_router(knowledge.admin_router, prefix="/api/v1")
    app.include_router(knowledge_base.router, prefix="/api/v1")
    app.include_router(generation.router, prefix="/api/v1")
    app.include_router(exercises.router, prefix="/api/v1")
    app.include_router(review.router, prefix="/api/v1")
    app.include_router(mastery.router, prefix="/api/v1")
    app.include_router(learning_report.router, prefix="/api/v1")
    app.include_router(recommendations.router, prefix="/api/v1")
    app.include_router(workbooks.router, prefix="/api/v1")
    app.include_router(workbook_exports.router, prefix="/api/v1")
    app.include_router(workbook_exports.preset_export_router, prefix="/api/v1")
    app.include_router(workbook_exports.wrong_export_router, prefix="/api/v1")
    app.include_router(preset_papers.router, prefix="/api/v1")
    app.include_router(preset_papers.admin_router, prefix="/api/v1")
    app.include_router(preset_papers.questions_router, prefix="/api/v1")
    app.include_router(wrong_review.router, prefix="/api/v1")
    app.include_router(variants_http.router, prefix="/api/v1")
    app.include_router(model_settings.router, prefix="/api/v1")
    app.include_router(assistant.router, prefix="/api/v1")
    app.include_router(tutor.router, prefix="/api/v1")
    app.include_router(question_feedback.router, prefix="/api/v1")
    app.include_router(question_stats.router, prefix="/api/v1")
    app.include_router(user_settings.router, prefix="/api/v1")
    app.include_router(today_plan.router, prefix="/api/v1")
    app.include_router(admin_usage.router, prefix="/api/v1")

    @app.get("/healthz", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/readyz", response_model=HealthResponse)
    async def ready(request: Request) -> HealthResponse:
        try:
            async with app.state.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception as error:
            raise ApiError(503, "SERVICE_NOT_READY", "服务暂时不可用") from error
        return HealthResponse(status="ok")

    return app
