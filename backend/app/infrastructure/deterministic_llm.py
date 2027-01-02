"""供自动化测试使用的确定性 LLM 适配器。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from collections import deque
from collections.abc import AsyncIterator

from app.application.llm_ports import (
    LlmMessage,
    LlmPermanentError,
    LlmResult,
    LlmServiceError,
    LlmStreamChunk,
    LlmToolCall,
    LlmUsage,
)
from app.core.config import Settings

_FIELD_PATTERN = re.compile(r"^([a-z_]+):\s*(.+)$", re.MULTILINE)
_UUID_PATTERN = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_SUBJECT_PATTERN = re.compile(r"课程代码：([a-z0-9._-]+)")
_KP_PATTERN = re.compile(r"([a-z][a-z0-9._-]*)（([^）]+)）")
_COUNT_PATTERN = re.compile(r"(\d+)\s*道")


_ASSISTANT_CAPABILITY_TEXT = """## 我可以帮你

我可以在**课程学习范围**内直接回答问题，也能帮你查询学习数据、生成练习。

- **查询学习情况**：看薄弱考点、错题、今日复习和近 7 天报告。
- **讲解题目**：已作答的题给完整解析，未作答的题只给方向提示。
- **梳理知识点**：按课程考点讲解概念、给学习建议。
- **制定学习计划**：按薄弱点排 3—7 天的学习安排。
- **生成练习与组卷**：生成练习题，或导出 `pdf` / `word` / `markdown` 练习册（操作前会先请你确认）。

### 怎么开始

