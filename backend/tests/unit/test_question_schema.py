from __future__ import annotations

from collections.abc import Mapping

import pytest
from pydantic import ValidationError

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import (
    AllowedKnowledgePoint,
    ChoiceOption,
    GeneratedQuestion,
    InvalidQuestionValue,
    QuestionAnswer,
    QuestionSource,
    QuestionStatus,
    QuestionType,
    QuestionVisibility,
    sanitize_model_text,
    validate_question_context,
)


def choice_options(count: int) -> list[ChoiceOption]:
    keys = "ABCDE"[:count]
    return [ChoiceOption(key=key, text=f"选项 {key}") for key in keys]


def single_choice_payload(**updates: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "type": QuestionType.SINGLE_CHOICE,
        "subject_code": "python",
        "knowledge_point_codes": ["loops.for"],
        "primary_knowledge_point_code": "loops.for",
        "difficulty": Difficulty.BASIC,
        "bloom_level": BloomLevel.UNDERSTAND,
        "stem": "以下哪个关键字用于提前结束整个循环？",
        "options": choice_options(4),
        "answer": QuestionAnswer(correct_keys=["A"]),
        "analysis": "break 会终止整个循环。",
        "error_cause_hint": "循环控制",
        "self_assessed_difficulty": Difficulty.BASIC,
    }
    payload.update(updates)
    return payload


def test_single_choice_requires_four_unique_options_and_one_valid_answer() -> None:
    question = GeneratedQuestion.model_validate(single_choice_payload())
    assert question.type is QuestionType.SINGLE_CHOICE
    assert question.answer.correct_keys == ["A"]

    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(options=choice_options(3))
        )
    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(answer=QuestionAnswer(correct_keys=["A", "B"]))
        )
    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(answer=QuestionAnswer(correct_keys=["E"]))
        )
    duplicate = choice_options(4)
    duplicate[1] = ChoiceOption(key="A", text="重复键")
    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(single_choice_payload(options=duplicate))


def test_multiple_choice_requires_four_or_five_options_and_multiple_answers() -> None:
    valid = GeneratedQuestion.model_validate(
        single_choice_payload(
            type=QuestionType.MULTIPLE_CHOICE,
            options=choice_options(5),
            answer=QuestionAnswer(correct_keys=["A", "C"]),
        )
    )
    assert len(valid.options) == 5

    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(
                type=QuestionType.MULTIPLE_CHOICE,
                options=choice_options(4),
                answer=QuestionAnswer(correct_keys=["A"]),
            )
        )
    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(
                type=QuestionType.MULTIPLE_CHOICE,
                options=choice_options(3),
                answer=QuestionAnswer(correct_keys=["A", "B"]),
            )
        )


def test_judge_uses_fixed_chinese_options_and_boolean_answer() -> None:
    valid = GeneratedQuestion.model_validate(
        single_choice_payload(
            type=QuestionType.JUDGE,
            options=[
                ChoiceOption(key="正确", text="正确"),
                ChoiceOption(key="错误", text="错误"),
            ],
            answer=QuestionAnswer(judge_value=False),
        )
    )
    assert valid.answer.judge_value is False

    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(
                type=QuestionType.JUDGE,
                options=choice_options(2),
                answer=QuestionAnswer(judge_value=True),
            )
        )
    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(
                type=QuestionType.JUDGE,
                options=[
                    ChoiceOption(key="正确", text="正确"),
                    ChoiceOption(key="错误", text="错误"),
                ],
                answer=QuestionAnswer(),
            )
        )


@pytest.mark.parametrize(
    "question_type",
    [QuestionType.FILL_BLANK, QuestionType.CODE_FILL],
)
def test_fill_types_require_at_least_one_equivalent_answer_per_blank(
    question_type: QuestionType,
) -> None:
    valid = GeneratedQuestion.model_validate(
        single_choice_payload(
            type=question_type,
            options=[],
            answer=QuestionAnswer(
                blank_answers=[["break", "Break"], ["终止循环"]]
            ),
        )
    )
    assert len(valid.answer.blank_answers) == 2

    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(
                type=question_type,
                options=[],
                answer=QuestionAnswer(blank_answers=[]),
            )
        )
    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(
                type=question_type,
                options=[],
                answer=QuestionAnswer(blank_answers=[[]]),
            )
        )


