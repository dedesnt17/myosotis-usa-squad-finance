"""Minimal FastAPI entrypoint for Myosotis x USA Squad."""

import logging

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.auth import router as auth_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.finance import router as finance_router
from app.api.v1.ai import router as ai_router
from app.api.v1.users import router as users_router
from app.api.v1.reports import router as reports_router
from app.api.v1.public import router as public_router
from app.core.config import get_settings
from app.core.database import check_database_connection

logger = logging.getLogger(__name__)
settings = get_settings()


def _api_docs_urls(app_env: str) -> dict[str, str | None]:
    """Disable public API docs in production; keep defaults in dev/test."""
    if (app_env or "").strip().lower() == "production":
        return {"docs_url": None, "redoc_url": None, "openapi_url": None}
    return {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    **_api_docs_urls(settings.app_env),
)

# Explicit CORS allowlist (no wildcard). Safe default for local dev only.
_allowed_origins = settings.allowed_origins_list() or [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "X-Share-Token", "Accept"],
)

app.include_router(auth_router)
app.include_router(dashboard_router)
app.include_router(finance_router)
app.include_router(ai_router)
app.include_router(users_router)
app.include_router(reports_router)
app.include_router(public_router)


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    """Return basic service liveness status."""
    return {"status": "ok"}


@app.get("/health/db", tags=["system"])
def database_health_check() -> JSONResponse:
    """Verify PostgreSQL connectivity without exposing credentials or internal details."""
    if not settings.has_database_password():
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "error",
                "database": "unconfigured",
                "detail": "Database password is not configured in backend/.env.",
            },
        )

    try:
        is_connected = check_database_connection()
    except SQLAlchemyError as exc:
        logger.error("Database health check failed (%s).", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "error",
                "database": "unavailable",
                "detail": "Unable to connect to PostgreSQL.",
            },
        )

    if not is_connected:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "error",
                "database": "unavailable",
                "detail": "Database connection verification failed.",
            },
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": "ok",
            "database": "connected",
        },
    )