1. 直接输入课程问题，例如「解释一下 for 循环的执行顺序」。
2. 需要查数据或生成内容时告诉我课程或考点名称。
3. 涉及生成、组卷等操作时，我会先弹确认卡片再执行。"""


STREAM_CHUNK_CHARS = 6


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
        tools: tuple[dict[str, object], ...] | None = None,
        tool_choice: str | dict[str, object] | None = None,
        max_tokens: int | None = None,
    ) -> LlmResult:
        del temperature, response_format, timeout_seconds, tool_choice, max_tokens
        if self._failures:
            raise self._failures.popleft()

        joined = "\n".join(message.content for message in messages)
        fields = dict(_FIELD_PATTERN.findall(joined))
        digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()
        if feature == "assistant":
            text, tool_calls = self._assistant_result(messages, digest, tools)
            input_tokens = max(1, len(joined) // 2)
            output_tokens = max(1, (len(text) + sum(len(c.arguments) for c in tool_calls)) // 2)
            return LlmResult(
                text=text,
                model=self._settings.assistant_llm_model,
                usage=LlmUsage(
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                ),
                latency_ms=0,
                provider_request_id=f"fake-{digest[:12]}",
                tool_calls=tool_calls,
            )
        if feature == "assistant_summary":
            text = self._summary_result(joined, digest)
            input_tokens = max(1, len(joined) // 2)
            output_tokens = max(1, len(text) // 2)
            return LlmResult(
                text=text,
                model=self._settings.assistant_llm_model,
                usage=LlmUsage(
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                ),
                latency_ms=0,
                provider_request_id=f"fake-{digest[:12]}",
            )
        if feature == "explain":
            text = self._explain_result(joined, digest)
        elif feature in {"tutor_hint", "tutor_explain", "tutor_ask"}:
            text = self._tutor_result(feature, joined, digest)
        elif feature == "reference_grade":
            text = self._reference_grade_result(joined)
        elif feature in {"generate", "variant"}:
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

    async def chat_stream(
        self,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        timeout_seconds: float,
        tools: tuple[dict[str, object], ...] | None = None,
        tool_choice: str | dict[str, object] | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[LlmStreamChunk]:
        """确定性伪流式：先算出完整结果，再按固定字数分片吐出文本。"""

        result = await self.chat(
            feature=feature,
            messages=messages,
            temperature=temperature,
            response_format=response_format,
            timeout_seconds=timeout_seconds,
            tools=tools,
            tool_choice=tool_choice,
            max_tokens=max_tokens,
        )
        text = result.text
        for start in range(0, len(text), STREAM_CHUNK_CHARS):
            await asyncio.sleep(0)
            yield LlmStreamChunk(delta=text[start : start + STREAM_CHUNK_CHARS])
        await asyncio.sleep(0)
        yield LlmStreamChunk(result=result)

    @staticmethod
    def _summary_result(joined: str, digest: str) -> str:
        continued = "【已有摘要】" in joined
        pending = (
            joined.split("【待压缩的早期会话】", 1)[1]
            if "【待压缩的早期会话】" in joined
            else ""
        )
        user_lines = [line for line in pending.splitlines() if line.startswith("用户：")]
        prefix = "延续既有摘要继续跟进" if continued else "开始记录"
        return (
            f"会话纪要：用户围绕课程学习与练习提问，{prefix}薄弱考点与待办练习；"
            f"已整理 {len(user_lines)} 条早期用户消息（摘要 {digest[:8]}）。"
        )

    @staticmethod
    def _tutor_result(feature: str, joined: str, digest: str) -> str:
        if feature == "tutor_hint":
            level_match = re.search(r"【提示层级】\s*L([123])", joined)
            level = level_match.group(1) if level_match else "1"
            if level == "3":
                return (
                    "具体线索（L3）：注意题干中的限定条件与边界情况，"
                    "先排除与规则明显矛盾的表述，再检查剩余选项或空格是否满足全部条件；"
                    f"最终结论请自行判断（线索摘要 {digest[:6]}）。"
                )
            if level == "2":
                return (
                    "关键步骤（L2）：第一步圈画题干条件与考查对象，"
                    "第二步对照相关规则逐一判断选项或空格，第三步回到题干验证约束是否全部满足；"
                    f"这里不给出最终结论（步骤摘要 {digest[:6]}）。"
                )
            return (
                "方向引导（L1）：先回忆该题考查的核心概念与题干限制，"
                "想一想可以从哪个知识点切入，暂不展开具体步骤与结论"
                f"（引导摘要 {digest[:6]}）。"
            )
        if feature == "tutor_explain":
            return DeterministicLlmProvider._explain_result(joined, digest)
        if "【参考答案】" in joined:
            answer = DeterministicLlmProvider._section(
                joined, "【参考答案】", "【解析】"
            )
            analysis = DeterministicLlmProvider._section(
                joined, "【解析】", "【参考资料】"
            )
            return (
                f"追问讲解：结合参考答案（{answer}），"
                f"这样判断的依据是：{analysis or '按题目约束逐步核对'}。"
            )
        return (
            "追问提示：围绕你的问题，建议先回到题干条件与涉及考点，"
            "按步骤自行核对每个选项或空格是否满足约束；这里只给思路提示，"
            f"不直接给出答案（追问摘要 {digest[:6]}）。"
        )

    @staticmethod
    def _reference_grade_result(joined: str) -> str:
        answer = DeterministicLlmProvider._section(
            joined, "【学生作答】", "【输出要求】"
        )
        if not answer or any(keyword in answer for keyword in ("不知道", "不会")):
            score = 2
            reason = "作答未覆盖主要参考要点，建议对照参考要点补充完整。"
        else:
            score = 4
            reason = "作答覆盖了主要参考要点，表述基本准确。"
        return json.dumps(
            {"score": score, "reason": reason},
            ensure_ascii=False,
            sort_keys=True,
        )

    @staticmethod
    def _section(joined: str, start: str, end: str) -> str:
        index = joined.find(start)
        if index < 0:
            return ""
        content = joined[index + len(start) :]
        if end in content:
            content = content.split(end, 1)[0]
        return content.strip()

    @staticmethod
    def _explain_result(joined: str, digest: str) -> str:
        if "【参考答案】" not in joined:
            return (
                "方向提示：先回顾题目涉及的核心概念与条件，再逐一核对每个选项或空格，"
                f"尝试自己写出推理过程（提示摘要 {digest[:6]}）。"
            )

        def section(start: str, end: str | None) -> str:
            index = joined.find(start)
            if index < 0:
                return ""
            content = joined[index + len(start) :]
            if end is not None and end in content:
                content = content.split(end, 1)[0]
            return content.strip()

        answer = section("【参考答案】", "【解析】")
        analysis = section("【解析】", "【参考资料】")
        return f"完整讲解：{answer} 解析：{analysis}".strip()

    def _assistant_result(
        self,
        messages: tuple[LlmMessage, ...],
        digest: str,
        tools: tuple[dict[str, object], ...] | None,
    ) -> tuple[str, tuple[LlmToolCall, ...]]:
        available_tools: set[str] = set()
        for tool in tools or ():
            if not isinstance(tool, dict):
                continue
            function = tool.get("function")
            if isinstance(function, dict):
                name = function.get("name")
                if isinstance(name, str):
                    available_tools.add(name)
        last = messages[-1] if messages else LlmMessage("user", "")
        if last.role == "tool":
            summary = last.content.strip()
            if len(summary) > 700:
                summary = summary[:700] + "…"
            return f"已根据查询结果整理如下：{summary}", ()
        user_text = ""
        for message in reversed(messages):
            if message.role == "user":
                user_text = message.content.strip()
                break
        if not user_text:
            return "", ()
        system_text = "\n".join(
            message.content for message in messages if message.role == "system"
        )
        lower = user_text.lower()
        if any(
            keyword in user_text
            for keyword in (
                "你能做什么",
                "你可以帮我做什么",
                "可以帮我做什么",
                "能帮我做什么",
                "你能帮我什么",
                "有什么功能",
                "怎么用",
            )
        ):
            return _ASSISTANT_CAPABILITY_TEXT, ()
        call_id = f"fakecall-{digest[:24]}"

        def call(name: str, arguments: dict[str, object]) -> tuple[str, tuple[LlmToolCall, ...]]:
            if available_tools and name not in available_tools:
                return "", ()
            return (
                "",
                (
                    LlmToolCall(
                        id=call_id,
                        name=name,
                        arguments=json.dumps(arguments, ensure_ascii=False, sort_keys=True),
                    ),
                ),
            )

        if "讲解" in user_text or "解释" in user_text:
            match = _UUID_PATTERN.search(user_text)
            if match is not None:
                return call("explain_question", {"question_id": match.group(0)})
        if "变式" in user_text or "错题重练" in user_text:
            match = _UUID_PATTERN.search(user_text)
            if match is None:
                match = _UUID_PATTERN.search(system_text)
            if match is not None:
                return call("generate_variants", {"wrong_id": match.group(0)})
        if "组卷" in user_text or "导出练习册" in user_text:
            subject_code = self._subject_code(system_text)
            if subject_code:
                arguments: dict[str, object] = {"subject_code": subject_code}
                count = _COUNT_PATTERN.search(user_text)
                if count is not None:
                    arguments["total_count"] = max(5, min(30, int(count.group(1))))
                if "只要 word" in lower or "仅 word" in lower or "仅word" in lower:
                    arguments["formats"] = ["docx"]
                elif "只要 pdf" in lower or "仅 pdf" in lower or "仅pdf" in lower:
                    arguments["formats"] = ["pdf"]
                elif (
                    "只要 markdown" in lower
                    or "仅 markdown" in lower
                    or "仅markdown" in lower
                    or "只要 md" in lower
                ):
                    arguments["formats"] = ["markdown"]
                return call("build_workbook", arguments)
        if "生成" in user_text or "出题" in user_text or "练习题" in user_text:
            subject_code = self._subject_code(system_text)
            if subject_code:
                arguments = {"subject_code": subject_code}
                count = _COUNT_PATTERN.search(user_text)
                arguments["total_count"] = (
                    max(5, min(20, int(count.group(1)))) if count is not None else 10
                )
                kp_codes = [
                    code
                    for code, name in self._kp_catalog(system_text, subject_code)
                    if name and name in user_text
                ]
                if kp_codes:
                    arguments["knowledge_point_codes"] = kp_codes[:5]
                return call("generate_exercise", arguments)
        if any(
            keyword in user_text
            for keyword in ("学习计划", "一周计划", "周计划", "复习计划")
        ):
            plan_args: dict[str, object] = {}
            subject_code = self._subject_code(system_text)
            if subject_code:
                plan_args["subject_code"] = subject_code
            if re.search(r"(三天|3\s*天)", user_text):
                plan_args["days"] = 3
            elif re.search(r"(五天|5\s*天)", user_text):
                plan_args["days"] = 5
            return call("plan_learning", plan_args)
        if any(keyword in user_text for keyword in ("知识点", "考点")) and any(
            keyword in user_text for keyword in ("讲解", "梳理", "总结", "讲讲", "讲一下")
        ):
            subject_code = self._subject_code(system_text)
            if subject_code:
                kp_codes = [
                    code
                    for code, name in self._kp_catalog(system_text, subject_code)
                    if name and name in user_text
                ]
                if kp_codes:
                    return call(
                        "explain_knowledge_point",
                        {
                            "subject_code": subject_code,
                            "knowledge_point_code": kp_codes[0],
                        },
                    )
        if any(
            keyword in user_text for keyword in ("预置卷", "预置练习册", "预置练习")
        ):
            preset_args: dict[str, object] = {}
            subject_code = self._subject_code(system_text)
            if subject_code:
                preset_args["subject_code"] = subject_code
            return call("list_preset_papers", preset_args)
        if "错题" in user_text and any(
            keyword in user_text
            for keyword in ("找", "搜", "筛选", "列表", "有哪些", "关于")
        ):
            wrong_args: dict[str, object] = {}
            subject_code = self._subject_code(system_text)
            if subject_code:
                wrong_args["subject_code"] = subject_code
            for cause, keywords in (
                ("concept", ("概念",)),
                ("review", ("复习",)),
                ("calculation", ("计算",)),
                ("method", ("方法",)),
            ):
                if any(keyword in user_text for keyword in keywords):
                    wrong_args["error_cause"] = cause
                    break
            return call("search_wrong_questions", wrong_args)
        if any(keyword in user_text for keyword in ("学情", "错题", "今日", "掌握度", "统计")):
            return call("query_learning_state", {})
        if any(keyword in user_text for keyword in ("找", "搜索", "搜题", "推荐几道")):
            query = self._search_query(user_text)
            return call("search_questions", {"query": query, "limit": 5})
        return "", ()

    @staticmethod
    def _subject_code(system_text: str) -> str:
        match = _SUBJECT_PATTERN.search(system_text)
        return match.group(1) if match is not None else ""

    @staticmethod
    def _kp_catalog(system_text: str, subject_code: str) -> list[tuple[str, str]]:
        marker = f"- 课程代码：{subject_code}；"
        for line in system_text.splitlines():
            if line.strip().startswith(marker):
                return [(code, name) for code, name in _KP_PATTERN.findall(line)]
        return []

    @staticmethod
    def _search_query(text: str) -> str:
        cleaned = re.sub(
            r"^(帮我|请)?(找|搜索|搜|推荐)(几道|一些|一下)?(关于)?",
            "",
            text,
        )
        cleaned = re.sub(r"(的)?(题目|题)?$", "", cleaned).strip()
        return (cleaned or text)[:200]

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
        elif question_type == "short_answer":
            stem = (
                f"简答题（第 {question_index} 题，{digest[:32]}）："
                f"请简述 {primary} 的核心规则与适用条件。"
            )
        elif question_type == "coding":
            stem = (
                f"代码编写题（第 {question_index} 题，{digest[:32]}）："
                f"请编写函数实现 {primary} 的要求。\n"
                "```python\ndef solve(nums):\n    ...\n```"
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
        elif question_type == "short_answer":
            base["options"] = []
            base["answer"] = {
                "reference_points": [
                    f"说明 {primary} 的核心概念",
                    "给出关键步骤或规则",
                    "指出适用条件与常见误区",
                ],
                "reference_answer": (
                    f"{primary} 的核心规则是先明确概念与条件，再按步骤执行并检查边界。"
                ),
            }
        elif question_type == "coding":
            base["options"] = []
            base["answer"] = {
                "reference_points": [
                    "思路正确，满足题目要求",
                    "正确处理空输入与边界情况",
                    "时间复杂度合理",
                ],
                "reference_answer": "def solve(nums):\n    return sum(nums)",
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
