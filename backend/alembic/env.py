from logging.config import fileConfig

from sqlalchemy import create_engine, pool

from alembic import context
from app.config import settings

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# テーブルは SQL で書くので、モデルからの自動生成(autogenerate)は使わない
target_metadata = None


def _url() -> str:
    # マイグレーションは Neon の接続プーラーを通さず、直接の接続で行う
    return settings.migration_database_url or settings.database_url


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
