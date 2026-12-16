"""知识体系读取与管理员维护接口。"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.application.knowledge_import import (
    MAX_IMPORT_BYTES,
    ImportFormat,
    KnowledgeImportValidationError,
)
from app.application.knowledge_ports import KnowledgePointView, KnowledgeTree
from app.application.knowledge_service import (
    ChapterChanges,
    KnowledgePointChanges,
    KnowledgePointDetail,
    KnowledgeService,
    SubjectChanges,
)
from app.domain.accounts import Role, User
from app.interfaces.http.dependencies import (
    get_current_user,
    get_knowledge_service,
    require_admin,
)
from app.interfaces.http.errors import ApiError
from app.interfaces.http.knowledge_schemas import (
    AuditListResponse,
    AuditResponse,
    ChapterCreate,
    ChapterPatch,
    ChapterResponse,
    ChapterTreeNode,
    ImportCommitResponse,
    ImportPreviewResponse,
    KnowledgePointCreate,
    KnowledgePointDetailResponse,
    KnowledgePointPatch,
    KnowledgePointResponse,
    KnowledgePointTreeNode,
    KnowledgeTreeResponse,
    RelationCreate,
    RelationPatch,
    RelationResponse,
    StrictSchema,
    SubjectBrief,
    SubjectCreate,
    SubjectPatch,
    SubjectResponse,
    SubjectTreeNode,
)

public_router = APIRouter(prefix="/kp", tags=["知识体系"])
admin_router = APIRouter(prefix="/admin/knowledge", tags=["知识体系管理"])

IMPORT_CONTENT_TYPES = {
    "application/json": ImportFormat.JSON,
    "application/yaml": ImportFormat.YAML,
    "application/x-yaml": ImportFormat.YAML,
    "text/yaml": ImportFormat.YAML,
    "text/csv": ImportFormat.CSV,
}


def _tree_response(tree: KnowledgeTree) -> KnowledgeTreeResponse:
    relations = [RelationResponse.from_view(value) for value in tree.relations]
    subjects: list[SubjectTreeNode] = []
    for subject in tree.subjects:
        chapters: list[ChapterTreeNode] = []
        for chapter in tree.chapters:
            if chapter.subject_id != subject.id:
                continue
            points: list[KnowledgePointTreeNode] = []
            for point in tree.knowledge_points:
                if point.chapter_id != chapter.id:
                    continue
                points.append(_point_node(point, relations))
            chapters.append(
                ChapterTreeNode(
                    **ChapterResponse.from_view(chapter).model_dump(),
                    knowledge_points=points,
                )
            )
        subjects.append(
            SubjectTreeNode(
                **SubjectResponse.from_view(subject).model_dump(),
                chapters=chapters,
            )
        )
    return KnowledgeTreeResponse(subjects=subjects, relations=relations)


def _point_node(
    point: KnowledgePointView, relations: list[RelationResponse]
) -> KnowledgePointTreeNode:
    return KnowledgePointTreeNode(
        **KnowledgePointResponse.from_view(point).model_dump(),
        prerequisites=[
            relation for relation in relations if relation.knowledge_point_id == point.id
        ],
        dependents=[relation for relation in relations if relation.prerequisite_id == point.id],
    )


def _point_detail_response(
    detail: KnowledgePointDetail,
) -> KnowledgePointDetailResponse:
    relations = [
        RelationResponse.from_view(value) for value in (*detail.prerequisites, *detail.dependents)
    ]
    return KnowledgePointDetailResponse(
        **KnowledgePointResponse.from_view(detail.point).model_dump(),
        subject=SubjectBrief(
            id=detail.subject.id,
            code=detail.subject.code,
            name=detail.subject.name,
        ),
        chapter={
            "id": detail.chapter.id,
            "code": detail.chapter.code,
            "name": detail.chapter.name,
        },
        prerequisites=[
            relation for relation in relations if relation.knowledge_point_id == detail.point.id
        ],
        dependents=[
            relation for relation in relations if relation.prerequisite_id == detail.point.id
        ],
    )


def _require_patch_fields(payload: StrictSchema) -> None:
    if not payload.model_fields_set:
        raise ApiError(422, "KNOWLEDGE_VALIDATION_FAILED", "至少需要修改一个字段")


def _description_change(
    payload: SubjectPatch | ChapterPatch | KnowledgePointPatch,
) -> str | None:
    if "description" not in payload.model_fields_set:
        return None
    return "" if payload.description is None else payload.description


@public_router.get("/tree", response_model=KnowledgeTreeResponse)
async def get_tree(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
    include_inactive: bool = False,
) -> KnowledgeTreeResponse:
    if include_inactive and user.role is not Role.ADMIN:
        raise ApiError(403, "ADMIN_REQUIRED", "当前账号不能查看停用结构")
    return _tree_response(await service.list_tree(include_inactive=include_inactive))


@public_router.get("/{point_id}", response_model=KnowledgePointDetailResponse)
async def get_knowledge_point(
    point_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> KnowledgePointDetailResponse:
    detail = await service.get_knowledge_point(point_id, include_inactive=user.role is Role.ADMIN)
    return _point_detail_response(detail)


@admin_router.post("/subjects", response_model=SubjectResponse, status_code=201)
async def create_subject(
    payload: SubjectCreate,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> SubjectResponse:
    value = await service.create_subject(
        code=payload.code,
        name=payload.name,
        description=payload.description,
        sort_order=payload.sort_order,
        actor_id=user.id,
    )
    return SubjectResponse.from_view(value)


@admin_router.patch("/subjects/{subject_id}", response_model=SubjectResponse)
async def update_subject(
    subject_id: UUID,
    payload: SubjectPatch,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> SubjectResponse:
    _require_patch_fields(payload)
    value = await service.update_subject(
        subject_id,
        SubjectChanges(
            code=payload.code,
            name=payload.name,
            description=_description_change(payload),
            sort_order=payload.sort_order,
            is_active=payload.is_active,
        ),
        user.id,
    )
    return SubjectResponse.from_view(value)


@admin_router.post("/chapters", response_model=ChapterResponse, status_code=201)
async def create_chapter(
    payload: ChapterCreate,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> ChapterResponse:
    value = await service.create_chapter(
        subject_id=payload.subject_id,
        code=payload.code,
        name=payload.name,
        description=payload.description,
        sort_order=payload.sort_order,
        actor_id=user.id,
    )
    return ChapterResponse.from_view(value)


@admin_router.patch("/chapters/{chapter_id}", response_model=ChapterResponse)
async def update_chapter(
    chapter_id: UUID,
    payload: ChapterPatch,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> ChapterResponse:
    _require_patch_fields(payload)
    value = await service.update_chapter(
        chapter_id,
        ChapterChanges(
            code=payload.code,
            name=payload.name,
            description=_description_change(payload),
            sort_order=payload.sort_order,
            is_active=payload.is_active,
        ),
        user.id,
    )
    return ChapterResponse.from_view(value)


@admin_router.post(
    "/knowledge-points",
    response_model=KnowledgePointResponse,
    status_code=201,
)
async def create_knowledge_point(
    payload: KnowledgePointCreate,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> KnowledgePointResponse:
    value = await service.create_knowledge_point(
        subject_id=payload.subject_id,
        chapter_id=payload.chapter_id,
        code=payload.code,
        name=payload.name,
        description=payload.description,
        reference_difficulty=payload.reference_difficulty,
        bloom_levels=tuple(payload.bloom_levels),
        sort_order=payload.sort_order,
        actor_id=user.id,
    )
    return KnowledgePointResponse.from_view(value)


@admin_router.patch(
    "/knowledge-points/{point_id}",
    response_model=KnowledgePointResponse,
)
async def update_knowledge_point(
    point_id: UUID,
    payload: KnowledgePointPatch,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> KnowledgePointResponse:
    _require_patch_fields(payload)
    value = await service.update_knowledge_point(
        point_id,
        KnowledgePointChanges(
            code=payload.code,
            name=payload.name,
            description=_description_change(payload),
            reference_difficulty=payload.reference_difficulty,
            bloom_levels=(
                tuple(payload.bloom_levels) if payload.bloom_levels is not None else None
            ),
            sort_order=payload.sort_order,
            is_active=payload.is_active,
        ),
        user.id,
    )
    return KnowledgePointResponse.from_view(value)


@admin_router.post("/relations", response_model=RelationResponse, status_code=201)
async def create_relation(
    payload: RelationCreate,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> RelationResponse:
    value = await service.add_relation(
        subject_id=payload.subject_id,
        prerequisite_id=payload.prerequisite_id,
        knowledge_point_id=payload.knowledge_point_id,
        strength=payload.strength,
        actor_id=user.id,
    )
    return RelationResponse.from_view(value)


@admin_router.patch("/relations/{relation_id}", response_model=RelationResponse)
async def update_relation(
    relation_id: UUID,
    payload: RelationPatch,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> RelationResponse:
    value = await service.update_relation(relation_id, payload.strength, user.id)
    return RelationResponse.from_view(value)


@admin_router.delete("/relations/{relation_id}", status_code=204)
async def delete_relation(
    relation_id: UUID,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
) -> Response:
    await service.delete_relation(relation_id, user.id)
    return Response(status_code=204)


@admin_router.post("/import", response_model=None)
async def import_knowledge(
    request: Request,
    _user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
    mode: str = Query(default="preview", pattern="^(preview|commit)$"),
) -> ImportPreviewResponse | ImportCommitResponse:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    format = IMPORT_CONTENT_TYPES.get(content_type)
    if format is None:
        raise ApiError(
            415,
            "UNSUPPORTED_IMPORT_FORMAT",
            "仅支持 JSON、YAML 或 CSV 导入文件",
        )
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_IMPORT_BYTES:
            raise ApiError(413, "REQUEST_TOO_LARGE", "导入文件不能超过 1 MiB")
    try:
        document = service.parse_import(bytes(body), format)
    except KnowledgeImportValidationError as error:
        issues = [issue.as_dict() for issue in error.issues]
        if mode == "commit":
            raise ApiError(
                422,
                error.code,
                error.message,
                {"issues": issues},
            ) from error
        return ImportPreviewResponse(
            valid=False,
            format=format.value,
            course_code=None,
            course_name=None,
            counts={"chapters": 0, "knowledge_points": 0, "relations": 0},
            issues=issues,
        )
    if mode == "preview":
        preview = await service.preview_import(document, format)
        return ImportPreviewResponse(
            valid=preview.valid,
            format=preview.format.value,
            course_code=preview.course_code,
            course_name=preview.course_name,
            counts=preview.counts,
            issues=[issue.as_dict() for issue in preview.issues],
        )
    subject = await service.commit_import(document, _user.id)
    return ImportCommitResponse(
        subject_id=subject.id,
        code=subject.code,
        counts=document.counts(),
    )


@admin_router.get("/audit", response_model=AuditListResponse)
async def list_audit(
    _user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
    target_type: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AuditListResponse:
    values = await service.list_audit(limit=limit, target_type=target_type)
    return AuditListResponse(items=[AuditResponse.from_view(value) for value in values])
