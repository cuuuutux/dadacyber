-- =====================================================================
-- ダダサイバー攻撃  本番データベース DDL(PostgreSQL 16)
-- もとにした資料:要件定義書 v0.2(2026年10月15日)
-- 版:ER図 第1版(2026年10月21日)
--
-- ・D-17「問題用の使い捨てデータ」は別のデータベース(SQLite)なので、ここには含めない
-- ・ランキングは solves から計算するので、テーブルを作らない
-- ・「(案)」と書いた列は、付録Aの未決事項が決まったら見直す
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. 利用者と管理者
-- ---------------------------------------------------------------------

-- D-01 ユーザー
CREATE TABLE users (
    user_id             UUID         PRIMARY KEY DEFAULT gen_random_uuid(), -- 連番にしない(IDOR対策)
    email               VARCHAR(254),                -- 退会時にNULLにする(R-17)
    password_hash       VARCHAR(255),                -- ソルト込みのハッシュ。退会時にNULL
    nickname            VARCHAR(12)  NOT NULL,       -- 重複可(R-02)
    email_verified_at   TIMESTAMPTZ,                 -- NULL=メール未確認(仮登録)
    terms_version       VARCHAR(20),                 -- 同意した利用規約の版(案:付録A No.11)
    terms_agreed_at     TIMESTAMPTZ,                 -- 利用規約に同意した日時(案)
    is_suspended        BOOLEAN      NOT NULL DEFAULT FALSE, -- 管理者による利用停止
    failed_login_count  SMALLINT     NOT NULL DEFAULT 0,     -- 連続ログイン失敗回数
    locked_until        TIMESTAMPTZ,                 -- この日時まではログイン不可
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    deleted_at          TIMESTAMPTZ,                 -- 退会日時(論理削除)
    CONSTRAINT ck_users_nickname_len CHECK (char_length(nickname) BETWEEN 1 AND 12),
    CONSTRAINT ck_users_withdrawn    CHECK (deleted_at IS NULL OR (email IS NULL AND password_hash IS NULL)),
    CONSTRAINT ck_users_active       CHECK (deleted_at IS NOT NULL OR (email IS NOT NULL AND password_hash IS NOT NULL))
);
-- 大文字・小文字の違いだけのメールアドレスを二重登録させない(R-01)
CREATE UNIQUE INDEX uq_users_email ON users (lower(email)) WHERE email IS NOT NULL;

