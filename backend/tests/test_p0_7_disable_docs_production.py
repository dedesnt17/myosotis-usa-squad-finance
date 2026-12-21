"""P0-7: disable public API docs in production (no DB)."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import _api_docs_urls  # noqa: E402


def _make_app(app_env: str) -> FastAPI:
    app = FastAPI(title="test", version="0.0.0", **_api_docs_urls(app_env))
    @app.get("/health")
    def health():
        return {"status": "ok"}
    return app


def test_docs_urls_disabled_for_production():
    assert _api_docs_urls("production") == {"docs_url": None, "redoc_url": None, "openapi_url": None}
    assert _api_docs_urls(" PRODUCTION ") == {"docs_url": None, "redoc_url": None, "openapi_url": None}


def test_docs_urls_enabled_for_non_production():
    assert _api_docs_urls("local") == {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}
    assert _api_docs_urls("test") == {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}
    assert _api_docs_urls("") == {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}


def test_production_returns_404_for_docs_endpoints():
    client = TestClient(_make_app("production"))
    for path in ("/docs", "/redoc", "/openapi.json"):
        res = client.get(path)
        assert res.status_code == 404, path
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}


def test_development_keeps_docs_available():
    client = TestClient(_make_app("local"))
    docs = client.get("/docs")
    assert docs.status_code == 200
    redoc = client.get("/redoc")
    assert redoc.status_code == 200
    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    assert openapi.json().get("openapi")
