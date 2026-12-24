from __future__ import annotations

import math
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import pytest

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.paper import (
    PaperCandidate,
    PaperConstraints,
    PaperPointState,
    PaperStrategy,
    build_paper,
)
from app.domain.preset import (
    DEFAULT_DIFFICULTY_RATIO,
    DEFAULT_TARGET_COUNTS,
    AvailabilityReason,
    PresetItemAddWay,
    PresetKind,
    PresetPaperConfig,
    PresetPaperScopeInvalid,
    PresetPaperSource,
    PresetQuestionState,
    PresetScopeChapter,
    PresetScopePoint,
    PresetScopeState,
    PresetValidationItem,
    ReplacementAnchor,
    ReplacementCandidate,
    ReplacementTarget,
    ScopeInvalidReason,
    append_mode,
    attempt_correct_rate,
    availability_reason,
    choose_replacement,
    default_est_minutes,
    dominant_difficulty,
    resolve_target_count,
    validate_append_count,
    validate_difficulty_ratio,
    validate_est_minutes,
    validate_kind_fields,
    validate_preset_paper,
    validate_sort_no,
)

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)
SUBJECT = UUID(int=1)
CHAPTER = UUID(int=10)
KP1 = UUID(int=100)
KP2 = UUID(int=101)


def uid(value: int) -> UUID:
    return UUID(int=value)


def make_config(
    kind: PresetKind = PresetKind.KP_DRILL,
    *,
    target_count: int = 15,
    ratio: dict[Difficulty, int] | None = None,
    question_type: str | None = None,
    chapter_id: UUID | None = None,
    kp_ids: tuple[UUID, ...] = (KP1,),
) -> PresetPaperConfig:
    return PresetPaperConfig(
        subject_id=SUBJECT,
        kind=kind,
        target_count=target_count,
        question_type=question_type,
        chapter_id=chapter_id,
        knowledge_point_ids=kp_ids,
        difficulty_ratio=ratio or dict(DEFAULT_DIFFICULTY_RATIO),
    )


def make_scope(*points: tuple[UUID, str, str]) -> PresetScopeState:
    ordered = tuple(
        PresetScopePoint(
            id=kp_id,
            code=code,
            name=name,
            chapter_id=CHAPTER,
            chapter_code="loops",
            chapter_name="循环结构",
            chapter_order=0,
            kp_order=index,
        )
        for index, (kp_id, code, name) in enumerate(points)
    )
    return PresetScopeState(
        valid=True,
        reason=None,
        chapter=PresetScopeChapter(id=CHAPTER, code="loops", name="循环结构"),
        knowledge_points=ordered,
    )


def make_question(
    question_id: UUID,
    *,
    primary_kp_id: UUID | None = KP1,
    difficulty: Difficulty = Difficulty.BASIC,
    question_type: str = "single_choice",
    stem_hash: str | None = None,
    embedding: tuple[float, ...] | None = None,
    version: int = 1,
    is_deleted: bool = False,
    status: str = "active",
    visibility: str = "public",
    subject_id: UUID = SUBJECT,
) -> PresetQuestionState:
    return PresetQuestionState(
        question_id=question_id,
        subject_id=subject_id,
        type=question_type,
        difficulty=difficulty,
        bloom_level=BloomLevel.UNDERSTAND,
        primary_kp_id=primary_kp_id,
        normalized_stem_hash=stem_hash or f"hash-{question_id}",
        embedding=embedding,
        version=version,
        is_deleted=is_deleted,
        status=status,
        visibility=visibility,
    )


def make_items(
    questions: list[PresetQuestionState],
    *,
    version: int = 1,
) -> list[PresetValidationItem]:
    return [
        PresetValidationItem(
            seq=index,
            question_id=question.question_id,
            question_version=version,
        )
        for index, question in enumerate(questions, start=1)
    ]