-- D-02 管理者
CREATE TABLE admins (
    admin_id            INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    login_id            VARCHAR(50)  NOT NULL UNIQUE,
    password_hash       VARCHAR(255) NOT NULL,
    totp_secret_enc     BYTEA,                        -- 二要素認証の秘密鍵(暗号化して保存)(案:付録A No.5)
    failed_login_count  SMALLINT     NOT NULL DEFAULT 0,
    locked_until        TIMESTAMPTZ,
    is_active           BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- (要件定義書への追加が必要)ログイン状態:5.5「ログイン状態はサーバー側で管理」
CREATE TABLE user_sessions (
    session_token_hash  CHAR(64)     PRIMARY KEY,     -- Cookieの値そのものではなく、そのSHA-256
    user_id             UUID         NOT NULL REFERENCES users (user_id),
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    expires_at          TIMESTAMPTZ  NOT NULL,
    revoked_at          TIMESTAMPTZ                   -- ログアウト・パスワード変更・退会で無効化
);
CREATE INDEX ix_user_sessions_user ON user_sessions (user_id);

CREATE TABLE admin_sessions (
    session_token_hash  CHAR(64)     PRIMARY KEY,
    admin_id            INTEGER      NOT NULL REFERENCES admins (admin_id),
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    expires_at          TIMESTAMPTZ  NOT NULL,
    revoked_at          TIMESTAMPTZ
);
CREATE INDEX ix_admin_sessions_admin ON admin_sessions (admin_id);

-- D-03 一時的な確認情報(メール確認・パスワード再設定)
CREATE TABLE user_tokens (
    token_id            BIGINT       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id             UUID         NOT NULL REFERENCES users (user_id),
    purpose             VARCHAR(20)  NOT NULL,
    token_hash          CHAR(64)     NOT NULL UNIQUE, -- リンクの値はハッシュで保存(DBが漏れても使えない)
    expires_at          TIMESTAMPTZ  NOT NULL,
    used_at             TIMESTAMPTZ,                  -- NULL=未使用。1回使ったら埋める
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT ck_user_tokens_purpose CHECK (purpose IN ('verify_email', 'reset_password'))
);
CREATE INDEX ix_user_tokens_user ON user_tokens (user_id);

-- ---------------------------------------------------------------------
-- 2. 問題
-- ---------------------------------------------------------------------

-- D-04 分野
CREATE TABLE categories (
    category_id         SMALLINT     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name                VARCHAR(30)  NOT NULL UNIQUE,
    sort_order          SMALLINT     NOT NULL
);

-- D-05 用語(ミニゲーム)
CREATE TABLE terms (
    term_id             INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    word                VARCHAR(100) NOT NULL UNIQUE,
    description         TEXT         NOT NULL,
    is_published        BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    deleted_at          TIMESTAMPTZ
);

-- D-06 問題
CREATE TABLE questions (
    question_id         INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    mode                VARCHAR(10)  NOT NULL,        -- beginner / expert
    category_id         SMALLINT     REFERENCES categories (category_id), -- 経験者向けのみ
    term_id             INTEGER      REFERENCES terms (term_id),           -- 入門者向けのみ
    format              VARCHAR(20),                  -- ミニゲームの出題形式(R-15)例:word_to_meaning
    answer_type         VARCHAR(10)  NOT NULL,        -- choice / text
    body                TEXT         NOT NULL,
    explanation         TEXT         NOT NULL,
    points              SMALLINT     NOT NULL,        -- 配点(R-09)
    flag_hash           CHAR(64),                     -- 文字入力の正解のSHA-256。正解そのものは保存しない
    is_case_sensitive   BOOLEAN      NOT NULL DEFAULT TRUE,
    is_published        BOOLEAN      NOT NULL DEFAULT FALSE,
    previous_question_id INTEGER     REFERENCES questions (question_id), -- 作り直す前の問題(R-18)
    created_by          INTEGER      NOT NULL REFERENCES admins (admin_id),
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    deleted_at          TIMESTAMPTZ,
    CONSTRAINT ck_questions_mode        CHECK (mode IN ('beginner', 'expert')),
    CONSTRAINT ck_questions_answer_type CHECK (answer_type IN ('choice', 'text')),
    CONSTRAINT ck_questions_points      CHECK (points >= 0),
    -- 入門者向けは「用語・形式あり、分野なし、選択式」。経験者向けは「分野あり、用語・形式なし」
    CONSTRAINT ck_questions_by_mode CHECK (
        (mode = 'beginner' AND term_id IS NOT NULL AND format IS NOT NULL
                           AND category_id IS NULL AND answer_type = 'choice')
     OR (mode = 'expert'   AND category_id IS NOT NULL AND term_id IS NULL AND format IS NULL)
    ),
    -- 文字入力の問題だけが正解のハッシュを持つ
    CONSTRAINT ck_questions_flag CHECK ((answer_type = 'text') = (flag_hash IS NOT NULL))
);
CREATE INDEX ix_questions_category ON questions (category_id) WHERE deleted_at IS NULL;
CREATE INDEX ix_questions_term     ON questions (term_id)     WHERE deleted_at IS NULL;

-- D-07 選択肢
CREATE TABLE choices (
    choice_id           INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    question_id         INTEGER      NOT NULL REFERENCES questions (question_id),
    label               TEXT         NOT NULL,
    is_correct          BOOLEAN      NOT NULL DEFAULT FALSE, -- この列はAPIでブラウザに返さない(R-11)
    sort_order          SMALLINT     NOT NULL,
    CONSTRAINT uq_choices_order UNIQUE (question_id, sort_order),
    CONSTRAINT ck_choices_order CHECK (sort_order BETWEEN 1 AND 4)   -- 選択肢は2〜4個
);
-- answers から「その問題の選択肢か」を確かめるための一意キー
ALTER TABLE choices ADD CONSTRAINT uq_choices_question UNIQUE (question_id, choice_id);

-- D-08 ヒント
CREATE TABLE hints (
    hint_id             INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    question_id         INTEGER      NOT NULL REFERENCES questions (question_id),
    body                TEXT         NOT NULL,
    penalty             SMALLINT     NOT NULL DEFAULT 30, -- 減点(仮)(R-10)
    sort_order          SMALLINT     NOT NULL DEFAULT 1,
    CONSTRAINT uq_hints_order UNIQUE (question_id, sort_order),
    CONSTRAINT ck_hints_penalty CHECK (penalty >= 0)
);

-- D-09 配布ファイル(ファイル本体はDBの外のストレージに置く)
CREATE TABLE attachments (
    attachment_id       INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    question_id         INTEGER      NOT NULL REFERENCES questions (question_id),
    file_name           VARCHAR(255) NOT NULL,        -- 利用者に見せる名前
    storage_key         VARCHAR(255) NOT NULL UNIQUE, -- 保存先の名前(ランダム。利用者の入力を使わない)
    content_type        VARCHAR(100) NOT NULL,
    size_bytes          INTEGER      NOT NULL,
    sha256              CHAR(64)     NOT NULL,        -- 配布ファイルが改ざんされていないかの確認用
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT ck_attachments_size CHECK (size_bytes BETWEEN 1 AND 10485760) -- 10MBまで(案)
);

-- ---------------------------------------------------------------------
-- 3. 遊んだ記録
-- ---------------------------------------------------------------------

-- D-10 ゲームの結果(ゲストは保存しないので user_id は必須)
CREATE TABLE game_sessions (
    session_id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID         NOT NULL REFERENCES users (user_id),
    mode                VARCHAR(10)  NOT NULL,
    category_id         SMALLINT     REFERENCES categories (category_id),
    score               INTEGER      NOT NULL DEFAULT 0,
    correct_count       SMALLINT     NOT NULL DEFAULT 0,
    end_reason          VARCHAR(10),                  -- NULL=プレイ中
    started_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    ended_at            TIMESTAMPTZ,
    CONSTRAINT ck_sessions_mode CHECK (
        (mode = 'beginner' AND category_id IS NULL) OR (mode = 'expert' AND category_id IS NOT NULL)
    ),
    CONSTRAINT ck_sessions_end CHECK (end_reason IN ('hp_zero', 'time_up', 'quit')),
    CONSTRAINT ck_sessions_ended CHECK ((end_reason IS NULL) = (ended_at IS NULL))
);
CREATE INDEX ix_sessions_user ON game_sessions (user_id, started_at DESC);

-- D-11 回答の記録(学習ログ)
CREATE TABLE answers (
    answer_id           BIGINT       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id          UUID         NOT NULL REFERENCES game_sessions (session_id),
    question_id         INTEGER      NOT NULL REFERENCES questions (question_id),
    choice_id           INTEGER,                      -- 選択式で選んだ選択肢
    submitted_text      VARCHAR(200),                 -- 文字入力で送った内容(よくある間違いの分析用)
    is_timeout          BOOLEAN      NOT NULL DEFAULT FALSE, -- 1問の制限時間切れ(R-14)
    is_correct          BOOLEAN      NOT NULL,
    response_ms         INTEGER      NOT NULL,        -- 答えるまでの時間(ミリ秒)
    answered_at         TIMESTAMPTZ  NOT NULL DEFAULT now(),
    -- 選んだ選択肢が「その問題の選択肢」であることをDBで保証する
    CONSTRAINT fk_answers_choice FOREIGN KEY (question_id, choice_id)
        REFERENCES choices (question_id, choice_id),
    CONSTRAINT ck_answers_input CHECK (
        (is_timeout AND choice_id IS NULL AND submitted_text IS NULL AND NOT is_correct)
     OR (NOT is_timeout AND (choice_id IS NULL) <> (submitted_text IS NULL))
    ),
    CONSTRAINT ck_answers_ms CHECK (response_ms >= 0),
    CONSTRAINT uq_answers_solve_ref UNIQUE (answer_id, question_id)
);
CREATE INDEX ix_answers_session  ON answers (session_id);
CREATE INDEX ix_answers_question ON answers (question_id);

-- (要件定義書への追加が必要)ヒントの閲覧記録:減点は「ヒントを見たか」で決まり、
-- 見るのは答える前・別のプレイのこともあるので、回答ではなく「人×ヒント」で記録する
CREATE TABLE hint_views (
    user_id             UUID         NOT NULL REFERENCES users (user_id),
    hint_id             INTEGER      NOT NULL REFERENCES hints (hint_id),
    viewed_at           TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, hint_id)
);

