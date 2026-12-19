from __future__ import annotations

import json

import pytest

from app.application.llm_ports import (
    LlmMessage,
    LlmTransientError,
)
from app.core.config import Settings
from app.infrastructure.deterministic_llm import DeterministicLlmProvider


def messages(feature: str) -> tuple[LlmMessage, ...]:
    return (
        LlmMessage("system", "只输出 JSON"),
        LlmMessage(
            "user",
            "\n".join(
                [
                    "subject_code: python",
                    "primary_knowledge_point_code: loops.break",
                    "difficulty: basic",
                    "bloom_level: understand",
                    "question_index: 1",
                    f"feature: {feature}",
                ]
            ),
        ),
    )


@pytest.mark.asyncio
async def test_returns_stable_valid_generation_selfcheck_and_scorecard_json() -> None:
    provider = DeterministicLlmProvider(Settings.load())

    first = await provider.chat(
        feature="generate",
        messages=messages("generate"),
        temperature=0.7,
        response_format={"type": "json_object"},
        timeout_seconds=20,
    )
    second = await provider.chat(
        feature="generate",
        messages=messages("generate"),
        temperature=0.7,
        response_format={"type": "json_object"},
        timeout_seconds=20,
    )
    generated = json.loads(first.text)
    assert first.text == second.text
    assert generated["type"] == "single_choice"
    assert generated["subject_code"] == "python"
    assert generated["primary_knowledge_point_code"] == "loops.break"
    assert generated["bloom_level"] == "understand"
    assert len(generated["options"]) == 4
    assert generated["answer"]["correct_keys"] == ["A"]

    selfcheck = json.loads(
        (
            await provider.chat(
                feature="selfcheck",
                messages=messages("selfcheck"),
                temperature=0.0,
                response_format={"type": "json_object"},
                timeout_seconds=20,
            )
        ).text
    )
    assert selfcheck == {
        "answer_correct": True,
        "answer_unique": True,
        "kp_hit": True,
        "issue": "",
    }

    scorecard = json.loads(
        (
            await provider.chat(
                feature="scorecard",
                messages=messages("scorecard"),
                temperature=0.0,
                response_format={"type": "json_object"},
                timeout_seconds=20,
            )
        ).text
    )
    assert set(scorecard["scores"]) == {"answer_correctness", "solvability", "kp_hit"}
    assert min(scorecard["scores"].values()) >= 4.0


@pytest.mark.asyncio
async def test_can_inject_one_transient_failure_for_retry_tests() -> None:
    provider = DeterministicLlmProvider(
        Settings.load(),
        failures=[LlmTransientError("暂时不可用")],
    )

    with pytest.raises(LlmTransientError):
        await provider.chat(
            feature="generate",
            messages=messages("generate"),
            temperature=0.7,
            response_format={"type": "json_object"},
            timeout_seconds=20,
        )

    result = await provider.chat(
        feature="generate",
        messages=messages("generate"),
        temperature=0.7,
        response_format={"type": "json_object"},
        timeout_seconds=20,
    )
    assert json.loads(result.text)["type"] == "single_choice"
    assert result.usage is not None
    assert result.usage.input_tokens > 0
    assert result.usage.output_tokens > 0
