"""知识体系的事务仓储与审计实现。"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.knowledge_import import KnowledgeImportDocument
from app.application.knowledge_ports import (
    AddRelation,
    AuditView,
    ChapterView,
    CreateChapter,
    CreateKnowledgePoint,
    CreateSubject,
    KnowledgeCycleDetected,
    KnowledgeParentInactive,
    KnowledgePointView,
    KnowledgeRecordConflict,
    KnowledgeRecordNotFound,
    KnowledgeRelationConflict,
    KnowledgeTree,
    RelationView,
    SubjectView,
    UpdateChapter,
    UpdateKnowledgePoint,
    UpdateRelation,
    UpdateSubject,
)
from app.domain.knowledge import (
    BloomLevel,
    Difficulty,
    canonical_bloom_levels,
    find_cycle,
    normalize_knowledge_code,
    ordered_chapters,
    ordered_knowledge_points,
    ordered_subjects,
    validate_description,
    validate_name,
    validate_sort_order,
    validate_strength,
)
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
    ChapterRecord,
    KnowledgePointRecord,
    KnowledgeRelationRecord,
    SubjectRecord,
)


class SqlAlchemyKnowledgeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_subject(self, command: CreateSubject) -> SubjectView:
        record = SubjectRecord(
            id=uuid4(),
            code=normalize_knowledge_code(command.code),
            name=validate_name(command.name),
            description=validate_description(command.description),
            sort_order=validate_sort_order(command.sort_order),
            is_active=True,
        )
        try:
            async with self._session.begin():
                self._session.add(record)
                await self._session.flush()
                before = None
                after = self._subject_payload(record)
                await self._audit(command.actor_id, "create", "subject", record.id, before, after)
        except IntegrityError as error:
            raise KnowledgeRecordConflict("课程编码已存在") from error
        return self._map_subject(record)

    async def update_subject(self, command: UpdateSubject) -> SubjectView:
        try:
            async with self._session.begin():
                record = await self._load_subject(command.id)
                before = self._subject_payload(record)
                record.code = normalize_knowledge_code(command.code)
                record.name = validate_name(command.name)
                record.description = validate_description(command.description)
                record.sort_order = validate_sort_order(command.sort_order)
                record.is_active = command.is_active
                record.updated_at = datetime.now(UTC)
                await self._session.flush()
                await self._audit(
                    command.actor_id,
                    "update",
                    "subject",
                    record.id,
                    before,
                    self._subject_payload(record),
                )
        except IntegrityError as error:
            raise KnowledgeRecordConflict("课程编码已存在") from error
        return self._map_subject(record)

    async def get_subject(self, subject_id: UUID) -> SubjectView:
        async with self._session.begin():
            return self._map_subject(await self._load_subject(subject_id))

    async def create_chapter(self, command: CreateChapter) -> ChapterView:
        record = ChapterRecord(
            id=uuid4(),
            subject_id=command.subject_id,
            code=normalize_knowledge_code(command.code),
            name=validate_name(command.name),
            description=validate_description(command.description),
            sort_order=validate_sort_order(command.sort_order),
            is_active=True,
        )
        try:
            async with self._session.begin():
                subject = await self._session.get(SubjectRecord, command.subject_id)
                if subject is None:
                    raise KnowledgeRecordNotFound("课程不存在")
                if not subject.is_active:
                    raise KnowledgeParentInactive()
                self._session.add(record)
                await self._session.flush()
                await self._audit(
                    command.actor_id,
                    "create",
                    "chapter",
                    record.id,
                    None,
                    self._chapter_payload(record),
                )
        except IntegrityError as error:
            raise KnowledgeRecordConflict("章节编码已存在") from error
        return self._map_chapter(record)

    async def update_chapter(self, command: UpdateChapter) -> ChapterView:
        try:
            async with self._session.begin():
                record = await self._load_chapter(command.id)
                if command.is_active and not record.is_active:
                    subject = await self._session.get(SubjectRecord, record.subject_id)
                    assert subject is not None
                    if not subject.is_active:
                        raise KnowledgeParentInactive("课程未启用，不能恢复章节")
                before = self._chapter_payload(record)
                record.code = normalize_knowledge_code(command.code)
                record.name = validate_name(command.name)
                record.description = validate_description(command.description)
                record.sort_order = validate_sort_order(command.sort_order)
                record.is_active = command.is_active
                record.updated_at = datetime.now(UTC)
                await self._session.flush()
                await self._audit(
                    command.actor_id,
                    "update",
                    "chapter",
                    record.id,
                    before,
                    self._chapter_payload(record),
                )
        except IntegrityError as error:
            raise KnowledgeRecordConflict("章节编码已存在") from error
        return self._map_chapter(record)

    async def get_chapter(self, chapter_id: UUID) -> ChapterView:
        async with self._session.begin():
            return self._map_chapter(await self._load_chapter(chapter_id))

    async def create_knowledge_point(self, command: CreateKnowledgePoint) -> KnowledgePointView:
        bloom_levels = canonical_bloom_levels(command.bloom_levels)
        record = KnowledgePointRecord(
            id=uuid4(),
            subject_id=command.subject_id,
            chapter_id=command.chapter_id,
            code=normalize_knowledge_code(command.code),
            name=validate_name(command.name),
            description=validate_description(command.description),
            reference_difficulty=Difficulty(command.reference_difficulty).value,
            bloom_levels=[level.value for level in bloom_levels],
            sort_order=validate_sort_order(command.sort_order),
            is_active=True,
        )
        try:
            async with self._session.begin():
                chapter = await self._session.get(ChapterRecord, command.chapter_id)
                if chapter is None:
                    raise KnowledgeRecordNotFound("章节不存在")
                if chapter.subject_id != command.subject_id:
                    raise KnowledgeRecordConflict("考点所属课程与章节不一致")
                subject = await self._session.get(SubjectRecord, command.subject_id)
                if subject is None:
                    raise KnowledgeRecordNotFound("课程不存在")
                if not subject.is_active or not chapter.is_active:
                    raise KnowledgeParentInactive()
                self._session.add(record)
                await self._session.flush()
                await self._audit(
                    command.actor_id,
                    "create",
                    "knowledge_point",
                    record.id,
                    None,
                    self._point_payload(record),
                )
        except IntegrityError as error:
            raise KnowledgeRecordConflict("考点编码已存在") from error
        return self._map_point(record)

    async def update_knowledge_point(self, command: UpdateKnowledgePoint) -> KnowledgePointView:
        bloom_levels = canonical_bloom_levels(command.bloom_levels)
        try:
            async with self._session.begin():
                record = await self._load_point(command.id)
                if command.is_active and not record.is_active:
                    chapter = await self._session.get(ChapterRecord, record.chapter_id)
                    subject = await self._session.get(SubjectRecord, record.subject_id)
                    assert chapter is not None and subject is not None
                    if not chapter.is_active or not subject.is_active:
                        raise KnowledgeParentInactive("上级课程或章节未启用，不能恢复考点")
                before = self._point_payload(record)
                record.code = normalize_knowledge_code(command.code)
                record.name = validate_name(command.name)
                record.description = validate_description(command.description)
                record.reference_difficulty = Difficulty(command.reference_difficulty).value
                record.bloom_levels = [level.value for level in bloom_levels]
                record.sort_order = validate_sort_order(command.sort_order)
                record.is_active = command.is_active
                record.updated_at = datetime.now(UTC)
                await self._session.flush()
                await self._audit(
                    command.actor_id,
                    "update",
                    "knowledge_point",
                    record.id,
                    before,
                    self._point_payload(record),
                )
        except IntegrityError as error:
            raise KnowledgeRecordConflict("考点编码已存在") from error
        return self._map_point(record)

    async def get_knowledge_point(self, point_id: UUID) -> KnowledgePointView:
        async with self._session.begin():
            return self._map_point(await self._load_point(point_id))

    async def get_tree(self, *, include_inactive: bool) -> KnowledgeTree:
        async with self._session.begin():
            return await self._read_tree(include_inactive=include_inactive)

    async def _read_tree(self, *, include_inactive: bool) -> KnowledgeTree:
        subject_query = select(SubjectRecord)
        if not include_inactive:
            subject_query = subject_query.where(SubjectRecord.is_active.is_(True))
        subjects = list(await self._session.scalars(subject_query))
        subject_ids = [record.id for record in subjects]
        if not subject_ids:
            return KnowledgeTree((), (), (), ())

        chapter_query = select(ChapterRecord).where(ChapterRecord.subject_id.in_(subject_ids))
        if not include_inactive:
            chapter_query = chapter_query.where(ChapterRecord.is_active.is_(True))
        chapters = list(await self._session.scalars(chapter_query))
        visible_chapter_ids = [record.id for record in chapters]

        point_query = select(KnowledgePointRecord).where(
            KnowledgePointRecord.subject_id.in_(subject_ids)
        )
        if not visible_chapter_ids:
            point_records: list[KnowledgePointRecord] = []
        else:
            if include_inactive:
                point_query = point_query.where(KnowledgePointRecord.subject_id.in_(subject_ids))
            else:
                point_query = point_query.where(
                    KnowledgePointRecord.chapter_id.in_(visible_chapter_ids),
                    KnowledgePointRecord.is_active.is_(True),
                )
            point_records = list(await self._session.scalars(point_query))

        visible_points = [self._map_point(record) for record in point_records]
        point_codes = {point.id: point.code for point in visible_points}
        relation_query = select(KnowledgeRelationRecord).where(
            KnowledgeRelationRecord.subject_id.in_(subject_ids)
        )
        relation_records = list(await self._session.scalars(relation_query))
        relations = tuple(
            RelationView(
                id=record.id,
                subject_id=record.subject_id,
                prerequisite_id=record.prerequisite_id,
                knowledge_point_id=record.knowledge_point_id,
                prerequisite_code=point_codes[record.prerequisite_id],
                knowledge_point_code=point_codes[record.knowledge_point_id],
                strength=Decimal(record.strength),
                created_by=record.created_by,
                created_at=record.created_at,
            )
            for record in relation_records
            if record.prerequisite_id in point_codes and record.knowledge_point_id in point_codes
        )
        return KnowledgeTree(
            subjects=tuple(ordered_subjects(self._map_subject(record) for record in subjects)),
            chapters=tuple(ordered_chapters(self._map_chapter(record) for record in chapters)),
            knowledge_points=tuple(ordered_knowledge_points(visible_points)),
            relations=relations,
        )

    async def list_audit(
        self, *, limit: int = 50, target_type: str | None = None
    ) -> tuple[AuditView, ...]:
        async with self._session.begin():
            return await self._read_audit(limit=limit, target_type=target_type)

    async def _read_audit(self, *, limit: int, target_type: str | None) -> tuple[AuditView, ...]:
        query = select(AuditLogRecord).order_by(AuditLogRecord.created_at.desc()).limit(limit)
        if target_type is not None:
            query = query.where(AuditLogRecord.target_type == target_type)
        records = list(await self._session.scalars(query))
        return tuple(
            AuditView(
                id=record.id,
                actor_id=record.actor_id,
                action=record.action,
                target_type=record.target_type,
                target_id=record.target_id,
                before=record.before,
                after=record.after,
                created_at=record.created_at,
            )
            for record in records
        )

    async def add_relation(self, command: AddRelation) -> RelationView:
        strength = validate_strength(command.strength)
        try:
            async with self._session.begin():
                await self._lock_graph(command.subject_id)
                prerequisite = await self._session.get(
                    KnowledgePointRecord, command.prerequisite_id
                )
                dependent = await self._session.get(
                    KnowledgePointRecord, command.knowledge_point_id
                )
                if prerequisite is None or dependent is None:
                    raise KnowledgeRecordNotFound("前置关系端点不存在")
                if (
                    prerequisite.subject_id != command.subject_id
                    or dependent.subject_id != command.subject_id
                ):
                    raise KnowledgeRelationConflict()
                if prerequisite.id == dependent.id:
                    raise KnowledgeCycleDetected((prerequisite.code, prerequisite.code))
                pairs = await self._graph_edges(command.subject_id)
                if (prerequisite.code, dependent.code) in pairs:
                    raise KnowledgeRelationConflict("该前置关系已存在")
                proposed = [
                    *pairs,
                    (prerequisite.code, dependent.code),
                ]
                cycle = find_cycle(proposed)
                if cycle is not None:
                    raise KnowledgeCycleDetected(tuple(cycle))

                record = KnowledgeRelationRecord(
                    id=uuid4(),
                    subject_id=command.subject_id,
                    prerequisite_id=prerequisite.id,
                    knowledge_point_id=dependent.id,
                    strength=strength,
                    created_by=command.actor_id,
                )
                self._session.add(record)
                await self._session.flush()
                await self._audit(
                    command.actor_id,
                    "create",
                    "relation",
                    record.id,
                    None,
                    self._relation_payload(record, prerequisite.code, dependent.code),
                )
                return self._map_relation(record, prerequisite.code, dependent.code)
        except IntegrityError as error:
            raise KnowledgeRelationConflict() from error

    async def update_relation(self, command: UpdateRelation) -> RelationView:
        strength = validate_strength(command.strength)
        try:
            async with self._session.begin():
                initial = await self._session.get(KnowledgeRelationRecord, command.id)
                if initial is None:
                    raise KnowledgeRecordNotFound("前置关系不存在")
                await self._lock_graph(initial.subject_id)
                record = await self._relation_for_update(command.id)
                prerequisite = await self._session.get(KnowledgePointRecord, record.prerequisite_id)
                dependent = await self._session.get(KnowledgePointRecord, record.knowledge_point_id)
                assert prerequisite is not None and dependent is not None
                before = self._relation_payload(record, prerequisite.code, dependent.code)
                record.strength = strength
                await self._session.flush()
                await self._audit(
                    command.actor_id,
                    "update",
                    "relation",
                    record.id,
                    before,
                    self._relation_payload(record, prerequisite.code, dependent.code),
                )
                return self._map_relation(record, prerequisite.code, dependent.code)
        except IntegrityError as error:
            raise KnowledgeRelationConflict() from error

    async def delete_relation(self, relation_id: UUID, actor_id: UUID) -> None:
        async with self._session.begin():
            initial = await self._session.get(KnowledgeRelationRecord, relation_id)
            if initial is None:
                raise KnowledgeRecordNotFound("前置关系不存在")
            await self._lock_graph(initial.subject_id)
            record = await self._relation_for_update(relation_id)
            prerequisite = await self._session.get(KnowledgePointRecord, record.prerequisite_id)
            dependent = await self._session.get(KnowledgePointRecord, record.knowledge_point_id)
            assert prerequisite is not None and dependent is not None
            before = self._relation_payload(record, prerequisite.code, dependent.code)
            await self._session.delete(record)
            await self._audit(
                actor_id,
                "delete",
                "relation",
                relation_id,
                before,
                None,
            )

    async def course_code_exists(self, code: str) -> bool:
        async with self._session.begin():
            value = await self._session.scalar(
                select(SubjectRecord.id).where(SubjectRecord.code == code)
            )
        return value is not None

    async def import_course(self, document: KnowledgeImportDocument, actor_id: UUID) -> SubjectView:
        try:
            async with self._session.begin():
                await self._lock_import(document.course_code)
                existing = await self._session.scalar(
                    select(SubjectRecord.id).where(SubjectRecord.code == document.course_code)
                )
                if existing is not None:
                    raise KnowledgeRecordConflict("课程编码已存在")

                subject_record = SubjectRecord(
                    id=uuid4(),
                    code=document.course_code,
                    name=document.course_name,
                    description=document.course_description,
                    sort_order=0,
                    is_active=True,
                )
                self._session.add(subject_record)
                await self._session.flush()
                point_records: dict[str, KnowledgePointRecord] = {}
                total_points = 0
                total_chapters = 0
                for chapter in document.chapters:
                    chapter_record = ChapterRecord(
                        id=uuid4(),
                        subject_id=subject_record.id,
                        code=chapter.code,
                        name=chapter.name,
                        description=chapter.description,
                        sort_order=chapter.sort_order,
                        is_active=True,
                    )
                    self._session.add(chapter_record)
                    await self._session.flush()
                    total_chapters += 1
                    for point in chapter.knowledge_points:
                        record = KnowledgePointRecord(
                            id=uuid4(),
                            subject_id=subject_record.id,
                            chapter_id=chapter_record.id,
                            code=point.code,
                            name=point.name,
                            description=point.description,
                            reference_difficulty=point.reference_difficulty.value,
                            bloom_levels=[level.value for level in point.bloom_levels],
                            sort_order=point.sort_order,
                            is_active=True,
                        )
                        self._session.add(record)
                        point_records[point.code] = record
                        total_points += 1
                await self._session.flush()

                for relation in document.relations:
                    self._session.add(
                        KnowledgeRelationRecord(
                            id=uuid4(),
                            subject_id=subject_record.id,
                            prerequisite_id=point_records[relation.prerequisite_code].id,
                            knowledge_point_id=point_records[relation.knowledge_point_code].id,
                            strength=relation.strength,
                            created_by=actor_id,
                        )
                    )
                await self._session.flush()
                await self._audit(
                    actor_id,
                    "knowledge_import",
                    "subject",
                    subject_record.id,
                    None,
                    {
                        "code": subject_record.code,
                        "name": subject_record.name,
                        "chapters": total_chapters,
                        "knowledge_points": total_points,
                        "relations": len(document.relations),
                    },
                )
        except IntegrityError as error:
            raise KnowledgeRecordConflict("导入课程与现有数据冲突") from error
        return self._map_subject(subject_record)

    async def _graph_edges(self, subject_id: UUID) -> list[tuple[str, str]]:
        points = list(
            await self._session.scalars(
                select(KnowledgePointRecord).where(KnowledgePointRecord.subject_id == subject_id)
            )
        )
        codes = {point.id: point.code for point in points}
        relations = list(
            await self._session.scalars(
                select(KnowledgeRelationRecord).where(
                    KnowledgeRelationRecord.subject_id == subject_id
                )
            )
        )
        pairs = [
            (
                codes[relation.prerequisite_id],
                codes[relation.knowledge_point_id],
            )
            for relation in relations
        ]
        return pairs

    async def _relation_for_update(self, relation_id: UUID) -> KnowledgeRelationRecord:
        record = await self._session.scalar(
            select(KnowledgeRelationRecord)
            .where(KnowledgeRelationRecord.id == relation_id)
            .with_for_update()
        )
        if record is None:
            raise KnowledgeRecordNotFound("前置关系不存在")
        return record

    async def _lock_graph(self, subject_id: UUID) -> None:
        key = int.from_bytes(
            hashlib.sha256(f"knowledge-graph:{subject_id}".encode()).digest()[:8],
            "big",
            signed=True,
        )
        await self._session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    async def _lock_import(self, course_code: str) -> None:
        key = int.from_bytes(
            hashlib.sha256(f"knowledge-import:{course_code}".encode()).digest()[:8],
            "big",
            signed=True,
        )
        await self._session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    async def _load_subject(self, subject_id: UUID) -> SubjectRecord:
        record = await self._session.get(SubjectRecord, subject_id)
        if record is None:
            raise KnowledgeRecordNotFound("课程不存在")
        return record

    async def _load_chapter(self, chapter_id: UUID) -> ChapterRecord:
        record = await self._session.get(ChapterRecord, chapter_id)
        if record is None:
            raise KnowledgeRecordNotFound("章节不存在")
        return record

    async def _load_point(self, point_id: UUID) -> KnowledgePointRecord:
        record = await self._session.get(KnowledgePointRecord, point_id)
        if record is None:
            raise KnowledgeRecordNotFound("考点不存在")
        return record

    async def _audit(
        self,
        actor_id: UUID,
        action: str,
        target_type: str,
        target_id: UUID,
        before: dict[str, object] | None,
        after: dict[str, object] | None,
    ) -> None:
        self._session.add(
            AuditLogRecord(
                id=uuid4(),
                actor_id=actor_id,
                action=action,
                target_type=target_type,
                target_id=target_id,
                before=before,
                after=after,
            )
        )

    @staticmethod
    def _subject_payload(record: SubjectRecord) -> dict[str, object]:
        return {
            "code": record.code,
            "name": record.name,
            "description": record.description,
            "sort_order": record.sort_order,
            "is_active": record.is_active,
        }

    @staticmethod
    def _chapter_payload(record: ChapterRecord) -> dict[str, object]:
        return {
            "subject_id": str(record.subject_id),
            "code": record.code,
            "name": record.name,
            "description": record.description,
            "sort_order": record.sort_order,
            "is_active": record.is_active,
        }

    @staticmethod
    def _point_payload(record: KnowledgePointRecord) -> dict[str, object]:
        return {
            "subject_id": str(record.subject_id),
            "chapter_id": str(record.chapter_id),
            "code": record.code,
            "name": record.name,
            "description": record.description,
            "reference_difficulty": record.reference_difficulty,
            "bloom_levels": list(record.bloom_levels),
            "sort_order": record.sort_order,
            "is_active": record.is_active,
        }

    @staticmethod
    def _relation_payload(
        record: KnowledgeRelationRecord,
        prerequisite_code: str,
        knowledge_point_code: str,
    ) -> dict[str, object]:
        return {
            "subject_id": str(record.subject_id),
            "prerequisite_id": str(record.prerequisite_id),
            "knowledge_point_id": str(record.knowledge_point_id),
            "prerequisite_code": prerequisite_code,
            "knowledge_point_code": knowledge_point_code,
            "strength": str(record.strength),
        }

    @staticmethod
    def _map_subject(record: SubjectRecord) -> SubjectView:
        return SubjectView(
            id=record.id,
            code=record.code,
            name=record.name,
            description=record.description,
            sort_order=record.sort_order,
            is_active=record.is_active,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    @staticmethod
    def _map_chapter(record: ChapterRecord) -> ChapterView:
        return ChapterView(
            id=record.id,
            subject_id=record.subject_id,
            code=record.code,
            name=record.name,
            description=record.description,
            sort_order=record.sort_order,
            is_active=record.is_active,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    @staticmethod
    def _map_point(record: KnowledgePointRecord) -> KnowledgePointView:
        return KnowledgePointView(
            id=record.id,
            subject_id=record.subject_id,
            chapter_id=record.chapter_id,
            code=record.code,
            name=record.name,
            description=record.description,
            reference_difficulty=Difficulty(record.reference_difficulty),
            bloom_levels=tuple(BloomLevel(level) for level in record.bloom_levels),
            sort_order=record.sort_order,
            is_active=record.is_active,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    @staticmethod
    def _map_relation(
        record: KnowledgeRelationRecord,
        prerequisite_code: str,
        knowledge_point_code: str,
    ) -> RelationView:
        return RelationView(
            id=record.id,
            subject_id=record.subject_id,
            prerequisite_id=record.prerequisite_id,
            knowledge_point_id=record.knowledge_point_id,
            prerequisite_code=prerequisite_code,
            knowledge_point_code=knowledge_point_code,
            strength=Decimal(record.strength),
            created_by=record.created_by,
            created_at=record.created_at,
        )
