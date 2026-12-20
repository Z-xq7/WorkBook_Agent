"""客观题服务端判分注册表。"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from app.domain.questions import QuestionType


class UnsupportedGradingType(Exception):
    code = "UNSUPPORTED_GRADING_TYPE"


@dataclass(frozen=True, slots=True)
class SubmittedAnswer:
    keys: tuple[str, ...] = ()
    judge_value: bool | None = None
    blanks: tuple[str, ...] = ()
    text: str | None = None


@dataclass(frozen=True, slots=True)
class GradingPolicy:
    multiple_partial_credit: bool = False


@dataclass(frozen=True, slots=True)
class GradeResult:
    score: float
    is_correct: bool
    normalized_answer: dict[str, object]


Handler = Callable[
    [
        Mapping[str, object],
        Mapping[str, object],
        SubmittedAnswer,
        GradingPolicy,
    ],
    GradeResult,
]


def _normalized_text(value: str, *, casefold: bool) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.casefold() if casefold else normalized


def _keys(answer: SubmittedAnswer) -> frozenset[str]:
    return frozenset(key.strip().upper() for key in answer.keys if key.strip())


def _values(value: object) -> list[object]:
    return list(value) if isinstance(value, (list, tuple, set)) else []


def _result(score: float, normalized: dict[str, object]) -> GradeResult:
    bounded = min(1.0, max(0.0, float(score)))
    return GradeResult(
        score=bounded,
        is_correct=bounded == 1.0,
        normalized_answer=normalized,
    )


def _single(
    _options: Mapping[str, object],
    snapshot_answer: Mapping[str, object],
    submitted: SubmittedAnswer,
    _policy: GradingPolicy,
) -> GradeResult:
    correct = frozenset(
        str(value).upper()
        for value in _values(snapshot_answer.get("correct_keys", []))
    )
    submitted_keys = _keys(submitted)
    score = 1.0 if len(correct) == 1 and submitted_keys == correct else 0.0
    return _result(score, {"keys": sorted(submitted_keys)})


def _multiple(
    options: Mapping[str, object],
    snapshot_answer: Mapping[str, object],
    submitted: SubmittedAnswer,
    policy: GradingPolicy,
) -> GradeResult:
    correct = frozenset(
        str(value).upper()
        for value in _values(snapshot_answer.get("correct_keys", []))
    )
    submitted_keys = _keys(submitted)
    if not submitted_keys or not submitted_keys <= correct:
        score = 0.0
    elif submitted_keys == correct:
        score = 1.0
    elif policy.multiple_partial_credit:
        score = len(submitted_keys) / len(correct)
    else:
        score = 0.0
    del options
    return _result(score, {"keys": sorted(submitted_keys)})


def _judge(
    _options: Mapping[str, object],
    snapshot_answer: Mapping[str, object],
    submitted: SubmittedAnswer,
    _policy: GradingPolicy,
) -> GradeResult:
    correct = snapshot_answer.get("judge_value")
    score = 1.0 if submitted.judge_value is not None and submitted.judge_value == correct else 0.0
    return _result(score, {"judge_value": submitted.judge_value})


def _blank_handler(*, casefold: bool) -> Handler:
    def grade(
        _options: Mapping[str, object],
        snapshot_answer: Mapping[str, object],
        submitted: SubmittedAnswer,
        _policy: GradingPolicy,
    ) -> GradeResult:
        raw_groups = _values(snapshot_answer.get("blank_answers", []))
        groups = [
            {
                _normalized_text(str(value), casefold=casefold)
                for value in group
            }
            for group in raw_groups
            if isinstance(group, list)
        ]
        values = tuple(
            _normalized_text(value, casefold=casefold)
            for value in submitted.blanks
        )
        score = (
            1.0
            if groups
            and len(values) == len(groups)
            and all(value and value in group for value, group in zip(values, groups, strict=True))
            else 0.0
        )
        return _result(score, {"blanks": list(values)})

    return grade


_HANDLERS: dict[QuestionType, Handler] = {
    QuestionType.SINGLE_CHOICE: _single,
    QuestionType.MULTIPLE_CHOICE: _multiple,
    QuestionType.JUDGE: _judge,
    QuestionType.FILL_BLANK: _blank_handler(casefold=True),
    QuestionType.CODE_FILL: _blank_handler(casefold=False),
}


def grade_question(
    question_type: QuestionType,
    snapshot_options: Mapping[str, object],
    snapshot_answer: Mapping[str, object],
    submitted: SubmittedAnswer,
    policy: GradingPolicy | None = None,
) -> GradeResult:
    handler = _HANDLERS.get(question_type)
    if handler is None:
        raise UnsupportedGradingType(
            f"当前阶段不支持 {question_type.value} 的服务端判分"
        )
    return handler(
        snapshot_options,
        snapshot_answer,
        submitted,
        policy or GradingPolicy(),
    )