def test_short_answer_requires_three_to_five_reference_points() -> None:
    valid = GeneratedQuestion.model_validate(
        single_choice_payload(
            type=QuestionType.SHORT_ANSWER,
            options=[],
            answer=QuestionAnswer(
                reference_points=["说明定义", "给出条件", "解释结果"],
                reference_answer="完整参考答案文本",
            ),
        )
    )
    assert len(valid.answer.reference_points) == 3

    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(
                type=QuestionType.SHORT_ANSWER,
                options=[],
                answer=QuestionAnswer(
                    reference_points=["只有一点"],
                    reference_answer="完整参考答案文本",
                ),
            )
        )
    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(
                type=QuestionType.SHORT_ANSWER,
                options=choice_options(4),
                answer=QuestionAnswer(
                    reference_points=["要点一", "要点二", "要点三"],
                    reference_answer="完整参考答案文本",
                ),
            )
        )


def test_question_schema_rejects_system_fields_and_primary_outside_codes() -> None:
    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(
                primary_knowledge_point_code="loops.while"
            )
        )
    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            {**single_choice_payload(), "status": QuestionStatus.ACTIVE}
        )


def test_validate_question_context_checks_subject_kp_bloom_and_difficulty() -> None:
    question = GeneratedQuestion.model_validate(single_choice_payload())
    points: Mapping[str, AllowedKnowledgePoint] = {
        "loops.for": AllowedKnowledgePoint(
            code="loops.for",
            difficulty=Difficulty.BASIC,
            bloom_levels=(BloomLevel.UNDERSTAND, BloomLevel.APPLY),
        )
    }
    validate_question_context(question, subject_code="python", points=points)

    with pytest.raises(InvalidQuestionValue):
        validate_question_context(question, subject_code="java", points=points)
    with pytest.raises(InvalidQuestionValue):
        validate_question_context(
            question,
            subject_code="python",
            points={
                "loops.for": AllowedKnowledgePoint(
                    code="loops.for",
                    difficulty=Difficulty.ADVANCED,
                    bloom_levels=(BloomLevel.UNDERSTAND,),
                )
            },
        )
    with pytest.raises(InvalidQuestionValue):
        validate_question_context(
            question,
            subject_code="python",
            points={
                "loops.for": AllowedKnowledgePoint(
                    code="loops.for",
                    difficulty=Difficulty.BASIC,
                    bloom_levels=(BloomLevel.REMEMBER,),
                )
            },
        )
    with pytest.raises(InvalidQuestionValue):
        validate_question_context(question, subject_code="python", points={})


def test_sanitize_model_text_removes_controls_but_preserves_code_and_html_text() -> None:
    raw = "  比较 <tag> && a == b\x00\r\n下一行  "
    assert sanitize_model_text(raw) == "比较 <tag> && a == b\n下一行"


def test_question_enums_use_stable_database_values() -> None:
    assert [item.value for item in QuestionType] == [
        "single_choice",
        "multiple_choice",
        "judge",
        "fill_blank",
        "code_fill",
        "short_answer",
        "coding",
    ]
    assert [item.value for item in QuestionStatus] == [
        "generating",
        "auto_passed",
        "active",
        "suspended",
        "discarded",
    ]
    assert [item.value for item in QuestionVisibility] == ["private", "public"]
    assert [item.value for item in QuestionSource] == ["ai", "human", "import"]


def test_coding_requires_reference_answer_and_points() -> None:
    valid = GeneratedQuestion.model_validate(
        single_choice_payload(
            type=QuestionType.CODING,
            options=[],
            answer=QuestionAnswer(
                reference_points=["思路", "边界", "复杂度"],
                reference_answer="def solve(nums):\n    return sum(nums)",
            ),
        )
    )
    assert valid.type is QuestionType.CODING
    assert valid.answer.reference_answer.startswith("def solve")

    for answer in (
        QuestionAnswer(
            reference_points=["思路", "边界"],
            reference_answer="def solve(nums):\n    return sum(nums)",
        ),
        QuestionAnswer(
            reference_points=["思路", "边界", "复杂度"],
            reference_answer="",
        ),
        QuestionAnswer(
            correct_keys=["A"],
            reference_points=["思路", "边界", "复杂度"],
            reference_answer="def solve(nums):\n    return sum(nums)",
        ),
    ):
        with pytest.raises(ValidationError):
            GeneratedQuestion.model_validate(
                single_choice_payload(
                    type=QuestionType.CODING, options=[], answer=answer
                )
            )


def test_reference_answer_forbidden_on_objective_types() -> None:
    with pytest.raises(ValidationError):
        GeneratedQuestion.model_validate(
            single_choice_payload(
                answer=QuestionAnswer(
                    correct_keys=["A"], reference_answer="不应存在"
                )
            )
        )
