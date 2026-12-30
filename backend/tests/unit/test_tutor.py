from __future__ import annotations

import pytest

from app.application.llm_ports import LlmMessage
from app.application.tutor_prompts import (
    build_tutor_ask_messages,
    build_tutor_explain_messages,
    build_tutor_hint_messages,
    tutor_context_hash,
)
from app.core.config import Settings
from app.domain.tutor import (
    TutorHintLevelExhausted,
    TutorHintLocked,
    TutorNotAvailable,
    decide_hint_level,
    hint_level_name,
    resolve_mode,
)
from app.infrastructure.deterministic_llm import DeterministicLlmProvider

ANSWER_MARKER = "只有正确选项A包含的独特答案标记XYZ"
ANALYSIS_MARKER = "独特解析标记解析内容QWE"


def detail() -> dict[str, object]:
    return {
        "question_id": "11111111-1111-1111-1111-111111111111",
        "type": "single_choice",
        "stem": "关于循环结构的说法哪项正确？",
        "options": [
            {"key": "A", "text": "选项 A 描述"},
            {"key": "B", "text": "选项 B 描述"},
        ],
        "answer": {"correct_keys": ["A"], "note": ANSWER_MARKER},
        "analysis": ANALYSIS_MARKER,
        "difficulty": "basic",
        "bloom_level": "understand",
        "knowledge_point_codes": ["loops.for"],
        "primary_knowledge_point_code": "loops.for",
        "primary_knowledge_point_name": "for 循环",
        "knowledge_point_names": {"loops.for": "for 循环"},
        "subject_name": "Python 程序设计",
    }


EVIDENCE = [
    {
        "chunk_id": "chunk-1",
        "document_title": "循环结构讲义",
        "page": 3,
        "snippet": "for 循环按顺序遍历可迭代对象。",
    }
]


def joined(messages: tuple[LlmMessage, ...]) -> str:
    return "\n".join(message.content for message in messages)


def test_resolve_mode_uses_current_exercise_status() -> None:
    assert resolve_mode("ongoing") == "hint"
    assert resolve_mode("submitted") == "explain"
    # 进行中的练习里已有作答记录的题进入完整讲解。
    assert resolve_mode("ongoing", item_answered=True) == "explain"
    assert resolve_mode("submitted", item_answered=False) == "explain"
    for status in ("preparing", "abandoned"):
        with pytest.raises(TutorNotAvailable) as error:
            resolve_mode(status)
        assert error.value.code == "TUTOR_NOT_AVAILABLE"


def test_decide_hint_level_progression_and_locks() -> None:
    assert decide_hint_level(requested_level=None, unlocked_levels=frozenset()) == (
        1,
        False,
    )
    assert decide_hint_level(
        requested_level=None, unlocked_levels=frozenset({1})
    ) == (2, False)
    assert decide_hint_level(
        requested_level=2, unlocked_levels=frozenset({1, 2})
    ) == (2, True)
    assert decide_hint_level(
        requested_level=3, unlocked_levels=frozenset({1, 2})
    ) == (3, False)
    with pytest.raises(TutorHintLocked):
        decide_hint_level(requested_level=3, unlocked_levels=frozenset({1}))
    with pytest.raises(TutorHintLevelExhausted):
        decide_hint_level(
            requested_level=None, unlocked_levels=frozenset({1, 2, 3})
        )
    with pytest.raises(TutorHintLocked):
        decide_hint_level(requested_level=4, unlocked_levels=frozenset({1, 2, 3}))
    assert hint_level_name(1) == "方向引导"
    assert hint_level_name(2) == "关键步骤"
    assert hint_level_name(3) == "具体线索"


def test_hint_prompts_never_include_answer_or_analysis() -> None:
    for level in (1, 2, 3):
        messages = build_tutor_hint_messages(
            detail=detail(),
            evidence=EVIDENCE,
            level=level,
            previous_hints=((1, "上一级提示内容"),) if level > 1 else (),
        )
        text = joined(messages)
        assert "【参考答案】" not in text
        assert "【解析】" not in text
        assert ANSWER_MARKER not in text
        assert ANALYSIS_MARKER not in text
        assert f"L{level}" in text
        assert "循环结构讲义" in text
        if level > 1:
            assert "上一级提示内容" in text


def test_explain_prompt_includes_answer_and_analysis() -> None:
    text = joined(build_tutor_explain_messages(detail=detail(), evidence=EVIDENCE))
    assert "【参考答案】" in text
    assert "【解析】" in text
    assert ANSWER_MARKER in text
    assert ANALYSIS_MARKER in text


