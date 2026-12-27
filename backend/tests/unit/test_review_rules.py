from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import (
    ChoiceOption,
    QuestionAnswer,
    QuestionStatus,
    QuestionType,
    QuestionVisibility,
)
from app.domain.review import (
    QuestionStateInvalid,
    QuestionValidationFailed,
    ReviewAction,
    ReviewConflict,
    ReviewContent,
    ReviewMutation,
    ReviewPatch,
    ReviewPatchInvalid,
    ReviewQuestionState,
    apply_review_action,
)


def content() -> ReviewContent:
    return ReviewContent(
        stem="break 语句的作用是什么？",
        options=(
            ChoiceOption(key="A", text="结束循环"),
            ChoiceOption(key="B", text="跳过本次循环"),
            ChoiceOption(key="C", text="定义函数"),
            ChoiceOption(key="D", text="创建列表"),
        ),
        answer=QuestionAnswer(correct_keys=["A"]),
        analysis="break 结束整个循环。",
        error_cause_hint="循环控制",
        difficulty=Difficulty.BASIC,
        bloom_level=BloomLevel.UNDERSTAND,
        self_assessed_difficulty=Difficulty.BASIC,
    )


def state(
    *,
    status: QuestionStatus = QuestionStatus.AUTO_PASSED,
    visibility: QuestionVisibility = QuestionVisibility.PRIVATE,
    previous_status: str | None = None,
    previous_visibility: str | None = None,
) -> ReviewQuestionState:
    return ReviewQuestionState(
        id=UUID("11111111-1111-1111-1111-111111111111"),
        type=QuestionType.SINGLE_CHOICE,
        subject_code="python",
        knowledge_point_codes=("loops.break",),
        primary_knowledge_point_code="loops.break",
        allowed_bloom_levels=(BloomLevel.UNDERSTAND, BloomLevel.APPLY),
        content=content(),
        status=status,
        visibility=visibility,
        version=1,
        previous_status=previous_status,
        previous_visibility=previous_visibility,
        updated_at=datetime(2026, 12, 15, tzinfo=UTC),
    )


def patch(**updates: object) -> ReviewPatch:
    return ReviewPatch(
        stem=str(updates.get("stem", "修改后的 break 作用是什么？")),
        options=list(
            updates.get(
                "options",
                [
                    {"key": "A", "text": "结束循环"},
                    {"key": "B", "text": "跳过本次循环"},
                    {"key": "C", "text": "定义函数"},
                    {"key": "D", "text": "创建列表"},
                ],
            )
        ),
        answer=updates.get("answer", {"correct_keys": ["A"]}),
        analysis=str(updates.get("analysis", "break 结束整个循环。")),
        error_cause_hint=str(updates.get("error_cause_hint", "循环控制")),
        difficulty=updates.get("difficulty", Difficulty.BASIC),
        bloom_level=updates.get("bloom_level", BloomLevel.UNDERSTAND),
        self_assessed_difficulty=updates.get(
            "self_assessed_difficulty",
            Difficulty.BASIC,
        ),
    )


@pytest.mark.parametrize(
    ("action", "new_status", "new_visibility", "edited"),
    [
        (ReviewAction.PUBLISH, QuestionStatus.ACTIVE, QuestionVisibility.PUBLIC, False),
        (ReviewAction.EDIT_PUBLISH, QuestionStatus.ACTIVE, QuestionVisibility.PUBLIC, True),
        (ReviewAction.REJECT, QuestionStatus.DISCARDED, QuestionVisibility.PRIVATE, False),
    ],
)
def test_publish_edit_publish_and_reject_require_pending_state_and_increment_version(
    action: ReviewAction,
    new_status: QuestionStatus,
    new_visibility: QuestionVisibility,
    edited: bool,
) -> None:
    mutation = apply_review_action(
        state(),
        action=action,
        expected_version=1,
        patch=patch() if edited else None,
    )

    assert mutation.status is new_status
    assert mutation.visibility is new_visibility
    assert mutation.version == 2
    assert mutation.previous_status is None
    assert mutation.previous_visibility is None
    assert mutation.content_changed is edited
    assert (mutation.question is not None) is edited