-- D-12 正解の記録(経験者向け。1人1問1回だけ:R-08)
CREATE TABLE solves (
    user_id             UUID         NOT NULL REFERENCES users (user_id),
    question_id         INTEGER      NOT NULL REFERENCES questions (question_id),
    answer_id           BIGINT       NOT NULL UNIQUE,  -- 初めて正解した回答
    points_awarded      SMALLINT     NOT NULL,         -- 配点−ヒントの減点(0未満にしない)
    solved_at           TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, question_id),                -- これが「得点は初回の正解だけ」をDBで保証する
    CONSTRAINT fk_solves_answer FOREIGN KEY (answer_id, question_id)
        REFERENCES answers (answer_id, question_id),
    CONSTRAINT ck_solves_points CHECK (points_awarded >= 0)
);

-- ---------------------------------------------------------------------
-- 4. 称号・バッジ
-- ---------------------------------------------------------------------

-- D-13 称号(得点の範囲で決まる。ほかのテーブルとはつながず、結果画面で計算する)
CREATE TABLE titles (
    title_id            SMALLINT     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    mode                VARCHAR(10)  NOT NULL,        -- モードごとに称号を分ける(案)
    name                VARCHAR(30)  NOT NULL,
    min_score           INTEGER      NOT NULL,
    CONSTRAINT uq_titles UNIQUE (mode, min_score),
    CONSTRAINT ck_titles_mode CHECK (mode IN ('beginner', 'expert'))
);