def test_kind_field_defaults_and_ratio_validation() -> None:
    assert resolve_target_count(PresetKind.KP_DRILL, None) == 15
    assert resolve_target_count(PresetKind.CHAPTER, None) == 20
    assert resolve_target_count(PresetKind.TYPE_DRILL, None) == 15
    assert resolve_target_count(PresetKind.MOCK, None) == 30
    assert DEFAULT_TARGET_COUNTS[PresetKind.MOCK] == 30
    assert default_est_minutes(20) == 40
    assert validate_est_minutes(1) == 1
    assert validate_sort_no(9999) == 9999
    with pytest.raises(PresetPaperScopeInvalid):
        resolve_target_count(PresetKind.MOCK, 4)
    with pytest.raises(PresetPaperScopeInvalid):
        validate_est_minutes(601)
    with pytest.raises(PresetPaperScopeInvalid):
        validate_sort_no(10000)

    validate_kind_fields(
        PresetKind.KP_DRILL,
        question_type=None,
        chapter_id=None,
        knowledge_point_ids=(KP1,),
    )
    validate_kind_fields(
        PresetKind.CHAPTER,
        question_type=None,
        chapter_id=CHAPTER,
        knowledge_point_ids=(),
    )
    validate_kind_fields(
        PresetKind.TYPE_DRILL,
        question_type="judge",
        chapter_id=None,
        knowledge_point_ids=(),
    )
    validate_kind_fields(
        PresetKind.MOCK,
        question_type=None,
        chapter_id=None,
        knowledge_point_ids=(),
    )
    invalid_kind_fields = [
        (
            PresetKind.KP_DRILL,
            {
                "question_type": None,
                "chapter_id": CHAPTER,
                "knowledge_point_ids": (KP1,),
            },
        ),
        (
            PresetKind.KP_DRILL,
            {
                "question_type": None,
                "chapter_id": None,
                "knowledge_point_ids": (KP1, KP2),
            },
        ),
        (
            PresetKind.CHAPTER,
            {
                "question_type": None,
                "chapter_id": None,
                "knowledge_point_ids": (),
            },
        ),
        (
            PresetKind.TYPE_DRILL,
            {
                "question_type": "short_answer",
                "chapter_id": None,
                "knowledge_point_ids": (),
            },
        ),
        (
            PresetKind.MOCK,
            {
                "question_type": "judge",
                "chapter_id": None,
                "knowledge_point_ids": (),
            },
        ),
    ]
    for kind, kwargs in invalid_kind_fields:
        with pytest.raises(PresetPaperScopeInvalid):
            validate_kind_fields(kind, **kwargs)

    assert validate_difficulty_ratio(PresetKind.KP_DRILL, None) == {
        Difficulty.BASIC: 50,
        Difficulty.INTERMEDIATE: 35,
        Difficulty.ADVANCED: 15,
    }
    assert validate_difficulty_ratio(
        PresetKind.TYPE_DRILL,
        {
            Difficulty.BASIC: 100,
            Difficulty.INTERMEDIATE: 0,
            Difficulty.ADVANCED: 0,
        },
    ) == {
        Difficulty.BASIC: 100,
        Difficulty.INTERMEDIATE: 0,
        Difficulty.ADVANCED: 0,
    }
    with pytest.raises(PresetPaperScopeInvalid):
        validate_difficulty_ratio(
            PresetKind.KP_DRILL,
            {
                Difficulty.BASIC: 50,
                Difficulty.INTERMEDIATE: 30,
                Difficulty.ADVANCED: 15,
            },
        )
    with pytest.raises(PresetPaperScopeInvalid):
        validate_difficulty_ratio(
            PresetKind.MOCK,
            {
                Difficulty.BASIC: 60,
                Difficulty.INTERMEDIATE: 25,
                Difficulty.ADVANCED: 15,
            },
        )
    with pytest.raises(PresetPaperScopeInvalid):
        validate_difficulty_ratio(
            PresetKind.KP_DRILL,
            {
                Difficulty.BASIC: -10,
                Difficulty.INTERMEDIATE: 60,
                Difficulty.ADVANCED: 50,
            },
        )

    assert dominant_difficulty(
        {
            Difficulty.BASIC: 35,
            Difficulty.INTERMEDIATE: 35,
            Difficulty.ADVANCED: 30,
        }
    ) is Difficulty.BASIC
    assert dominant_difficulty(
        {
            Difficulty.BASIC: 20,
            Difficulty.INTERMEDIATE: 40,
            Difficulty.ADVANCED: 40,
        }
    ) is Difficulty.INTERMEDIATE
    assert dominant_difficulty(
        {
            Difficulty.BASIC: 10,
            Difficulty.INTERMEDIATE: 30,
            Difficulty.ADVANCED: 60,
        }
    ) is Difficulty.ADVANCED
    assert validate_append_count(0) == 0
    assert validate_append_count(10) == 10
    with pytest.raises(PresetPaperScopeInvalid):
        validate_append_count(11)
    assert append_mode(0) == "preset"
    assert append_mode(5) == "hybrid"
    assert PresetItemAddWay.REPLACED.value == "replaced"
    assert PresetPaperSource.PERSONAL_WEAK.value == "personal_weak"


