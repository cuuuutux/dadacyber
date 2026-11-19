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
