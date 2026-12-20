"""统一使用北京时间的学生学习日期。"""

from datetime import date, datetime, timedelta, timezone

BEIJING = timezone(timedelta(hours=8))


def beijing_today() -> date:
    return datetime.now(BEIJING).date()
