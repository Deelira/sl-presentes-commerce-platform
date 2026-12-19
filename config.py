import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
UNSAFE_SECRET_VALUES = {
    "change-me-in-production-please",
    "troque-esta-chave-em-producao",
    "dev-local-secret-change-me",
}


def _normalize_database_uri(uri: str | None) -> str:
    if not uri:
        return f"sqlite:///{BASE_DIR / 'instance' / 'sl-presentes.db'}"

    if uri.startswith("postgres://"):
        return "postgresql://" + uri.removeprefix("postgres://")

    if uri.startswith("sqlite:///") and not uri.startswith("sqlite:////"):
        relative_path = uri.replace("sqlite:///", "", 1)
        absolute_path = (BASE_DIR / relative_path).resolve()
        return f"sqlite:///{absolute_path}"

    return uri


def get_env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name, default)
    if value is None:
        return None

    return value.strip()


def is_placeholder(value: str | None) -> bool:
    if value is None:
        return True

    return value.strip().lower() in UNSAFE_SECRET_VALUES


class Config:
    APP_ENV = get_env("FLASK_ENV", "development")
    DEBUG = get_env("FLASK_DEBUG", "true" if APP_ENV == "development" else "false").lower() == "true"

    SECRET_KEY = get_env("SECRET_KEY") or (
        "dev-local-secret-change-me" if APP_ENV != "production" else None
    )

    SQLALCHEMY_DATABASE_URI = _normalize_database_uri(get_env("DATABASE_URL"))
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_TIME_LIMIT = 3600
    UPLOAD_FOLDER = BASE_DIR / "static" / "images" / "uploads"
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024  # 8 MB
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = APP_ENV == "production"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SECURE = APP_ENV == "production"

    # WhatsApp da loja (pedidos da vitrine). Sobrescreva com WHATSAPP_NUMBER.
    STORE_WHATSAPP_NUMBER = get_env("WHATSAPP_NUMBER", "5583991148158")

    # Cupom demonstrável da vitrine (a loja troca/desliga por ambiente,
    # sem mexer no código): CUPOM_CODIGO, CUPOM_PERCENTUAL, CUPOM_ATIVO.
    CUPOM_CODIGO = get_env("CUPOM_CODIGO", "BEMVINDA10")
    CUPOM_PERCENTUAL = get_env("CUPOM_PERCENTUAL", "10")
    CUPOM_ATIVO = get_env("CUPOM_ATIVO", "false").lower() == "true"

    # Pix manual por chave (opcional): sem os três valores, o botão Pix
    # não aparece e a loja segue finalizando só pelo WhatsApp.
    PIX_KEY = get_env("PIX_KEY")
    PIX_RECEIVER_NAME = get_env("PIX_RECEIVER_NAME")
    PIX_CITY = get_env("PIX_CITY")

    STORE_NAME = "SL PRESENTES"
    STORE_TAGLINE = "Tudo para surpreender quem você ama!"
    CURRENCY = "R$"


# E-mail transacional opcional, configurado somente por variáveis de ambiente.
MAIL_SERVER = get_env("MAIL_SERVER", "smtp.gmail.com")
MAIL_PORT = int(get_env("MAIL_PORT", "587"))
MAIL_USE_TLS = get_env("MAIL_USE_TLS", "true").lower() == "true"
MAIL_USE_SSL = get_env("MAIL_USE_SSL", "false").lower() == "true"
MAIL_USERNAME = get_env("MAIL_USERNAME")
MAIL_PASSWORD = get_env("MAIL_PASSWORD")
MAIL_DEFAULT_SENDER = get_env("MAIL_DEFAULT_SENDER", MAIL_USERNAME)
