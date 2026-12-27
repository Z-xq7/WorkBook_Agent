"""预置练习册：学生书架、开练与管理端编排接口。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response

from app.application.preset_paper_ports import (
    PresetAdminFilters,
    PresetPaperWrite,
    PresetQuestionFilters,
    PresetShelfFilters,
)
from app.application.preset_paper_service import PresetPaperService
from app.domain.accounts import User
from app.domain.knowledge import Difficulty
from app.domain.preset import DEFAULT_APPEND_WEAK, PresetKind, PresetStatus
from app.interfaces.http.dependencies import (
    get_current_user,
    get_preset_paper_service,
    require_admin,
)
from app.interfaces.http.idempotency import require_idempotency_key
from app.interfaces.http.preset_paper_schemas import (
    PresetAdminDetailResponse,
    PresetAdminPageResponse,
    PresetAdminQuestionPageResponse,
    PresetPaperCopyRequest,
    PresetPaperCreateRequest,
    PresetPaperDetailResponse,
    PresetPaperItemRequest,
    PresetPaperStartRequest,
    PresetPaperUpdateRequest,
    PresetShelfResponse,
    PresetStartResponse,
    PresetVersionRequest,
)

router = APIRouter(prefix="/preset-papers", tags=["预置练习册"])
admin_router = APIRouter(prefix="/admin/preset-papers", tags=["预置练习册管理"])
questions_router = APIRouter(prefix="/admin", tags=["预置练习册管理"])
ObjectiveQuestionType = Literal[
    "single_choice",
    "multiple_choice",
    "judge",
    "fill_blank",
    "code_fill",
    "short_answer",
    "coding",
]


def _write_from_request(
    payload: PresetPaperCreateRequest | PresetPaperUpdateRequest,
    items: Sequence[PresetPaperItemRequest],
) -> PresetPaperWrite:
    ratio = None
    if payload.difficulty_ratio is not None:
        ratio = {
            Difficulty.BASIC: payload.difficulty_ratio.basic,
            Difficulty.INTERMEDIATE: payload.difficulty_ratio.intermediate,
            Difficulty.ADVANCED: payload.difficulty_ratio.advanced,
        }
    question_ids = tuple(item.question_id for item in items)
    return PresetPaperWrite(
        title=payload.title,
        subject_id=payload.subject_id,
        kind=payload.kind,
        intro=payload.intro,
        target_count=payload.target_count,
        question_type=payload.question_type,
        chapter_id=payload.chapter_id,
        knowledge_point_ids=tuple(payload.knowledge_point_ids),
        difficulty_ratio=ratio,
        est_minutes=payload.est_minutes,
        sort_no=payload.sort_no,
        question_ids=question_ids,
    )


# ----------------------------------------------------------------------
# 学生端
# ----------------------------------------------------------------------
@router.get("", response_model=PresetShelfResponse)
async def list_preset_papers(
    _user: Annotated[User, Depends(get_current_user)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
    subject_id: UUID | None = None,
    kind: PresetKind | None = None,
    difficulty: Difficulty | None = None,
    search: str | None = Query(default=None, max_length=64),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=12, ge=1, le=50),
) -> PresetShelfResponse:
    result = await service.list_shelf(
        user_id=_user.id,
        filters=PresetShelfFilters(
            subject_id=subject_id,
            kind=kind,
            difficulty=difficulty,
            search=search,
        ),
        page=page,
        size=size,
    )
    return PresetShelfResponse.from_page(result)


@router.get("/{paper_id}", response_model=PresetPaperDetailResponse)
async def get_preset_paper(
    paper_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
) -> PresetPaperDetailResponse:
    view = await service.get_detail(user_id=user.id, paper_id=paper_id)
    return PresetPaperDetailResponse.from_view(view)


@router.post(
    "/{paper_id}/start",
    response_model=PresetStartResponse,
    status_code=201,
)
async def start_preset_paper(
    paper_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
    payload: PresetPaperStartRequest | None = None,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> PresetStartResponse:
    key = require_idempotency_key(idempotency_key)
    append_weak_count = (
        DEFAULT_APPEND_WEAK
        if payload is None
        else payload.append_weak_count
    )
    view = await service.start(
        user_id=user.id,
        paper_id=paper_id,
        append_weak_count=append_weak_count,
        idempotency_key=key,
    )
    return PresetStartResponse.from_view(view)


# ----------------------------------------------------------------------
# 管理端
# ----------------------------------------------------------------------
@admin_router.get("", response_model=PresetAdminPageResponse)
async def list_admin_preset_papers(
    _user: Annotated[User, Depends(require_admin)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
    subject_id: UUID | None = None,
    kind: PresetKind | None = None,
    status: PresetStatus | None = None,
    search: str | None = Query(default=None, max_length=64),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=50),
) -> PresetAdminPageResponse:
    result = await service.list_admin(
        filters=PresetAdminFilters(
            subject_id=subject_id,
            kind=kind,
            status=status,
            search=search,
        ),
        page=page,
        size=size,
    )
    return PresetAdminPageResponse.from_page(result)


@admin_router.post(
    "",
    response_model=PresetAdminDetailResponse,
    status_code=201,
)
async def create_admin_preset_paper(
    payload: PresetPaperCreateRequest,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
) -> PresetAdminDetailResponse:
    view = await service.create(
        actor_id=user.id,
        payload=_write_from_request(payload, payload.items),
    )
    return PresetAdminDetailResponse.from_view(view)


@admin_router.get("/{paper_id}", response_model=PresetAdminDetailResponse)
async def get_admin_preset_paper(
    paper_id: UUID,
    _user: Annotated[User, Depends(require_admin)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
) -> PresetAdminDetailResponse:
    view = await service.get_admin(paper_id=paper_id)
    return PresetAdminDetailResponse.from_view(view)


@admin_router.put("/{paper_id}", response_model=PresetAdminDetailResponse)
async def update_admin_preset_paper(
    paper_id: UUID,
    payload: PresetPaperUpdateRequest,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
) -> PresetAdminDetailResponse:
    view = await service.update(
        actor_id=user.id,
        paper_id=paper_id,
        payload=_write_from_request(payload, payload.items),
        expected_version=payload.expected_version,
    )
    return PresetAdminDetailResponse.from_view(view)


@admin_router.delete("/{paper_id}", status_code=204)
async def delete_admin_preset_paper(
    paper_id: UUID,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
) -> Response:
    await service.delete(actor_id=user.id, paper_id=paper_id)
    return Response(status_code=204)


@admin_router.post(
    "/{paper_id}/copy",
    response_model=PresetAdminDetailResponse,
    status_code=201,
)
async def copy_admin_preset_paper(
    paper_id: UUID,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
    payload: PresetPaperCopyRequest | None = None,
) -> PresetAdminDetailResponse:
    view = await service.copy(
        actor_id=user.id,
        paper_id=paper_id,
        title=None if payload is None else payload.title,
    )
    return PresetAdminDetailResponse.from_view(view)


@admin_router.post(
    "/{paper_id}/publish",
    response_model=PresetAdminDetailResponse,
)
async def publish_admin_preset_paper(
    paper_id: UUID,
    payload: PresetVersionRequest,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
) -> PresetAdminDetailResponse:
    view = await service.publish(
        actor_id=user.id,
        paper_id=paper_id,
        expected_version=payload.expected_version,
    )
    return PresetAdminDetailResponse.from_view(view)


@admin_router.post(
    "/{paper_id}/offline",
    response_model=PresetAdminDetailResponse,
)
async def offline_admin_preset_paper(
    paper_id: UUID,
    payload: PresetVersionRequest,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
) -> PresetAdminDetailResponse:
    view = await service.offline(
        actor_id=user.id,
        paper_id=paper_id,
        expected_version=payload.expected_version,
    )
    return PresetAdminDetailResponse.from_view(view)


@admin_router.post(
    "/{paper_id}/validate",
    response_model=PresetAdminDetailResponse,
)
async def validate_admin_preset_paper(
    paper_id: UUID,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
) -> PresetAdminDetailResponse:
    view = await service.validate(actor_id=user.id, paper_id=paper_id)
    return PresetAdminDetailResponse.from_view(view)


@questions_router.get(
    "/questions",
    response_model=PresetAdminQuestionPageResponse,
)
async def list_admin_questions(
    _user: Annotated[User, Depends(require_admin)],
    service: Annotated[PresetPaperService, Depends(get_preset_paper_service)],
    subject_id: UUID,
    knowledge_point_id: UUID | None = None,
    question_type: ObjectiveQuestionType | None = None,
    difficulty: Difficulty | None = None,
    search: str | None = Query(default=None, max_length=64),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=50),
) -> PresetAdminQuestionPageResponse:
    result = await service.list_questions(
        filters=PresetQuestionFilters(
            subject_id=subject_id,
            knowledge_point_id=knowledge_point_id,
            question_type=question_type,
            difficulty=difficulty,
            search=search,
        ),
        page=page,
        size=size,
    )
    return PresetAdminQuestionPageResponse.from_page(result)
