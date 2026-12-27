"""参考评分领域规则与提示词单元测试。"""

from __future__ import annotations

import json

import pytest

from app.application.llm_ports import LlmMessage
from app.application.reference_grade_prompts import (
    REFERENCE_GRADE_PROMPT_VERSION,
    build_reference_grade_messages,
)
from app.core.config import Settings
from app.domain.questions import QuestionType
from app.domain.reference_grade import (
    InvalidReferenceGradeOutput,
    ReferencePointHit,
    compute_point_hits,
    parse_reference_grade_output,
    score_passed,
    score_ratio,
)
from app.infrastructure.deterministic_llm import DeterministicLlmProvider


def test_parse_reference_grade_output_accepts_integer_score() -> None:
    parsed = parse_reference_grade_output(
        json.dumps({"score": 4, "reason": "要点覆盖完整"}, ensure_ascii=False)
    )
    assert parsed.score == 4
    assert parsed.reason == "要点覆盖完整"


@pytest.mark.parametrize(
    "raw",
    [
        '{"score": 4.5, "reason": "小数"}',
        '{"score": 6, "reason": "越界"}',
        '{"score": -1, "reason": "越界"}',
        '{"score": true, "reason": "布尔"}',
        '{"score": 3, "reason": ""}',
        '{"score": 3, "reason": "理由", "extra": 1}',
        '{"score": 3}',
        "not json",
    ],
)
def test_parse_reference_grade_output_rejects_invalid_payload(raw: str) -> None:
    with pytest.raises(InvalidReferenceGradeOutput):
        parse_reference_grade_output(raw)


def test_score_mapping_and_passing_line() -> None:
    assert score_passed(3) is True
    assert score_passed(2) is False
    assert score_ratio(5) == 1.0
    assert score_ratio(4) == 0.8
    assert score_ratio(1) == 0.2
    with pytest.raises(ValueError):
        score_ratio(6)


def test_point_hits_use_similarity_threshold_and_rounding() -> None:
    student = (1.0, 0.0)
    points = ["命中要点", "未命中要点", "零向量要点"]
    vectors = [
        (0.6, 0.8),  # 相似度 0.6 -> 命中
        (0.0, 1.0),  # 相似度 0 -> 未命中
        (0.0, 0.0),  # 零向量 -> 0 -> 未命中
    ]
    hits = compute_point_hits(student, vectors, points, threshold=0.6)
    assert [hit.hit for hit in hits] == [True, False, False]
    assert [hit.similarity for hit in hits] == [0.6, 0.0, 0.0]
    assert hits[0].text == "命中要点"


def test_point_hits_validate_vectors_and_threshold() -> None:
    with pytest.raises(ValueError):
        compute_point_hits((1.0,), [], ["要点"], threshold=0.6)
    with pytest.raises(ValueError):
        compute_point_hits((1.0,), [(1.0, 2.0)], ["要点"], threshold=0.6)
    with pytest.raises(ValueError):
        compute_point_hits((1.0,), [(1.0,)], ["要点"], threshold=1.2)


def test_reference_grade_prompt_contains_reference_and_student_answer() -> None:
    messages = build_reference_grade_messages(
        question_type=QuestionType.CODING,
        stem="请编写函数 sum_even(nums)",
        reference_answer="def sum_even(nums):\n    return sum(nums)",
        points=(
            ReferencePointHit(text="遍历并判断偶数", hit=True, similarity=0.9),
            ReferencePointHit(text="处理空列表", hit=False, similarity=0.2),
        ),
        student_text="def sum_even(nums):\n    return 0",
    )
    assert len(messages) == 2
    assert isinstance(messages[0], LlmMessage)
    assert "不执行" in messages[0].content or "不得运行" in messages[0].content
    user = messages[1].content
    assert "【题型】代码编写题" in user
    assert "请编写函数 sum_even(nums)" in user
    assert "【参考要点】" in user
    assert "遍历并判断偶数（语义相似度 0.900，命中）" in user
    assert "处理空列表（语义相似度 0.200，未命中）" in user
    assert "【参考代码】" in user
    assert "【学生作答】" in user
    assert "def sum_even(nums):\n    return 0" in user
    assert REFERENCE_GRADE_PROMPT_VERSION == "reference_grade.v1"


@pytest.mark.asyncio
async def test_deterministic_llm_reference_grade_outputs() -> None:
    settings = Settings(
        database_url="postgresql+asyncpg://u:p@127.0.0.1:5432/db",
        jwt_secret="x" * 32,
        refresh_hmac_secret="y" * 32,
        llm_provider="deterministic_fake",
        embedding_provider="deterministic_fake",
    )
    provider = DeterministicLlmProvider(settings)
    good = await provider.chat(
        feature="reference_grade",
        messages=(
            LlmMessage("system", "评分"),
            LlmMessage(
                "user",
                "【学生作答】\n函数遍历列表并累加偶数\n【输出要求】\nJSON",
            ),
        ),
        temperature=0.0,
        response_format={"type": "json_object"},
        timeout_seconds=10,
    )
    good_payload = json.loads(good.text)
    assert good_payload["score"] == 4
    assert good_payload["reason"]

    poor = await provider.chat(
        feature="reference_grade",
        messages=(
            LlmMessage("system", "评分"),
            LlmMessage("user", "【学生作答】\n不知道\n【输出要求】\nJSON"),
        ),
        temperature=0.0,
        response_format={"type": "json_object"},
        timeout_seconds=10,
    )
    poor_payload = json.loads(poor.text)
    assert poor_payload["score"] == 2
    assert poor_payload["reason"]
