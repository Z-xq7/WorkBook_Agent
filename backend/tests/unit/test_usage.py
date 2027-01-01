"""管理端用量口径单测。"""

from __future__ import annotations

from app.domain.usage import (
    CONFIG_SPECS,
    DEFAULT_USAGE_WINDOW_DAYS,
    FEATURE_LABELS,
    USAGE_WINDOWS,
    feature_label,
    format_config_value,
    success_rate,
)


def test_usage_window_constants_and_feature_labels() -> None:
    assert USAGE_WINDOWS == (30, 90)
    assert DEFAULT_USAGE_WINDOW_DAYS == 30
    assert feature_label("assistant") == "AI 学习助手"
    assert feature_label("embedding") == "向量化"
    assert feature_label("unknown_feature") == "unknown_feature"
    assert set(FEATURE_LABELS) >= {
        "assistant",
        "generate",
        "variant",
        "scorecard",
        "selfcheck",
        "explain",
        "tutor_hint",
        "reference_grade",
        "embedding",
    }


def test_success_rate_rounding_and_empty() -> None:
    assert success_rate(0, 0) is None
    assert success_rate(3, 0) == 1.0
    assert success_rate(0, 4) == 0.0
    assert success_rate(2, 1) == 0.667
    assert success_rate(1, 2) == 0.333


def test_config_specs_have_unique_keys_and_labels() -> None:
    keys = [spec.key for spec in CONFIG_SPECS]
    assert len(keys) == len(set(keys))
    assert "assistant_monthly_protection_yuan" in keys
    assert "question_feedback_suspend_threshold" in keys
    assert "generation_scorecard_threshold" in keys
    assert all(spec.label and spec.description for spec in CONFIG_SPECS)
    assert format_config_value(True) == "开启"
    assert format_config_value(False) == "关闭"
    assert format_config_value(4.0) == "4"
    assert format_config_value(50.0) == "50"
    assert format_config_value("deterministic_fake") == "deterministic_fake"
