"""练习条目快照的共享构造（自动组卷与预置练习册共用）。"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.paper import CandidateSource
from app.domain.questions import ChoiceOption, QuestionType

DEFAULT_DISCLAIMER = "AI 生成，仅供练习参考"
OBJECTIVE_QUESTION_TYPES: tuple[str, ...] = (
    QuestionType.SINGLE_CHOICE.value,
    QuestionType.MULTIPLE_CHOICE.value,
    QuestionType.JUDGE.value,
    QuestionType.FILL_BLANK.value,
    QuestionType.CODE_FILL.value,
)


@dataclass(frozen=True, slots=True)
class QuestionSnapshotMeta:
    question_id: UUID
    type: QuestionType
    stem: str
    options: tuple[ChoiceOption, ...]
    answer: dict[str, object]
    analysis: str
    error_cause_hint: str
    difficulty: Difficulty
    bloom_level: BloomLevel
    self_assessed_difficulty: Difficulty
    knowledge_point_codes: tuple[str, ...]
    primary_knowledge_point_id: UUID
    primary_knowledge_point_code: str
    primary_knowledge_point_name: str
    subject_code: str
    quality_score: float | None
    quality_detail: dict[str, object] | None
    source_model: str | None
    disclaimer: str
    source: CandidateSource


def build_item_snapshot(
    meta: QuestionSnapshotMeta,
    *,
    paper_source: str | None = None,
) -> dict[str, object]:
    snapshot: dict[str, object] = {
        "type": meta.type.value,
        "stem": meta.stem,
        "options": [
            option.model_dump(mode="json") for option in meta.options
        ],
        "answer": dict(meta.answer),
        "analysis": meta.analysis,
        "error_cause_hint": meta.error_cause_hint,
        "difficulty": meta.difficulty.value,
        "bloom_level": meta.bloom_level.value,
        "self_assessed_difficulty": meta.self_assessed_difficulty.value,
        "knowledge_point_codes": list(meta.knowledge_point_codes),
        "primary_knowledge_point_code": meta.primary_knowledge_point_code,
        "subject_code": meta.subject_code,
        "quality_score": meta.quality_score,
        "quality_detail": (
            None if meta.quality_detail is None else dict(meta.quality_detail)
        ),
        "source_model": meta.source_model,
        "disclaimer": meta.disclaimer,
    }
    if paper_source is not None:
        snapshot["paper_source"] = paper_source
    return snapshot
