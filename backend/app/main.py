from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .core.errors import install_error_handlers
from .routers import admin_questions, auth, game_sessions, health, questions, ranking

API_PREFIX = "/api/v1"
IS_DEV = settings.app_env == "dev"

# 本番では /docs を公開しない(基本設計書 2.2)
app = FastAPI(
    title="ダダサイバー攻撃 API",
    docs_url="/docs" if IS_DEV else None,
    redoc_url=None,
    openapi_url="/openapi.json" if IS_DEV else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,  # ログイン状態を Cookie で送るため
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)
install_error_handlers(app)
for r in (health, auth, questions, game_sessions, ranking, admin_questions):
    app.include_router(r.router, prefix=API_PREFIX)
