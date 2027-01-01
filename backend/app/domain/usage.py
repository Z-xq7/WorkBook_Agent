"""管理端用量与运行参数的只读口径。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

USAGE_WINDOWS: tuple[int, ...] = (30, 90)
DEFAULT_USAGE_WINDOW_DAYS = 30

FEATURE_LABELS: dict[str, str] = {
    "assistant": "AI 学习助手",
    "generate": "题目生成",
    "variant": "变式生成",
    "selfcheck": "答案自检",
    "scorecard": "评分卡",
    "explain": "题目讲解",
    "tutor_hint": "题内提示",
    "tutor_explain": "题内讲解",
    "tutor_ask": "题内追问",
    "reference_grade": "参考评分",
    "embedding": "向量化",
}


def feature_label(feature: str) -> str:
    return FEATURE_LABELS.get(feature, feature)


def success_rate(succeeded: int, failed: int) -> float | None:
    """生成成功率 = 成功 / (成功 + 失败)，无终态样本时返回 None。"""

    total = succeeded + failed
    if total <= 0:
        return None
    value = (Decimal(succeeded) / Decimal(total)).quantize(
        Decimal("0.001"), rounding=ROUND_HALF_UP
    )
    return float(value)


@dataclass(frozen=True, slots=True)
class ConfigSpec:
    key: str
    label: str
    description: str


CONFIG_SPECS: tuple[ConfigSpec, ...] = (
    ConfigSpec("llm_provider", "模型提供方", "服务端环境变量 LLM_PROVIDER"),
    ConfigSpec(
        "assistant_llm_model",
        "助手模型",
        "服务端环境变量 ASSISTANT_LLM_MODEL",
    ),
    ConfigSpec(
        "assistant_monthly_protection_yuan",
        "助手月度成本保护阈值（元）",
        "官方模型助手当月成本达到该值后暂停回答",
    ),
    ConfigSpec(
        "assistant_daily_session_limit",
        "每日新建会话上限",
        "学生每日可新建的助手会话数",
    ),
    ConfigSpec("assistant_max_turns", "单会话最大轮数", "达到上限后会话结束"),
    ConfigSpec(
        "assistant_max_output_tokens",
        "助手单次最大输出 tokens",
        "单次模型调用的输出上限",
    ),
    ConfigSpec(
        "question_feedback_suspend_threshold",
        "反馈自动停用阈值",
        "同一题累计有效反馈达到该值自动转入复核池",
    ),
    ConfigSpec(
        "generation_dedup_threshold",
        "生成查重阈值",
        "余弦相似度达到该值判定重复并拦截",
    ),
    ConfigSpec(
        "generation_scorecard_threshold",
        "评分卡通过阈值",
        "综合评分达到该值才允许自动通过",
    ),
    ConfigSpec(
        "reference_point_hit_threshold",
        "参考要点命中阈值",
        "简答题与代码题要点命中判定阈值",
    ),
    ConfigSpec(
        "mastery_short_answer_weight",
        "主观题掌握度折算权重",
        "参考评分题计入掌握度时的折算系数",
    ),
    ConfigSpec(
        "llm_max_transient_retries",
        "模型瞬时失败重试次数",
        "限流或超时时的最大重试次数",
    ),
    ConfigSpec(
        "llm_task_timeout_seconds",
        "长任务超时时长（秒）",
        "生成等后台任务的超时阈值",
    ),
)


def format_config_value(value: object) -> str:
    if isinstance(value, bool):
        return "开启" if value else "关闭"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)
