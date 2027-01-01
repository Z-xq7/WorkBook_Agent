"""学习计划生成的纯函数规则。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from app.domain.today_plan import PrimaryAction, PrimaryStep

MAX_PLAN_POINTS = 5


@dataclass(frozen=True, slots=True)
class PlanPoint:
    kp_code: str
    kp_name: str
    mastery: float
    path_label: str = ""


@dataclass(frozen=True, slots=True)
class PlanDay:
    day: int
    date: str
    label: str
    focus: str
    tasks: tuple[str, ...]
    kp_code: str | None = None
    mastery: float | None = None
    path_label: str | None = None


def build_plan_points(
    recommendations: Sequence[Mapping[str, object]],
    weak_points: Sequence[Mapping[str, object]],
    *,
    limit: int = MAX_PLAN_POINTS,
) -> tuple[PlanPoint, ...]:
    """推荐考点在前、薄弱考点按掌握度升序补足，按考点编码去重。"""

    points: list[PlanPoint] = []
    seen: set[str] = set()
    for item in recommendations:
        code = str(item.get("kp_code") or "")
        if not code or code in seen:
            continue
        seen.add(code)
        points.append(
            PlanPoint(
                kp_code=code,
                kp_name=str(item.get("kp_name") or code),
                mastery=float(str(item.get("mastery", 0.0))),
                path_label=str(item.get("path_label") or ""),
            )
        )
    ordered_weak = sorted(
        (item for item in weak_points if str(item.get("code") or "")),
        key=lambda item: float(str(item.get("overall", 0.0))),
    )
    for item in ordered_weak:
        code = str(item.get("code") or "")
        if code in seen:
            continue
        seen.add(code)
        points.append(
            PlanPoint(
                kp_code=code,
                kp_name=str(item.get("name") or code),
                mastery=float(str(item.get("overall", 0.0))),
            )
        )
        if len(points) >= limit:
            break
    return tuple(points[:limit])


def build_learning_plan(
    *,
    today: date,
    days: int,
    points: Sequence[PlanPoint],
    due_review_count: int,
    daily_goal: int,
    primary: PrimaryStep | None = None,
) -> tuple[PlanDay, ...]:
    """生成 3—7 天学习计划：进行中练习优先、到期复习、考点轮转、最后一天复盘。"""

    target = min(max(daily_goal, 5), 20)
    first_point = points[0] if points else None
    plan: list[PlanDay] = []

    # 第 1 天与首页今日计划同口径：进行中练习 > 到期复习 > 考点攻坚 > 智能出题。
    if primary is not None and primary.action is PrimaryAction.CONTINUE_EXERCISE:
        tasks = [primary.reason]
        if due_review_count > 0:
            tasks.append(f"完成今日到期错题复习 {due_review_count} 题")
        if first_point is not None:
            tasks.append(f"攻克「{first_point.kp_name}」专项 10 题")
        plan.append(
            PlanDay(
                day=1,
                date=today.isoformat(),
                label="今天",
                focus="继续完成进行中的练习",
                tasks=tuple(tasks),
                kp_code=first_point.kp_code if first_point else None,
                mastery=first_point.mastery if first_point else None,
                path_label=(first_point.path_label or None) if first_point else None,
            )
        )
    elif due_review_count > 0:
        tasks = [f"完成今日到期错题复习 {due_review_count} 题"]
        if first_point is not None:
            tasks.append(f"复习后攻克「{first_point.kp_name}」专项 10 题")
        plan.append(
            PlanDay(
                day=1,
                date=today.isoformat(),
                label="今天",
                focus="今日到期复习",
                tasks=tuple(tasks),
                kp_code=first_point.kp_code if first_point else None,
                mastery=first_point.mastery if first_point else None,
                path_label=(first_point.path_label or None) if first_point else None,
            )
        )
    elif first_point is not None:
        plan.append(
            PlanDay(
                day=1,
                date=today.isoformat(),
                label="今天",
                focus=f"攻克「{first_point.kp_name}」",
                tasks=(
                    f"完成「{first_point.kp_name}」专项练习 10 题",
                    f"当日练满 {daily_goal} 题",
                ),
                kp_code=first_point.kp_code,
                mastery=first_point.mastery,
                path_label=first_point.path_label or None,
            )
        )
    else:
        plan.append(
            PlanDay(
                day=1,
                date=today.isoformat(),
                label="今天",
                focus="完成一次智能出题",
                tasks=(f"完成智能出题 {target} 题",),
            )
        )

    # 第 2 天到倒数第 2 天：考点轮转或错题/智能出题交替。
    for day in range(2, days):
        if points:
            point = points[(day - 2) % len(points)]
            plan.append(
                PlanDay(
                    day=day,
                    date=(today + timedelta(days=day - 1)).isoformat(),
                    label=f"第 {day} 天",
                    focus=f"攻克「{point.kp_name}」",
                    tasks=(
                        f"完成「{point.kp_name}」专项练习 10 题",
                        "回看该考点错题并标注错因",
                    ),
                    kp_code=point.kp_code,
                    mastery=point.mastery,
                    path_label=point.path_label or None,
                )
            )
        elif day % 2 == 0:
            plan.append(
                PlanDay(
                    day=day,
                    date=(today + timedelta(days=day - 1)).isoformat(),
                    label=f"第 {day} 天",
                    focus="错题复习与错因整理",
                    tasks=(
                        "回看最近错题并整理错因",
                        "对薄弱考点完成一组错题重练",
                    ),
                )
            )
        else:
            plan.append(
                PlanDay(
                    day=day,
                    date=(today + timedelta(days=day - 1)).isoformat(),
                    label=f"第 {day} 天",
                    focus=f"智能出题 {target} 题",
                    tasks=(f"完成智能出题 {target} 题",),
                )
            )

    # 最后一天：复盘。
    if days >= 2:
        plan.append(
            PlanDay(
                day=days,
                date=(today + timedelta(days=days - 1)).isoformat(),
                label=f"第 {days} 天",
                focus="本周复盘",
                tasks=(
                    "查看学情报告，对比本周掌握度变化",
                    f"完成一组综合练习（{daily_goal} 题）",
                ),
            )
        )
    return tuple(plan)


def learning_plan_summary(scope: str, plan: Sequence[PlanDay]) -> str:
    """生成 ≤450 字计划摘要（完整任务见卡片）。"""

    if not plan:
        return f"{scope} 学习计划：暂无可用计划。"
    first = plan[0]
    head = f"{scope} 学习计划：{first.label} {first.focus}"
    if first.tasks:
        head += f"（{first.tasks[0]}）"
    rest_parts: list[str] = []
    for item in plan[1:]:
        part = f"{item.label} {item.focus}"
        if item.tasks:
            part += f"（{item.tasks[0]}）"
        rest_parts.append(part)
    rest = "；".join(rest_parts)
    text = head + ("；" + rest if rest else "")
    return text[:450]


def plan_day_payload(day: PlanDay) -> dict[str, object]:
    return {
        "day": day.day,
        "date": day.date,
        "label": day.label,
        "focus": day.focus,
        "tasks": list(day.tasks),
        "kp_code": day.kp_code,
        "mastery": day.mastery,
        "path_label": day.path_label,
    }