def test_ask_prompt_isolated_by_mode() -> None:
    hint_text = joined(
        build_tutor_ask_messages(
            detail=detail(),
            evidence=EVIDENCE,
            mode="hint",
            hint_level=2,
            unlocked_hints=((1, "方向提示"), (2, "关键步骤")),
            explain_content=None,
            followups=(("举个例子", "上一个提示回答"),),
            user_content="这一步为什么？",
        )
    )
    assert "【参考答案】" not in hint_text
    assert "【解析】" not in hint_text
    assert ANSWER_MARKER not in hint_text
    assert ANALYSIS_MARKER not in hint_text
    assert "【学习者追问】这一步为什么？" in hint_text
    assert "上一个提示回答" in hint_text

    explain_text = joined(
        build_tutor_ask_messages(
            detail=detail(),
            evidence=EVIDENCE,
            mode="explain",
            hint_level=1,
            unlocked_hints=(),
            explain_content="已有完整讲解内容",
            followups=(("再讲一遍", "上一轮完整回答"),),
            user_content="再讲一遍",
        )
    )
    assert "【参考答案】" in explain_text
    assert ANSWER_MARKER in explain_text
    assert "已有完整讲解内容" in explain_text
    assert "上一轮完整回答" in explain_text


def test_context_hash_changes_with_context_but_is_stable() -> None:
    base = dict(
        question_id="11111111-1111-1111-1111-111111111111",
        question_version=1,
        mode="hint",
        kind="hint",
        level=1,
        user_content="",
        history=(),
        base_content="",
        evidence=EVIDENCE,
        degraded=False,
    )
    first = tutor_context_hash(**base)
    assert tutor_context_hash(**base) == first
    assert (
        tutor_context_hash(**{**base, "question_digest": "digest-a"})
        != tutor_context_hash(**{**base, "question_digest": "digest-b"})
    )
    assert tutor_context_hash(**{**base, "level": 2}) != first
    assert tutor_context_hash(**{**base, "question_version": 2}) != first
    assert tutor_context_hash(**{**base, "user_content": "举个例子"}) != first
    assert tutor_context_hash(**{**base, "degraded": True}) != first
    assert (
        tutor_context_hash(
            **{**base, "history": (("追问", "回答"),)}
        )
        != first
    )
    assert (
        tutor_context_hash(
            **{**base, "evidence": [{**EVIDENCE[0], "snippet": "不同片段"}]}
        )
        != first
    )


@pytest.mark.asyncio
async def test_deterministic_tutor_outputs_are_level_specific_and_safe() -> None:
    provider = DeterministicLlmProvider(Settings.load())
    hints: list[str] = []
    for level, marker in ((1, "方向引导"), (2, "关键步骤"), (3, "具体线索")):
        result = await provider.chat(
            feature="tutor_hint",
            messages=(
                LlmMessage("system", "渐进提示"),
                LlmMessage("user", f"【提示层级】L{level}\n题干内容"),
            ),
            temperature=0.2,
            response_format=None,
            timeout_seconds=5,
        )
        hints.append(result.text)
        assert marker in result.text
        assert ANSWER_MARKER not in result.text
        assert ANALYSIS_MARKER not in result.text
    assert len(set(hints)) == 3

    explain = await provider.chat(
        feature="tutor_explain",
        messages=(
            LlmMessage("system", "完整讲解"),
            LlmMessage(
                "user",
                f"【参考答案】{ANSWER_MARKER}\n【解析】{ANALYSIS_MARKER}\n【参考资料】无",
            ),
        ),
        temperature=0.2,
        response_format=None,
        timeout_seconds=5,
    )
    assert ANSWER_MARKER in explain.text
    assert ANALYSIS_MARKER in explain.text

    hint_ask = await provider.chat(
        feature="tutor_ask",
        messages=(
            LlmMessage("system", "追问提示"),
            LlmMessage("user", "【当前模式】hint\n【学习者追问】这一步为什么？"),
        ),
        temperature=0.2,
        response_format=None,
        timeout_seconds=5,
    )
    assert "追问提示" in hint_ask.text
    assert ANSWER_MARKER not in hint_ask.text

    explain_ask = await provider.chat(
        feature="tutor_ask",
        messages=(
            LlmMessage("system", "追问讲解"),
            LlmMessage(
                "user",
                f"【学习者追问】这一步为什么？\n【参考答案】{ANSWER_MARKER}\n"
                f"【解析】{ANALYSIS_MARKER}\n【参考资料】无",
            ),
        ),
        temperature=0.2,
        response_format=None,
        timeout_seconds=5,
    )
    assert "追问讲解" in explain_ask.text
    assert ANSWER_MARKER in explain_ask.text


def test_tutor_limits_settings_validation() -> None:
    base = Settings.load()
    assert base.tutor_exercise_limit == 10
    assert base.tutor_followup_limit == 5
    with pytest.raises(ValueError):
        Settings.require_tutor_exercise_limit(0)
    with pytest.raises(ValueError):
        Settings.require_tutor_followup_limit(11)
