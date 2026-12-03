"""版 2.1 のスキーマの変更(詳細設計書 2.21)

詳細設計書 2.21 の DDL を、schema.sql(ER図 第1版)との違いに合わせて次のように直している。
- terms の一意制約: schema.sql では列に UNIQUE を書いているので、制約名は自動の terms_word_key。
  2.21 の「DROP CONSTRAINT IF EXISTS uq_terms_word」ではこれが消えないため、terms_word_key を消す。
- attachments.sha256: schema.sql にすでにあるので追加しない。
- hints.penalty の初期値: 詳細設計書 2.10 では 10(1 段階 -10 点)。schema.sql は 30(仮)なので直す。
- questions.level の範囲チェック: 名前の決まり(ck_ で始める)に合わせて ck_questions_level_range と名付ける。

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-03
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = [
    # 問題: レベル・題名・作り直しは 1 回だけ
    "ALTER TABLE questions ADD COLUMN level SMALLINT"
    " CONSTRAINT ck_questions_level_range CHECK (level BETWEEN 1 AND 5)",
    "ALTER TABLE questions ADD COLUMN title VARCHAR(80)",
    "ALTER TABLE questions ADD CONSTRAINT ck_questions_level"
    " CHECK (mode <> 'expert' OR level IS NOT NULL)",
    "CREATE UNIQUE INDEX uq_questions_prev ON questions (previous_question_id)"
    " WHERE previous_question_id IS NOT NULL",
    # 用語: 回復問題に使うか・削除済み以外で一意
    "ALTER TABLE terms ADD COLUMN is_easy BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE terms DROP CONSTRAINT terms_word_key",
    "CREATE UNIQUE INDEX uq_terms_word ON terms (word) WHERE deleted_at IS NULL",
    # 選択肢: 1 問に正解は 1 つ
    "CREATE UNIQUE INDEX uq_choices_correct ON choices (question_id) WHERE is_correct",
    # ヒント: 減点の初期値(詳細設計書 2.10)
    "ALTER TABLE hints ALTER COLUMN penalty SET DEFAULT 10",
    # 操作記録: 失敗したログインも記録する(admin_id は NULL 可)
    "ALTER TABLE admin_audit_logs ALTER COLUMN admin_id DROP NOT NULL",
    "CREATE INDEX ix_audit_created ON admin_audit_logs (created_at DESC)",
    "CREATE INDEX ix_audit_action ON admin_audit_logs (action, created_at DESC)",
    # 称号: 削除せず無効化
    "ALTER TABLE titles ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE",
    # ゲームセッション: 自動終了・最後まで解いた
    "ALTER TABLE game_sessions DROP CONSTRAINT ck_sessions_end",
    "ALTER TABLE game_sessions ADD CONSTRAINT ck_sessions_end"
    " CHECK (end_reason IN ('hp_zero', 'time_up', 'quit', 'idle', 'finish'))",
    # 回答: 期間検索用。経験者向けは答えるまでの時間を測らない
    "CREATE INDEX ix_answers_answered_at ON answers (answered_at)",
    "ALTER TABLE answers ALTER COLUMN response_ms DROP NOT NULL",
    # 管理者: 二要素認証(TOTP)の使用済みステップ(再利用の防止)
    "ALTER TABLE admins ADD COLUMN totp_last_step BIGINT",
    # 利用者: 本登録のあとは利用規約の同意が必須
    "ALTER TABLE users ADD CONSTRAINT ck_users_terms CHECK ("
    "email_verified_at IS NULL OR (terms_version IS NOT NULL AND terms_agreed_at IS NOT NULL))",
    # バッジ: 条件の種類
    "ALTER TABLE badges ADD CONSTRAINT ck_badges_cond CHECK (condition_type IN"
    " ('total_points', 'category_clear', 'streak', 'play_count', 'solved_count'))",
]

DOWNGRADE = [
    "ALTER TABLE badges DROP CONSTRAINT ck_badges_cond",
    "ALTER TABLE users DROP CONSTRAINT ck_users_terms",
    "ALTER TABLE admins DROP COLUMN totp_last_step",
    "ALTER TABLE answers ALTER COLUMN response_ms SET NOT NULL",
    "DROP INDEX ix_answers_answered_at",
    "ALTER TABLE game_sessions DROP CONSTRAINT ck_sessions_end",
    "ALTER TABLE game_sessions ADD CONSTRAINT ck_sessions_end"
    " CHECK (end_reason IN ('hp_zero', 'time_up', 'quit'))",
    "ALTER TABLE titles DROP COLUMN is_active",
    "DROP INDEX ix_audit_action",
    "DROP INDEX ix_audit_created",
    "ALTER TABLE admin_audit_logs ALTER COLUMN admin_id SET NOT NULL",
    "ALTER TABLE hints ALTER COLUMN penalty SET DEFAULT 30",
    "DROP INDEX uq_choices_correct",
    "DROP INDEX uq_terms_word",
    "ALTER TABLE terms ADD CONSTRAINT terms_word_key UNIQUE (word)",
    "ALTER TABLE terms DROP COLUMN is_easy",
    "DROP INDEX uq_questions_prev",
    "ALTER TABLE questions DROP CONSTRAINT ck_questions_level",
    "ALTER TABLE questions DROP COLUMN title",
    "ALTER TABLE questions DROP COLUMN level",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
