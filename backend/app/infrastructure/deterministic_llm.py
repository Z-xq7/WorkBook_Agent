"""供自动化测试使用的确定性 LLM 适配器。"""

from __future__ import annotations

import hashlib
import json
import re
from collections import deque

from app.application.llm_ports import (
    LlmMessage,
    LlmPermanentError,
    LlmResult,
    LlmServiceError,
    LlmUsage,
)
from app.core.config import Settings

_FIELD_PATTERN = re.compile(r"^([a-z_]+):\s*(.+)$", re.MULTILINE)


class DeterministicLlmProvider:
    def __init__(
        self,
        settings: Settings,
        *,
        failures: list[LlmServiceError] | None = None,
    ) -> None:
        self._settings = settings
        self._failures = deque(failures or [])

    async def chat(
        self,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        timeout_seconds: float,
    ) -> LlmResult:
        del temperature, response_format, timeout_seconds
        if self._failures:
            raise self._failures.popleft()

        joined = "\n".join(message.content for message in messages)
        fields = dict(_FIELD_PATTERN.findall(joined))
        digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()
        if feature in {"generate", "variant"}:
            text = self._generation_json(fields, digest)
        elif feature == "selfcheck":
            text = json.dumps(
                {
                    "answer_correct": True,
                    "answer_unique": True,
                    "kp_hit": True,
                    "issue": "",
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        elif feature == "scorecard":
            text = json.dumps(
                {
                    "scores": {
                        "answer_correctness": 4.8,
                        "solvability": 4.6,
                        "kp_hit": 4.5,
                    },
                    "total": 4.665,
                    "issue": "",
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        else:
            raise LlmPermanentError("确定性 LLM 假适配器不支持该功能")

        input_tokens = max(1, len(joined) // 2)
        output_tokens = max(1, len(text) // 2)
        return LlmResult(
            text=text,
            model=self._settings.llm_model,
            usage=LlmUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            ),
            latency_ms=0,
            provider_request_id=f"fake-{digest[:12]}",
        )

    @staticmethod
    def _generation_json(
        fields: dict[str, str],
        digest: str,
    ) -> str:
        subject_code = fields.get("subject_code", "python")
        primary = fields.get("primary_knowledge_point_code", "loops.for")
        difficulty = fields.get("difficulty", "basic")
        bloom_level = fields.get("bloom_level", "understand")
        question_index = fields.get("question_index", "1")
        question_type = fields.get("question_type", "single_choice")
        if question_type == "multiple_choice":
            stem = (
                f"多选题（第 {question_index} 题，{digest[:32]}）："
                f"围绕 {primary}，下列哪些选项同时成立？"
            )
        elif question_type == "judge":
            stem = (
                f"判断题（第 {question_index} 题，{digest[:32]}）："
                f"请判断这条关于 {primary} 的陈述：循环控制方式正确。"
            )
        elif question_type == "fill_blank":
            stem = (
                f"填空题（第 {question_index} 题，{digest[:32]}）："
                f"根据 {primary} 的规则，第一空填____，第二空填____。"
            )
        elif question_type == "code_fill":
            stem = (
                f"代码填空（第 {question_index} 题，{digest[:32]}）："
                f"补全程序片段，空格____处应填写____，以实现 {primary}。"
            )
        else:
            stem = (
                f"单选题（第 {question_index} 题，{digest[:32]}）："
                f"{primary} 相关概念中，哪一项表述正确？"
            )
        base: dict[str, object] = {
            "type": question_type,
            "subject_code": subject_code,
            "knowledge_point_codes": [primary],
            "primary_knowledge_point_code": primary,
            "difficulty": difficulty,
            "bloom_level": bloom_level,
            "stem": stem,
            "analysis": f"依据确定性教学规则完成校验，摘要 {digest[48:60]}。",
            "error_cause_hint": "概念理解",
            "self_assessed_difficulty": difficulty,
        }
        if question_type == "multiple_choice":
            base["options"] = [
                {"key": "A", "text": f"正确特征 {digest[0:12]}，与题目约束一致。"},
                {"key": "B", "text": f"另一正确特征 {digest[12:24]}，同样满足约束。"},
                {"key": "C", "text": f"干扰特征 {digest[24:36]}，条件不完整。"},
                {"key": "D", "text": f"干扰特征 {digest[36:48]}，适用范围错误。"},
            ]
            base["answer"] = {"correct_keys": ["A", "B"]}
        elif question_type == "judge":
            base["options"] = [
                {"key": "正确", "text": "判断为正确"},
                {"key": "错误", "text": "判断为错误"},
            ]
            base["answer"] = {"judge_value": True}
        elif question_type in {"fill_blank", "code_fill"}:
            first_value = "break" if question_type == "code_fill" else "1"
            second_value = "continue" if question_type == "code_fill" else "4"
            base["options"] = []
            base["answer"] = {
                "blank_answers": [[first_value], [second_value]],
            }
        else:
            base["options"] = [
                {"key": "A", "text": f"正确特征 {digest[0:12]}，与题目约束一致。"},
                {"key": "B", "text": f"干扰特征 {digest[12:24]}，偏离题目约束。"},
                {"key": "C", "text": f"干扰特征 {digest[24:36]}，条件不完整。"},
                {"key": "D", "text": f"干扰特征 {digest[36:48]}，适用范围错误。"},
            ]
            base["answer"] = {"correct_keys": ["A"]}
        return json.dumps(base, ensure_ascii=False, sort_keys=True)

    async def close(self) -> None:
        return None
