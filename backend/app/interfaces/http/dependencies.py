from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.assistant_service import AssistantService
from app.application.auth_ports import (
    Clock,
    ExpiredAccessToken,
    InvalidAccessToken,
    MissingAccessToken,
)
from app.application.auth_service import AuthService
from app.application.exercise_query import ExerciseQueryService
from app.application.export_service import WorkbookExportService
from app.application.generation_task_service import GenerationTaskService
from app.application.knowledge_base_service import KnowledgeBaseService
from app.application.knowledge_service import KnowledgeService
from app.application.learning_report_service import LearningReportService
from app.application.model_settings_service import ModelSettingsService
from app.application.preset_paper_service import PresetPaperService
from app.application.question_feedback_service import QuestionFeedbackService
from app.application.question_stats_service import QuestionStatsService
from app.application.question_tutor_service import QuestionTutorService
from app.application.recommendation_service import RecommendationService
from app.application.reference_grade_service import ReferenceGradeService
from app.application.review_service import ReviewService
from app.application.today_plan_service import TodayPlanService
from app.application.usage_service import AdminUsageService
from app.application.user_settings_service import UserSettingsService
from app.application.variant_task_service import VariantTaskService
from app.application.workbook_service import WorkbookService
from app.application.workbook_supplement_service import WorkbookSupplementService
from app.application.wrong_review_service import WrongReviewService
from app.core.security import PasswordHasher
from app.domain.accounts import Role, User
from app.domain.user_settings import UserPreferences
from app.infrastructure.auth_store import SqlAlchemyAuthStore
from app.infrastructure.document_parsers import DocumentTextParser
from app.infrastructure.document_storage import LocalDocumentStorage
from app.infrastructure.embedding_providers import create_embedding_provider
from app.infrastructure.exercise_store import SqlAlchemyExerciseStore
from app.infrastructure.generation_store import SqlAlchemyGenerationTaskStore
from app.infrastructure.knowledge_base_store import SqlAlchemyDocumentStore
from app.infrastructure.knowledge_formats import CourseImportParser
from app.infrastructure.knowledge_store import SqlAlchemyKnowledgeRepository
from app.infrastructure.learning_report_store import SqlAlchemyLearningReportStore
from app.infrastructure.mastery_store import SqlAlchemyMasteryStore
from app.infrastructure.model_settings_store import SqlAlchemyUserModelSettingsStore
from app.infrastructure.preset_paper_store import SqlAlchemyPresetPaperStore
from app.infrastructure.question_feedback_store import (
    SqlAlchemyQuestionFeedbackStore,
)
from app.infrastructure.question_stats_store import SqlAlchemyQuestionStatsStore
from app.infrastructure.recommendation_store import SqlAlchemyRecommendationStore
from app.infrastructure.review_store import SqlAlchemyReviewStore
from app.infrastructure.today_plan_store import SqlAlchemyTodayPlanStore
from app.infrastructure.token_issuer import JwtAccessTokens
from app.infrastructure.usage_store import SqlAlchemyAdminUsageStore
from app.infrastructure.user_export_store import SqlAlchemyUserDataExportStore
from app.infrastructure.user_settings_store import SqlAlchemyUserSettingsStore
from app.infrastructure.workbook_export_store import SqlAlchemyWorkbookExportStore
from app.infrastructure.workbook_store import SqlAlchemyWorkbookStore
from app.infrastructure.wrong_review_store import WrongReviewStore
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


