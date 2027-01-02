from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.application.exercise_ports import (
    ExerciseInvalidAnswer,
    ExerciseNotFound,
    ExerciseNotSubmitted,
    ExerciseStateInvalid,
    PracticeCheckUnsupported,
)
from app.application.export_ports import (
    ExportActiveExists,
    ExportFailed,
    ExportNotReady,
    WorkbookFileNotFound,
    WorkbookNotFound,
    WorkbookSourceInvalid,
    WorkbookStateInvalid,
    WrongQuestionNotFound,
)
from app.application.generation_ports import (
    GenerationActiveScopeExists,
    GenerationCountNotSupported,
    GenerationScopeInvalid,
    GenerationTaskNotCancellable,
    GenerationTaskNotFound,
    GenerationTypeNotSupported,
    IdempotencyKeyConflict,
)
from app.application.knowledge_base_ports import (
    DocumentDuplicate,
    DocumentInvalid,
    DocumentJobActive,
    DocumentNotFound,
    DocumentNotReprocessable,
    DocumentParseError,
    DocumentScopeInvalid,
    DocumentTooLarge,
    DocumentTypeUnsupported,
    EmbeddingModelMismatch,
    EmbeddingPermanentError,
    EmbeddingTransientError,
)
from app.application.knowledge_ports import (
    KnowledgeCycleDetected,
    KnowledgeParentInactive,
    KnowledgeRecordConflict,
    KnowledgeRecordNotFound,
    KnowledgeRelationConflict,
)
from app.application.learning_report_ports import LearningReportSubjectNotFound
from app.application.question_stats_ports import QuestionStatsSubjectNotFound
from app.application.recommendation_ports import (
    RecommendationPathUnavailable,
    RecommendationPointNotFound,
)
from app.application.reference_grade_service import ReferenceGradeUnavailable
from app.application.review_ports import QuestionNotFound
from app.application.user_settings_ports import (
    AdminDeletionForbidden,
    CurrentPasswordInvalid,
    EmailAlreadyInUse,
    PasswordUnchanged,
)
from app.application.variant_ports import (
    VariantCauseRequired,
    VariantSourceTypeUnsupported,
    VariantSourceUnavailable,
)
from app.application.workbook_ports import (
    PaperScopeInvalid,
    SubjectNotFound,
    SupplementInProgress,
)
from app.domain.assistant import (
    AssistantAttachmentLimitReached,
    AssistantAttachmentNotFound,
    AssistantAttachmentTooLarge,
    AssistantConversationBusy,
    AssistantConversationEnded,
    AssistantConversationNotFound,
    AssistantDailyLimitReached,
    AssistantRegenerateUnsupported,
    AssistantToolCallBusy,
    AssistantToolCallNotFound,
    AssistantToolCallStateInvalid,
)
from app.domain.grading import UnsupportedGradingType
from app.domain.knowledge import InvalidKnowledgeValue
from app.domain.model_settings import (
    ModelConfigNotFound,
    ModelSettingsIncomplete,
    ModelSettingsInvalid,
    ModelTestRateLimited,
)
from app.domain.paper import PaperQuestionUnavailable, PaperSelectionInvalid
from app.domain.paper_supplement import SupplementNotNeeded, SupplementUnavailable
from app.domain.preset import (
    PresetPaperInUse,
    PresetPaperInvalid,
    PresetPaperItemInvalid,
    PresetPaperNotFound,
    PresetPaperScopeInvalid,
    PresetPaperStateInvalid,
    PresetPaperUnavailable,
    PresetPaperVersionConflict,
)
from app.domain.question_feedback import (
    FeedbackAlreadyResolved,
    FeedbackError,
    FeedbackKnowledgeInvalid,
    FeedbackNotAvailable,
    FeedbackNotFound,
    FeedbackNotResolved,
    FeedbackQuestionNotFound,
)
from app.domain.review import (
    QuestionStateInvalid,
    QuestionValidationFailed,
    ReviewConflict,
    ReviewPatchInvalid,
)
from app.domain.review_schedule import ReviewPlanNotAvailable
from app.domain.tutor import (
    TutorAskLocked,
    TutorBusy,
    TutorError,
    TutorFollowupLimitReached,
    TutorHintLevelExhausted,
    TutorHintLocked,
    TutorLimitReached,
    TutorModelUnavailable,
    TutorNotAvailable,
    TutorProtectionLimit,
    TutorQuestionNotFound,
)
from app.domain.user_settings import (
    InvalidPreferenceField,
    InvalidProfileField,
    InvalidUserPassword,
)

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

    @app.exception_handler(DocumentTooLarge)
    async def handle_document_too_large(request: Request, error: DocumentTooLarge) -> JSONResponse:
        return error_response(request, 413, error.code, error.message)

    @app.exception_handler(DocumentTypeUnsupported)
    async def handle_document_type_unsupported(
        request: Request, error: DocumentTypeUnsupported
    ) -> JSONResponse:
        return error_response(request, 415, error.code, error.message)

    @app.exception_handler(DocumentInvalid)
    async def handle_document_invalid(request: Request, error: DocumentInvalid) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(DocumentParseError)
    async def handle_document_parse_error(
        request: Request, error: DocumentParseError
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(DocumentScopeInvalid)
    async def handle_document_scope_invalid(
        request: Request, error: DocumentScopeInvalid
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(DocumentDuplicate)
    async def handle_document_duplicate(request: Request, error: DocumentDuplicate) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(DocumentJobActive)
    async def handle_document_job_active(
        request: Request, error: DocumentJobActive
    ) -> JSONResponse:
        return error_response(
            request,
            409,
            error.code,
            str(error) or "资料已有正在执行的处理任务",
        )

    @app.exception_handler(DocumentNotReprocessable)
    async def handle_document_not_reprocessable(
        request: Request, error: DocumentNotReprocessable
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(DocumentNotFound)
    async def handle_document_not_found(request: Request, error: DocumentNotFound) -> JSONResponse:
        return error_response(request, 404, error.code, str(error) or "资料不存在")

    @app.exception_handler(EmbeddingModelMismatch)
    async def handle_embedding_model_mismatch(
        request: Request, error: EmbeddingModelMismatch
    ) -> JSONResponse:
        return error_response(
            request,
            409,
            error.code,
            "当前 Embedding 模型或维度与知识库索引不一致",
        )

    @app.exception_handler(EmbeddingTransientError)
    async def handle_embedding_transient(
        request: Request, error: EmbeddingTransientError
    ) -> JSONResponse:
        return error_response(
            request,
            503,
            error.code,
            "Embedding 服务暂时不可用，请稍后重试",
        )

    @app.exception_handler(EmbeddingPermanentError)
    async def handle_embedding_permanent(
        request: Request, error: EmbeddingPermanentError
    ) -> JSONResponse:
        return error_response(
            request,
            502,
            error.code,
            "Embedding 请求失败，请检查模型配置",
        )

    @app.exception_handler(GenerationScopeInvalid)
    async def handle_generation_scope(
        request: Request, error: GenerationScopeInvalid
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(GenerationTypeNotSupported)
    async def handle_generation_type(
        request: Request, error: GenerationTypeNotSupported
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(GenerationCountNotSupported)
    async def handle_generation_count(
        request: Request, error: GenerationCountNotSupported
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(GenerationActiveScopeExists)
    async def handle_generation_active_scope(
        request: Request, error: GenerationActiveScopeExists
    ) -> JSONResponse:
        return error_response(
            request,
            409,
            error.code,
            str(error),
            {
                "existing_exercise_id": str(error.existing_exercise_id),
                "existing_task_id": str(error.existing_task_id),
            },
        )

    @app.exception_handler(RecommendationPointNotFound)
    async def handle_recommendation_point_not_found(
        request: Request, error: RecommendationPointNotFound
    ) -> JSONResponse:
        return error_response(
            request,
            404,
            error.code,
            error.message,
        )

    @app.exception_handler(RecommendationPathUnavailable)
    async def handle_recommendation_path_unavailable(
        request: Request, error: RecommendationPathUnavailable
    ) -> JSONResponse:
        return error_response(
            request,
            409,
            error.code,
            error.message,
        )

    @app.exception_handler(QuestionStatsSubjectNotFound)
    async def handle_question_stats_subject_not_found(
        request: Request, error: QuestionStatsSubjectNotFound
    ) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(LearningReportSubjectNotFound)
    async def handle_learning_report_subject_not_found(
        request: Request, error: LearningReportSubjectNotFound
    ) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(SubjectNotFound)
    async def handle_subject_not_found(request: Request, error: SubjectNotFound) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(PaperScopeInvalid)
    async def handle_paper_scope_invalid(
        request: Request, error: PaperScopeInvalid
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(PaperSelectionInvalid)
    async def handle_paper_selection_invalid(
        request: Request, error: PaperSelectionInvalid
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(PaperQuestionUnavailable)
    async def handle_paper_question_unavailable(
        request: Request, error: PaperQuestionUnavailable
    ) -> JSONResponse:
        return error_response(
            request,
            409,
            error.code,
            error.message,
            {"question_ids": [str(value) for value in error.question_ids]},
        )

    @app.exception_handler(SupplementUnavailable)
    async def handle_supplement_unavailable(
        request: Request, error: SupplementUnavailable
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(SupplementNotNeeded)
    async def handle_supplement_not_needed(
        request: Request, error: SupplementNotNeeded
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(SupplementInProgress)
    async def handle_supplement_in_progress(
        request: Request, error: SupplementInProgress
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(VariantCauseRequired)
    async def handle_variant_cause_required(
        request: Request, _error: VariantCauseRequired
    ) -> JSONResponse:
        return error_response(
            request,
            422,
            "VARIANT_CAUSE_REQUIRED",
            "请先选择或标记错因",
        )

    @app.exception_handler(VariantSourceUnavailable)
    async def handle_variant_source_unavailable(
        request: Request, error: VariantSourceUnavailable
    ) -> JSONResponse:
        return error_response(
            request,
            409,
            "VARIANT_SOURCE_UNAVAILABLE",
            error.message,
        )

    @app.exception_handler(VariantSourceTypeUnsupported)
    async def handle_variant_source_type_unsupported(
        request: Request, error: VariantSourceTypeUnsupported
    ) -> JSONResponse:
        return error_response(
            request,
            422,
            "VARIANT_SOURCE_TYPE_UNSUPPORTED",
            error.message,
        )

    @app.exception_handler(WorkbookNotFound)
    async def handle_workbook_not_found(request: Request, error: WorkbookNotFound) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(WorkbookFileNotFound)
    async def handle_workbook_file_not_found(
        request: Request, error: WorkbookFileNotFound
    ) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(WorkbookSourceInvalid)
    async def handle_workbook_source_invalid(
        request: Request, error: WorkbookSourceInvalid
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(ExportActiveExists)
    async def handle_export_active_exists(
        request: Request, error: ExportActiveExists
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(WorkbookStateInvalid)
    async def handle_workbook_state_invalid(
        request: Request, error: WorkbookStateInvalid
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(ExportNotReady)
    async def handle_export_not_ready(request: Request, error: ExportNotReady) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(ExportFailed)
    async def handle_export_failed(request: Request, error: ExportFailed) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(WrongQuestionNotFound)
    async def handle_wrong_question_not_found(
        request: Request, error: WrongQuestionNotFound
    ) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(GenerationTaskNotFound)
    async def handle_generation_task_not_found(
        request: Request, _error: GenerationTaskNotFound
    ) -> JSONResponse:
        return error_response(request, 404, "GENERATION_TASK_NOT_FOUND", "生成任务不存在")

    @app.exception_handler(GenerationTaskNotCancellable)
    async def handle_generation_task_not_cancellable(
        request: Request, _error: GenerationTaskNotCancellable
    ) -> JSONResponse:
        return error_response(
            request,
            409,
            "GENERATION_TASK_NOT_CANCELLABLE",
            "任务已结束，不能取消",
        )

    @app.exception_handler(ExerciseNotFound)
    async def handle_exercise_not_found(request: Request, _error: ExerciseNotFound) -> JSONResponse:
        return error_response(request, 404, "EXERCISE_NOT_FOUND", "练习不存在")

    @app.exception_handler(ExerciseStateInvalid)
    async def handle_exercise_state(request: Request, error: ExerciseStateInvalid) -> JSONResponse:
        return error_response(request, 409, "EXERCISE_STATE_INVALID", str(error))

    @app.exception_handler(ExerciseNotSubmitted)
    async def handle_exercise_not_submitted(
        request: Request, _error: ExerciseNotSubmitted
    ) -> JSONResponse:
        return error_response(request, 409, "EXERCISE_NOT_SUBMITTED", "练习尚未提交")

    @app.exception_handler(PracticeCheckUnsupported)
    async def handle_practice_check_unsupported(
        request: Request, error: PracticeCheckUnsupported
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(ExerciseInvalidAnswer)
    async def handle_invalid_answer(request: Request, error: ExerciseInvalidAnswer) -> JSONResponse:
        return error_response(request, 422, "EXERCISE_INVALID_ANSWER", str(error))

    @app.exception_handler(ReferenceGradeUnavailable)
    async def handle_reference_grade_unavailable(
        request: Request, error: ReferenceGradeUnavailable
    ) -> JSONResponse:
        return error_response(request, 503, error.code, error.message)

    @app.exception_handler(UnsupportedGradingType)
    async def handle_unsupported_grading(
        request: Request, error: UnsupportedGradingType
    ) -> JSONResponse:
        return error_response(request, 422, "UNSUPPORTED_GRADING_TYPE", str(error))

    @app.exception_handler(QuestionNotFound)
    async def handle_question_not_found(request: Request, _error: QuestionNotFound) -> JSONResponse:
        return error_response(request, 404, "QUESTION_NOT_FOUND", "题目不存在")

    @app.exception_handler(FeedbackQuestionNotFound)
    async def handle_feedback_question_not_found(
        request: Request, error: FeedbackQuestionNotFound
    ) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(FeedbackNotFound)
    async def handle_feedback_not_found(request: Request, error: FeedbackNotFound) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(FeedbackNotAvailable)
    async def handle_feedback_not_available(
        request: Request, error: FeedbackNotAvailable
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(FeedbackAlreadyResolved)
    async def handle_feedback_already_resolved(
        request: Request, error: FeedbackAlreadyResolved
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(FeedbackNotResolved)
    async def handle_feedback_not_resolved(
        request: Request, error: FeedbackNotResolved
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(FeedbackKnowledgeInvalid)
    async def handle_feedback_knowledge_invalid(
        request: Request, error: FeedbackKnowledgeInvalid
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(FeedbackError)
    async def handle_feedback_error(request: Request, error: FeedbackError) -> JSONResponse:
        return error_response(request, 400, error.code, error.message)

    @app.exception_handler(ReviewConflict)
    async def handle_review_conflict(request: Request, error: ReviewConflict) -> JSONResponse:
        return error_response(
            request,
            409,
            "REVIEW_CONFLICT",
            "题目已被其他管理员处理，请刷新后重试",
            {"current_version": error.current_version},
        )

    @app.exception_handler(QuestionStateInvalid)
    async def handle_question_state_invalid(
        request: Request, error: QuestionStateInvalid
    ) -> JSONResponse:
        return error_response(
            request,
            409,
            "QUESTION_STATE_INVALID",
            str(error) or "当前题目状态不能执行该操作",
        )

    @app.exception_handler(ReviewPatchInvalid)
    async def handle_review_patch_invalid(
        request: Request, error: ReviewPatchInvalid
    ) -> JSONResponse:
        return error_response(
            request,
            422,
            "REVIEW_PATCH_INVALID",
            str(error) or "题目补丁无效",
        )

    @app.exception_handler(QuestionValidationFailed)
    async def handle_question_validation_failed(
        request: Request, _error: QuestionValidationFailed
    ) -> JSONResponse:
        return error_response(
            request,
            422,
            "QUESTION_VALIDATION_FAILED",
            "题目内容未通过校验",
        )

    @app.exception_handler(ReviewPlanNotAvailable)
    async def handle_review_plan_not_available(
        request: Request, error: ReviewPlanNotAvailable
    ) -> JSONResponse:
        return error_response(
            request,
            409,
            "REVIEW_PLAN_NOT_AVAILABLE",
            str(error) or "复习计划已不可用",
        )

    @app.exception_handler(PresetPaperNotFound)
    async def handle_preset_paper_not_found(
        request: Request, error: PresetPaperNotFound
    ) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(PresetPaperUnavailable)
    async def handle_preset_paper_unavailable(
        request: Request, error: PresetPaperUnavailable
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(PresetPaperVersionConflict)
    async def handle_preset_paper_version_conflict(
        request: Request, error: PresetPaperVersionConflict
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(PresetPaperStateInvalid)
    async def handle_preset_paper_state_invalid(
        request: Request, error: PresetPaperStateInvalid
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(PresetPaperInUse)
    async def handle_preset_paper_in_use(request: Request, error: PresetPaperInUse) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(PresetPaperScopeInvalid)
    async def handle_preset_paper_scope_invalid(
        request: Request, error: PresetPaperScopeInvalid
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(PresetPaperItemInvalid)
    async def handle_preset_paper_item_invalid(
        request: Request, error: PresetPaperItemInvalid
    ) -> JSONResponse:
        return error_response(
            request,
            422,
            error.code,
            error.message,
            {"question_ids": [str(value) for value in error.question_ids]},
        )

    @app.exception_handler(PresetPaperInvalid)
    async def handle_preset_paper_invalid(
        request: Request, error: PresetPaperInvalid
    ) -> JSONResponse:
        return error_response(
            request,
            422,
            error.code,
            error.message,
            {"issues": [issue.to_dict() for issue in error.issues]},
        )

    @app.exception_handler(IdempotencyKeyConflict)
    async def handle_idempotency_conflict(
        request: Request, _error: IdempotencyKeyConflict
    ) -> JSONResponse:
        return error_response(
            request,
            409,
            "IDEMPOTENCY_KEY_CONFLICT",
            "同一 Idempotency-Key 不能用于不同请求",
        )

    @app.exception_handler(AssistantConversationNotFound)
    async def handle_assistant_conversation_not_found(
        request: Request, error: AssistantConversationNotFound
    ) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(AssistantConversationEnded)
    async def handle_assistant_conversation_ended(
        request: Request, error: AssistantConversationEnded
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(AssistantRegenerateUnsupported)
    async def handle_assistant_regenerate_unsupported(
        request: Request, error: AssistantRegenerateUnsupported
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(AssistantConversationBusy)
    async def handle_assistant_conversation_busy(
        request: Request, error: AssistantConversationBusy
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(AssistantDailyLimitReached)
    async def handle_assistant_daily_limit(
        request: Request, error: AssistantDailyLimitReached
    ) -> JSONResponse:
        return error_response(request, 429, error.code, error.message)

    @app.exception_handler(AssistantAttachmentNotFound)
    async def handle_assistant_attachment_not_found(
        request: Request, error: AssistantAttachmentNotFound
    ) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(AssistantAttachmentLimitReached)
    async def handle_assistant_attachment_limit(
        request: Request, error: AssistantAttachmentLimitReached
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(AssistantAttachmentTooLarge)
    async def handle_assistant_attachment_too_large(
        request: Request, error: AssistantAttachmentTooLarge
    ) -> JSONResponse:
        return error_response(request, 413, error.code, error.message)

    @app.exception_handler(AssistantToolCallNotFound)
    async def handle_assistant_tool_not_found(
        request: Request, error: AssistantToolCallNotFound
    ) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(AssistantToolCallStateInvalid)
    async def handle_assistant_tool_state_invalid(
        request: Request, error: AssistantToolCallStateInvalid
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(AssistantToolCallBusy)
    async def handle_assistant_tool_busy(
        request: Request, error: AssistantToolCallBusy
    ) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(TutorQuestionNotFound)
    async def handle_tutor_question_not_found(
        request: Request, error: TutorQuestionNotFound
    ) -> JSONResponse:
        return error_response(request, 404, error.code, error.message)

    @app.exception_handler(TutorNotAvailable)
    @app.exception_handler(TutorBusy)
    @app.exception_handler(TutorHintLocked)
    @app.exception_handler(TutorHintLevelExhausted)
    @app.exception_handler(TutorAskLocked)
    @app.exception_handler(TutorFollowupLimitReached)
    async def handle_tutor_conflict(request: Request, error: TutorError) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(TutorLimitReached)
    async def handle_tutor_limit(request: Request, error: TutorLimitReached) -> JSONResponse:
        return error_response(request, 429, error.code, error.message)

    @app.exception_handler(TutorProtectionLimit)
    async def handle_tutor_protection(
        request: Request, error: TutorProtectionLimit
    ) -> JSONResponse:
        return error_response(
            request,
            429,
            error.code,
            error.message,
            {"alternatives": [{"label": "前往模型设置", "path": "/settings/model"}]},
        )

    @app.exception_handler(TutorModelUnavailable)
    async def handle_tutor_model_unavailable(
        request: Request, error: TutorModelUnavailable
    ) -> JSONResponse:
        return error_response(
            request,
            503,
            error.code,
            error.message,
            {"alternatives": [{"label": "前往模型设置", "path": "/settings/model"}]},
        )

    @app.exception_handler(ModelSettingsInvalid)
    async def handle_model_settings_invalid(
        request: Request, error: ModelSettingsInvalid
    ) -> JSONResponse:
        return error_response(request, 422, error.code, str(error))

    @app.exception_handler(ModelConfigNotFound)
    async def handle_model_config_not_found(
        request: Request, error: ModelConfigNotFound
    ) -> JSONResponse:
        return error_response(request, 404, error.code, str(error))

    @app.exception_handler(ModelSettingsIncomplete)
    async def handle_model_settings_incomplete(
        request: Request, error: ModelSettingsIncomplete
    ) -> JSONResponse:
        return error_response(request, 409, error.code, str(error))

    @app.exception_handler(ModelTestRateLimited)
    async def handle_model_test_rate_limited(
        request: Request, error: ModelTestRateLimited
    ) -> JSONResponse:
        return error_response(request, 429, error.code, str(error))

    @app.exception_handler(InvalidProfileField)
    async def handle_invalid_profile(request: Request, error: InvalidProfileField) -> JSONResponse:
        return error_response(request, 422, error.code, error.message, {"field": error.field})

    @app.exception_handler(InvalidPreferenceField)
    async def handle_invalid_preference(
        request: Request, error: InvalidPreferenceField
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message, {"field": error.field})

    @app.exception_handler(InvalidUserPassword)
    async def handle_invalid_user_password(
        request: Request, error: InvalidUserPassword
    ) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(EmailAlreadyInUse)
    async def handle_email_in_use(request: Request, error: EmailAlreadyInUse) -> JSONResponse:
        return error_response(request, 409, error.code, error.message)

    @app.exception_handler(CurrentPasswordInvalid)
    async def handle_current_password_invalid(
        request: Request, error: CurrentPasswordInvalid
    ) -> JSONResponse:
        return error_response(request, 400, error.code, error.message)

    @app.exception_handler(PasswordUnchanged)
    async def handle_password_unchanged(request: Request, error: PasswordUnchanged) -> JSONResponse:
        return error_response(request, 422, error.code, error.message)

    @app.exception_handler(AdminDeletionForbidden)
    async def handle_admin_deletion_forbidden(
        request: Request, error: AdminDeletionForbidden
    ) -> JSONResponse:
        return error_response(request, 403, error.code, error.message)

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
