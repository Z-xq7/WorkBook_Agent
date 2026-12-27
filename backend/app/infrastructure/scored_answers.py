"""已评分作答的统一过滤条件。

参考评分题在提交后先以 ``is_correct=false`` 占位，只有完成 AI 参考评分
（或空作答、没有评分记录）后才真正计入掌握度滑窗、归因、学习报告与
掌握度概览；待评分、评分中与失败的占位记录不应污染这些统计。
"""

from __future__ import annotations

from sqlalchemy import ColumnElement, or_

from app.domain.questions import REFERENCE_QUESTION_TYPE_VALUES
from app.infrastructure.attempt_models import ReferenceGradeRecord
from app.infrastructure.question_models import QuestionRecord


def scored_answer_filter() -> ColumnElement[bool]:
    """返回用于过滤已评分作答的 SQL 条件（需连接题目并外连接评分记录）。"""

    return or_(
        QuestionRecord.type.notin_(REFERENCE_QUESTION_TYPE_VALUES),
        ReferenceGradeRecord.status == "completed",
        ReferenceGradeRecord.id.is_(None),
    )
