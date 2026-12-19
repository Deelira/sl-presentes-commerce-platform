"""Regressao: /healthz publico legivel pela tela de loading estatica."""
from pathlib import Path

APP_PY = Path(__file__).resolve().parents[1] / "app.py"


def test_healthz_allows_loading_screen_to_read_status():
    source = APP_PY.read_text(encoding="utf-8")
    healthz = source.split('@app.get("/healthz")', 1)[1].split("# Error handlers", 1)[0]
    assert 'response.headers["Access-Control-Allow-Origin"] = "*"' in healthz
    assert 'response.headers["Cache-Control"] = "no-store"' in healthz
    assert "response.status_code = status_code" in healthz


def test_cors_is_scoped_to_healthz_only():
    source = APP_PY.read_text(encoding="utf-8")
    assert source.count("Access-Control-Allow-Origin") == 1
