"""管理者の問題の読み書き(ChallengeWriteRepository。AdminChallengeService だけが使う)。"""

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


class ChallengeWriteRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def _one(self, sql: str, params: dict[str, Any]) -> dict[str, Any] | None:
        row = self._db.execute(text(sql), params).mappings().first()
        return dict(row) if row else None

    def _all(self, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        return [dict(r) for r in self._db.execute(text(sql), params).mappings()]

    def category_exists(self, category_id: int) -> bool:
        return (
            self._one("SELECT 1 AS x FROM categories WHERE category_id = :id", {"id": category_id})
            is not None
        )

    def term_exists(self, term_id: int) -> bool:
        return (
            self._one(
                "SELECT 1 AS x FROM terms WHERE term_id = :id AND deleted_at IS NULL",
                {"id": term_id},
            )
            is not None
        )

    def insert_question(self, q: dict[str, Any]) -> int:
        return self._db.execute(
            text(
                """
                INSERT INTO questions (mode, category_id, term_id, format, answer_type, title,
                    level, body, explanation, points, flag_hash, is_case_sensitive, created_by)
                VALUES (:mode, :category_id, :term_id, :format, :answer_type, :title,
                    :level, :body, :explanation, :points, :flag_hash, :is_case_sensitive,
                    :created_by)
                RETURNING question_id
                """
            ),
            q,
        ).scalar_one()

    def insert_choice(self, question_id: int, label: str, is_correct: bool, order: int) -> None:
        self._db.execute(
            text(
                """
                INSERT INTO choices (question_id, label, is_correct, sort_order)
                VALUES (:q, :l, :c, :o)
                """
            ),
            {"q": question_id, "l": label, "c": is_correct, "o": order},
        )

    def insert_hint(self, question_id: int, body: str, penalty: int, order: int) -> None:
        self._db.execute(
            text(
                """
                INSERT INTO hints (question_id, body, penalty, sort_order)
                VALUES (:q, :b, :p, :o)
                """
            ),
            {"q": question_id, "b": body, "p": penalty, "o": order},
        )

    def count(self, where: str, params: dict[str, Any]) -> int:
        return self._db.execute(
            text(f"SELECT count(*) FROM questions q WHERE {where}"), params
        ).scalar_one()

    def page(self, where: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        return self._all(
            f"""
            SELECT q.question_id, q.mode, c.name AS category_name, t.word AS term_word,
                   q.title, q.level, left(q.body, 50) AS body_preview, q.points,
                   q.is_published, q.deleted_at, q.previous_question_id
            FROM questions q
            LEFT JOIN categories c ON c.category_id = q.category_id
            LEFT JOIN terms t ON t.term_id = q.term_id
            WHERE {where}
            ORDER BY q.question_id DESC
            LIMIT :limit OFFSET :offset
            """,
            params,
        )

    def find(self, question_id: int, *, for_update: bool = False) -> dict[str, Any] | None:
        sql = """
            SELECT question_id, mode, category_id, term_id, format, answer_type, title, level,
                   body, explanation, points, (flag_hash IS NOT NULL) AS has_flag,
                   is_case_sensitive, is_published, previous_question_id, created_at,
                   updated_at, deleted_at
            FROM questions WHERE question_id = :id
        """
        if for_update:
            sql += " FOR UPDATE"
        return self._one(sql, {"id": question_id})

    def choices(self, question_id: int) -> list[dict[str, Any]]:
        return self._all(
            """
            SELECT choice_id, label, is_correct, sort_order FROM choices
            WHERE question_id = :id ORDER BY sort_order
            """,
            {"id": question_id},
        )

    def hints(self, question_id: int) -> list[dict[str, Any]]:
        return self._all(
            """
            SELECT hint_id, body, penalty, sort_order FROM hints
            WHERE question_id = :id ORDER BY sort_order
            """,
            {"id": question_id},
        )

    def attachments(self, question_id: int) -> list[dict[str, Any]]:
        return self._all(
            """
            SELECT attachment_id, file_name, size_bytes, sha256 FROM attachments
            WHERE question_id = :id ORDER BY attachment_id
            """,
            {"id": question_id},
        )

    def stats(self, question_id: int) -> dict[str, Any]:
        # 挑戦人数は「答えた人の数」。正答率は回答のうち正解の割合(回答がなければ null)
        return dict(
            self._db.execute(
                text(
                    """
                    SELECT count(DISTINCT g.user_id)::int AS attempts,
                           CASE WHEN count(*) = 0 THEN NULL
                                ELSE round(avg(a.is_correct::int), 3)::float END
                               AS correct_rate
                    FROM answers a JOIN game_sessions g ON g.session_id = a.session_id
                    WHERE a.question_id = :id
                    """
                ),
                {"id": question_id},
            )
            .mappings()
            .one()
        )

    def term_is_published(self, term_id: int) -> bool:
        return (
            self._one(
                "SELECT 1 AS x FROM terms WHERE term_id = :id AND is_published AND deleted_at IS NULL",
                {"id": term_id},
            )
            is not None
        )

    def set_published(self, question_id: int, is_published: bool) -> None:
        self._db.execute(
            text(
                """
                UPDATE questions SET is_published = :p, updated_at = now()
                WHERE question_id = :id
                """
            ),
            {"id": question_id, "p": is_published},
        )

    def audit(
        self,
        admin_id: int,
        action: str,
        target_id: int,
        detail: dict[str, Any],
        ip: str | None,
    ) -> None:
        """操作記録(追記のみ)。正解(flag)・パスワード・メールアドレスは書かない。"""
        self._db.execute(
            text(
                """
                INSERT INTO admin_audit_logs (admin_id, action, target_type, target_id, detail,
                    ip_address)
                VALUES (:a, :act, 'question', :t, CAST(:d AS jsonb), CAST(:ip AS inet))
                """
            ),
            {
                "a": admin_id,
                "act": action,
                "t": str(target_id),
                "d": json.dumps(detail, ensure_ascii=False, default=str),
                "ip": ip,
            },
        )
