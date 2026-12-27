"""简答题与代码编写题的 AI 参考评分纯规则。"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_SCORE = 5
PASS_SCORE = 3
MAX_REASON_LENGTH = 500
MIN_REFERENCE_POINTS = 3
MAX_REFERENCE_POINTS = 5
AI_NOTICE = "AI 参考评分，非教师评分"


class InvalidReferenceGradeOutput(ValueError):
    """模型参考评分输出不符合约定结构。"""


@dataclass(frozen=True, slots=True)
class ReferencePointHit:
    text: str
    hit: bool
    similarity: float


@dataclass(frozen=True, slots=True)
class ReferenceGradeOutcome:
    score: int
    reason: str
    points: tuple[ReferencePointHit, ...]
    model: str | None
    prompt_version: str | None

    @property
    def passed(self) -> bool:
        return score_passed(self.score)

    @property
    def ratio(self) -> float:
        return score_ratio(self.score)


class ReferenceGradeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: Annotated[int, Field(strict=True, ge=0, le=MAX_SCORE)]
    reason: str = Field(min_length=1, max_length=MAX_REASON_LENGTH)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("参考评分理由不能为空")
        return cleaned


def parse_reference_grade_output(text: str) -> ReferenceGradeOutput:
    try:
        result = ReferenceGradeOutput.model_validate_json(text)
    except Exception as error:  # pydantic 的 ValidationError 与 JSON 解析错误统一收敛
        raise InvalidReferenceGradeOutput("参考评分输出格式无效") from error
    return result


def score_passed(score: int) -> bool:
    return score >= PASS_SCORE


def score_ratio(score: int) -> float:
    if not 0 <= score <= MAX_SCORE:
        raise ValueError("参考评分超出范围")
    return float(
        (Decimal(score) / Decimal(MAX_SCORE)).quantize(
            Decimal("0.001"), rounding=ROUND_HALF_UP
        )
    )


def round_similarity(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("相似度必须是有限数值")
    clamped = min(1.0, max(0.0, value))
    return float(
        Decimal(str(clamped)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    )


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        raise ValueError("向量维度必须一致且非空")
    left_norm = math.sqrt(math.fsum(float(value) * float(value) for value in left))
    right_norm = math.sqrt(math.fsum(float(value) * float(value) for value in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    dot = math.fsum(
        float(a) * float(b) for a, b in zip(left, right, strict=True)
    )
    return max(-1.0, min(1.0, dot / (left_norm * right_norm)))


def compute_point_hits(
    student_vector: Sequence[float],
    point_vectors: Sequence[Sequence[float]],
    points: Sequence[str],
    *,
    threshold: float,
) -> tuple[ReferencePointHit, ...]:
    if len(points) != len(point_vectors):
        raise ValueError("参考要点与向量数量不一致")
    if not 0.0 <= threshold <= 1.0:
        raise ValueError("要点命中阈值必须在 0 到 1 之间")
    hits: list[ReferencePointHit] = []
    for point, vector in zip(points, point_vectors, strict=True):
        similarity = cosine_similarity(student_vector, vector)
        hits.append(
            ReferencePointHit(
                text=point,
                hit=similarity >= threshold,
                similarity=round_similarity(similarity),
            )
        )
    return tuple(hits)
