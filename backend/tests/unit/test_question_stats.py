"""题库质量统计领域规则单元测试。"""

from __future__ import annotations

from app.domain.knowledge import Difficulty
from app.domain.question_feedback import FeedbackType
from app.domain.question_stats import (
    DIFFICULTY_LABELS,
    DIFFICULTY_ORDER,
    FEEDBACK_TOP_LIMIT,
    POOL_STATUSES,
    QUESTION_STATUS_LABELS,
    SOURCE_LABELS,
    SOURCE_ORDER,
    STATUS_ORDER,
    STEM_PREVIEW_LENGTH,
    pick_top_feedback_type,
    preview_stem,
    question_type_label,
)
from app.domain.questions import QuestionSource, QuestionStatus, QuestionType


def test_labels_and_fixed_orders_cover_all_values() -> None:
    assert [value.value for value in STATUS_ORDER] == [
        "generating",
        "auto_passed",
        "active",
        "suspended",
        "discarded",
    ]
    assert [value.value for value in DIFFICULTY_ORDER] == [
        "basic",
        "intermediate",
        "advanced",
    ]
    assert [value.value for value in SOURCE_ORDER] == ["ai", "human", "import"]
    assert set(QUESTION_STATUS_LABELS) == {value.value for value in QuestionStatus}
    assert set(DIFFICULTY_LABELS) == {value.value for value in Difficulty}
    assert set(SOURCE_LABELS) == {value.value for value in QuestionSource}
    assert [value.value for value in POOL_STATUSES] == [
        "auto_passed",
        "active",
        "suspended",
    ]
    assert FEEDBACK_TOP_LIMIT == 10
    assert STEM_PREVIEW_LENGTH == 80


def test_preview_stem_trims_and_truncates() -> None:
    assert preview_stem("  循环结构题  ") == "循环结构题"
    exact = "题" * 80
    assert preview_stem(exact) == exact
    longer = "题" * 81
    assert preview_stem(longer) == "题" * 80 + "…"
    assert preview_stem(f"  {longer}  ") == "题" * 80 + "…"


def test_pick_top_feedback_type_prefers_count_then_declaration_order() -> None:
    assert pick_top_feedback_type({}) is None
    assert pick_top_feedback_type({"wrong_answer": 0}) is None
    assert (
        pick_top_feedback_type(
            {
                FeedbackType.WRONG_ANSWER.value: 1,
                FeedbackType.AMBIGUOUS_STEM.value: 3,
            }
        )
        == "ambiguous_stem"
    )
    assert (
        pick_top_feedback_type(
            {
                FeedbackType.OTHER.value: 2,
                FeedbackType.WRONG_ANSWER.value: 2,
            }
        )
        == "wrong_answer"
    )
    assert (
        pick_top_feedback_type(
            {
                FeedbackType.OTHER.value: 2,
                FeedbackType.WRONG_KNOWLEDGE_POINT.value: 2,
            }
        )
        == "wrong_knowledge_point"
    )


def test_question_type_label_covers_all_types() -> None:
    assert question_type_label(QuestionType.SHORT_ANSWER.value) == "简答题"
    assert question_type_label(QuestionType.CODE_FILL.value) == "代码填空题"
    assert question_type_label("unknown") == "unknown"


def test_trend_constants_and_gate_labels() -> None:
    from app.domain.question_stats import (
        DEFAULT_TREND_WINDOW_DAYS,
        GENERATE_GATE_LABELS,
        GENERATE_GATE_ORDER,
        REVIEW_PASS_ACTIONS,
        REVIEW_REJECT_ACTIONS,
        TREND_WINDOW_DAYS,
        generate_gate_label,
    )
    from app.domain.review import ReviewAction

    assert TREND_WINDOW_DAYS == (7, 30)
    assert DEFAULT_TREND_WINDOW_DAYS == 7
    assert GENERATE_GATE_ORDER == (
        "schema",
        "dedup",
        "selfcheck",
        "scorecard",
        "llm",
        "timeout",
    )
    assert set(GENERATE_GATE_LABELS) == set(GENERATE_GATE_ORDER)
    assert generate_gate_label("schema") == "格式校验"
    assert generate_gate_label("custom_gate") == "custom_gate"
    assert generate_gate_label("  ") == "其他"

    audited = set(REVIEW_PASS_ACTIONS) | set(REVIEW_REJECT_ACTIONS)
    assert audited == {f"question.{action.value}" for action in ReviewAction}
    assert not set(REVIEW_PASS_ACTIONS) & set(REVIEW_REJECT_ACTIONS)
