"""初期スキーマ(ER図 第1版の schema.sql。19 テーブル)

Revision ID: 0001
Revises:
Create Date: 2026-12-03
"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SQL_FILE = Path(__file__).resolve().parent.parent / "sql" / "0001_initial_schema.sql"


def upgrade() -> None:
    sql = SQL_FILE.read_text(encoding="utf-8")
    # SQLAlchemy の text() を通すと、コメントの「案:付録A」の「:付録A」がパラメーターと
    # 誤解される。そのため、ドライバー(psycopg)にそのまま渡す。パラメーターなしなら、
    # psycopg は複数の SQL 文を 1 回で実行できる。
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    op.execute(
        "DROP TABLE IF EXISTS"
        " admin_audit_logs, user_badges, badges, titles, solves, hint_views, answers,"
        " game_sessions, attachments, hints, choices, questions, terms, categories,"
        " user_tokens, admin_sessions, user_sessions, admins, users"
        " CASCADE"
    )