async def get_stream_current_user(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    """在返回流响应前完成鉴权并关闭请求级数据库会话。"""

    scheme, separator, token = (authorization or "").partition(" ")
    if not separator or scheme.lower() != "bearer" or not token:
        raise ApiError(401, MissingAccessToken.code, MissingAccessToken.message)
    clock: Clock = request.app.state.clock
    async with request.app.state.session_factory() as session:
        service = AuthService(
            store=SqlAlchemyAuthStore(session),
            passwords=PasswordHasher(),
            tokens=JwtAccessTokens(request.app.state.settings, clock),
            clock=clock,
        )
        try:
            return await service.current_user(token)
        except ExpiredAccessToken as error:
            raise ApiError(401, error.code, error.message) from error
        except InvalidAccessToken as error:
            raise ApiError(401, error.code, error.message) from error


async def require_admin(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    if user.role is not Role.ADMIN:
        raise ApiError(403, "ADMIN_REQUIRED", "当前账号没有管理员权限")
    return user


async def get_knowledge_service(
    request: Request,
) -> AsyncIterator[KnowledgeService]:
    async with request.app.state.session_factory() as session:
        yield KnowledgeService(SqlAlchemyKnowledgeRepository(session), CourseImportParser())


async def get_knowledge_base_service(
    request: Request,
) -> AsyncIterator[KnowledgeBaseService]:
    settings = request.app.state.settings
    embeddings = create_embedding_provider(settings)
    try:
        async with request.app.state.session_factory() as session:
            yield KnowledgeBaseService(
                store=SqlAlchemyDocumentStore(session),
                storage=LocalDocumentStorage(settings.storage_root),
                parser=DocumentTextParser(),
                embeddings=embeddings,
                embedding_model=settings.embedding_model,
                embedding_dimension=settings.embedding_dimension,
            )
    finally:
        await embeddings.close()


async def get_generation_task_service(
    request: Request,
) -> AsyncIterator[GenerationTaskService]:
    settings = request.app.state.settings
    async with request.app.state.session_factory() as session:
        yield GenerationTaskService(
            store=SqlAlchemyGenerationTaskStore(session),
            model=settings.llm_model,
            global_limit=settings.llm_global_task_concurrency,
        )


async def get_variant_task_service(
    request: Request,
) -> AsyncIterator[VariantTaskService]:
    settings = request.app.state.settings
    async with request.app.state.session_factory() as session:
        yield VariantTaskService(
            store=SqlAlchemyGenerationTaskStore(session),
            model=settings.llm_model,
            global_limit=settings.llm_global_task_concurrency,
        )


async def get_recommendation_service(
    request: Request,
) -> AsyncIterator[RecommendationService]:
    settings = request.app.state.settings
    async with request.app.state.session_factory() as session:
        yield RecommendationService(
            store=SqlAlchemyRecommendationStore(session),
            model=settings.llm_model,
            global_limit=settings.llm_global_task_concurrency,
            clock=request.app.state.clock,
        )


async def get_exercise_query_service(
    request: Request,
) -> AsyncIterator[ExerciseQueryService]:
    settings = request.app.state.settings
    async with request.app.state.session_factory() as session:
        yield ExerciseQueryService(
            SqlAlchemyExerciseStore(
                session,
                reference_mastery_default=settings.mastery_include_short_answer,
                mastery_short_answer_weight=settings.mastery_short_answer_weight,
            )
        )


async def get_workbook_service(
    request: Request,
) -> AsyncIterator[WorkbookService]:
    async with request.app.state.session_factory() as session:
        yield WorkbookService(
            store=SqlAlchemyWorkbookStore(session),
            clock=request.app.state.clock,
        )


async def get_workbook_supplement_service(
    request: Request,
) -> AsyncIterator[WorkbookSupplementService]:
    settings = request.app.state.settings
    async with request.app.state.session_factory() as session:
        yield WorkbookSupplementService(
            store=SqlAlchemyWorkbookStore(session),
            clock=request.app.state.clock,
            model=settings.llm_model,
            global_limit=settings.llm_global_task_concurrency,
        )


async def get_preset_paper_service(
    request: Request,
) -> AsyncIterator[PresetPaperService]:
    async with request.app.state.session_factory() as session:
        yield PresetPaperService(
            store=SqlAlchemyPresetPaperStore(session),
            clock=request.app.state.clock,
        )


async def get_workbook_export_service(
    request: Request,
) -> AsyncIterator[WorkbookExportService]:
    settings = request.app.state.settings
    async with request.app.state.session_factory() as session:
        yield WorkbookExportService(
            store=SqlAlchemyWorkbookExportStore(session),
            preset_store=SqlAlchemyPresetPaperStore(session),
            storage=LocalDocumentStorage(settings.storage_root),
            clock=request.app.state.clock,
        )


async def get_review_service(
    request: Request,
) -> AsyncIterator[ReviewService]:
    async with request.app.state.session_factory() as session:
        yield ReviewService(SqlAlchemyReviewStore(session))


async def get_mastery_store(
    request: Request,
) -> AsyncIterator[SqlAlchemyMasteryStore]:
    async with request.app.state.session_factory() as session:
        yield SqlAlchemyMasteryStore(session)


async def get_wrong_review_store(
    request: Request,
) -> AsyncIterator[WrongReviewStore]:
    async with request.app.state.session_factory() as session:
        yield WrongReviewStore(session)


async def get_wrong_review_service(
    request: Request,
) -> AsyncIterator[WrongReviewService]:
    settings = request.app.state.settings
    async with request.app.state.session_factory() as session:
        yield WrongReviewService(
            store=WrongReviewStore(
                session,
                reference_mastery_default=settings.mastery_include_short_answer,
            ),
            grader=ReferenceGradeService(
                settings=settings,
                sessions=request.app.state.session_factory,
            ),
            settings=settings,
        )

async def get_assistant_service(
    request: Request,
) -> AsyncIterator[AssistantService]:
    yield AssistantService(
        settings=request.app.state.settings,
        sessions=request.app.state.session_factory,
        clock=request.app.state.clock,
    )


async def get_question_feedback_service(
    request: Request,
) -> AsyncIterator[QuestionFeedbackService]:
    yield QuestionFeedbackService(
        store=SqlAlchemyQuestionFeedbackStore(
            request.app.state.session_factory
        ),
        suspend_threshold=(
            request.app.state.settings.question_feedback_suspend_threshold
        ),
    )


async def get_question_stats_service(
    request: Request,
) -> AsyncIterator[QuestionStatsService]:
    async with request.app.state.session_factory() as session:
        yield QuestionStatsService(SqlAlchemyQuestionStatsStore(session))


async def get_learning_report_service(
    request: Request,
) -> AsyncIterator[LearningReportService]:
    async with request.app.state.session_factory() as session:
        yield LearningReportService(SqlAlchemyLearningReportStore(session))


async def get_admin_usage_service(
    request: Request,
) -> AsyncIterator[AdminUsageService]:
    async with request.app.state.session_factory() as session:
        yield AdminUsageService(
            store=SqlAlchemyAdminUsageStore(session),
            settings=request.app.state.settings,
            clock=request.app.state.clock,
        )


async def get_today_plan_service(
    request: Request,
) -> AsyncIterator[TodayPlanService]:
    yield TodayPlanService(
        store=SqlAlchemyTodayPlanStore(request.app.state.session_factory),
        clock=request.app.state.clock,
    )


async def get_question_tutor_service(
    request: Request,
) -> AsyncIterator[QuestionTutorService]:
    yield QuestionTutorService(
        settings=request.app.state.settings,
        sessions=request.app.state.session_factory,
        clock=request.app.state.clock,
    )


async def get_model_settings_service(
    request: Request,
) -> AsyncIterator[ModelSettingsService]:
    async with request.app.state.session_factory() as session:
        yield ModelSettingsService(
            settings=request.app.state.settings,
            store=SqlAlchemyUserModelSettingsStore(session),
            clock=request.app.state.clock,
            sessions=request.app.state.session_factory,
        )


async def get_user_settings_service(
    request: Request,
) -> AsyncIterator[UserSettingsService]:
    settings = request.app.state.settings
    async with request.app.state.session_factory() as session:
        yield UserSettingsService(
            store=SqlAlchemyUserSettingsStore(
                session,
                default_preferences=UserPreferences(
                    reference_mastery_enabled=settings.mastery_include_short_answer
                ),
            ),
            export_store=SqlAlchemyUserDataExportStore(session),
            passwords=PasswordHasher(),
            clock=request.app.state.clock,
        )