def test_suspend_saves_private_or_public_origin_and_clears_visibility() -> None:
    private = apply_review_action(
        state(),
        action=ReviewAction.SUSPEND,
        expected_version=1,
        patch=None,
    )
    public = apply_review_action(
        state(
            status=QuestionStatus.ACTIVE,
            visibility=QuestionVisibility.PUBLIC,
        ),
        action=ReviewAction.SUSPEND,
        expected_version=1,
        patch=None,
    )

    assert (private.status, private.visibility, private.version) == (
        QuestionStatus.SUSPENDED,
        QuestionVisibility.PRIVATE,
        2,
    )
    assert (private.previous_status, private.previous_visibility) == (
        "auto_passed",
        "private",
    )
    assert (public.previous_status, public.previous_visibility) == (
        "active",
        "public",
    )


@pytest.mark.parametrize(
    ("origin_status", "origin_visibility", "new_status", "new_visibility"),
    [
        (
            QuestionStatus.AUTO_PASSED,
            QuestionVisibility.PRIVATE,
            QuestionStatus.AUTO_PASSED,
            QuestionVisibility.PRIVATE,
        ),
        (
            QuestionStatus.ACTIVE,
            QuestionVisibility.PUBLIC,
            QuestionStatus.ACTIVE,
            QuestionVisibility.PUBLIC,
        ),
    ],
)
def test_restore_edit_restore_and_discard_only_use_valid_saved_origin(
    origin_status: QuestionStatus,
    origin_visibility: QuestionVisibility,
    new_status: QuestionStatus,
    new_visibility: QuestionVisibility,
) -> None:
    saved = state(
        status=QuestionStatus.SUSPENDED,
        visibility=QuestionVisibility.PRIVATE,
        previous_status=origin_status.value,
        previous_visibility=origin_visibility.value,
    )

    restored = apply_review_action(
        saved,
        action=ReviewAction.RESTORE,
        expected_version=1,
        patch=None,
    )
    edited = apply_review_action(
        saved,
        action=ReviewAction.EDIT_RESTORE,
        expected_version=1,
        patch=patch(),
    )
    discarded = apply_review_action(
        saved,
        action=ReviewAction.DISCARD,
        expected_version=1,
        patch=None,
    )

    assert (restored.status, restored.visibility) == (
        new_status,
        new_visibility,
    )
    assert (edited.status, edited.visibility) == (new_status, new_visibility)
    assert edited.content_changed is True
    assert (discarded.status, discarded.visibility) == (
        QuestionStatus.DISCARDED,
        QuestionVisibility.PRIVATE,
    )
    assert all(
        value.previous_status is None
        and value.previous_visibility is None
        for value in (restored, edited, discarded)
    )


def test_corrupt_or_missing_previous_state_is_rejected() -> None:
    for previous in [
        (None, None),
        ("auto_passed", "public"),
        ("active", "private"),
        ("discarded", "private"),
    ]:
        saved = state(
            status=QuestionStatus.SUSPENDED,
            previous_status=previous[0],
            previous_visibility=previous[1],
        )
        with pytest.raises(QuestionStateInvalid):
            apply_review_action(
                saved,
                action=ReviewAction.RESTORE,
                expected_version=1,
                patch=None,
            )