def test_kp_drill_coverage_boundary_and_issue_order() -> None:
    config = make_config(kind=PresetKind.KP_DRILL, target_count=15)
    scope = make_scope((KP1, "loops.for", "for 循环"))

    passing_questions = [
        make_question(
            uid(1000 + index),
            primary_kp_id=KP1 if index < 12 else KP2,
            difficulty=Difficulty.INTERMEDIATE
            if index < 4
            else Difficulty.BASIC
            if index < 14
            else Difficulty.ADVANCED,
        )
        for index in range(15)
    ]
    report = validate_preset_paper(
        config,
        scope,
        make_items(passing_questions),
        {item.question_id: item for item in passing_questions},
    )
    # 题量 15、覆盖 12/15 通过，但实际难度为 10/4/1，偏差超过 0.10
    assert report.checks["count"] == {"passed": True, "actual": 15, "target": 15}
    coverage = report.checks["coverage"]
    assert isinstance(coverage, dict)
    assert coverage["passed"] is True
    assert coverage["hit_count"] == 12
    assert coverage["required_hit_count"] == 12
    assert report.passed is False
    assert [issue.code for issue in report.issues] == ["difficulty_deviation"]
    assert report.issues[0].message == (
        "难度配比偏差过大：当前基础 10 题、提高 4 题、综合 1 题，"
        "目标比例为基础 50%、提高 35%、综合 15%。"
    )

    failing_questions = [
        make_question(
            uid(2000 + index),
            primary_kp_id=KP1 if index < 11 else KP2,
        )
        for index in range(15)
    ]
    report = validate_preset_paper(
        config,
        scope,
        make_items(failing_questions),
        {item.question_id: item for item in failing_questions},
    )
    codes = [issue.code for issue in report.issues]
    assert codes[0] == "coverage_missing"
    assert codes[1] == "difficulty_deviation"
    assert report.issues[0].message == (
        "考点覆盖不足：考点专项卷至少 12 题须命中考点「for 循环」，当前 11 题。"
    )

    short = failing_questions[:4]
    report = validate_preset_paper(
        config,
        scope,
        make_items(short),
        {item.question_id: item for item in short},
    )
    assert report.issues[0].code == "count_mismatch"
    assert report.issues[0].message == "题量不符：目标 15 题，当前 4 题。"


def test_chapter_type_drill_and_mock_coverage() -> None:
    chapter_config = make_config(
        kind=PresetKind.CHAPTER,
        target_count=5,
        ratio={
            Difficulty.BASIC: 100,
            Difficulty.INTERMEDIATE: 0,
            Difficulty.ADVANCED: 0,
        },
        chapter_id=CHAPTER,
        kp_ids=(),
    )
    scope = make_scope(
        (KP1, "loops.a", "循环一"),
        (KP2, "loops.b", "循环二"),
    )
    questions = [make_question(uid(3000 + index), primary_kp_id=KP1) for index in range(5)]
    report = validate_preset_paper(
        chapter_config,
        scope,
        make_items(questions),
        {item.question_id: item for item in questions},
    )
    assert report.passed is False
    assert [issue.code for issue in report.issues] == ["coverage_missing"]
    assert report.issues[0].message == "章节综合卷未覆盖考点：loops.b。"
    coverage = report.checks["coverage"]
    assert isinstance(coverage, dict)
    assert coverage["missing_kp_ids"] == [str(KP2)]

    type_config = make_config(
        kind=PresetKind.TYPE_DRILL,
        target_count=5,
        ratio={
            Difficulty.BASIC: 100,
            Difficulty.INTERMEDIATE: 0,
            Difficulty.ADVANCED: 0,
        },
        question_type="single_choice",
        kp_ids=(),
    )
    mixed = [make_question(uid(3100 + index)) for index in range(4)] + [
        make_question(uid(3200), question_type="judge")
    ]
    report = validate_preset_paper(
        type_config,
        make_scope((KP1, "loops.a", "循环一")),
        make_items(mixed),
        {item.question_id: item for item in mixed},
    )
    assert [issue.code for issue in report.issues] == [
        "coverage_missing",
        "question_unavailable",
    ]
    assert report.issues[0].message == "题型专练卷存在非「单选题」题目 1 道。"
    assert report.issues[1].message == "第 5 题不可用：题型不支持。"

    mock_config = make_config(
        kind=PresetKind.MOCK,
        target_count=5,
        ratio={
            Difficulty.BASIC: 100,
            Difficulty.INTERMEDIATE: 0,
            Difficulty.ADVANCED: 0,
        },
        kp_ids=(),
    )
    report = validate_preset_paper(
        mock_config,
        make_scope((KP1, "loops.a", "循环一")),
        make_items(questions),
        {item.question_id: item for item in questions},
    )
    assert report.passed is True
    assert report.issues == ()
    assert report.checks["scope"] == {"passed": True, "reason": None}


