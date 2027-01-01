"""管理端用量与标定观测的 SQLAlchemy 聚合查询。"""

from __future__ import annotations

from datetime import datetime
from typing import cast

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.usage_ports import UsageFeatureRow, UsageModelRow
from app.domain.learning_report import (
    DIFFICULTY_ORDER,
    DifficultyCalibration,
    compute_calibration,
)
from app.infrastructure.attempt_models import AnswerRecord, ReferenceGradeRecord
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    ModelUsageRecord,
)
from app.infrastructure.question_models import ExerciseItemRecord, QuestionRecord
from app.infrastructure.scored_answers import scored_answer_filter


def _as_int(value: object) -> int:
    if isinstance(value, int):
        return value
    return int(str(value or 0))


def _as_float(value: object) -> float:
    if isinstance(value, float):
        return value
    return float(str(value or 0))


class SqlAlchemyAdminUsageStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def feature_rows(
        self, start_at: datetime, end_at: datetime
    ) -> list[UsageFeatureRow]:
        rows = await self._session.execute(
            select(
                ModelUsageRecord.feature,
                func.count(ModelUsageRecord.id),
                func.count(ModelUsageRecord.id).filter(
                    ModelUsageRecord.status == "failed"
                ),
                func.coalesce(func.sum(ModelUsageRecord.input_tokens), 0),
                func.coalesce(func.sum(ModelUsageRecord.output_tokens), 0),
                func.coalesce(func.sum(ModelUsageRecord.cost_yuan), 0),
            )
            .where(
                ModelUsageRecord.created_at >= start_at,
                ModelUsageRecord.created_at < end_at,
            )
            .group_by(ModelUsageRecord.feature)
        )
        result = [
            UsageFeatureRow(
                feature=str(feature),
                label=str(feature),
                calls=_as_int(calls),
                failed=_as_int(failed),
                tokens_in=_as_int(tokens_in),
                tokens_out=_as_int(tokens_out),
                cost_yuan=round(_as_float(cost), 6),
            )
            for feature, calls, failed, tokens_in, tokens_out, cost in rows
        ]
        result.sort(key=lambda row: (-row.cost_yuan, -row.calls, row.feature))
        return result

    async def model_rows(
        self, start_at: datetime, end_at: datetime
    ) -> list[UsageModelRow]:
        rows = await self._session.execute(
            select(
                ModelUsageRecord.model,
                ModelUsageRecord.model_source,
                func.count(ModelUsageRecord.id),
                func.coalesce(func.sum(ModelUsageRecord.input_tokens), 0),
                func.coalesce(func.sum(ModelUsageRecord.output_tokens), 0),
                func.coalesce(func.sum(ModelUsageRecord.cost_yuan), 0),
            )
            .where(
                ModelUsageRecord.created_at >= start_at,
                ModelUsageRecord.created_at < end_at,
            )
            .group_by(ModelUsageRecord.model, ModelUsageRecord.model_source)
        )
        result = [
            UsageModelRow(
                model=str(model),
                model_source=str(source),
                calls=_as_int(calls),
                tokens_in=_as_int(tokens_in),
                tokens_out=_as_int(tokens_out),
                cost_yuan=round(_as_float(cost), 6),
            )
            for model, source, calls, tokens_in, tokens_out, cost in rows
        ]
        result.sort(key=lambda row: (-row.calls, row.model, row.model_source))
        return result

    async def generation_stats(
        self, start_at: datetime, end_at: datetime
    ) -> tuple[int, int, int, int]:
        rows = await self._session.execute(
            select(GenerationTaskRecord.status, func.count(GenerationTaskRecord.id))
            .where(
                GenerationTaskRecord.task_group == "generation",
                GenerationTaskRecord.created_at >= start_at,
                GenerationTaskRecord.created_at < end_at,
            )
            .group_by(GenerationTaskRecord.status)
        )
        counts = {str(status): _as_int(count) for status, count in rows}
        total = sum(counts.values())
        return (
            total,
            counts.get("succeeded", 0),
            counts.get("failed", 0),
            counts.get("cancelled", 0),
        )

    async def month_totals(
        self, start_at: datetime, end_at: datetime
    ) -> tuple[float, int, int]:
        row = (
            await self._session.execute(
                select(
                    func.coalesce(func.sum(ModelUsageRecord.cost_yuan), 0),
                    func.coalesce(func.sum(ModelUsageRecord.input_tokens), 0),
                    func.coalesce(func.sum(ModelUsageRecord.output_tokens), 0),
                ).where(
                    ModelUsageRecord.created_at >= start_at,
                    ModelUsageRecord.created_at < end_at,
                )
            )
        ).one()
        return (_as_float(row[0]), _as_int(row[1]), _as_int(row[2]))

    async def calibration(
        self, start_at: datetime, end_at: datetime
    ) -> DifficultyCalibration:
        tier_values = [difficulty.value for difficulty in DIFFICULTY_ORDER]
        snapshot_tier = ExerciseItemRecord.snapshot.op("->>")(
            "self_assessed_difficulty"
        )
        tier_expr = case(
            (snapshot_tier.in_(tier_values), snapshot_tier),
            else_=AnswerRecord.difficulty,
        )
        rows = await self._session.execute(
            select(
                tier_expr.label("tier"),
                func.count(AnswerRecord.id),
                func.count(AnswerRecord.id).filter(AnswerRecord.is_correct.is_(True)),
            )
            .select_from(AnswerRecord)
            .join(QuestionRecord, QuestionRecord.id == AnswerRecord.question_id)
            .join(
                ExerciseItemRecord,
                ExerciseItemRecord.id == AnswerRecord.exercise_item_id,
            )
            .outerjoin(
                ReferenceGradeRecord,
                ReferenceGradeRecord.answer_record_id == AnswerRecord.id,
            )
            .where(
                AnswerRecord.created_at >= start_at,
                AnswerRecord.created_at < end_at,
                scored_answer_filter(),
            )
            .group_by(tier_expr)
        )
        counts = {
            str(tier): (cast(int, answered), cast(int, correct))
            for tier, answered, correct in rows
            if str(tier) in tier_values
        }
        return compute_calibration(counts)
