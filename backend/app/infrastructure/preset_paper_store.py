"""预置练习册的 PostgreSQL 存储：书架、开练、有效性修复与管理端编排。"""

from __future__ import annotations

import hashlib
from collections import defaultdict, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Integer,
    and_,
    case,
    cast,
    delete,
    func,
    or_,
    select,
    text,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.application.export_ports import WorkbookSourceInvalid
from app.application.generation_ports import IdempotencyKeyConflict
from app.application.preset_paper_ports import (
    PresetAdminDetailView,
    PresetAdminFilters,
    PresetAdminItemView,
    PresetAdminPage,
    PresetAdminPointView,
    PresetAdminQuestionPage,
    PresetAdminQuestionView,
    PresetAdminSummaryView,
    PresetDetailItemView,
    PresetLatestAttemptView,
    PresetLatestScoreView,
    PresetPaperDetailView,
    PresetPaperWrite,
    PresetQuestionFilters,
    PresetScopePointView,
    PresetScopeView,
    PresetShelfFilters,
    PresetShelfItemView,
    PresetShelfPage,
    PresetStartView,
    PresetSubjectView,
    PresetValidationIssueView,
    PresetValidationReportView,
)
from app.application.workbook_ports import PaperRequest, PaperScopeInvalid, SubjectNotFound
from app.domain.export import (
    ExportSnapshot,
    ExportSnapshotInvalid,
    ExportSource,
    format_ratio_mix,
)
from app.domain.export import build_item_snapshot as build_export_item_snapshot
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.paper import (
    CandidateSource,
    PaperCandidate,
    PaperConstraints,
    PaperStrategy,
    build_paper,
)
from app.domain.preset import (
    AVAILABILITY_REASON_LABELS,
    OBJECTIVE_QUESTION_TYPES,
    PRESET_MAX_ITEMS,
    PRESET_TITLE_MAX,
    SCOPE_REASON_LABELS,
    PresetItemAddWay,
    PresetKind,
    PresetPaperConfig,
    PresetPaperInUse,
    PresetPaperInvalid,
    PresetPaperItemInvalid,
    PresetPaperNotFound,
    PresetPaperScopeInvalid,
    PresetPaperSource,
    PresetPaperStateInvalid,
    PresetPaperUnavailable,
    PresetPaperVersionConflict,
    PresetQuestionState,
    PresetScopeChapter,
    PresetScopePoint,
    PresetScopeState,
    PresetStatus,
    PresetValidationItem,
    PresetValidationReport,
    ReplacementAnchor,
    ReplacementCandidate,
    ReplacementTarget,
    ScopeInvalidReason,
    append_mode,
    availability_reason,
    choose_replacement,
    default_est_minutes,
    dominant_difficulty,
    resolve_target_count,
    validate_difficulty_ratio,
    validate_est_minutes,
    validate_kind_fields,
    validate_preset_paper,
    validate_sort_no,
)
from app.domain.questions import ChoiceOption, QuestionType
from app.infrastructure.exercise_snapshot import (
    DEFAULT_DISCLAIMER,
    QuestionSnapshotMeta,
    build_item_snapshot,
)
from app.infrastructure.generation_models import IdempotencyRecord
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.preset_models import (
    PresetPaperAttemptRecord,
    PresetPaperItemRecord,
    PresetPaperRecord,
)
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.workbook_store import load_paper_data

PRESET_START_OPERATION = "preset_paper.start"
IDEMPOTENCY_TTL = timedelta(hours=24)
_DIFFICULTY_ORDER: tuple[Difficulty, ...] = (
    Difficulty.BASIC,
    Difficulty.INTERMEDIATE,
    Difficulty.ADVANCED,
)
_OBJECTIVE_TYPES = OBJECTIVE_QUESTION_TYPES


@dataclass(frozen=True, slots=True)
class _ScopeData:
    scope: PresetScopeState


@dataclass(frozen=True, slots=True)
class _QuestionDetail:
    record: QuestionRecord
    primary_kp: KnowledgePointRecord | None


@dataclass(frozen=True, slots=True)
class _RepairOutcome:
    scope_data: _ScopeData
    items: tuple[PresetPaperItemRecord, ...]
    replaced_count: int
    invalid_count: int
    scope_invalid: bool


@dataclass(frozen=True, slots=True)
class _ValidatedWrite:
    kind: PresetKind
    target_count: int
    difficulty_ratio: dict[Difficulty, int]
    est_minutes: int
    sort_no: int
    items: tuple[tuple[UUID, int], ...]


@dataclass(frozen=True, slots=True)
class _Progress:
    attempt_count: int
    completed: bool
    latest_attempt: PresetLatestAttemptView | None
    latest_score: PresetLatestScoreView | None
    active_exercise_id: UUID | None


def _ratio_from_record(raw: Mapping[str, object]) -> dict[Difficulty, int]:
    result: dict[Difficulty, int] = {}
    for difficulty in _DIFFICULTY_ORDER:
        value = raw.get(difficulty.value, 0)
        result[difficulty] = (
            int(value)
            if isinstance(value, int) and not isinstance(value, bool)
            else 0
        )
    return result


def _ratio_to_json(ratio: Mapping[Difficulty, int]) -> dict[str, int]:
    return {difficulty.value: int(ratio[difficulty]) for difficulty in _DIFFICULTY_ORDER}


def _embedding(value: Sequence[float] | None) -> tuple[float, ...] | None:
    if value is None:
        return None
    return tuple(float(item) for item in value)