def test_difficulty_deviation_boundary() -> None:
    config = make_config(
        kind=PresetKind.KP_DRILL,
        target_count=20,
        ratio={
            Difficulty.BASIC: 50,
            Difficulty.INTERMEDIATE: 35,
            Difficulty.ADVANCED: 15,
        },
    )
    scope = make_scope((KP1, "loops.for", "for 循环"))
    exact = [
        make_question(
            uid(4000 + index),
            primary_kp_id=KP1,
            difficulty=(
                Difficulty.BASIC
                if index < 12
                else Difficulty.INTERMEDIATE
                if index < 19
                else Difficulty.ADVANCED
            ),
        )
        for index in range(20)
    ]
    report = validate_preset_paper(
        config,
        scope,
        make_items(exact),
        {item.question_id: item for item in exact},
    )
    assert report.passed is True
    difficulty = report.checks["difficulty"]
    assert isinstance(difficulty, dict)
    assert difficulty["passed"] is True
    assert difficulty["max_deviation"] == 0.1

    over = (
        [
            make_question(uid(4200 + index), difficulty=Difficulty.BASIC)
            for index in range(13)
        ]
        + [
            make_question(uid(4300 + index), difficulty=Difficulty.INTERMEDIATE)
            for index in range(5)
        ]
        + [
            make_question(uid(4400 + index), difficulty=Difficulty.ADVANCED)
            for index in range(2)
        ]
    )
    report = validate_preset_paper(
        config,
        scope,
        make_items(over),
        {item.question_id: item for item in over},
    )
    assert report.passed is False
    assert [issue.code for issue in report.issues] == ["difficulty_deviation"]
    difficulty = report.checks["difficulty"]
    assert isinstance(difficulty, dict)
    assert difficulty["passed"] is False


