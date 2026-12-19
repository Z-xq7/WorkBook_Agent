"""用独立短会话读取生成任务的流快照。"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.generation_stream import (
    GenerationStreamSnapshot,
    snapshot_task,
)
from app.infrastructure.generation_store import SqlAlchemyGenerationTaskStore


class SqlAlchemyGenerationStreamReader:
    """每次读取都开启并在返回前关闭一个数据库会话。"""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
    ) -> None:
        self._sessions = sessions

    async def read(
        self,
        task_id: UUID,
        user_id: UUID,
    ) -> GenerationStreamSnapshot:
        async with self._sessions() as session:
            task = await SqlAlchemyGenerationTaskStore(session).get_task_for_user(
                task_id,
                user_id,
            )
            return snapshot_task(task)