-- D-14 バッジ
CREATE TABLE badges (
    badge_id            SMALLINT     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name                VARCHAR(30)  NOT NULL UNIQUE,
    description         TEXT         NOT NULL,
    condition_type      VARCHAR(30)  NOT NULL,        -- 例:total_points / category_clear / streak(案:付録A No.2)
    condition_value     INTEGER                       -- 例:500(点)
);

-- D-15 獲得したバッジ(users と badges の多対多を分解する中間テーブル)
CREATE TABLE user_badges (
    user_id             UUID         NOT NULL REFERENCES users (user_id),
    badge_id            SMALLINT     NOT NULL REFERENCES badges (badge_id),
    session_id          UUID         REFERENCES game_sessions (session_id), -- どのプレイで獲得したか(結果画面の「新しいバッジ」)
    earned_at           TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, badge_id)                   -- 同じバッジは1人1回(R-16)
);

-- ---------------------------------------------------------------------
-- 5. 管理者の操作記録
-- ---------------------------------------------------------------------

-- D-16 管理者の操作記録(追記のみ。更新・削除の権限をアプリに与えない)
CREATE TABLE admin_audit_logs (
    log_id              BIGINT       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    admin_id            INTEGER      NOT NULL REFERENCES admins (admin_id),
    action              VARCHAR(50)  NOT NULL,        -- 例:question.update / user.suspend
    target_type         VARCHAR(30)  NOT NULL,        -- 例:question / user
    target_id           VARCHAR(64)  NOT NULL,        -- 対象が消えても記録が残るよう、外部キーにしない
    detail              JSONB,                        -- 変更前後の値(パスワードやメールアドレスは書かない)
    ip_address          INET,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_admin ON admin_audit_logs (admin_id, created_at DESC);