def test_duplicates_and_availability_and_scope_issues() -> None:
    config = make_config(
        kind=PresetKind.KP_DRILL,
        target_count=5,
        ratio={
            Difficulty.BASIC: 100,
            Difficulty.INTERMEDIATE: 0,
            Difficulty.ADVANCED: 0,
        },
    )
    scope = make_scope((KP1, "loops.for", "for 循环"))

    def same_hash_questions() -> list[PresetQuestionState]:
        return [
            make_question(uid(5000 + index), stem_hash="same" if index < 2 else None)
            for index in range(5)
        ]

    questions = same_hash_questions()
    report = validate_preset_paper(
        config,
        scope,
        make_items(questions),
        {item.question_id: item for item in questions},
    )
    assert [issue.code for issue in report.issues] == ["duplicate_questions"]
    assert report.issues[0].message == "卷内存在 1 组重复或高度相似题目。"
    duplicates = report.checks["duplicates"]
    assert isinstance(duplicates, dict)
    assert duplicates["pairs"] == [
        {
            "left_question_id": str(uid(5000)),
            "right_question_id": str(uid(5001)),
            "reason": "same_stem",
        }
    ]

    boundary = [
        make_question(uid(5100), embedding=(1.0, 0.0)),
        make_question(uid(5101), embedding=(0.85, math.sqrt(1 - 0.85**2))),
        *[make_question(uid(5102 + index)) for index in range(3)],
    ]
    report = validate_preset_paper(
        config,
        scope,
        make_items(boundary),
        {item.question_id: item for item in boundary},
    )
    assert [issue.code for issue in report.issues] == ["duplicate_questions"]
    pairs = report.checks["duplicates"]
    assert isinstance(pairs, dict)
    assert pairs["pairs"][0]["reason"] == "high_similarity"
    just_below = [
        make_question(uid(5200), embedding=(1.0, 0.0)),
        make_question(
            uid(5201),
            embedding=(0.8499, math.sqrt(1 - 0.8499**2)),
        ),
    ] + [make_question(uid(5202 + index)) for index in range(3)]
    report = validate_preset_paper(
        config,
        scope,
        make_items(just_below),
        {item.question_id: item for item in just_below},
    )
    assert report.issues == ()

    reason_cases = [
        (None, 1, AvailabilityReason.MISSING, "题目不存在"),
        (
            make_question(uid(5300), is_deleted=True),
            1,
            AvailabilityReason.DELETED,
            "题目已删除",
        ),
        (
            make_question(uid(5300), subject_id=uid(9)),
            1,
            AvailabilityReason.SUBJECT_MISMATCH,
            "题目不属于当前课程",
        ),
        (
            make_question(uid(5300), question_type="short_answer"),
            1,
            AvailabilityReason.TYPE_UNSUPPORTED,
            "题型不支持",
        ),
        (
            make_question(uid(5300), status="suspended"),
            1,
            AvailabilityReason.NOT_SHARED,
            "题目未处于共享可用状态",
        ),
        (
            make_question(uid(5300), version=2),
            1,
            AvailabilityReason.VERSION_CHANGED,
            "题目已修订",
        ),
        (
            make_question(uid(5300), primary_kp_id=None),
            1,
            AvailabilityReason.PRIMARY_KP_MISSING,
            "题目缺少主考点",
        ),
    ]
    for question, version, expected_reason, expected_label in reason_cases:
        assert (
            availability_reason(config, question, version) is expected_reason
        )
        items = [
            PresetValidationItem(seq=1, question_id=uid(5300), question_version=version),
            *[
                PresetValidationItem(seq=index, question_id=uid(5400 + index), question_version=1)
                for index in range(2, 6)
            ],
        ]
        valid_questions = [
            make_question(uid(5400 + index)) for index in range(2, 6)
        ]
        mapping = {item.question_id: item for item in valid_questions}
        if question is not None:
            mapping[uid(5300)] = question
        assert question is None or question.question_id == uid(5300)
        report = validate_preset_paper(config, scope, items, mapping)
        assert any(
            issue.code == "question_unavailable"
            and issue.message == f"第 1 题不可用：{expected_label}。"
            for issue in report.issues
        ), report.issues

    invalid_scope = PresetScopeState(
        valid=False,
        reason=ScopeInvalidReason.POINT_INACTIVE,
        chapter=None,
        knowledge_points=(),
    )
    report = validate_preset_paper(
        config,
        invalid_scope,
        make_items([]),
        {},
    )
    codes = [issue.code for issue in report.issues]
    assert codes == [
        "count_mismatch",
        "coverage_missing",
        "difficulty_deviation",
        "scope_unavailable",
    ]
    assert report.issues[-1].message == "预置卷范围不可用：考点停用。"
    assert report.issues[-1].to_dict()["details"] == {"reason": "point_inactive"}


def test_attempt_correct_rate_rounds_half_up() -> None:
    assert attempt_correct_rate(0, 5) == Decimal("0.000")
    assert attempt_correct_rate(3, 5) == Decimal("0.600")
    assert attempt_correct_rate(1, 16) == Decimal("0.063")
    assert attempt_correct_rate(1, 3) == Decimal("0.333")
    assert attempt_correct_rate(2, 3) == Decimal("0.667")
    assert attempt_correct_rate(5, 5) == Decimal("1.000")
    with pytest.raises(ValueError):
        attempt_correct_rate(3, 2)
    with pytest.raises(ValueError):
        attempt_correct_rate(-1, 5)
    with pytest.raises(ValueError):
        attempt_correct_rate(0, 0)


