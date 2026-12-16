"""知识体系用例与基础设施之间的数据契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from app.application.knowledge_import import KnowledgeImportDocument
from app.domain.knowledge import BloomLevel, Difficulty


class KnowledgeRecordNotFound(Exception):
    code = "KNOWLEDGE_NOT_FOUND"

    def __init__(self, message: str = "知识体系对象不存在") -> None:
        super().__init__(message)
        self.message = message


class KnowledgeRecordConflict(Exception):
    code = "KNOWLEDGE_CODE_CONFLICT"

    def __init__(self, message: str = "编码已存在或对象关系冲突") -> None:
        super().__init__(message)
        self.message = message


class KnowledgeParentInactive(Exception):
    code = "KNOWLEDGE_PARENT_INACTIVE"

    def __init__(self, message: str = "上级课程或章节未启用") -> None:
        super().__init__(message)
        self.message = message


class KnowledgeRelationConflict(Exception):
    code = "KNOWLEDGE_RELATION_CONFLICT"

    def __init__(self, message: str = "前置关系已存在或两个端点不在同一课程") -> None:
        super().__init__(message)
        self.message = message


class KnowledgeCycleDetected(Exception):
    code = "KNOWLEDGE_CYCLE_DETECTED"

    def __init__(self, cycle: tuple[str, ...]) -> None:
        super().__init__("前置关系不能形成环")
        self.message = "前置关系不能形成环"
        self.cycle = cycle


@dataclass(frozen=True, slots=True)
class SubjectView:
    id: UUID
    code: str
    name: str
    description: str | None
    sort_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class ChapterView:
    id: UUID
    subject_id: UUID
    code: str
    name: str
    description: str | None
    sort_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class KnowledgePointView:
    id: UUID
    subject_id: UUID
    chapter_id: UUID
    code: str
    name: str
    description: str | None
    reference_difficulty: Difficulty
    bloom_levels: tuple[BloomLevel, ...]
    sort_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class RelationView:
    id: UUID
    subject_id: UUID
    prerequisite_id: UUID
    knowledge_point_id: UUID
    prerequisite_code: str
    knowledge_point_code: str
    strength: Decimal
    created_by: UUID
    created_at: datetime


@dataclass(frozen=True, slots=True)
class AuditView:
    id: UUID
    actor_id: UUID | None
    action: str
    target_type: str
    target_id: UUID
    before: dict[str, object] | None
    after: dict[str, object] | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class KnowledgeTree:
    subjects: tuple[SubjectView, ...]
    chapters: tuple[ChapterView, ...]
    knowledge_points: tuple[KnowledgePointView, ...]
    relations: tuple[RelationView, ...]


@dataclass(frozen=True, slots=True)
class CreateSubject:
    code: str
    name: str
    description: str | None
    sort_order: int
    actor_id: UUID


@dataclass(frozen=True, slots=True)
class UpdateSubject:
    id: UUID
    code: str
    name: str
    description: str | None
    sort_order: int
    is_active: bool
    actor_id: UUID


@dataclass(frozen=True, slots=True)
class CreateChapter:
    subject_id: UUID
    code: str
    name: str
    description: str | None
    sort_order: int
    actor_id: UUID


@dataclass(frozen=True, slots=True)
class UpdateChapter:
    id: UUID
    code: str
    name: str
    description: str | None
    sort_order: int
    is_active: bool
    actor_id: UUID


@dataclass(frozen=True, slots=True)
class CreateKnowledgePoint:
    subject_id: UUID
    chapter_id: UUID
    code: str
    name: str
    description: str | None
    reference_difficulty: Difficulty
    bloom_levels: tuple[BloomLevel, ...]
    sort_order: int
    actor_id: UUID


@dataclass(frozen=True, slots=True)
class UpdateKnowledgePoint:
    id: UUID
    code: str
    name: str
    description: str | None
    reference_difficulty: Difficulty
    bloom_levels: tuple[BloomLevel, ...]
    sort_order: int
    is_active: bool
    actor_id: UUID


@dataclass(frozen=True, slots=True)
class AddRelation:
    subject_id: UUID
    prerequisite_id: UUID
    knowledge_point_id: UUID
    strength: Decimal
    actor_id: UUID


@dataclass(frozen=True, slots=True)
class UpdateRelation:
    id: UUID
    strength: Decimal
    actor_id: UUID


class KnowledgeRepository(Protocol):
    async def create_subject(self, command: CreateSubject) -> SubjectView: ...

    async def update_subject(self, command: UpdateSubject) -> SubjectView: ...

    async def get_subject(self, subject_id: UUID) -> SubjectView: ...

    async def create_chapter(self, command: CreateChapter) -> ChapterView: ...

    async def update_chapter(self, command: UpdateChapter) -> ChapterView: ...

    async def get_chapter(self, chapter_id: UUID) -> ChapterView: ...

    async def create_knowledge_point(self, command: CreateKnowledgePoint) -> KnowledgePointView: ...

    async def update_knowledge_point(self, command: UpdateKnowledgePoint) -> KnowledgePointView: ...

    async def get_knowledge_point(self, point_id: UUID) -> KnowledgePointView: ...

    async def get_tree(self, *, include_inactive: bool) -> KnowledgeTree: ...

    async def list_audit(
        self, *, limit: int = 50, target_type: str | None = None
    ) -> tuple[AuditView, ...]: ...

    async def add_relation(self, command: AddRelation) -> RelationView: ...

    async def update_relation(self, command: UpdateRelation) -> RelationView: ...

    async def delete_relation(self, relation_id: UUID, actor_id: UUID) -> None: ...

    async def course_code_exists(self, code: str) -> bool: ...

    async def import_course(
        self, document: KnowledgeImportDocument, actor_id: UUID
    ) -> SubjectView: ...
