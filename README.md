# ダダサイバー攻撃

設計書: DDC-DES-001（基本）/ DDC-DDS-P1〜P4（詳細）

## URL を発行する手順
1. GitHub で新しいリポジトリを作る（例: `dada-cyber`）
2. このフォルダの中身をそのリポジトリの `main` に push する
3. GitHub の Settings → Pages → Build and deployment の Source を **GitHub Actions** にする
4. Actions タブで "Deploy to GitHub Pages" が緑になれば、公開 URL は
   `https://<ユーザー名>.github.io/<リポジトリ名>/`

## 注意
- GitHub Pages は静的ファイル専用。FastAPI・PostgreSQL（判定・認証）は動かせないため、配信先は別途決める（DES-01）。
- 画面だけの公開なら、`web/` に Next.js の静的出力（`output: 'export'`）を置いて同じ手順で公開できる。
- 公開リポジトリに、正解・フラグ・秘密鍵・`.env` を入れない。

## Lint / フォーマッタ（3.3）
| 対象 | Lint | フォーマッタ | 設定ファイル |
|---|---|---|---|
| API（`backend/`, Python 3.12） | Ruff | Ruff format | `backend/pyproject.toml` |
| 画面（`web/`, Next.js / TypeScript） | ESLint（`eslint-config-next`） | Prettier | `.prettierrc.json` / `.prettierignore` |
| 共通 | — | EditorConfig | `.editorconfig` |

```bash
# API
cd backend
ruff check . --fix
ruff format .

# 画面（web/ に Next.js を作った後）
cd web
npx eslint .
npx prettier --write . --ignore-path ../.prettierignore
```

- VS Code は推奨拡張（`.vscode/extensions.json`）を入れると、保存時に自動で整形される（`.vscode/settings.json`）。
- CI（`.github/workflows/ci.yml`）で PR ごとに同じチェックを行う。画面側は `web/package.json` ができると自動で有効になる。
- `web/` を `create-next-app` で作るときは ESLint を「Yes」にし、`npm i -D prettier eslint-config-prettier` を追加して ESLint の設定に `prettier` を加える（ESLint と Prettier の整形ルールがぶつからないようにする）。