def test_choose_replacement_ordering_and_constraints() -> None:
    base_time = datetime(2026, 12, 1, tzinfo=UTC)
    target = ReplacementTarget(primary_kp_id=KP1, difficulty=Difficulty.BASIC)
    candidates = [
        ReplacementCandidate(
            question_id=uid(6001),
            primary_kp_id=KP1,
            difficulty=Difficulty.BASIC,
            normalized_stem_hash="h1",
            embedding=None,
            quality_score=3.0,
            created_at=base_time,
            version=1,
        ),
        ReplacementCandidate(
            question_id=uid(6002),
            primary_kp_id=KP1,
            difficulty=Difficulty.BASIC,
            normalized_stem_hash="h2",
            embedding=None,
            quality_score=None,
            created_at=base_time,
            version=1,
        ),
        ReplacementCandidate(
            question_id=uid(6003),
            primary_kp_id=KP1,
            difficulty=Difficulty.BASIC,
            normalized_stem_hash="h3",
            embedding=None,
            quality_score=4.5,
            created_at=base_time,
            version=1,
        ),
        ReplacementCandidate(
            question_id=uid(6004),
            primary_kp_id=KP2,
            difficulty=Difficulty.BASIC,
            normalized_stem_hash="h4",
            embedding=None,
            quality_score=5.0,
            created_at=base_time,
            version=1,
        ),
        ReplacementCandidate(
            question_id=uid(6005),
            primary_kp_id=KP1,
            difficulty=Difficulty.INTERMEDIATE,
            normalized_stem_hash="h5",
            embedding=None,
            quality_score=5.0,
            created_at=base_time,
            version=1,
        ),
    ]
    chosen = choose_replacement(
        candidates,
        target=target,
        used_ids=set(),
        anchors=(),
    )
    assert chosen is not None
    assert chosen.question_id == uid(6003)

    # 已用 ID 与原卷重复锚点会被排除；同分按创建时间再按 ID 升序
    chosen = choose_replacement(
        candidates,
        target=target,
        used_ids={uid(6003)},
        anchors=(
            ReplacementAnchor(
                question_id=uid(9999), normalized_stem_hash="h1", embedding=None
            ),
        ),
    )
    assert chosen is not None
    assert chosen.question_id == uid(6002)

    similar_anchor = ReplacementAnchor(
        question_id=uid(9999),
        normalized_stem_hash=None,
        embedding=(1.0, 0.0),
    )
    with_embedding = ReplacementCandidate(
        question_id=uid(6006),
        primary_kp_id=KP1,
        difficulty=Difficulty.BASIC,
        normalized_stem_hash=None,
        embedding=(0.85, math.sqrt(1 - 0.85**2)),
        quality_score=5.0,
        created_at=base_time,
        version=1,
    )
    chosen = choose_replacement(
        [with_embedding],
        target=target,
        used_ids=set(),
        anchors=(similar_anchor,),
    )
    assert chosen is None

    assert (
        choose_replacement(
            [],
            target=target,
            used_ids=set(),
            anchors=(),
        )
        is None
    )


def test_build_paper_existing_candidates_dedup() -> None:
    point = PaperPointState(
        kp_id=KP1,
        kp_code="loops.for",
        kp_name="for 循环",
        subject_id=SUBJECT,
        subject_code="python",
        subject_name="Python 程序设计",
        subject_order=0,
        chapter_id=CHAPTER,
        chapter_code="loops",
        chapter_name="循环结构",
        chapter_order=0,
        kp_order=0,
        bloom_levels=(BloomLevel.UNDERSTAND,),
    )
    candidates = [
        PaperCandidate(
            question_id=uid(7000 + index),
            primary_kp_id=KP1,
            difficulty=Difficulty.BASIC,
            bloom_level=BloomLevel.UNDERSTAND,
            normalized_stem_hash="dup" if index == 0 else f"hash-{index}",
            embedding=None,
            quality_score=4.0,
            created_at=NOW,
        )
        for index in range(3)
    ]
    existing = [
        PaperCandidate(
            question_id=uid(7999),
            primary_kp_id=KP1,
            difficulty=Difficulty.BASIC,
            bloom_level=BloomLevel.UNDERSTAND,
            normalized_stem_hash="dup",
            embedding=None,
            quality_score=4.0,
            created_at=NOW,
        )
    ]
    constraints = PaperConstraints(total_count=2, scope_kp_ids=(KP1,))
    plan = build_paper(
        points=[point],
        candidates=candidates,
        constraints=constraints,
        strategy=PaperStrategy.MASTERY_DRIVEN,
        prerequisite_links={},
        existing_candidates=existing,
    )
    selected_ids = [item.question_id for item in plan.items]
    assert uid(7000) not in selected_ids
    assert len(selected_ids) == 2
    assert plan.report.dedup_skipped == 1

    without_existing = build_paper(
        points=[point],
        candidates=candidates,
        constraints=constraints,
        strategy=PaperStrategy.MASTERY_DRIVEN,
        prerequisite_links={},
    )
    assert len(without_existing.items) == 2
    assert without_existing.report.dedup_skipped == 0
