from __future__ import annotations

from datetime import date

from app.domain.learning_plan import (
    build_learning_plan,
    build_plan_points,
    learning_plan_summary,
    plan_day_payload,
)

TODAY = date(2026, 12, 30)


def points():
    return build_plan_points(
        [
            {"kp_code": "loops.for", "kp_name": "for 循环", "mastery": 0.3, "path_label": "攻当前"},
            {
                "kp_code": "loops.while",
                "kp_name": "while 循环",
                "mastery": 0.4,
                "path_label": "巩固",
            },
        ],
        [
            {"code": "loops.while", "name": "while 循环", "overall": 0.4},
            {"code": "func.def", "name": "函数定义", "overall": 0.2},
            {"code": "loops.break", "name": "break 语句", "overall": 0.1},
        ],
        limit=3,
    )


def test_build_plan_points_prioritizes_recommendations_and_dedupes() -> None:
    pts = points()
    assert [item.kp_code for item in pts] == [
        "loops.for",
        "loops.while",
        "loops.break",
    ]
    assert pts[0].path_label == "攻当前"
    # 薄弱考点按掌握度升序补足，且不与推荐重复。
    assert pts[2].kp_name == "break 语句"


def test_plan_day_one_prefers_due_review_then_point_then_generation() -> None:
    with_review = build_learning_plan(
        today=TODAY,
        days=5,
        points=points(),
        due_review_count=3,
        daily_goal=15,
    )
    assert with_review[0].focus == "今日到期复习"
    assert with_review[0].tasks[0] == "完成今日到期错题复习 3 题"
    assert with_review[0].tasks[1] == "复习后攻克「for 循环」专项 10 题"
    assert with_review[0].kp_code == "loops.for"

    no_review = build_learning_plan(
        today=TODAY,
        days=5,
        points=points(),
        due_review_count=0,
        daily_goal=18,
    )
    assert no_review[0].focus == "攻克「for 循环」"
    assert no_review[0].tasks == (
        "完成「for 循环」专项练习 10 题",
        "当日练满 18 题",
    )

    no_data = build_learning_plan(
        today=TODAY,
        days=5,
        points=(),
        due_review_count=0,
        daily_goal=30,
    )
    assert no_data[0].focus == "完成一次智能出题"
    assert no_data[0].tasks == ("完成智能出题 20 题",)


def test_plan_rotates_points_and_ends_with_review_day() -> None:
    plan = build_learning_plan(
        today=TODAY,
        days=7,
        points=points(),
        due_review_count=0,
        daily_goal=10,
    )
    assert len(plan) == 7
    # 第 2..6 天按考点池轮转。
    assert plan[1].focus == "攻克「for 循环」"
    assert plan[2].focus == "攻克「while 循环」"
    assert plan[3].focus == "攻克「break 语句」"
    assert plan[4].focus == "攻克「for 循环」"
    assert plan[5].focus == "攻克「while 循环」"
    assert plan[1].tasks == ("完成「for 循环」专项练习 10 题", "回看该考点错题并标注错因")
    # 最后一天复盘。
    assert plan[-1].label == "第 7 天"
    assert plan[-1].focus == "本周复盘"
    assert plan[-1].tasks == (
        "查看学情报告，对比本周掌握度变化",
        "完成一组综合练习（10 题）",
    )
    # 日期与标签。
    assert plan[0].date == "2026-12-30"
    assert plan[0].label == "今天"
    assert plan[1].date == "2026-12-31"
    assert plan[1].label == "第 2 天"
    assert plan[-1].date == "2027-01-05"


def test_three_day_plan_and_alternating_fallback() -> None:
    plan = build_learning_plan(
        today=TODAY,
        days=3,
        points=(),
        due_review_count=2,
        daily_goal=12,
    )
    assert len(plan) == 3
    assert plan[0].focus == "今日到期复习"
    # 无考点池时第 2 天与第 3 天交替；第 3 天固定复盘。
    assert plan[1].focus == "错题复习与错因整理"
    assert plan[2].focus == "本周复盘"

    four_days = build_learning_plan(
        today=TODAY,
        days=4,
        points=(),
        due_review_count=0,
        daily_goal=12,
    )
    assert four_days[0].focus == "完成一次智能出题"
    assert four_days[1].focus == "错题复习与错因整理"
    assert four_days[2].focus == "智能出题 12 题"
    assert four_days[3].focus == "本周复盘"


def test_summary_and_payload() -> None:
    plan = build_learning_plan(
        today=TODAY,
        days=5,
        points=points(),
        due_review_count=3,
        daily_goal=15,
    )
    summary = learning_plan_summary("Python 程序设计", plan)
    assert summary.startswith(
        "Python 程序设计 学习计划：今天 今日到期复习（完成今日到期错题复习 3 题）"
    )
    assert "第 5 天 本周复盘" in summary
    assert len(summary) <= 450

    payload = plan_day_payload(plan[0])
    assert payload["day"] == 1
    assert payload["label"] == "今天"
    assert isinstance(payload["tasks"], list)
    assert payload["kp_code"] == "loops.for"