def test_edit_patch_rejects_bad_option_answer_bloom_and_unknown_fields() -> None:
    bad_answer = patch(answer={"correct_keys": ["E"]})
    bad_bloom = patch(bloom_level=BloomLevel.ANALYZE)
    with pytest.raises(QuestionValidationFailed):
        apply_review_action(
            state(),
            action=ReviewAction.EDIT_PUBLISH,
            expected_version=1,
            patch=bad_answer,
        )
    with pytest.raises(QuestionValidationFailed):
        apply_review_action(
            state(),
            action=ReviewAction.EDIT_PUBLISH,
            expected_version=1,
            patch=bad_bloom,
        )
    with pytest.raises(ValidationError):
        ReviewPatch.model_validate(
            {
                **patch().model_dump(),
                "status": "active",
            }
        )
    with pytest.raises(ReviewPatchInvalid):
        apply_review_action(
            state(),
            action=ReviewAction.PUBLISH,
            expected_version=1,
            patch=patch(),
        )


def test_patch_cannot_change_identity_status_quality_or_source() -> None:
    mutation: ReviewMutation = apply_review_action(
        state(),
        action=ReviewAction.EDIT_PUBLISH,
        expected_version=1,
        patch=patch(),
    )
    question = mutation.question
    assert question is not None

    assert question.subject_code == "python"
    assert question.knowledge_point_codes == ["loops.break"]
    assert question.primary_knowledge_point_code == "loops.break"
    assert question.type is QuestionType.SINGLE_CHOICE
    assert mutation.status is QuestionStatus.ACTIVE
    assert mutation.visibility is QuestionVisibility.PUBLIC


def test_stale_version_conflicts_before_any_state_mutation() -> None:
    with pytest.raises(ReviewConflict) as captured:
        apply_review_action(
            state(),
            action=ReviewAction.PUBLISH,
            expected_version=0,
            patch=None,
        )

    assert captured.value.current_version == 1


def test_edit_coding_question_preserves_reference_answer_and_rejects_objective_patch() -> None:
    from dataclasses import replace

    coding_state = replace(
        state(),
        type=QuestionType.CODING,
        content=ReviewContent(
            stem="编写函数 sum_even。",
            options=(),
            answer=QuestionAnswer(
                reference_points=["遍历输入列表", "筛选偶数", "返回累加和"],
                reference_answer="def sum_even(nums):\n    return 0",
            ),
            analysis="代码编写题解析",
            error_cause_hint="边界遗漏",
            difficulty=Difficulty.BASIC,
            bloom_level=BloomLevel.APPLY,
            self_assessed_difficulty=Difficulty.BASIC,
        ),
    )
    coding_patch = ReviewPatch(
        stem="编写函数 sum_even，返回偶数之和。",
        options=[],
        answer={
            "reference_points": ["遍历输入列表", "筛选偶数", "返回累加和"],
            "reference_answer": (
                "def sum_even(nums):\n"
                "    return sum(n for n in nums if n % 2 == 0)"
            ),
        },
        analysis="修订后的代码编写题解析",
        error_cause_hint="边界遗漏",
        difficulty=Difficulty.BASIC,
        bloom_level=BloomLevel.APPLY,
        self_assessed_difficulty=Difficulty.BASIC,
    )
    mutation = apply_review_action(
        coding_state,
        action=ReviewAction.EDIT_PUBLISH,
        expected_version=1,
        patch=coding_patch,
    )
    assert mutation.question is not None
    assert mutation.question.type is QuestionType.CODING
    assert mutation.question.options == []
    assert list(mutation.question.answer.reference_points) == [
        "遍历输入列表",
        "筛选偶数",
        "返回累加和",
    ]
    assert mutation.question.answer.reference_answer.startswith("def sum_even")

    objective_patch = ReviewPatch(
        stem=coding_patch.stem,
        options=[],
        answer={"correct_keys": ["A"]},
        analysis=coding_patch.analysis,
        error_cause_hint=coding_patch.error_cause_hint,
        difficulty=coding_patch.difficulty,
        bloom_level=coding_patch.bloom_level,
        self_assessed_difficulty=coding_patch.self_assessed_difficulty,
    )
    with pytest.raises(QuestionValidationFailed):
        apply_review_action(
            coding_state,
            action=ReviewAction.EDIT_PUBLISH,
            expected_version=1,
            patch=objective_patch,
        )
