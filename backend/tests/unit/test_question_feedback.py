from __future__ import annotations

import pytest

from app.core.config import Settings
from app.domain.question_feedback import (
    FEEDBACK_RESOLUTION_LABELS,
    FEEDBACK_STATUS_LABELS,
    FEEDBACK_TYPE_LABELS,
    FeedbackKnowledgeInvalid,
    FeedbackResolution,
    FeedbackStatus,
    FeedbackType,
    can_accept_feedback,
    feedback_resolution_label,
    feedback_status_label,
    feedback_type_label,
    normalize_resolution_note,
    should_auto_suspend,
    validate_description,
    validate_knowledge_selection,
)


def test_feedback_labels_cover_all_enums() -> None:
    assert len(FEEDBACK_TYPE_LABELS) == 7
    assert feedback_type_label("wrong_answer") == "答案错误"
    assert feedback_type_label("wrong_knowledge_point") == "知识点标记有误"
    assert feedback_type_label("other") == "其他"
    assert feedback_status_label(FeedbackStatus.PENDING.value) == "待处理"
    assert feedback_status_label(FeedbackStatus.ADOPTED.value) == "已采纳"
    assert feedback_status_label(FeedbackStatus.REJECTED.value) == "不采纳"
    assert set(FEEDBACK_STATUS_LABELS) == {"pending", "adopted", "rejected"}
    assert feedback_resolution_label("question_edit") == "已修改题目"
    assert feedback_resolution_label("knowledge_edit") == "已调整考点"
    assert feedback_resolution_label("question_discarded") == "已废弃题目"
    assert feedback_resolution_label(None) is None
    assert set(FEEDBACK_RESOLUTION_LABELS) == {item.value for item in FeedbackResolution}


def test_description_validation_trims_and_requires_other_text() -> None:
    assert validate_description("wrong_answer", None) is None
    assert validate_description("wrong_answer", "   ") is None
    assert validate_description("wrong_answer", " 答案不对 ") == "答案不对"
    assert validate_description("other", " 其他说明 ") == "其他说明"
    with pytest.raises(ValueError, match="必须填写补充说明"):
        validate_description("other", None)
    with pytest.raises(ValueError, match="必须填写补充说明"):
        validate_description("other", "   ")
    with pytest.raises(ValueError, match="不能超过 500 字"):
        validate_description("wrong_answer", "字" * 501)
    assert validate_description("wrong_answer", "字" * 500) == "字" * 500
    assert normalize_resolution_note("  ") is None
    assert normalize_resolution_note(" 已修正 ") == "已修正"
    with pytest.raises(ValueError, match="处理说明不能超过 500 字"):
        normalize_resolution_note("字" * 501)


def test_feedbackable_and_suspend_rules() -> None:
    for status in ("auto_passed", "active", "suspended"):
        assert can_accept_feedback(status)
    for status in ("generating", "discarded", "unknown"):
        assert not can_accept_feedback(status)

    assert should_auto_suspend(
        question_status="active", feedback_count=3, threshold=3
    )
    assert should_auto_suspend(
        question_status="auto_passed", feedback_count=4, threshold=3
    )
    assert not should_auto_suspend(
        question_status="suspended", feedback_count=3, threshold=3
    )
    assert not should_auto_suspend(
        question_status="discarded", feedback_count=3, threshold=3
    )
    assert not should_auto_suspend(
        question_status="active", feedback_count=2, threshold=3
    )


def test_feedback_type_enum_values() -> None:
    assert {item.value for item in FeedbackType} == set(FEEDBACK_TYPE_LABELS)


def test_knowledge_selection_rules() -> None:
    primary = "11111111-1111-1111-1111-111111111111"
    linked = "22222222-2222-2222-2222-222222222222"
    from uuid import UUID

    primary_id, ids = validate_knowledge_selection(
        primary_id=UUID(primary),
        knowledge_point_ids=[UUID(linked), UUID(primary)],
    )
    assert primary_id == UUID(primary)
    assert len(ids) == 2

    with pytest.raises(FeedbackKnowledgeInvalid, match="至少选择一个考点"):
        validate_knowledge_selection(primary_id=UUID(primary), knowledge_point_ids=[])
    with pytest.raises(FeedbackKnowledgeInvalid, match="主考点必须包含"):
        validate_knowledge_selection(
            primary_id=UUID(primary), knowledge_point_ids=[UUID(linked)]
        )
    with pytest.raises(FeedbackKnowledgeInvalid, match="不能重复"):
        validate_knowledge_selection(
            primary_id=UUID(primary),
            knowledge_point_ids=[UUID(primary), UUID(primary)],
        )
    too_many = [
        UUID(f"00000000-0000-0000-0000-00000000000{index}")
        for index in range(1, 7)
    ]
    with pytest.raises(FeedbackKnowledgeInvalid, match="不能超过 5 个"):
        validate_knowledge_selection(
            primary_id=too_many[0], knowledge_point_ids=too_many
        )


def test_feedback_threshold_config_validation() -> None:
    assert Settings.require_feedback_suspend_threshold(1) == 1
    assert Settings.require_feedback_suspend_threshold(20) == 20
    for invalid in (0, 21):
        with pytest.raises(ValueError, match="1 到 20"):
            Settings.require_feedback_suspend_threshold(invalid)
