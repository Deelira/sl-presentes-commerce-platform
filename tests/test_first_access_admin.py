"""Primeiro acesso da administradora: cadastra a senha uma unica vez.

Roda em subprocesso porque importar app.py cria a aplicacao (bootstrap
incluido); cada cenario usa um banco SQLite temporario proprio.
"""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EMAIL = "administradora@loja.com.br"

SCENARIO = textwrap.dedent(
    """
    from app import application, _bootstrap_first_access_admin
    from models import db
    from models.user import User

    application.config["TESTING"] = True
    application.config["WTF_CSRF_ENABLED"] = False
    client = application.test_client()
    email = "administradora@loja.com.br"

    # Tela de login oferece o primeiro acesso.
    page = client.get("/auth/login")
    assert page.status_code == 200
    assert "Primeiro acesso? Cadastre sua senha" in page.get_data(as_text=True)

    with application.app_context():
        user = User.query.filter_by(email=email).first()
        assert user is not None and user.is_admin and user.is_active_flag
        assert user.password_setup_pending is True
        assert user.password_setup_completed_at is None

    # Login normal nao entra enquanto pendente.
    resp = client.post("/auth/login", data={"email": email, "password": "qualquer1"})
    assert resp.status_code == 302 and "/auth/primeiro-acesso" in resp.headers["Location"]

    # E-mail errado nao cadastra.
    resp = client.post(
        "/auth/primeiro-acesso",
        data={"email": "outra@loja.com.br", "password": "SenhaNova123", "confirm": "SenhaNova123"},
    )
    assert resp.status_code == 200
    assert "não está disponível" in resp.get_data(as_text=True)

    # Pendente cadastra e ja entra no painel.
    resp = client.post(
        "/auth/primeiro-acesso",
        data={"email": email, "password": "SenhaNova123", "confirm": "SenhaNova123"},
    )
    assert resp.status_code == 302 and "/admin" in resp.headers["Location"]
    with application.app_context():
        user = User.query.filter_by(email=email).first()
        assert user.password_setup_pending is False
        assert user.password_setup_completed_at is not None
        assert user.check_password("SenhaNova123")
    client.get("/auth/logout")

    # Segundo cadastro e recusado e nao troca a senha.
    resp = client.post(
        "/auth/primeiro-acesso",
        data={"email": email, "password": "OutraSenha456", "confirm": "OutraSenha456"},
    )
    assert resp.status_code == 200
    assert "não está disponível" in resp.get_data(as_text=True)

    # Bootstrap de novo (redeploy) nao reabre o primeiro acesso.
    with application.app_context():
        _bootstrap_first_access_admin()
        user = User.query.filter_by(email=email).first()
        assert user.password_setup_pending is False

    # Login normal com a senha cadastrada funciona.
    resp = client.post("/auth/login", data={"email": email, "password": "SenhaNova123"})
    assert resp.status_code == 302 and "/admin" in resp.headers["Location"]
    client.get("/auth/logout")

    # A senha da segunda tentativa nao vale.
    resp = client.post("/auth/login", data={"email": email, "password": "OutraSenha456"})
    assert resp.status_code == 200
    assert "Credenciais inválidas" in resp.get_data(as_text=True)

    print("cenario ok")
    """
)


def _run(tmp_path, prepare=None):
    db_path = tmp_path / "teste.db"
    if prepare is not None:
        prepare(db_path)
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{db_path}",
        "FIRST_ACCESS_ADMIN_EMAIL": EMAIL,
        "SECRET_KEY": "teste-primeiro-acesso",
        "FLASK_ENV": "development",
    }
    env.pop("INIT_ADMIN_EMAIL", None)
    env.pop("INIT_ADMIN_PASSWORD", None)
    result = subprocess.run(
        [sys.executable, "-c", SCENARIO],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "cenario ok" in result.stdout


def test_first_access_new_account(tmp_path):
    _run(tmp_path)


def test_first_access_existing_account_old_schema(tmp_path):
    """Banco antigo sem as colunas novas e conta ja existente."""
    import sqlite3

    from werkzeug.security import generate_password_hash

    def prepare(db_path):
        conn = sqlite3.connect(db_path)
        conn.execute(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                name VARCHAR(120) NOT NULL,
                email VARCHAR(180) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL,
                phone VARCHAR(30),
                cpf VARCHAR(14),
                role VARCHAR(20) NOT NULL,
                is_active_flag BOOLEAN,
                created_at DATETIME
            )
            """
        )
        conn.execute(
            "INSERT INTO users (name, email, password_hash, role, is_active_flag) "
            "VALUES (?, ?, ?, 'admin', 1)",
            ("Administradora", EMAIL, generate_password_hash("SenhaAntiga123")),
        )
        conn.commit()
        conn.close()

    _run(tmp_path, prepare=prepare)
