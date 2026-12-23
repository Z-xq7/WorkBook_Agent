from __future__ import annotations

import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.core.config import Settings
from app.infrastructure.attempt_models import ATTEMPT_METADATA
from app.infrastructure.generation_models import GENERATION_METADATA
from app.infrastructure.knowledge_base_models import KNOWLEDGE_BASE_METADATA
from app.infrastructure.knowledge_models import KNOWLEDGE_METADATA
from app.infrastructure.mastery_models import MASTERY_METADATA
from app.infrastructure.preset_models import PRESET_METADATA
from app.infrastructure.question_models import QUESTION_METADATA
from app.infrastructure.wrong_review_models import WRONG_REVIEW_METADATA

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = Settings.load()
config.set_main_option("sqlalchemy.url", settings.database_url)
target_metadata = KNOWLEDGE_METADATA
assert KNOWLEDGE_BASE_METADATA is target_metadata
assert GENERATION_METADATA is target_metadata
assert QUESTION_METADATA is target_metadata
assert ATTEMPT_METADATA is target_metadata
assert MASTERY_METADATA is target_metadata
assert WRONG_REVIEW_METADATA is target_metadata
assert PRESET_METADATA is target_metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: object) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
