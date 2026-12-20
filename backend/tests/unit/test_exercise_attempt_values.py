from app.application.exercise_ports import SubmittedAnswerView


def test_whitespace_equivalent_answer_is_semantically_empty() -> None:
    assert SubmittedAnswerView(keys=("",), blanks=("   ",), text="  ").is_empty()
    assert not SubmittedAnswerView(keys=("A",)).is_empty()
    assert not SubmittedAnswerView(judge_value=False).is_empty()
    assert not SubmittedAnswerView(blanks=("输出",)).is_empty()
