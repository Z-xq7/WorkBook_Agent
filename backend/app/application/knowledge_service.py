"""知识体系应用用例编排。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from app.application.knowledge_import import (
    ImportFormat,
    ImportIssue,
    ImportPreview,
    KnowledgeImportDocument,
    KnowledgeImportParser,
)
from app.application.knowledge_ports import (
    AddRelation,
    AuditView,
    ChapterView,
    CreateChapter,
    CreateKnowledgePoint,
    CreateSubject,
    KnowledgePointView,
    KnowledgeRecordNotFound,
    KnowledgeRepository,
    KnowledgeTree,
    RelationView,
    SubjectView,
    UpdateChapter,
    UpdateKnowledgePoint,
    UpdateRelation,
    UpdateSubject,
)
from app.domain.knowledge import BloomLevel, Difficulty


@dataclass(frozen=True, slots=True)
class SubjectChanges:
    code: str | None = None
    name: str | None = None
    description: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None


@dataclass(frozen=True, slots=True)
class ChapterChanges:
    code: str | None = None
    name: str | None = None
    description: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None


@dataclass(frozen=True, slots=True)
class KnowledgePointChanges:
    code: str | None = None
    name: str | None = None
    description: str | None = None
    reference_difficulty: Difficulty | None = None
    bloom_levels: tuple[BloomLevel, ...] | None = None
    sort_order: int | None = None
    is_active: bool | None = None


@dataclass(frozen=True, slots=True)
class KnowledgePointDetail:
    point: KnowledgePointView
    subject: SubjectView
    chapter: ChapterView
    prerequisites: tuple[RelationView, ...]
    dependents: tuple[RelationView, ...]


class KnowledgeService:
    def __init__(
        self,
        repository: KnowledgeRepository,
        import_parser: KnowledgeImportParser,
    ) -> None:
        self._repository = repository
        self._import_parser = import_parser

    async def list_tree(self, *, include_inactive: bool) -> KnowledgeTree:
        return await self._repository.get_tree(include_inactive=include_inactive)

    async def get_knowledge_point(
        self, point_id: UUID, *, include_inactive: bool
    ) -> KnowledgePointDetail:
        point = await self._repository.get_knowledge_point(point_id)
        tree = await self._repository.get_tree(include_inactive=True)
        subject = next(
            (value for value in tree.subjects if value.id == point.subject_id),
            None,
        )
        chapter = next(
            (value for value in tree.chapters if value.id == point.chapter_id),
            None,
        )
        if subject is None or chapter is None:
            raise KnowledgeRecordNotFound()
        if not include_inactive and not (
            point.is_active and subject.is_active and chapter.is_active
        ):
            raise KnowledgeRecordNotFound("考点不存在或未启用")
        return KnowledgePointDetail(
            point=point,
            subject=subject,
            chapter=chapter,
            prerequisites=tuple(
                relation for relation in tree.relations if relation.knowledge_point_id == point.id
            ),
            dependents=tuple(
                relation for relation in tree.relations if relation.prerequisite_id == point.id
            ),
        )

    async def create_subject(
        self,
        *,
        code: str,
        name: str,
        description: str | None,
        sort_order: int,
        actor_id: UUID,
    ) -> SubjectView:
        return await self._repository.create_subject(
            CreateSubject(code, name, description, sort_order, actor_id)
        )

    async def update_subject(
        self,
        subject_id: UUID,
        changes: SubjectChanges,
        actor_id: UUID,
    ) -> SubjectView:
        current = await self._repository.get_subject(subject_id)
        return await self._repository.update_subject(
            UpdateSubject(
                id=subject_id,
                code=changes.code if changes.code is not None else current.code,
                name=changes.name if changes.name is not None else current.name,
                description=(
                    changes.description if changes.description is not None else current.description
                ),
                sort_order=(
                    changes.sort_order if changes.sort_order is not None else current.sort_order
                ),
                is_active=(
                    changes.is_active if changes.is_active is not None else current.is_active
                ),
                actor_id=actor_id,
            )
        )

    async def create_chapter(
        self,
        *,
        subject_id: UUID,
        code: str,
        name: str,
        description: str | None,
        sort_order: int,
        actor_id: UUID,
    ) -> ChapterView:
        return await self._repository.create_chapter(
            CreateChapter(subject_id, code, name, description, sort_order, actor_id)
        )

    async def update_chapter(
        self,
        chapter_id: UUID,
        changes: ChapterChanges,
        actor_id: UUID,
    ) -> ChapterView:
        current = await self._repository.get_chapter(chapter_id)
        return await self._repository.update_chapter(
            UpdateChapter(
                id=chapter_id,
                code=changes.code if changes.code is not None else current.code,
                name=changes.name if changes.name is not None else current.name,
                description=(
                    changes.description if changes.description is not None else current.description
                ),
                sort_order=(
                    changes.sort_order if changes.sort_order is not None else current.sort_order
                ),
                is_active=(
                    changes.is_active if changes.is_active is not None else current.is_active
                ),
                actor_id=actor_id,
            )
        )

    async def create_knowledge_point(
        self,
        *,
        subject_id: UUID,
        chapter_id: UUID,
        code: str,
        name: str,
        description: str | None,
        reference_difficulty: Difficulty,
        bloom_levels: tuple[BloomLevel, ...],
        sort_order: int,
        actor_id: UUID,
    ) -> KnowledgePointView:
        return await self._repository.create_knowledge_point(
            CreateKnowledgePoint(
                subject_id,
                chapter_id,
                code,
                name,
                description,
                reference_difficulty,
                bloom_levels,
                sort_order,
                actor_id,
            )
        )

    async def update_knowledge_point(
        self,
        point_id: UUID,
        changes: KnowledgePointChanges,
        actor_id: UUID,
    ) -> KnowledgePointView:
        current = await self._repository.get_knowledge_point(point_id)
        return await self._repository.update_knowledge_point(
            UpdateKnowledgePoint(
                id=point_id,
                code=changes.code if changes.code is not None else current.code,
                name=changes.name if changes.name is not None else current.name,
                description=(
                    changes.description if changes.description is not None else current.description
                ),
                reference_difficulty=(
                    changes.reference_difficulty
                    if changes.reference_difficulty is not None
                    else current.reference_difficulty
                ),
                bloom_levels=(
                    changes.bloom_levels
                    if changes.bloom_levels is not None
                    else current.bloom_levels
                ),
                sort_order=(
                    changes.sort_order if changes.sort_order is not None else current.sort_order
                ),
                is_active=(
                    changes.is_active if changes.is_active is not None else current.is_active
                ),
                actor_id=actor_id,
            )
        )

    async def list_audit(self, *, limit: int, target_type: str | None) -> tuple[AuditView, ...]:
        return await self._repository.list_audit(limit=limit, target_type=target_type)

    async def add_relation(
        self,
        *,
        subject_id: UUID,
        prerequisite_id: UUID,
        knowledge_point_id: UUID,
        strength: Decimal,
        actor_id: UUID,
    ) -> RelationView:
        return await self._repository.add_relation(
            AddRelation(
                subject_id,
                prerequisite_id,
                knowledge_point_id,
                strength,
                actor_id,
            )
        )

    async def update_relation(
        self, relation_id: UUID, strength: Decimal, actor_id: UUID
    ) -> RelationView:
        return await self._repository.update_relation(
            UpdateRelation(relation_id, strength, actor_id)
        )

    async def delete_relation(self, relation_id: UUID, actor_id: UUID) -> None:
        await self._repository.delete_relation(relation_id, actor_id)

    async def preview_import(
        self, document: KnowledgeImportDocument, format: ImportFormat
    ) -> ImportPreview:
        issues: list[ImportIssue] = []
        if await self._repository.course_code_exists(document.course_code):
            issues.append(
                ImportIssue(
                    "course.code",
                    "COURSE_EXISTS",
                    "课程编码已存在",
                )
            )
        return ImportPreview(
            valid=not issues,
            format=format,
            course_code=document.course_code,
            course_name=document.course_name,
            counts=document.counts(),
            issues=tuple(issues),
        )

    async def commit_import(self, document: KnowledgeImportDocument, actor_id: UUID) -> SubjectView:
        return await self._repository.import_course(document, actor_id)

    def parse_import(self, content: bytes, format: ImportFormat) -> KnowledgeImportDocument:
        return self._import_parser.parse(content, format)
