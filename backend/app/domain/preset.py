"""预置练习册的纯规则：卷种配置、内容校验、失效替换与追加模式。

本模块不访问数据库、不调用模型，也不依赖 Web 框架。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from uuid import UUID

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import QuestionType

PRESET_TARGET_MIN = 5
PRESET_TARGET_MAX = 30
PRESET_EST_MIN = 1
PRESET_EST_MAX = 600
PRESET_SORT_MAX = 9999
PRESET_MAX_ITEMS = 50
PRESET_TITLE_MAX = 128
PRESET_INTRO_MAX = 1000
APPEND_WEAK_MIN = 0
APPEND_WEAK_MAX = 10
DEFAULT_APPEND_WEAK = 5
DIFFICULTY_DEVIATION_LIMIT = 0.10
DEDUPE_COSINE_THRESHOLD = 0.85
_EPSILON = 1e-9
_COSINE_EPSILON = 1e-12

OBJECTIVE_QUESTION_TYPES: tuple[str, ...] = (
    QuestionType.SINGLE_CHOICE.value,
    QuestionType.MULTIPLE_CHOICE.value,
    QuestionType.JUDGE.value,
    QuestionType.FILL_BLANK.value,
    QuestionType.CODE_FILL.value,
)

QUESTION_TYPE_LABELS: dict[str, str] = {
    QuestionType.SINGLE_CHOICE.value: "单选题",
    QuestionType.MULTIPLE_CHOICE.value: "多选题",
    QuestionType.JUDGE.value: "判断题",
    QuestionType.FILL_BLANK.value: "填空题",
    QuestionType.CODE_FILL.value: "代码填空题",
}

_DIFFICULTY_ORDER: tuple[Difficulty, ...] = (
    Difficulty.BASIC,
    Difficulty.INTERMEDIATE,
    Difficulty.ADVANCED,
)


class PresetKind(StrEnum):
    KP_DRILL = "kp_drill"
    CHAPTER = "chapter"
    TYPE_DRILL = "type_drill"
    MOCK = "mock"


class PresetStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    MAINTENANCE = "maintenance"
    OFFLINE = "offline"


class PresetItemAddWay(StrEnum):
    MANUAL = "manual"
    AI_FILL = "ai_fill"
    REPLACED = "replaced"


class PresetPaperSource(StrEnum):
    PRESET = "preset"
    PERSONAL_WEAK = "personal_weak"


class AvailabilityReason(StrEnum):
    MISSING = "missing"
    DELETED = "deleted"
    NOT_SHARED = "not_shared"
    VERSION_CHANGED = "version_changed"
    SUBJECT_MISMATCH = "subject_mismatch"
    TYPE_UNSUPPORTED = "type_unsupported"
    PRIMARY_KP_MISSING = "primary_kp_missing"


class ScopeInvalidReason(StrEnum):
    SUBJECT_INACTIVE = "subject_inactive"
    CHAPTER_INACTIVE = "chapter_inactive"
    POINT_INACTIVE = "point_inactive"
    EMPTY_SCOPE = "empty_scope"


PRESET_KIND_LABELS: dict[PresetKind, str] = {
    PresetKind.KP_DRILL: "考点专项",
    PresetKind.CHAPTER: "章节综合",
    PresetKind.TYPE_DRILL: "题型专练",
    PresetKind.MOCK: "期末模拟",
}

DEFAULT_TARGET_COUNTS: dict[PresetKind, int] = {
    PresetKind.KP_DRILL: 15,
    PresetKind.CHAPTER: 20,
    PresetKind.TYPE_DRILL: 15,
    PresetKind.MOCK: 30,
}

DEFAULT_DIFFICULTY_RATIO: dict[Difficulty, int] = {
    Difficulty.BASIC: 50,
    Difficulty.INTERMEDIATE: 35,
    Difficulty.ADVANCED: 15,
}

AVAILABILITY_REASON_LABELS: dict[AvailabilityReason, str] = {
    AvailabilityReason.MISSING: "题目不存在",
    AvailabilityReason.DELETED: "题目已删除",
    AvailabilityReason.NOT_SHARED: "题目未处于共享可用状态",
    AvailabilityReason.VERSION_CHANGED: "题目已修订",
    AvailabilityReason.SUBJECT_MISMATCH: "题目不属于当前课程",
    AvailabilityReason.TYPE_UNSUPPORTED: "题型不支持",
    AvailabilityReason.PRIMARY_KP_MISSING: "题目缺少主考点",
}

SCOPE_REASON_LABELS: dict[ScopeInvalidReason, str] = {
    ScopeInvalidReason.SUBJECT_INACTIVE: "课程停用",
    ScopeInvalidReason.CHAPTER_INACTIVE: "章节停用",
    ScopeInvalidReason.POINT_INACTIVE: "考点停用",
    ScopeInvalidReason.EMPTY_SCOPE: "范围为空",
}

DIFFICULTY_LABELS: dict[Difficulty, str] = {
    Difficulty.BASIC: "基础",
    Difficulty.INTERMEDIATE: "提高",
    Difficulty.ADVANCED: "综合",
}


class PresetPaperNotFound(Exception):
    code = "PRESET_PAPER_NOT_FOUND"

    def __init__(self, message: str = "预置练习卷不存在或未上架") -> None:
        super().__init__(message)
        self.message = message


class PresetPaperUnavailable(Exception):
    code = "PRESET_PAPER_UNAVAILABLE"

    def __init__(
        self,
        message: str = "该预置卷存在无法替换的失效题，已自动下架待维护。",
    ) -> None:
        super().__init__(message)
        self.message = message


class PresetPaperVersionConflict(Exception):
    code = "PRESET_PAPER_VERSION_CONFLICT"

    def __init__(self, message: str = "预置卷版本已变化，请刷新后重试") -> None:
        super().__init__(message)
        self.message = message


class PresetPaperStateInvalid(Exception):
    code = "PRESET_PAPER_STATE_INVALID"

    def __init__(self, message: str = "当前预置卷状态不能执行该操作") -> None:
        super().__init__(message)
        self.message = message


class PresetPaperInUse(Exception):
    code = "PRESET_PAPER_IN_USE"

    def __init__(
        self,
        message: str = "已上架或已有练习记录的预置卷不能删除",
    ) -> None:
        super().__init__(message)
        self.message = message


class PresetPaperScopeInvalid(ValueError):
    code = "PRESET_PAPER_SCOPE_INVALID"

    def __init__(self, message: str = "预置卷范围或配置无效") -> None:
        super().__init__(message)
        self.message = message


class PresetPaperItemInvalid(ValueError):
    code = "PRESET_PAPER_ITEM_INVALID"

    def __init__(
        self,
        question_ids: Sequence[UUID],
        message: str = "所选题目不存在、不属于当前课程或不是受支持的客观题",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.question_ids = tuple(question_ids)


class PresetPaperInvalid(ValueError):
    code = "PRESET_PAPER_INVALID"

    def __init__(
        self,
        issues: Sequence[PresetIssue],
        message: str = "预置卷未通过校验，请先处理问题",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.issues = tuple(issues)


@dataclass(frozen=True, slots=True)
class PresetPaperConfig:
    subject_id: UUID
    kind: PresetKind
    target_count: int
    question_type: str | None
    chapter_id: UUID | None
    knowledge_point_ids: tuple[UUID, ...]
    difficulty_ratio: Mapping[Difficulty, int]


@dataclass(frozen=True, slots=True)
class PresetScopePoint:
    id: UUID
    code: str
    name: str
    chapter_id: UUID
    chapter_code: str
    chapter_name: str
    chapter_order: int
    kp_order: int


@dataclass(frozen=True, slots=True)
class PresetScopeChapter:
    id: UUID
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class PresetScopeState:
    valid: bool
    reason: ScopeInvalidReason | None
    chapter: PresetScopeChapter | None
    knowledge_points: tuple[PresetScopePoint, ...]


@dataclass(frozen=True, slots=True)
class PresetValidationItem:
    seq: int
    question_id: UUID
    question_version: int


@dataclass(frozen=True, slots=True)
class PresetQuestionState:
    question_id: UUID
    subject_id: UUID
    type: str
    difficulty: Difficulty
    bloom_level: BloomLevel
    primary_kp_id: UUID | None
    normalized_stem_hash: str | None
    embedding: tuple[float, ...] | None
    version: int
    is_deleted: bool
    status: str
    visibility: str


@dataclass(frozen=True, slots=True)
class PresetIssue:
    code: str
    message: str
    question_ids: tuple[UUID, ...] = ()
    details: Mapping[str, object] | None = None

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "code": self.code,
            "message": self.message,
            "question_ids": [str(value) for value in self.question_ids],
        }
        if self.details:
            payload["details"] = dict(self.details)
        return payload


@dataclass(frozen=True, slots=True)
class PresetValidationReport:
    passed: bool
    issues: tuple[PresetIssue, ...]
    checks: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class ReplacementTarget:
    primary_kp_id: UUID
    difficulty: Difficulty


@dataclass(frozen=True, slots=True)
class ReplacementCandidate:
    question_id: UUID
    primary_kp_id: UUID
    difficulty: Difficulty
    normalized_stem_hash: str | None
    embedding: tuple[float, ...] | None
    quality_score: float | None
    created_at: datetime
    version: int


@dataclass(frozen=True, slots=True)
class ReplacementAnchor:
    question_id: UUID
    normalized_stem_hash: str | None
    embedding: tuple[float, ...] | None


def resolve_target_count(kind: PresetKind, raw: int | None) -> int:
    if raw is None:
        return DEFAULT_TARGET_COUNTS[kind]
    if raw < PRESET_TARGET_MIN or raw > PRESET_TARGET_MAX:
        raise PresetPaperScopeInvalid(
            f"题量必须在 {PRESET_TARGET_MIN} 到 {PRESET_TARGET_MAX} 题之间"
        )
    return raw


def default_est_minutes(target_count: int) -> int:
    return target_count * 2


def validate_est_minutes(value: int) -> int:
    if value < PRESET_EST_MIN or value > PRESET_EST_MAX:
        raise PresetPaperScopeInvalid(
            f"预估时长必须在 {PRESET_EST_MIN} 到 {PRESET_EST_MAX} 分钟之间"
        )
    return value


def validate_sort_no(value: int) -> int:
    if value < 0 or value > PRESET_SORT_MAX:
        raise PresetPaperScopeInvalid(f"排序值必须在 0 到 {PRESET_SORT_MAX} 之间")
    return value


def validate_difficulty_ratio(
    kind: PresetKind,
    values: Mapping[Difficulty, int] | None,
) -> dict[Difficulty, int]:
    if values is None:
        ratio = dict(DEFAULT_DIFFICULTY_RATIO)
    else:
        ratio = {}
        for difficulty in _DIFFICULTY_ORDER:
            value = values.get(difficulty)
            if isinstance(value, bool) or not isinstance(value, int):
                raise PresetPaperScopeInvalid("难度配比必须是非负整数")
            if value < 0 or value > 100:
                raise PresetPaperScopeInvalid("难度配比每项须在 0 到 100 之间")
            ratio[difficulty] = value
    if sum(ratio.values()) != 100:
        raise PresetPaperScopeInvalid("难度配比三项之和必须为 100")
    if kind is PresetKind.MOCK and ratio != DEFAULT_DIFFICULTY_RATIO:
        raise PresetPaperScopeInvalid("期末模拟卷难度配比固定为基础 50%、提高 35%、综合 15%")
    return ratio


def validate_kind_fields(
    kind: PresetKind,
    *,
    question_type: str | None,
    chapter_id: UUID | None,
    knowledge_point_ids: Sequence[UUID],
) -> None:
    points = list(knowledge_point_ids)
    if kind is PresetKind.KP_DRILL:
        if len(points) != 1 or chapter_id is not None or question_type is not None:
            raise PresetPaperScopeInvalid("考点专项卷必须且只能指定 1 个考点")
    elif kind is PresetKind.CHAPTER:
        if chapter_id is None or points or question_type is not None:
            raise PresetPaperScopeInvalid("章节综合卷必须指定 1 个章节")
    elif kind is PresetKind.TYPE_DRILL:
        if (
            question_type not in OBJECTIVE_QUESTION_TYPES
            or chapter_id is not None
            or points
        ):
            raise PresetPaperScopeInvalid("题型专练卷必须指定受支持的客观题题型")
    elif chapter_id is not None or points or question_type is not None:
        raise PresetPaperScopeInvalid("期末模拟卷不能指定章节、考点或题型")


def dominant_difficulty(ratio: Mapping[Difficulty, int]) -> Difficulty:
    best = Difficulty.BASIC
    for difficulty in _DIFFICULTY_ORDER[1:]:
        if ratio[difficulty] > ratio[best]:
            best = difficulty
    return best


def validate_append_count(value: int) -> int:
    if value < APPEND_WEAK_MIN or value > APPEND_WEAK_MAX:
        raise PresetPaperScopeInvalid(
            f"追加薄弱题数量必须在 {APPEND_WEAK_MIN} 到 {APPEND_WEAK_MAX} 之间"
        )
    return value


def availability_reason(
    config: PresetPaperConfig,
    question: PresetQuestionState | None,
    question_version: int,
) -> AvailabilityReason | None:
    if question is None:
        return AvailabilityReason.MISSING
    if question.is_deleted:
        return AvailabilityReason.DELETED
    if question.subject_id != config.subject_id:
        return AvailabilityReason.SUBJECT_MISMATCH
    if question.type not in OBJECTIVE_QUESTION_TYPES:
        return AvailabilityReason.TYPE_UNSUPPORTED
    if (
        config.kind is PresetKind.TYPE_DRILL
        and question.type != config.question_type
    ):
        return AvailabilityReason.TYPE_UNSUPPORTED
    if question.status != "active" or question.visibility != "public":
        return AvailabilityReason.NOT_SHARED
    if question.version != question_version:
        return AvailabilityReason.VERSION_CHANGED
    if question.primary_kp_id is None:
        return AvailabilityReason.PRIMARY_KP_MISSING
    return None


def attempt_correct_rate(correct_count: int, item_count: int) -> Decimal:
    """提交回写正确率：四舍五入到三位小数。"""
    if item_count <= 0:
        raise ValueError("题目数量必须为正整数")
    if correct_count < 0 or correct_count > item_count:
        raise ValueError("正确题数须在 0 到题目数量之间")
    return (Decimal(correct_count) / Decimal(item_count)).quantize(
        Decimal("0.001"),
        rounding=ROUND_HALF_UP,
    )


def append_mode(appended_count: int) -> str:
    return "hybrid" if appended_count > 0 else "preset"


def validate_preset_paper(
    config: PresetPaperConfig,
    scope: PresetScopeState,
    items: Sequence[PresetValidationItem],
    questions: Mapping[UUID, PresetQuestionState],
) -> PresetValidationReport:
    issues: list[PresetIssue] = []
    checks: dict[str, object] = {}

    count_check, count_issue = _check_count(config, items)
    checks["count"] = count_check
    if count_issue is not None:
        issues.append(count_issue)

    coverage_check, coverage_issue = _check_coverage(
        config, scope, items, questions
    )
    checks["coverage"] = coverage_check
    if coverage_issue is not None:
        issues.append(coverage_issue)

    difficulty_check, difficulty_issue = _check_difficulty(
        config, items, questions
    )
    checks["difficulty"] = difficulty_check
    if difficulty_issue is not None:
        issues.append(difficulty_issue)

    duplicates_check, duplicate_issue = _check_duplicates(items, questions)
    checks["duplicates"] = duplicates_check
    if duplicate_issue is not None:
        issues.append(duplicate_issue)

    availability_check, availability_issues = _check_availability(
        config, items, questions
    )
    checks["availability"] = availability_check
    issues.extend(availability_issues)

    scope_check, scope_issue = _check_scope(scope)
    checks["scope"] = scope_check
    if scope_issue is not None:
        issues.append(scope_issue)

    passed = (
        bool(count_check["passed"])
        and bool(coverage_check["passed"])
        and bool(difficulty_check["passed"])
        and bool(duplicates_check["passed"])
        and bool(availability_check["passed"])
        and bool(scope_check["passed"])
    )
    return PresetValidationReport(
        passed=passed,
        issues=tuple(issues),
        checks=checks,
    )


def _check_count(
    config: PresetPaperConfig,
    items: Sequence[PresetValidationItem],
) -> tuple[dict[str, object], PresetIssue | None]:
    actual = len(items)
    passed = actual == config.target_count
    check: dict[str, object] = {
        "passed": passed,
        "actual": actual,
        "target": config.target_count,
    }
    if passed:
        return check, None
    issue = PresetIssue(
        code="count_mismatch",
        message=f"题量不符：目标 {config.target_count} 题，当前 {actual} 题。",
    )
    return check, issue


def _check_coverage(
    config: PresetPaperConfig,
    scope: PresetScopeState,
    items: Sequence[PresetValidationItem],
    questions: Mapping[UUID, PresetQuestionState],
) -> tuple[dict[str, object], PresetIssue | None]:
    primary_ids: list[UUID | None] = []
    for item in items:
        question = questions.get(item.question_id)
        primary_ids.append(question.primary_kp_id if question is not None else None)

    if config.kind is PresetKind.KP_DRILL:
        target_kp = (
            config.knowledge_point_ids[0]
            if config.knowledge_point_ids
            else None
        )
        target_name = next(
            (
                point.name
                for point in scope.knowledge_points
                if point.id == target_kp
            ),
            "所选考点",
        )
        hit_count = (
            sum(1 for value in primary_ids if value == target_kp)
            if target_kp is not None
            else 0
        )
        required = math.ceil(config.target_count * 4 / 5)
        passed = hit_count * 5 >= config.target_count * 4
        covered = [str(target_kp)] if hit_count > 0 and target_kp else []
        missing = (
            [str(target_kp)]
            if not passed and target_kp is not None
            else []
        )
        check: dict[str, object] = {
            "passed": passed,
            "rule": PresetKind.KP_DRILL.value,
            "covered_kp_ids": covered,
            "missing_kp_ids": missing,
            "hit_count": hit_count,
            "required_hit_count": required,
        }
        if passed:
            return check, None
        issue = PresetIssue(
            code="coverage_missing",
            message=(
                f"考点覆盖不足：考点专项卷至少 {required} 题须命中考点"
                f"「{target_name}」，当前 {hit_count} 题。"
            ),
        )
        return check, issue

    if config.kind is PresetKind.CHAPTER:
        required_points = list(scope.knowledge_points)
        covered_ids = [
            point.id for point in required_points if point.id in primary_ids
        ]
        covered_set = set(covered_ids)
        missing_points = [
            point for point in required_points if point.id not in covered_set
        ]
        passed = not missing_points
        check = {
            "passed": passed,
            "rule": PresetKind.CHAPTER.value,
            "covered_kp_ids": [str(value) for value in covered_ids],
            "missing_kp_ids": [str(point.id) for point in missing_points],
            "hit_count": len(covered_ids),
            "required_hit_count": len(required_points),
        }
        if passed:
            return check, None
        codes = "、".join(point.code for point in missing_points)
        issue = PresetIssue(
            code="coverage_missing",
            message=f"章节综合卷未覆盖考点：{codes}。",
            details={
                "missing_kp_ids": [str(point.id) for point in missing_points]
            },
        )
        return check, issue

    if config.kind is PresetKind.TYPE_DRILL:
        wrong = [
            item
            for item in items
            if _question_type(questions.get(item.question_id)) != config.question_type
        ]
        passed = not wrong
        check = {
            "passed": passed,
            "rule": PresetKind.TYPE_DRILL.value,
            "covered_kp_ids": [],
            "missing_kp_ids": [],
            "hit_count": len(items) - len(wrong),
            "required_hit_count": len(items),
        }
        if passed:
            return check, None
        label = QUESTION_TYPE_LABELS.get(str(config.question_type), "客观题")
        issue = PresetIssue(
            code="coverage_missing",
            message=f"题型专练卷存在非「{label}」题目 {len(wrong)} 道。",
            question_ids=tuple(item.question_id for item in wrong),
        )
        return check, issue

    return (
        {
            "passed": True,
            "rule": PresetKind.MOCK.value,
            "covered_kp_ids": [],
            "missing_kp_ids": [],
            "hit_count": 0,
            "required_hit_count": 0,
        },
        None,
    )


def _question_type(question: PresetQuestionState | None) -> str | None:
    return question.type if question is not None else None


def _check_difficulty(
    config: PresetPaperConfig,
    items: Sequence[PresetValidationItem],
    questions: Mapping[UUID, PresetQuestionState],
) -> tuple[dict[str, object], PresetIssue | None]:
    actual: dict[str, int] = {
        difficulty.value: 0 for difficulty in _DIFFICULTY_ORDER
    }
    for item in items:
        question = questions.get(item.question_id)
        if question is not None and question.difficulty in _DIFFICULTY_ORDER:
            actual[question.difficulty.value] += 1
    total = len(items)
    target = {
        difficulty.value: int(config.difficulty_ratio.get(difficulty, 0))
        for difficulty in _DIFFICULTY_ORDER
    }
    if total == 0:
        actual_ratio = {difficulty.value: 0.0 for difficulty in _DIFFICULTY_ORDER}
        max_deviation = 1.0
        passed = False
    else:
        deviations: list[float] = []
        actual_ratio = {}
        for difficulty in _DIFFICULTY_ORDER:
            ratio = actual[difficulty.value] / total
            actual_ratio[difficulty.value] = round(ratio, 3)
            deviations.append(abs(ratio - target[difficulty.value] / 100))
        max_deviation = max(deviations)
        passed = max_deviation <= DIFFICULTY_DEVIATION_LIMIT + _EPSILON
    check: dict[str, object] = {
        "passed": passed,
        "target": target,
        "actual": actual,
        "actual_ratio": actual_ratio,
        "max_deviation": round(max_deviation, 3),
    }
    if passed:
        return check, None
    issue = PresetIssue(
        code="difficulty_deviation",
        message=(
            "难度配比偏差过大："
            f"当前基础 {actual[Difficulty.BASIC.value]} 题、"
            f"提高 {actual[Difficulty.INTERMEDIATE.value]} 题、"
            f"综合 {actual[Difficulty.ADVANCED.value]} 题，"
            f"目标比例为基础 {target[Difficulty.BASIC.value]}%、"
            f"提高 {target[Difficulty.INTERMEDIATE.value]}%、"
            f"综合 {target[Difficulty.ADVANCED.value]}%。"
        ),
    )
    return check, issue


def _check_duplicates(
    items: Sequence[PresetValidationItem],
    questions: Mapping[UUID, PresetQuestionState],
) -> tuple[dict[str, object], PresetIssue | None]:
    pairs: list[dict[str, str]] = []
    involved: list[UUID] = []
    for left_index in range(len(items)):
        left_item = items[left_index]
        left = questions.get(left_item.question_id)
        for right_index in range(left_index + 1, len(items)):
            right_item = items[right_index]
            right = questions.get(right_item.question_id)
            reason = _duplicate_reason(
                left_item.question_id,
                left,
                right_item.question_id,
                right,
            )
            if reason is None:
                continue
            pairs.append(
                {
                    "left_question_id": str(left_item.question_id),
                    "right_question_id": str(right_item.question_id),
                    "reason": reason,
                }
            )
            for value in (left_item.question_id, right_item.question_id):
                if value not in involved:
                    involved.append(value)
    passed = not pairs
    check: dict[str, object] = {"passed": passed, "pairs": pairs}
    if passed:
        return check, None
    issue = PresetIssue(
        code="duplicate_questions",
        message=f"卷内存在 {len(pairs)} 组重复或高度相似题目。",
        question_ids=tuple(involved),
        details={"pairs": pairs},
    )
    return check, issue


def _duplicate_reason(
    left_id: UUID,
    left: PresetQuestionState | None,
    right_id: UUID,
    right: PresetQuestionState | None,
) -> str | None:
    if left_id == right_id:
        return "same_question"
    if left is None or right is None:
        return None
    if (
        left.normalized_stem_hash is not None
        and left.normalized_stem_hash == right.normalized_stem_hash
    ):
        return "same_stem"
    if (
        left.embedding is not None
        and right.embedding is not None
        and cosine_similarity(left.embedding, right.embedding)
        >= DEDUPE_COSINE_THRESHOLD - _COSINE_EPSILON
    ):
        return "high_similarity"
    return None


def _check_availability(
    config: PresetPaperConfig,
    items: Sequence[PresetValidationItem],
    questions: Mapping[UUID, PresetQuestionState],
) -> tuple[dict[str, object], list[PresetIssue]]:
    problems: list[dict[str, object]] = []
    issues: list[PresetIssue] = []
    for item in items:
        reason = availability_reason(
            config,
            questions.get(item.question_id),
            item.question_version,
        )
        if reason is None:
            continue
        problems.append(
            {
                "seq": item.seq,
                "question_id": str(item.question_id),
                "reason": reason.value,
            }
        )
        issues.append(
            PresetIssue(
                code="question_unavailable",
                message=(
                    f"第 {item.seq} 题不可用："
                    f"{AVAILABILITY_REASON_LABELS[reason]}。"
                ),
                question_ids=(item.question_id,),
                details={"seq": item.seq, "reason": reason.value},
            )
        )
    check: dict[str, object] = {
        "passed": not problems,
        "issues": problems,
    }
    return check, issues


def _check_scope(
    scope: PresetScopeState,
) -> tuple[dict[str, object], PresetIssue | None]:
    if scope.valid:
        return {"passed": True, "reason": None}, None
    reason = scope.reason or ScopeInvalidReason.EMPTY_SCOPE
    issue = PresetIssue(
        code="scope_unavailable",
        message=f"预置卷范围不可用：{SCOPE_REASON_LABELS[reason]}。",
        details={"reason": reason.value},
    )
    return {"passed": False, "reason": reason.value}, issue


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm_left = math.sqrt(sum(a * a for a in left))
    norm_right = math.sqrt(sum(b * b for b in right))
    if norm_left == 0 or norm_right == 0:
        return 0.0
    return dot / (norm_left * norm_right)


def _is_duplicate_anchor(
    candidate: ReplacementCandidate,
    anchor: ReplacementAnchor,
) -> bool:
    if candidate.question_id == anchor.question_id:
        return True
    if (
        candidate.normalized_stem_hash is not None
        and candidate.normalized_stem_hash == anchor.normalized_stem_hash
    ):
        return True
    if candidate.embedding is not None and anchor.embedding is not None:
        return cosine_similarity(candidate.embedding, anchor.embedding) >= (
            DEDUPE_COSINE_THRESHOLD - _COSINE_EPSILON
        )
    return False


def choose_replacement(
    candidates: Sequence[ReplacementCandidate],
    *,
    target: ReplacementTarget,
    used_ids: set[UUID],
    anchors: Sequence[ReplacementAnchor],
) -> ReplacementCandidate | None:
    ordered = sorted(
        candidates,
        key=lambda candidate: (
            candidate.quality_score is None,
            -(candidate.quality_score or 0.0),
            -candidate.created_at.timestamp(),
            str(candidate.question_id),
        ),
    )
    for candidate in ordered:
        if candidate.primary_kp_id != target.primary_kp_id:
            continue
        if candidate.difficulty is not target.difficulty:
            continue
        if candidate.question_id in used_ids:
            continue
        if any(_is_duplicate_anchor(candidate, anchor) for anchor in anchors):
            continue
        return candidate
    return None


@dataclass(frozen=True, slots=True)
class PresetSourceSummary:
    preset: int
    personal_weak: int

    def to_dict(self) -> dict[str, int]:
        return {"preset": self.preset, "personal_weak": self.personal_weak}


@dataclass(frozen=True, slots=True)
class PresetItemSourceEntry:
    seq: int
    question_id: UUID
    source: str = field(default=PresetPaperSource.PRESET.value)