def _quality(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _kp_ids_from_record(record: PresetPaperRecord) -> tuple[UUID, ...]:
    result: list[UUID] = []
    for raw in record.knowledge_point_ids:
        try:
            result.append(UUID(str(raw)))
        except ValueError:
            continue
    return tuple(result)


def _like_pattern(search: str) -> str:
    escaped = (
        search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    )
    return f"%{escaped}%"


def _subject_view(subject: SubjectRecord) -> PresetSubjectView:
    return PresetSubjectView(id=subject.id, code=subject.code, name=subject.name)


def _config_from_record(record: PresetPaperRecord) -> PresetPaperConfig:
    question_type = record.question_type
    return PresetPaperConfig(
        subject_id=record.subject_id,
        kind=PresetKind(record.kind),
        target_count=record.target_count,
        question_type=question_type,
        chapter_id=record.chapter_id,
        knowledge_point_ids=_kp_ids_from_record(record),
        difficulty_ratio=_ratio_from_record(record.difficulty_ratio),
    )


def _question_state(
    record: QuestionRecord,
    primary_kp_id: UUID | None,
) -> PresetQuestionState:
    return PresetQuestionState(
        question_id=record.id,
        subject_id=record.subject_id,
        type=record.type,
        difficulty=Difficulty(record.difficulty),
        bloom_level=BloomLevel(record.bloom_level),
        primary_kp_id=primary_kp_id,
        normalized_stem_hash=record.normalized_stem_hash,
        embedding=_embedding(record.embedding),
        version=record.version,
        is_deleted=record.is_deleted,
        status=record.status,
        visibility=record.visibility,
    )


def _validation_items(
    items: Sequence[PresetPaperItemRecord],
) -> tuple[PresetValidationItem, ...]:
    return tuple(
        PresetValidationItem(
            seq=item.seq,
            question_id=item.question_id,
            question_version=item.question_version,
        )
        for item in items
    )


def _invalid_scope(reason: ScopeInvalidReason) -> _ScopeData:
    return _ScopeData(
        scope=PresetScopeState(
            valid=False,
            reason=reason,
            chapter=None,
            knowledge_points=(),
        )
    )


def _report_view(report: PresetValidationReport) -> PresetValidationReportView:
    return PresetValidationReportView(
        passed=report.passed,
        issues=tuple(
            PresetValidationIssueView(
                code=issue.code,
                message=issue.message,
                question_ids=issue.question_ids,
                details=(
                    None if issue.details is None else dict(issue.details)
                ),
            )
            for issue in report.issues
        ),
        checks=dict(report.checks),
    )


def _option_tuple(record: QuestionRecord) -> tuple[ChoiceOption, ...]:
    return tuple(
        ChoiceOption.model_validate(option) for option in record.options
    )


def _copy_title(original: str, requested: str | None) -> str:
    if requested:
        return requested
    suffix = "（副本）"
    base = original
    if len(base) + len(suffix) > PRESET_TITLE_MAX:
        base = base[: PRESET_TITLE_MAX - len(suffix)]
    return f"{base}{suffix}"


def _start_from_snapshot(raw: object) -> PresetStartView:
    if not isinstance(raw, Mapping):
        raise ValueError("开练响应快照无效")
    try:
        return PresetStartView(
            exercise_id=UUID(str(raw["exercise_id"])),
            source=str(raw["source"]),
            mode=str(raw["mode"]),
            item_count=int(str(raw["item_count"])),
            append_requested=int(str(raw["append_requested"])),
            appended_count=int(str(raw["appended_count"])),
            replaced_count=int(str(raw["replaced_count"])),
            offline_mode=bool(raw["offline_mode"]),
        )
    except (KeyError, ValueError) as error:
        raise ValueError("开练响应快照无效") from error


def _start_to_snapshot(view: PresetStartView) -> dict[str, object]:
    return {
        "exercise_id": str(view.exercise_id),
        "source": view.source,
        "mode": view.mode,
        "item_count": view.item_count,
        "append_requested": view.append_requested,
        "appended_count": view.appended_count,
        "replaced_count": view.replaced_count,
        "offline_mode": view.offline_mode,
    }


class SqlAlchemyPresetPaperStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------------
    # 公共加载与范围解析
    # ------------------------------------------------------------------
    async def _load_scope(
        self,
        *,
        subject_id: UUID,
        kind: PresetKind,
        chapter_id: UUID | None,
        knowledge_point_ids: Sequence[UUID | str],
    ) -> _ScopeData:
        subject = await self._session.get(SubjectRecord, subject_id)
        if subject is None or not subject.is_active:
            return _invalid_scope(ScopeInvalidReason.SUBJECT_INACTIVE)
        rows = (
            await self._session.execute(
                select(KnowledgePointRecord, ChapterRecord)
                .join(
                    ChapterRecord,
                    ChapterRecord.id == KnowledgePointRecord.chapter_id,
                )
                .where(
                    KnowledgePointRecord.subject_id == subject.id,
                    KnowledgePointRecord.is_active.is_(True),
                    ChapterRecord.subject_id == subject.id,
                    ChapterRecord.is_active.is_(True),
                )
                .order_by(
                    ChapterRecord.sort_order,
                    ChapterRecord.code,
                    ChapterRecord.id,
                    KnowledgePointRecord.sort_order,
                    KnowledgePointRecord.code,
                    KnowledgePointRecord.id,
                )
            )
        ).all()
        ordered_points = tuple(
            PresetScopePoint(
                id=point.id,
                code=point.code,
                name=point.name,
                chapter_id=chapter.id,
                chapter_code=chapter.code,
                chapter_name=chapter.name,
                chapter_order=chapter.sort_order,
                kp_order=point.sort_order,
            )
            for point, chapter in rows
        )
        if kind is PresetKind.KP_DRILL:
            parsed: list[UUID] = []
            for raw in knowledge_point_ids:
                try:
                    parsed.append(raw if isinstance(raw, UUID) else UUID(str(raw)))
                except ValueError:
                    return _invalid_scope(ScopeInvalidReason.POINT_INACTIVE)
            if len(parsed) != 1:
                return _invalid_scope(ScopeInvalidReason.POINT_INACTIVE)
            target = parsed[0]
            point = await self._session.get(KnowledgePointRecord, target)
            if (
                point is None
                or point.subject_id != subject.id
                or not point.is_active
            ):
                return _invalid_scope(ScopeInvalidReason.POINT_INACTIVE)
            chapter = await self._session.get(ChapterRecord, point.chapter_id)
            if (
                chapter is None
                or chapter.subject_id != subject.id
                or not chapter.is_active
            ):
                return _invalid_scope(ScopeInvalidReason.CHAPTER_INACTIVE)
            match = next(
                (value for value in ordered_points if value.id == target), None
            )
            if match is None:
                return _invalid_scope(ScopeInvalidReason.POINT_INACTIVE)
            return _ScopeData(
                scope=PresetScopeState(
                    valid=True,
                    reason=None,
                    chapter=None,
                    knowledge_points=(match,),
                )
            )
        if kind is PresetKind.CHAPTER:
            if chapter_id is None:
                return _invalid_scope(ScopeInvalidReason.CHAPTER_INACTIVE)
            chapter = await self._session.get(ChapterRecord, chapter_id)
            if (
                chapter is None
                or chapter.subject_id != subject.id
                or not chapter.is_active
            ):
                return _invalid_scope(ScopeInvalidReason.CHAPTER_INACTIVE)
            points = tuple(
                value for value in ordered_points if value.chapter_id == chapter.id
            )
            if not points:
                return _invalid_scope(ScopeInvalidReason.EMPTY_SCOPE)
            return _ScopeData(
                scope=PresetScopeState(
                    valid=True,
                    reason=None,
                    chapter=PresetScopeChapter(
                        id=chapter.id, code=chapter.code, name=chapter.name
                    ),
                    knowledge_points=points,
                )
            )
        if not ordered_points:
            return _invalid_scope(ScopeInvalidReason.EMPTY_SCOPE)
        return _ScopeData(
            scope=PresetScopeState(
                valid=True,
                reason=None,
                chapter=None,
                knowledge_points=ordered_points,
            )
        )

    async def _load_scope_for_record(self, record: PresetPaperRecord) -> _ScopeData:
        return await self._load_scope(
            subject_id=record.subject_id,
            kind=PresetKind(record.kind),
            chapter_id=record.chapter_id,
            knowledge_point_ids=record.knowledge_point_ids,
        )

    async def _load_question_details(
        self,
        question_ids: Sequence[UUID],
    ) -> dict[UUID, _QuestionDetail]:
        unique_ids = list(dict.fromkeys(question_ids))
        if not unique_ids:
            return {}
        records = {
            record.id: record
            for record in await self._session.scalars(
                select(QuestionRecord).where(QuestionRecord.id.in_(unique_ids))
            )
        }
        primary_rows = (
            await self._session.execute(
                select(
                    QuestionKnowledgePointRecord.question_id,
                    KnowledgePointRecord,
                )
                .join(
                    KnowledgePointRecord,
                    KnowledgePointRecord.id
                    == QuestionKnowledgePointRecord.knowledge_point_id,
                )
                .where(
                    QuestionKnowledgePointRecord.question_id.in_(unique_ids),
                    QuestionKnowledgePointRecord.is_primary.is_(True),
                )
            )
        ).all()
        primary = {question_id: point for question_id, point in primary_rows}
        return {
            question_id: _QuestionDetail(record, primary.get(question_id))
            for question_id, record in records.items()
        }

    async def _load_primary_kp_ids(
        self,
        question_ids: Sequence[UUID],
    ) -> dict[UUID, UUID]:
        unique_ids = list(dict.fromkeys(question_ids))
        if not unique_ids:
            return {}
        rows = (
            await self._session.execute(
                select(
                    QuestionKnowledgePointRecord.question_id,
                    QuestionKnowledgePointRecord.knowledge_point_id,
                ).where(
                    QuestionKnowledgePointRecord.question_id.in_(unique_ids),
                    QuestionKnowledgePointRecord.is_primary.is_(True),
                )
            )
        ).all()
        return {question_id: kp_id for question_id, kp_id in rows}

    async def _load_kp_codes(
        self,
        question_ids: Sequence[UUID],
        *,
        subject_id: UUID,
    ) -> dict[UUID, list[str]]:
        unique_ids = list(dict.fromkeys(question_ids))
        if not unique_ids:
            return {}
        rows = (
            await self._session.execute(
                select(
                    QuestionKnowledgePointRecord.question_id,
                    KnowledgePointRecord.code,
                )
                .join(
                    KnowledgePointRecord,
                    KnowledgePointRecord.id
                    == QuestionKnowledgePointRecord.knowledge_point_id,
                )
                .where(
                    QuestionKnowledgePointRecord.question_id.in_(unique_ids),
                    KnowledgePointRecord.subject_id == subject_id,
                )
                .order_by(
                    QuestionKnowledgePointRecord.question_id,
                    KnowledgePointRecord.sort_order,
                    KnowledgePointRecord.code,
                    KnowledgePointRecord.id,
                )
            )
        ).all()
        codes: dict[UUID, list[str]] = defaultdict(list)
        for question_id, code in rows:
            codes[question_id].append(str(code))
        return dict(codes)

    async def _lock_paper(self, paper_id: UUID) -> PresetPaperRecord:
        paper = await self._session.scalar(
            select(PresetPaperRecord)
            .where(PresetPaperRecord.id == paper_id)
            .with_for_update()
        )
        if paper is None:
            raise PresetPaperNotFound()
        return paper

    async def _load_paper_items(
        self, paper_id: UUID
    ) -> list[PresetPaperItemRecord]:
        return list(
            await self._session.scalars(
                select(PresetPaperItemRecord)
                .where(PresetPaperItemRecord.paper_id == paper_id)
                .order_by(PresetPaperItemRecord.seq)
            )
        )

    async def _load_states(
        self, question_ids: Sequence[UUID]
    ) -> dict[UUID, PresetQuestionState]:
        unique_ids = list(dict.fromkeys(question_ids))
        records = {
            record.id: record
            for record in await self._session.scalars(
                select(QuestionRecord).where(QuestionRecord.id.in_(unique_ids))
            )
        }
        primary_ids = await self._load_primary_kp_ids(unique_ids)
        return {
            question_id: _question_state(record, primary_ids.get(question_id))
            for question_id, record in records.items()
        }

    async def _current_report(
        self,
        paper: PresetPaperRecord,
        outcome: _RepairOutcome,
    ) -> PresetValidationReport:
        config = _config_from_record(paper)
        states = await self._load_states(
            [item.question_id for item in outcome.items]
        )
        return validate_preset_paper(
            config,
            outcome.scope_data.scope,
            _validation_items(outcome.items),
            states,
        )

    # ------------------------------------------------------------------
    # 有效性修复
    # ------------------------------------------------------------------
    async def _load_replacement_pool(
        self,
        paper: PresetPaperRecord,
        target_kp_ids: set[UUID],
    ) -> list[ReplacementCandidate]:
        conditions = [
            QuestionRecord.subject_id == paper.subject_id,
            QuestionRecord.is_deleted.is_(False),
            QuestionRecord.status == "active",
            QuestionRecord.visibility == "public",
            QuestionRecord.type.in_(_OBJECTIVE_TYPES),
            QuestionKnowledgePointRecord.knowledge_point_id.in_(target_kp_ids),
        ]
        if paper.kind == PresetKind.TYPE_DRILL.value:
            conditions.append(QuestionRecord.type == paper.question_type)
        rows = (
            await self._session.execute(
                select(
                    QuestionRecord,
                    QuestionKnowledgePointRecord.knowledge_point_id,
                )
                .join(
                    QuestionKnowledgePointRecord,
                    and_(
                        QuestionKnowledgePointRecord.question_id
                        == QuestionRecord.id,
                        QuestionKnowledgePointRecord.is_primary.is_(True),
                    ),
                )
                .join(
                    KnowledgePointRecord,
                    and_(
                        KnowledgePointRecord.id
                        == QuestionKnowledgePointRecord.knowledge_point_id,
                        KnowledgePointRecord.subject_id
                        == QuestionRecord.subject_id,
                        KnowledgePointRecord.is_active.is_(True),
                    ),
                )
                .join(
                    ChapterRecord,
                    and_(
                        ChapterRecord.id == KnowledgePointRecord.chapter_id,
                        ChapterRecord.subject_id == QuestionRecord.subject_id,
                        ChapterRecord.is_active.is_(True),
                    ),
                )
                .where(*conditions)
            )
        ).all()
        return [
            ReplacementCandidate(
                question_id=record.id,
                primary_kp_id=kp_id,
                difficulty=Difficulty(record.difficulty),
                normalized_stem_hash=record.normalized_stem_hash,
                embedding=_embedding(record.embedding),
                quality_score=_quality(record.quality_score),
                created_at=record.created_at,
                version=record.version,
            )
            for record, kp_id in rows
        ]

    async def _repair_locked(
        self,
        paper: PresetPaperRecord,
        now: datetime,
    ) -> _RepairOutcome:
        items = await self._load_paper_items(paper.id)
        scope_data = await self._load_scope_for_record(paper)
        config = _config_from_record(paper)
        question_ids = [item.question_id for item in items]
        states = await self._load_states(question_ids)
        reasons = {
            item.id: availability_reason(
                config,
                states.get(item.question_id),
                item.question_version,
            )
            for item in items
        }
        scope_invalid = not scope_data.scope.valid
        replaced_count = 0
        invalid_count = 0
        replacements: list[dict[str, object]] = []
        items_before = [
            {
                "seq": item.seq,
                "question_id": str(item.question_id),
                "question_version": item.question_version,
                "add_way": item.add_way,
            }
            for item in items
        ]
        old_status = paper.status
        old_version = paper.version

        if scope_invalid:
            invalid_count = sum(
                1 for item in items if reasons[item.id] is not None
            )
        else:
            invalid_items = [
                item for item in items if reasons[item.id] is not None
            ]
            if invalid_items:
                anchors: list[ReplacementAnchor] = []
                for item in items:
                    if reasons[item.id] is not None:
                        continue
                    state = states.get(item.question_id)
                    if state is not None:
                        anchors.append(
                            ReplacementAnchor(
                                question_id=item.question_id,
                                normalized_stem_hash=state.normalized_stem_hash,
                                embedding=state.embedding,
                            )
                        )
                used_ids = set(question_ids)
                target_kp_ids: set[UUID] = set()
                for item in invalid_items:
                    state = states.get(item.question_id)
                    if state is not None and state.primary_kp_id is not None:
                        target_kp_ids.add(state.primary_kp_id)
                pool: list[ReplacementCandidate] = []
                if target_kp_ids:
                    pool = await self._load_replacement_pool(paper, target_kp_ids)
                for item in items:
                    if reasons[item.id] is None:
                        continue
                    state = states.get(item.question_id)
                    chosen: ReplacementCandidate | None = None
                    if state is not None and state.primary_kp_id is not None:
                        chosen = choose_replacement(
                            pool,
                            target=ReplacementTarget(
                                primary_kp_id=state.primary_kp_id,
                                difficulty=state.difficulty,
                            ),
                            used_ids=used_ids,
                            anchors=anchors,
                        )
                    if chosen is None:
                        invalid_count += 1
                        continue
                    old_question_id = item.question_id
                    item.question_id = chosen.question_id
                    item.question_version = chosen.version
                    item.add_way = PresetItemAddWay.REPLACED.value
                    used_ids.add(chosen.question_id)
                    anchors.append(
                        ReplacementAnchor(
                            question_id=chosen.question_id,
                            normalized_stem_hash=chosen.normalized_stem_hash,
                            embedding=chosen.embedding,
                        )
                    )
                    replaced_count += 1
                    replacements.append(
                        {
                            "seq": item.seq,
                            "old_question_id": str(old_question_id),
                            "new_question_id": str(chosen.question_id),
                        }
                    )

        status_changed = False
        if (
            scope_invalid or invalid_count > 0
        ) and paper.status == "published":
            paper.status = "maintenance"
            status_changed = True
        if replaced_count > 0 or status_changed:
            paper.version += 1
        paper.last_validated_at = now
        if replaced_count > 0 or status_changed:
            paper.updated_at = now
            self._session.add(
                AuditLogRecord(
                    id=uuid4(),
                    actor_id=None,
                    action="auto_replace",
                    target_type="preset_paper",
                    target_id=paper.id,
                    before={
                        "items": items_before,
                        "status": old_status,
                        "version": old_version,
                    },
                    after={
                        "replacements": replacements,
                        "invalid_count": invalid_count,
                        "status": paper.status,
                        "version": paper.version,
                    },
                    created_at=now,
                )
            )
        return _RepairOutcome(
            scope_data=scope_data,
            items=tuple(items),
            replaced_count=replaced_count,
            invalid_count=invalid_count,
            scope_invalid=scope_invalid,
        )

    async def freeze_export_snapshot(
        self,
        paper_id: UUID,
        now: datetime,
    ) -> tuple[ExportSnapshot, UUID] | None:
        """提交修复后冻结导出快照；范围失效或已转待维护时返回 None。"""
        frozen: tuple[ExportSnapshot, UUID] | None = None
        invalid_content = False
        async with self._session.begin():
            paper = await self._lock_paper(paper_id)
            if paper.status != "published":
                raise PresetPaperNotFound()
            outcome = await self._repair_locked(paper, now)
            if not outcome.scope_data.scope.valid or paper.status != "published":
                return None
            subject = await self._session.get(SubjectRecord, paper.subject_id)
            if subject is None:
                return None
            ordered_items = sorted(outcome.items, key=lambda item: item.seq)
            question_ids = [item.question_id for item in ordered_items]
            details = await self._load_question_details(question_ids)
            codes_map = await self._load_kp_codes(
                question_ids, subject_id=paper.subject_id
            )
            snapshot_items = []
            for item in ordered_items:
                detail = details.get(item.question_id)
                if detail is None or detail.primary_kp is None:
                    return None
                record = detail.record
                try:
                    snapshot_items.append(
                        build_export_item_snapshot(
                            seq=item.seq,
                            question_id=record.id,
                            paper_source=None,
                            question_type=record.type,
                            stem=record.stem,
                            options=record.options,
                            answer=record.answer,
                            analysis=record.analysis,
                            difficulty=record.difficulty,
                            bloom_level=record.bloom_level,
                            knowledge_point_codes=codes_map.get(record.id, []),
                            primary_knowledge_point_code=detail.primary_kp.code,
                        )
                    )
                except ExportSnapshotInvalid:
                    invalid_content = True
                    break
            if not invalid_content:
                if not snapshot_items:
                    return None
                frozen = (
                    ExportSnapshot(
                        title=paper.title,
                        subject_name=subject.name,
                        source=ExportSource.PRESET_PAPER.value,
                        source_id=paper.id,
                        replaced_count=outcome.replaced_count,
                        difficulty_mix=format_ratio_mix(
                            _ratio_from_record(paper.difficulty_ratio)
                        ),
                        items=tuple(snapshot_items),
                    ),
                    paper.subject_id,
                )
        if invalid_content:
            raise WorkbookSourceInvalid("当前预置卷内容不支持导出")
        return frozen

    # ------------------------------------------------------------------
    # 学生书架与详情
    # ------------------------------------------------------------------
    async def _load_progress(
        self,
        user_id: UUID,
        paper_ids: Sequence[UUID],
    ) -> dict[UUID, _Progress]:
        if not paper_ids:
            return {}
        rows = (
            await self._session.execute(
                select(PresetPaperAttemptRecord, ExerciseRecord.status)
                .join(
                    ExerciseRecord,
                    ExerciseRecord.id == PresetPaperAttemptRecord.exercise_id,
                )
                .where(
                    PresetPaperAttemptRecord.user_id == user_id,
                    PresetPaperAttemptRecord.paper_id.in_(paper_ids),
                )
            )
        ).all()
        grouped: dict[UUID, list[tuple[PresetPaperAttemptRecord, str]]] = defaultdict(
            list
        )
        for record, status in rows:
            grouped[record.paper_id].append((record, status))
        return {
            paper_id: _build_progress(entries)
            for paper_id, entries in grouped.items()
        }

    async def list_shelf(
        self,
        *,
        user_id: UUID,
        filters: PresetShelfFilters,
        page: int,
        size: int,
        now: datetime,
    ) -> PresetShelfPage:
        conditions: list[ColumnElement[bool]] = [
            PresetPaperRecord.status == "published",
            SubjectRecord.is_active.is_(True),
        ]
        if filters.subject_id is not None:
            conditions.append(PresetPaperRecord.subject_id == filters.subject_id)
        if filters.kind is not None:
            conditions.append(PresetPaperRecord.kind == filters.kind.value)
        if filters.difficulty is not None:
            conditions.append(
                _dominant_difficulty_expression() == filters.difficulty.value
            )
        search = (filters.search or "").strip()
        if search:
            pattern = _like_pattern(search)
            conditions.append(
                or_(
                    PresetPaperRecord.title.ilike(pattern, escape="\\"),
                    PresetPaperRecord.intro.ilike(pattern, escape="\\"),
                )
            )
        total = int(
            await self._session.scalar(
                select(func.count())
                .select_from(PresetPaperRecord)
                .join(
                    SubjectRecord,
                    SubjectRecord.id == PresetPaperRecord.subject_id,
                )
                .where(*conditions)
            )
            or 0
        )
        rows = (
            await self._session.execute(
                select(PresetPaperRecord, SubjectRecord)
                .join(
                    SubjectRecord,
                    SubjectRecord.id == PresetPaperRecord.subject_id,
                )
                .where(*conditions)
                .order_by(
                    SubjectRecord.sort_order,
                    SubjectRecord.code,
                    SubjectRecord.id,
                    PresetPaperRecord.sort_no,
                    PresetPaperRecord.created_at.desc(),
                    PresetPaperRecord.id,
                )
                .offset((page - 1) * size)
                .limit(size)
            )
        ).all()
        paper_ids = [paper.id for paper, _subject in rows]
        progress = await self._load_progress(user_id, paper_ids)
        items = tuple(
            _shelf_item_view(
                paper,
                _subject_view(subject),
                progress.get(paper.id, _EMPTY_PROGRESS),
            )
            for paper, subject in rows
        )
        return PresetShelfPage(items=items, total=total, page=page, size=size)

    async def get_detail(
        self,
        *,
        user_id: UUID,
        paper_id: UUID,
        now: datetime,
    ) -> PresetPaperDetailView:
        unavailable = False
        view: PresetPaperDetailView | None = None
        async with self._session.begin():
            paper = await self._session.scalar(
                select(PresetPaperRecord)
                .where(PresetPaperRecord.id == paper_id)
                .with_for_update()
            )
            if paper is None or paper.status != "published":
                raise PresetPaperNotFound()
            outcome = await self._repair_locked(paper, now)
            if not outcome.scope_data.scope.valid or paper.status != "published":
                unavailable = True
            else:
                view = await self._detail_view_locked(
                    user_id=user_id,
                    paper=paper,
                    outcome=outcome,
                )
        if unavailable or view is None:
            raise PresetPaperUnavailable()
        return view

    async def _detail_view_locked(
        self,
        *,
        user_id: UUID,
        paper: PresetPaperRecord,
        outcome: _RepairOutcome,
    ) -> PresetPaperDetailView:
        subject = await self._session.get(SubjectRecord, paper.subject_id)
        if subject is None:
            raise PresetPaperNotFound()
        details = await self._load_question_details(
            [item.question_id for item in outcome.items]
        )
        detail_items: list[PresetDetailItemView] = []
        for item in outcome.items:
            detail = details.get(item.question_id)
            if detail is None:
                continue
            record = detail.record
            primary = detail.primary_kp
            detail_items.append(
                PresetDetailItemView(
                    seq=item.seq,
                    question_id=record.id,
                    type=QuestionType(record.type),
                    stem=record.stem,
                    options=_option_tuple(record),
                    difficulty=Difficulty(record.difficulty),
                    bloom_level=BloomLevel(record.bloom_level),
                    knowledge_point_code=primary.code if primary else "",
                    knowledge_point_name=primary.name if primary else "",
                )
            )
        progress = (
            await self._load_progress(user_id, [paper.id])
        ).get(paper.id, _EMPTY_PROGRESS)
        base = _shelf_item_view(paper, _subject_view(subject), progress)
        scope = outcome.scope_data.scope
        chapter_view = (
            None
            if scope.chapter is None
            else PresetScopePointView(
                id=scope.chapter.id,
                code=scope.chapter.code,
                name=scope.chapter.name,
            )
        )
        return PresetPaperDetailView(
            id=base.id,
            subject=base.subject,
            title=base.title,
            kind=base.kind,
            intro=base.intro,
            target_count=base.target_count,
            est_minutes=base.est_minutes,
            difficulty_ratio=base.difficulty_ratio,
            dominant_difficulty=base.dominant_difficulty,
            sort_no=base.sort_no,
            attempt_count=base.attempt_count,
            completed=base.completed,
            latest_attempt=base.latest_attempt,
            latest_score=base.latest_score,
            active_exercise_id=base.active_exercise_id,
            items=tuple(detail_items),
            scope=PresetScopeView(
                chapter=chapter_view,
                knowledge_points=tuple(
                    PresetScopePointView(
                        id=point.id, code=point.code, name=point.name
                    )
                    for point in scope.knowledge_points
                ),
            ),
            replaced_count=outcome.replaced_count,
            last_validated_at=paper.last_validated_at,
        )

    # ------------------------------------------------------------------
    # 开练
    # ------------------------------------------------------------------
    async def start(
        self,
        *,
        user_id: UUID,
        paper_id: UUID,
        append_weak_count: int,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> PresetStartView:
        unavailable = False
        view: PresetStartView | None = None
        async with self._session.begin():
            lock_key = int.from_bytes(
                hashlib.sha256(
                    f"{user_id}:{PRESET_START_OPERATION}:{idempotency_key}".encode()
                ).digest()[:8],
                "big",
                signed=True,
            )
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": lock_key},
            )
            existing_record = await self._session.scalar(
                select(IdempotencyRecord)
                .where(
                    IdempotencyRecord.user_id == user_id,
                    IdempotencyRecord.operation == PRESET_START_OPERATION,
                    IdempotencyRecord.idempotency_key == idempotency_key,
                )
                .with_for_update()
            )
            if existing_record is not None and existing_record.expires_at > now:
                if existing_record.request_hash != request_hash:
                    raise IdempotencyKeyConflict()
                return _start_from_snapshot(existing_record.response_snapshot)

            paper = await self._session.scalar(
                select(PresetPaperRecord)
                .where(PresetPaperRecord.id == paper_id)
                .with_for_update()
            )
            if paper is None or paper.status != "published":
                raise PresetPaperNotFound()
            outcome = await self._repair_locked(paper, now)
            if not outcome.scope_data.scope.valid or paper.status != "published":
                unavailable = True
            else:
                created = await self._create_exercise_locked(
                    user_id=user_id,
                    paper=paper,
                    outcome=outcome,
                    append_weak_count=append_weak_count,
                    now=now,
                )
                if created is None:
                    unavailable = True
                else:
                    view, response_snapshot = created
                    if existing_record is None:
                        self._session.add(
                            IdempotencyRecord(
                                id=uuid4(),
                                user_id=user_id,
                                operation=PRESET_START_OPERATION,
                                idempotency_key=idempotency_key,
                                request_hash=request_hash,
                                resource_type="exercise",
                                resource_id=view.exercise_id,
                                response_snapshot=response_snapshot,
                                created_at=now,
                                expires_at=now + IDEMPOTENCY_TTL,
                            )
                        )
                    else:
                        existing_record.request_hash = request_hash
                        existing_record.resource_type = "exercise"
                        existing_record.resource_id = view.exercise_id
                        existing_record.response_snapshot = response_snapshot
                        existing_record.created_at = now
                        existing_record.expires_at = now + IDEMPOTENCY_TTL
        if unavailable or view is None:
            raise PresetPaperUnavailable()
        return view

    async def _create_exercise_locked(
        self,
        *,
        user_id: UUID,
        paper: PresetPaperRecord,
        outcome: _RepairOutcome,
        append_weak_count: int,
        now: datetime,
    ) -> tuple[PresetStartView, dict[str, object]] | None:
        subject = await self._session.get(SubjectRecord, paper.subject_id)
        if subject is None:
            return None
        preset_ids = [item.question_id for item in outcome.items]
        details = await self._load_question_details(preset_ids)
        codes_map = await self._load_kp_codes(preset_ids, subject_id=paper.subject_id)
        built_items: list[tuple[UUID, dict[str, object], str]] = []
        existing_candidates: list[PaperCandidate] = []
        for item in outcome.items:
            detail = details.get(item.question_id)
            if detail is None or detail.primary_kp is None:
                return None
            record = detail.record
            primary = detail.primary_kp
            loaded_codes = codes_map.get(record.id, [])
            ordered_codes = (
                primary.code,
                *(code for code in loaded_codes if code != primary.code),
            )
            meta = _snapshot_meta_from_record(
                record,
                primary=primary,
                subject_code=subject.code,
                ordered_codes=ordered_codes,
            )
            built_items.append(
                (
                    record.id,
                    build_item_snapshot(
                        meta, paper_source=PresetPaperSource.PRESET.value
                    ),
                    PresetPaperSource.PRESET.value,
                )
            )
            existing_candidates.append(
                PaperCandidate(
                    question_id=record.id,
                    primary_kp_id=primary.id,
                    difficulty=Difficulty(record.difficulty),
                    bloom_level=BloomLevel(record.bloom_level),
                    normalized_stem_hash=record.normalized_stem_hash,
                    embedding=_embedding(record.embedding),
                    quality_score=_quality(record.quality_score),
                    created_at=record.created_at,
                    source=CandidateSource.SHARED,
                    recently_answered=False,
                )
            )

        appended_count = 0
        if append_weak_count > 0:
            appended = await self._select_appended_candidates(
                user_id=user_id,
                paper=paper,
                preset_ids=set(preset_ids),
                existing_candidates=existing_candidates,
                append_weak_count=append_weak_count,
                now=now,
            )
            for question_id, meta in appended:
                built_items.append(
                    (
                        question_id,
                        build_item_snapshot(
                            meta,
                            paper_source=PresetPaperSource.PERSONAL_WEAK.value,
                        ),
                        PresetPaperSource.PERSONAL_WEAK.value,
                    )
                )
            appended_count = len(appended)

        mode = append_mode(appended_count)
        item_count = len(built_items)
        preset_total = len(outcome.items)
        source_counts = {
            "preset": preset_total,
            "personal_weak": appended_count,
        }
        item_sources = [
            {
                "seq": seq,
                "question_id": str(question_id),
                "source": source,
            }
            for seq, (question_id, _snapshot, source) in enumerate(
                built_items, start=1
            )
        ]
        exercise_id = uuid4()
        params_snapshot: dict[str, object] = {
            "source": "preset_paper",
            "paper_id": str(paper.id),
            "paper_title": paper.title,
            "paper_kind": paper.kind,
            "paper_version": paper.version,
            "mode": mode,
            "append_requested": append_weak_count,
            "appended_count": appended_count,
            "replaced_count": outcome.replaced_count,
            "item_sources": item_sources,
            "source_counts": source_counts,
            "generated_at": now.isoformat(),
        }
        self._session.add(
            ExerciseRecord(
                id=exercise_id,
                user_id=user_id,
                subject_id=paper.subject_id,
                source="preset_paper",
                params_snapshot=params_snapshot,
                status="ongoing",
                total_count=item_count,
                kp_scope_hash=None,
                correct_count=None,
                started_at=now,
                submitted_at=None,
                offline_mode=True,
                created_at=now,
                updated_at=now,
            )
        )
        await self._session.flush()
        item_records: list[ExerciseItemRecord] = []
        for seq, (question_id, snapshot, _source) in enumerate(
            built_items, start=1
        ):
            item_records.append(
                ExerciseItemRecord(
                    id=uuid4(),
                    exercise_id=exercise_id,
                    question_id=question_id,
                    snapshot=snapshot,
                    seq=seq,
                    answer=None,
                    is_correct=None,
                    error_cause=None,
                    duration_ms=None,
                )
            )
        self._session.add_all(item_records)
        self._session.add(
            PresetPaperAttemptRecord(
                id=uuid4(),
                paper_id=paper.id,
                user_id=user_id,
                exercise_id=exercise_id,
                paper_version=paper.version,
                mode=mode,
                append_requested=append_weak_count,
                appended_count=appended_count,
                replaced_count=outcome.replaced_count,
                item_count=item_count,
                source_counts=source_counts,
                correct_count=None,
                correct_rate=None,
                duration_ms=None,
                finished_at=None,
                created_at=now,
            )
        )
        view = PresetStartView(
            exercise_id=exercise_id,
            source="preset_paper",
            mode=mode,
            item_count=item_count,
            append_requested=append_weak_count,
            appended_count=appended_count,
            replaced_count=outcome.replaced_count,
            offline_mode=True,
        )
        return view, _start_to_snapshot(view)

    async def _select_appended_candidates(
        self,
        *,
        user_id: UUID,
        paper: PresetPaperRecord,
        preset_ids: set[UUID],
        existing_candidates: Sequence[PaperCandidate],
        append_weak_count: int,
        now: datetime,
    ) -> list[tuple[UUID, QuestionSnapshotMeta]]:
        kind = PresetKind(paper.kind)
        command = PaperRequest(
            subject_id=paper.subject_id,
            strategy=PaperStrategy.MASTERY_DRIVEN,
            total_count=append_weak_count,
            chapter_ids=(
                (paper.chapter_id,)
                if kind is PresetKind.CHAPTER and paper.chapter_id
                else ()
            ),
            knowledge_point_ids=(
                _kp_ids_from_record(paper)[:1]
                if kind is PresetKind.KP_DRILL
                else ()
            ),
        )
        try:
            data = await load_paper_data(
                self._session,
                user_id=user_id,
                command=command,
                now=now,
            )
        except (SubjectNotFound, PaperScopeInvalid):
            return []
        candidates: list[PaperCandidate] = []
        for candidate in data.candidates:
            if candidate.question_id in preset_ids:
                continue
            meta = data.question_meta.get(candidate.question_id)
            if meta is None:
                continue
            if (
                kind is PresetKind.TYPE_DRILL
                and meta.type.value != paper.question_type
            ):
                continue
            candidates.append(candidate)
        plan = build_paper(
            points=data.points,
            candidates=candidates,
            constraints=PaperConstraints(
                total_count=append_weak_count,
                scope_kp_ids=data.scope_point_ids,
            ),
            strategy=PaperStrategy.MASTERY_DRIVEN,
            prerequisite_links={},
            relations=data.relations,
            existing_candidates=existing_candidates,
        )
        return [
            (item.question_id, data.question_meta[item.question_id])
            for item in plan.items
            if item.question_id in data.question_meta
        ]

    # ------------------------------------------------------------------
    # 管理端：列表、详情与写操作
    # ------------------------------------------------------------------
    async def list_admin(
        self,
        *,
        filters: PresetAdminFilters,
        page: int,
        size: int,
        now: datetime,
    ) -> PresetAdminPage:
        conditions: list[ColumnElement[bool]] = []
        if filters.subject_id is not None:
            conditions.append(PresetPaperRecord.subject_id == filters.subject_id)
        if filters.kind is not None:
            conditions.append(PresetPaperRecord.kind == filters.kind.value)
        if filters.status is not None:
            conditions.append(PresetPaperRecord.status == filters.status.value)
        search = (filters.search or "").strip()
        if search:
            pattern = _like_pattern(search)
            conditions.append(
                or_(
                    PresetPaperRecord.title.ilike(pattern, escape="\\"),
                    PresetPaperRecord.intro.ilike(pattern, escape="\\"),
                )
            )
        total = int(
            await self._session.scalar(
                select(func.count())
                .select_from(PresetPaperRecord)
                .where(*conditions)
            )
            or 0
        )
        rows = (
            await self._session.execute(
                select(PresetPaperRecord, SubjectRecord)
                .join(
                    SubjectRecord,
                    SubjectRecord.id == PresetPaperRecord.subject_id,
                )
                .where(*conditions)
                .order_by(
                    SubjectRecord.sort_order,
                    SubjectRecord.code,
                    SubjectRecord.id,
                    PresetPaperRecord.sort_no,
                    PresetPaperRecord.updated_at.desc(),
                    PresetPaperRecord.id,
                )
                .offset((page - 1) * size)
                .limit(size)
            )
        ).all()
        paper_ids = [paper.id for paper, _subject in rows]
        counts: dict[UUID, int] = {}
        if paper_ids:
            for paper_id, count in (
                await self._session.execute(
                    select(
                        PresetPaperItemRecord.paper_id,
                        func.count(),
                    )
                    .where(PresetPaperItemRecord.paper_id.in_(paper_ids))
                    .group_by(PresetPaperItemRecord.paper_id)
                )
            ).all():
                counts[paper_id] = int(count)
        items = tuple(
            PresetAdminSummaryView(
                id=paper.id,
                subject=_subject_view(subject),
                title=paper.title,
                kind=PresetKind(paper.kind),
                question_type=paper.question_type,
                target_count=paper.target_count,
                item_count=counts.get(paper.id, 0),
                difficulty_ratio=_ratio_to_json(
                    _ratio_from_record(paper.difficulty_ratio)
                ),
                status=PresetStatus(paper.status),
                version=paper.version,
                sort_no=paper.sort_no,
                est_minutes=paper.est_minutes,
                last_validated_at=paper.last_validated_at,
                updated_at=paper.updated_at,
            )
            for paper, subject in rows
        )
        return PresetAdminPage(items=items, total=total, page=page, size=size)

    async def get_admin(
        self,
        *,
        paper_id: UUID,
        now: datetime,
    ) -> PresetAdminDetailView:
        paper = await self._session.get(PresetPaperRecord, paper_id)
        if paper is None:
            raise PresetPaperNotFound()
        return await self._admin_detail_locked(paper)

    async def _admin_detail_locked(
        self,
        paper: PresetPaperRecord,
        *,
        replaced_count: int = 0,
    ) -> PresetAdminDetailView:
        subject = await self._session.get(SubjectRecord, paper.subject_id)
        if subject is None:
            raise PresetPaperNotFound()
        items = await self._load_paper_items(paper.id)
        scope_data = await self._load_scope_for_record(paper)
        config = _config_from_record(paper)
        question_ids = [item.question_id for item in items]
        details = await self._load_question_details(question_ids)
        states = await self._load_states(question_ids)
        report = validate_preset_paper(
            config,
            scope_data.scope,
            _validation_items(items),
            states,
        )
        admin_items: list[PresetAdminItemView] = []
        invalid_count = 0
        for item in items:
            detail = details.get(item.question_id)
            state = states.get(item.question_id)
            reason = availability_reason(
                config, state, item.question_version
            )
            if reason is not None:
                invalid_count += 1
            if detail is None:
                admin_items.append(
                    PresetAdminItemView(
                        seq=item.seq,
                        question_id=item.question_id,
                        question_version=item.question_version,
                        add_way=item.add_way,
                        type=None,
                        stem="",
                        options=(),
                        difficulty=None,
                        bloom_level=None,
                        primary_knowledge_point=None,
                        current_status=None,
                        current_visibility=None,
                        current_version=None,
                        unavailable_reason=(
                            AVAILABILITY_REASON_LABELS[reason]
                            if reason is not None
                            else None
                        ),
                    )
                )
                continue
            record = detail.record
            primary = detail.primary_kp
            admin_items.append(
                PresetAdminItemView(
                    seq=item.seq,
                    question_id=item.question_id,
                    question_version=item.question_version,
                    add_way=item.add_way,
                    type=record.type,
                    stem=record.stem,
                    options=_option_tuple(record),
                    difficulty=Difficulty(record.difficulty),
                    bloom_level=BloomLevel(record.bloom_level),
                    primary_knowledge_point=(
                        None
                        if primary is None
                        else PresetAdminPointView(
                            id=primary.id, code=primary.code, name=primary.name
                        )
                    ),
                    current_status=record.status,
                    current_visibility=record.visibility,
                    current_version=record.version,
                    unavailable_reason=(
                        AVAILABILITY_REASON_LABELS[reason]
                        if reason is not None
                        else None
                    ),
                )
            )
        chapter_view: PresetAdminPointView | None = None
        if paper.chapter_id is not None:
            chapter = await self._session.get(ChapterRecord, paper.chapter_id)
            if chapter is not None:
                chapter_view = PresetAdminPointView(
                    id=chapter.id, code=chapter.code, name=chapter.name
                )
        kp_views = tuple(
            PresetAdminPointView(id=point.id, code=point.code, name=point.name)
            for point in scope_data.scope.knowledge_points
        )
        ratio = _ratio_from_record(paper.difficulty_ratio)
        return PresetAdminDetailView(
            id=paper.id,
            subject=_subject_view(subject),
            title=paper.title,
            kind=PresetKind(paper.kind),
            question_type=paper.question_type,
            chapter=chapter_view,
            knowledge_point_ids=_kp_ids_from_record(paper),
            knowledge_points=kp_views,
            target_count=paper.target_count,
            difficulty_ratio=_ratio_to_json(ratio),
            dominant_difficulty=dominant_difficulty(ratio),
            est_minutes=paper.est_minutes,
            intro=paper.intro,
            sort_no=paper.sort_no,
            status=PresetStatus(paper.status),
            version=paper.version,
            last_validated_at=paper.last_validated_at,
            created_at=paper.created_at,
            updated_at=paper.updated_at,
            items=tuple(admin_items),
            validation=_report_view(report),
            validity={
                "replaced_count": replaced_count,
                "invalid_count": invalid_count,
            },
            replaced_count=replaced_count,
            invalid_count=invalid_count,
        )

    async def _validate_write(
        self, payload: PresetPaperWrite
    ) -> _ValidatedWrite:
        validate_kind_fields(
            payload.kind,
            question_type=payload.question_type,
            chapter_id=payload.chapter_id,
            knowledge_point_ids=payload.knowledge_point_ids,
        )
        ratio = validate_difficulty_ratio(
            payload.kind, payload.difficulty_ratio
        )
        target_count = resolve_target_count(payload.kind, payload.target_count)
        est_minutes = (
            default_est_minutes(target_count)
            if payload.est_minutes is None
            else validate_est_minutes(payload.est_minutes)
        )
        sort_no = validate_sort_no(payload.sort_no)
        if len(payload.question_ids) > PRESET_MAX_ITEMS:
            raise PresetPaperItemInvalid(payload.question_ids[PRESET_MAX_ITEMS:])
        scope_data = await self._load_scope(
            subject_id=payload.subject_id,
            kind=payload.kind,
            chapter_id=payload.chapter_id,
            knowledge_point_ids=payload.knowledge_point_ids,
        )
        if not scope_data.scope.valid:
            reason = scope_data.scope.reason or ScopeInvalidReason.EMPTY_SCOPE
            raise PresetPaperScopeInvalid(
                f"预置卷范围不可用：{SCOPE_REASON_LABELS[reason]}。"
            )
        unique_ids = list(dict.fromkeys(payload.question_ids))
        records = {
            record.id: record
            for record in await self._session.scalars(
                select(QuestionRecord).where(QuestionRecord.id.in_(unique_ids))
            )
        } if unique_ids else {}
        invalid_ids = [
            question_id
            for question_id in payload.question_ids
            if (
                question_id not in records
                or records[question_id].is_deleted
                or records[question_id].subject_id != payload.subject_id
                or records[question_id].type not in _OBJECTIVE_TYPES
            )
        ]
        if invalid_ids:
            raise PresetPaperItemInvalid(invalid_ids)
        items = tuple(
            (question_id, records[question_id].version)
            for question_id in payload.question_ids
        )
        return _ValidatedWrite(
            kind=payload.kind,
            target_count=target_count,
            difficulty_ratio=ratio,
            est_minutes=est_minutes,
            sort_no=sort_no,
            items=items,
        )

    async def create(
        self,
        *,
        actor_id: UUID,
        payload: PresetPaperWrite,
        now: datetime,
    ) -> PresetAdminDetailView:
        async with self._session.begin():
            validated = await self._validate_write(payload)
            paper = PresetPaperRecord(
                id=uuid4(),
                subject_id=payload.subject_id,
                title=payload.title,
                kind=payload.kind.value,
                question_type=payload.question_type,
                chapter_id=payload.chapter_id,
                knowledge_point_ids=[
                    str(value) for value in payload.knowledge_point_ids
                ],
                target_count=validated.target_count,
                difficulty_ratio=_ratio_to_json(validated.difficulty_ratio),
                est_minutes=validated.est_minutes,
                intro=payload.intro,
                status="draft",
                version=1,
                sort_no=validated.sort_no,
                last_validated_at=None,
                created_at=now,
                updated_at=now,
            )
            self._session.add(paper)
            await self._session.flush()
            self._session.add_all(
                [
                    PresetPaperItemRecord(
                        id=uuid4(),
                        paper_id=paper.id,
                        question_id=question_id,
                        question_version=version,
                        seq=seq,
                        add_way=PresetItemAddWay.MANUAL.value,
                        created_at=now,
                    )
                    for seq, (question_id, version) in enumerate(
                        validated.items, start=1
                    )
                ]
            )
            self._session.add(
                AuditLogRecord(
                    id=uuid4(),
                    actor_id=actor_id,
                    action="create",
                    target_type="preset_paper",
                    target_id=paper.id,
                    before=None,
                    after={
                        "title": paper.title,
                        "kind": paper.kind,
                        "status": paper.status,
                        "item_count": len(validated.items),
                    },
                    created_at=now,
                )
            )
            await self._session.flush()
            return await self._admin_detail_locked(paper)

    async def update(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        payload: PresetPaperWrite,
        expected_version: int,
        now: datetime,
    ) -> PresetAdminDetailView:
        async with self._session.begin():
            paper = await self._lock_paper(paper_id)
            if paper.status == "published":
                raise PresetPaperStateInvalid("已上架预置卷请先下架或复制改卷")
            if paper.version != expected_version:
                raise PresetPaperVersionConflict()
            validated = await self._validate_write(payload)
            existing_items = await self._load_paper_items(paper.id)
            preserved: dict[UUID, deque[tuple[int, str]]] = defaultdict(deque)
            for item in existing_items:
                preserved[item.question_id].append(
                    (item.question_version, item.add_way)
                )
            before = {
                "title": paper.title,
                "kind": paper.kind,
                "status": paper.status,
                "version": paper.version,
                "item_count": len(existing_items),
            }
            await self._session.execute(
                delete(PresetPaperItemRecord).where(
                    PresetPaperItemRecord.paper_id == paper.id
                )
            )
            new_items: list[PresetPaperItemRecord] = []
            for seq, (question_id, current_version) in enumerate(
                validated.items, start=1
            ):
                queue = preserved.get(question_id)
                if queue:
                    question_version, add_way = queue.popleft()
                else:
                    question_version = current_version
                    add_way = PresetItemAddWay.MANUAL.value
                new_items.append(
                    PresetPaperItemRecord(
                        id=uuid4(),
                        paper_id=paper.id,
                        question_id=question_id,
                        question_version=question_version,
                        seq=seq,
                        add_way=add_way,
                        created_at=now,
                    )
                )
            self._session.add_all(new_items)
            paper.title = payload.title
            paper.subject_id = payload.subject_id
            paper.kind = payload.kind.value
            paper.question_type = payload.question_type
            paper.chapter_id = payload.chapter_id
            paper.knowledge_point_ids = [
                str(value) for value in payload.knowledge_point_ids
            ]
            paper.target_count = validated.target_count
            paper.difficulty_ratio = _ratio_to_json(validated.difficulty_ratio)
            paper.est_minutes = validated.est_minutes
            paper.intro = payload.intro
            paper.sort_no = validated.sort_no
            paper.version += 1
            paper.last_validated_at = None
            paper.updated_at = now
            self._session.add(
                AuditLogRecord(
                    id=uuid4(),
                    actor_id=actor_id,
                    action="update",
                    target_type="preset_paper",
                    target_id=paper.id,
                    before=before,
                    after={
                        "title": paper.title,
                        "kind": paper.kind,
                        "status": paper.status,
                        "version": paper.version,
                        "item_count": len(new_items),
                    },
                    created_at=now,
                )
            )
            await self._session.flush()
            return await self._admin_detail_locked(paper)

    async def delete(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        now: datetime,
    ) -> None:
        async with self._session.begin():
            paper = await self._lock_paper(paper_id)
            if paper.status == "published":
                raise PresetPaperInUse()
            attempt_count = int(
                await self._session.scalar(
                    select(func.count())
                    .select_from(PresetPaperAttemptRecord)
                    .where(PresetPaperAttemptRecord.paper_id == paper.id)
                )
                or 0
            )
            if attempt_count > 0:
                raise PresetPaperInUse()
            before = {
                "title": paper.title,
                "kind": paper.kind,
                "status": paper.status,
                "version": paper.version,
            }
            await self._session.execute(
                delete(PresetPaperItemRecord).where(
                    PresetPaperItemRecord.paper_id == paper.id
                )
            )
            self._session.add(
                AuditLogRecord(
                    id=uuid4(),
                    actor_id=actor_id,
                    action="delete",
                    target_type="preset_paper",
                    target_id=paper.id,
                    before=before,
                    after=None,
                    created_at=now,
                )
            )
            await self._session.delete(paper)
            await self._session.flush()

    async def copy(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        title: str | None,
        now: datetime,
    ) -> PresetAdminDetailView:
        async with self._session.begin():
            source = await self._lock_paper(paper_id)
            scope_data = await self._load_scope_for_record(source)
            if not scope_data.scope.valid:
                reason = (
                    scope_data.scope.reason or ScopeInvalidReason.EMPTY_SCOPE
                )
                raise PresetPaperScopeInvalid(
                    f"预置卷范围不可用：{SCOPE_REASON_LABELS[reason]}。"
                )
            new_title = _copy_title(source.title, title)
            copied = PresetPaperRecord(
                id=uuid4(),
                subject_id=source.subject_id,
                title=new_title,
                kind=source.kind,
                question_type=source.question_type,
                chapter_id=source.chapter_id,
                knowledge_point_ids=list(source.knowledge_point_ids),
                target_count=source.target_count,
                difficulty_ratio=dict(source.difficulty_ratio),
                est_minutes=source.est_minutes,
                intro=source.intro,
                status="draft",
                version=1,
                sort_no=0,
                last_validated_at=None,
                created_at=now,
                updated_at=now,
            )
            self._session.add(copied)
            await self._session.flush()
            source_items = await self._load_paper_items(source.id)
            self._session.add_all(
                [
                    PresetPaperItemRecord(
                        id=uuid4(),
                        paper_id=copied.id,
                        question_id=item.question_id,
                        question_version=item.question_version,
                        seq=item.seq,
                        add_way=item.add_way,
                        created_at=now,
                    )
                    for item in source_items
                ]
            )
            self._session.add(
                AuditLogRecord(
                    id=uuid4(),
                    actor_id=actor_id,
                    action="copy",
                    target_type="preset_paper",
                    target_id=copied.id,
                    before={
                        "source_paper_id": str(source.id),
                        "title": source.title,
                    },
                    after={
                        "paper_id": str(copied.id),
                        "title": new_title,
                    },
                    created_at=now,
                )
            )
            await self._session.flush()
            return await self._admin_detail_locked(copied)

    async def publish(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        expected_version: int,
        now: datetime,
    ) -> PresetAdminDetailView:
        failure: PresetValidationReport | None = None
        view: PresetAdminDetailView | None = None
        async with self._session.begin():
            paper = await self._lock_paper(paper_id)
            if paper.status == "published":
                raise PresetPaperStateInvalid("预置卷已上架，无需重复上架")
            if paper.version != expected_version:
                raise PresetPaperVersionConflict()
            before_status = paper.status
            outcome = await self._repair_locked(paper, now)
            report = await self._current_report(paper, outcome)
            if not report.passed:
                failure = report
            else:
                paper.status = "published"
                paper.version += 1
                paper.updated_at = now
                self._session.add(
                    AuditLogRecord(
                        id=uuid4(),
                        actor_id=actor_id,
                        action="publish",
                        target_type="preset_paper",
                        target_id=paper.id,
                        before={"status": before_status, "version": expected_version},
                        after={
                            "status": paper.status,
                            "version": paper.version,
                            "invalid_count": outcome.invalid_count,
                        },
                        created_at=now,
                    )
                )
                await self._session.flush()
                view = await self._admin_detail_locked(
                    paper, replaced_count=outcome.replaced_count
                )
        if failure is not None:
            raise PresetPaperInvalid(failure.issues)
        assert view is not None
        return view

    async def offline(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        expected_version: int,
        now: datetime,
    ) -> PresetAdminDetailView:
        async with self._session.begin():
            paper = await self._lock_paper(paper_id)
            if paper.status != "published":
                raise PresetPaperStateInvalid("仅已上架预置卷可以下架")
            if paper.version != expected_version:
                raise PresetPaperVersionConflict()
            paper.status = "offline"
            paper.version += 1
            paper.updated_at = now
            self._session.add(
                AuditLogRecord(
                    id=uuid4(),
                    actor_id=actor_id,
                    action="offline",
                    target_type="preset_paper",
                    target_id=paper.id,
                    before={"status": "published", "version": expected_version},
                    after={"status": paper.status, "version": paper.version},
                    created_at=now,
                )
            )
            await self._session.flush()
            return await self._admin_detail_locked(paper)

    async def validate(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        now: datetime,
    ) -> PresetAdminDetailView:
        async with self._session.begin():
            paper = await self._lock_paper(paper_id)
            outcome = await self._repair_locked(paper, now)
            report = await self._current_report(paper, outcome)
            self._session.add(
                AuditLogRecord(
                    id=uuid4(),
                    actor_id=actor_id,
                    action="validate",
                    target_type="preset_paper",
                    target_id=paper.id,
                    before=None,
                    after={
                        "replaced_count": outcome.replaced_count,
                        "invalid_count": outcome.invalid_count,
                        "status": paper.status,
                        "version": paper.version,
                        "passed": report.passed,
                    },
                    created_at=now,
                )
            )
            await self._session.flush()
            return await self._admin_detail_locked(
                paper, replaced_count=outcome.replaced_count
            )

    # ------------------------------------------------------------------
    # 管理员候选题
    # ------------------------------------------------------------------
    async def list_questions(
        self,
        *,
        filters: PresetQuestionFilters,
        page: int,
        size: int,
    ) -> PresetAdminQuestionPage:
        conditions: list[ColumnElement[bool]] = [
            QuestionRecord.subject_id == filters.subject_id,
            QuestionRecord.is_deleted.is_(False),
            QuestionRecord.status == "active",
            QuestionRecord.visibility == "public",
            QuestionRecord.type.in_(_OBJECTIVE_TYPES),
        ]
        if filters.question_type:
            conditions.append(QuestionRecord.type == filters.question_type)
        if filters.difficulty is not None:
            conditions.append(
                QuestionRecord.difficulty == filters.difficulty.value
            )
        search = (filters.search or "").strip()
        if search:
            conditions.append(
                QuestionRecord.stem.ilike(
                    _like_pattern(search), escape="\\"
                )
            )
        if filters.knowledge_point_id is not None:
            conditions.append(
                QuestionRecord.id.in_(
                    select(QuestionKnowledgePointRecord.question_id).where(
                        QuestionKnowledgePointRecord.knowledge_point_id
                        == filters.knowledge_point_id
                    )
                )
            )
        base = (
            select(QuestionRecord)
            .join(
                SubjectRecord,
                and_(
                    SubjectRecord.id == QuestionRecord.subject_id,
                    SubjectRecord.is_active.is_(True),
                ),
            )
            .join(
                QuestionKnowledgePointRecord,
                and_(
                    QuestionKnowledgePointRecord.question_id == QuestionRecord.id,
                    QuestionKnowledgePointRecord.is_primary.is_(True),
                ),
            )
            .join(
                KnowledgePointRecord,
                and_(
                    KnowledgePointRecord.id
                    == QuestionKnowledgePointRecord.knowledge_point_id,
                    KnowledgePointRecord.subject_id == QuestionRecord.subject_id,
                    KnowledgePointRecord.is_active.is_(True),
                ),
            )
            .join(
                ChapterRecord,
                and_(
                    ChapterRecord.id == KnowledgePointRecord.chapter_id,
                    ChapterRecord.subject_id == QuestionRecord.subject_id,
                    ChapterRecord.is_active.is_(True),
                ),
            )
            .where(*conditions)
        )
        total = int(
            await self._session.scalar(
                select(func.count()).select_from(base.subquery())
            )
            or 0
        )
        rows = (
            await self._session.execute(
                select(QuestionRecord, KnowledgePointRecord)
                .join(
                    SubjectRecord,
                    and_(
                        SubjectRecord.id == QuestionRecord.subject_id,
                        SubjectRecord.is_active.is_(True),
                    ),
                )
                .join(
                    QuestionKnowledgePointRecord,
                    and_(
                        QuestionKnowledgePointRecord.question_id
                        == QuestionRecord.id,
                        QuestionKnowledgePointRecord.is_primary.is_(True),
                    ),
                )
                .join(
                    KnowledgePointRecord,
                    and_(
                        KnowledgePointRecord.id
                        == QuestionKnowledgePointRecord.knowledge_point_id,
                        KnowledgePointRecord.subject_id
                        == QuestionRecord.subject_id,
                        KnowledgePointRecord.is_active.is_(True),
                    ),
                )
                .join(
                    ChapterRecord,
                    and_(
                        ChapterRecord.id == KnowledgePointRecord.chapter_id,
                        ChapterRecord.subject_id == QuestionRecord.subject_id,
                        ChapterRecord.is_active.is_(True),
                    ),
                )
                .where(*conditions)
                .order_by(
                    QuestionRecord.quality_score.desc().nulls_last(),
                    QuestionRecord.created_at.desc(),
                    QuestionRecord.id,
                )
                .offset((page - 1) * size)
                .limit(size)
            )
        ).all()
        items = tuple(
            PresetAdminQuestionView(
                question_id=record.id,
                type=QuestionType(record.type),
                stem=record.stem,
                options=_option_tuple(record),
                answer=dict(record.answer),
                analysis=record.analysis,
                error_cause_hint=record.error_cause_hint,
                difficulty=Difficulty(record.difficulty),
                bloom_level=BloomLevel(record.bloom_level),
                primary_knowledge_point=PresetAdminPointView(
                    id=point.id, code=point.code, name=point.name
                ),
                version=record.version,
                quality_score=_quality(record.quality_score),
                created_at=record.created_at,
            )
            for record, point in rows
        )
        return PresetAdminQuestionPage(
            items=items, total=total, page=page, size=size
        )


_EMPTY_PROGRESS = _Progress(
    attempt_count=0,
    completed=False,
    latest_attempt=None,
    latest_score=None,
    active_exercise_id=None,
)


def _dominant_difficulty_expression() -> ColumnElement[str]:
    ratio = PresetPaperRecord.difficulty_ratio
    basic = cast(ratio["basic"].astext, Integer)
    intermediate = cast(ratio["intermediate"].astext, Integer)
    advanced = cast(ratio["advanced"].astext, Integer)
    return case(
        (and_(basic >= intermediate, basic >= advanced), "basic"),
        (intermediate >= advanced, "intermediate"),
        else_="advanced",
    )



def _build_progress(
    entries: Sequence[tuple[PresetPaperAttemptRecord, str]],
) -> _Progress:
    ordered = sorted(
        entries,
        key=lambda pair: (pair[0].created_at, str(pair[0].id)),
        reverse=True,
    )
    completed = any(status == "submitted" for _record, status in entries)
    latest_attempt: PresetLatestAttemptView | None = None
    if ordered:
        record, status = ordered[0]
        latest_attempt = PresetLatestAttemptView(
            exercise_id=record.exercise_id,
            mode=record.mode,
            exercise_status=status,
            correct_count=record.correct_count,
            correct_rate=(
                None if record.correct_rate is None else float(record.correct_rate)
            ),
            submitted_at=record.finished_at,
            created_at=record.created_at,
        )
    latest_score: PresetLatestScoreView | None = None
    finished = [
        pair for pair in entries if pair[0].finished_at is not None
    ]
    if finished:
        score_record, _status = sorted(
            finished,
            key=lambda pair: (
                pair[0].finished_at,
                pair[0].created_at,
                str(pair[0].id),
            ),
            reverse=True,
        )[0]
        submitted_at = score_record.finished_at
        assert submitted_at is not None
        latest_score = PresetLatestScoreView(
            correct_count=score_record.correct_count or 0,
            item_count=score_record.item_count,
            correct_rate=(
                0.0
                if score_record.correct_rate is None
                else float(score_record.correct_rate)
            ),
            submitted_at=submitted_at,
        )
    active_exercise_id = next(
        (
            record.exercise_id
            for record, status in ordered
            if status == "ongoing"
        ),
        None,
    )
    return _Progress(
        attempt_count=len(entries),
        completed=completed,
        latest_attempt=latest_attempt,
        latest_score=latest_score,
        active_exercise_id=active_exercise_id,
    )


def _shelf_item_view(
    paper: PresetPaperRecord,
    subject: PresetSubjectView,
    progress: _Progress,
) -> PresetShelfItemView:
    ratio = _ratio_from_record(paper.difficulty_ratio)
    return PresetShelfItemView(
        id=paper.id,
        subject=subject,
        title=paper.title,
        kind=PresetKind(paper.kind),
        intro=paper.intro,
        target_count=paper.target_count,
        est_minutes=paper.est_minutes,
        difficulty_ratio=_ratio_to_json(ratio),
        dominant_difficulty=dominant_difficulty(ratio),
        sort_no=paper.sort_no,
        attempt_count=progress.attempt_count,
        completed=progress.completed,
        latest_attempt=progress.latest_attempt,
        latest_score=progress.latest_score,
        active_exercise_id=progress.active_exercise_id,
    )


def _snapshot_meta_from_record(
    record: QuestionRecord,
    *,
    primary: KnowledgePointRecord,
    subject_code: str,
    ordered_codes: Sequence[str],
) -> QuestionSnapshotMeta:
    payload = record.payload if isinstance(record.payload, dict) else {}
    raw_disclaimer = payload.get("disclaimer")
    disclaimer = (
        raw_disclaimer
        if isinstance(raw_disclaimer, str) and raw_disclaimer.strip()
        else DEFAULT_DISCLAIMER
    )
    return QuestionSnapshotMeta(
        question_id=record.id,
        type=QuestionType(record.type),
        stem=record.stem,
        options=_option_tuple(record),
        answer=dict(record.answer),
        analysis=record.analysis,
        error_cause_hint=record.error_cause_hint,
        difficulty=Difficulty(record.difficulty),
        bloom_level=BloomLevel(record.bloom_level),
        self_assessed_difficulty=Difficulty(record.self_assessed_difficulty),
        knowledge_point_codes=tuple(ordered_codes),
        primary_knowledge_point_id=primary.id,
        primary_knowledge_point_code=primary.code,
        primary_knowledge_point_name=primary.name,
        subject_code=subject_code,
        quality_score=_quality(record.quality_score),
        quality_detail=(
            None
            if record.quality_detail is None
            else dict(record.quality_detail)
        ),
        source_model=record.source_model,
        disclaimer=disclaimer,
        source=CandidateSource.SHARED,
    )
