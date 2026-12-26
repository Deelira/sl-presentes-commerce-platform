"""Application factory."""

import logging
import os
import secrets
from datetime import datetime
from pathlib import Path

from extensions import csrf
from flask import Flask, jsonify, render_template
from flask_login import LoginManager
from flask_mail import Mail
from flask_migrate import Migrate
from sqlalchemy import func, inspect, text

from config import Config, is_placeholder
from models import db
from models.user import User

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _init_sentry():
    """Liga o Sentry sem nunca derrubar a loja.

    DSN publico do projeto sl-presentes como padrao; SENTRY_DSN no
    ambiente sobrescreve, e SENTRY_DSN vazio desliga. Se o pacote nao
    estiver instalado ou o Sentry cair, a loja segue normal.
    """
    dsn = os.environ.get(
        "SENTRY_DSN",
        "https://251d911777fcde1f14def578067dd696@o4512654236450816.ingest.us.sentry.io/4512654247723008",
    ).strip()
    if not dsn:
        return
    try:
        import sentry_sdk
        from sentry_sdk.integrations.flask import FlaskIntegration

        sentry_sdk.init(
            dsn=dsn,
            integrations=[FlaskIntegration()],
            traces_sample_rate=0.1,
            send_default_pii=False,
            environment=os.environ.get("SENTRY_ENVIRONMENT", "production"),
        )
    except Exception:
        logger.warning("Sentry nao inicializado; loja segue sem ele.", exc_info=True)


_init_sentry()

login_manager = LoginManager()

mail = Mail()

migrate = Migrate()


_KNOWN_DEFAULT_CREDENTIALS = {
    "admin@exemplo.com": "admin123",
    "cliente@exemplo.com": "cliente123",
}
_WEAK_PASSWORDS = {"admin123", "cliente123", "123456", "password", "senha123"}


def _disable_known_default_users():
    """Neutraliza contas de demonstração com senha pública conhecida."""
    changed = False
    for email, password in _KNOWN_DEFAULT_CREDENTIALS.items():
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            user.is_active_flag = False
            user.set_password(secrets.token_urlsafe(32))
            changed = True
            logger.warning("Conta de demonstração desativada: %s", email)
    if changed:
        db.session.commit()


def _ensure_user_password_setup_columns():
    """Migracao leve das colunas de primeiro acesso (PostgreSQL/SQLite)."""
    inspector = inspect(db.engine)
    if "users" not in inspector.get_table_names():
        return  # create_all cria a tabela ja com as colunas
    columns = {column["name"] for column in inspector.get_columns("users")}
    dialect = db.engine.dialect.name
    statements = []
    if "password_setup_pending" not in columns:
        if dialect == "postgresql":
            statements.append(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS "
                "password_setup_pending BOOLEAN NOT NULL DEFAULT FALSE"
            )
        else:
            statements.append(
                "ALTER TABLE users ADD COLUMN "
                "password_setup_pending BOOLEAN NOT NULL DEFAULT 0"
            )
    if "password_setup_completed_at" not in columns:
        if dialect == "postgresql":
            statements.append(
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS "
                "password_setup_completed_at TIMESTAMP"
            )
        else:
            statements.append(
                "ALTER TABLE users ADD COLUMN password_setup_completed_at DATETIME"
            )
    if statements:
        with db.engine.begin() as conn:
            for statement in statements:
                conn.execute(text(statement))


def _bootstrap_first_access_admin():
    """Deixa a administradora designada pronta para cadastrar a propria senha.

    O e-mail vem de FIRST_ACCESS_ADMIN_EMAIL (ambiente, nao codigo). Sem
    conta, cria admin ativa com senha aleatoria inutilizavel e pendencia.
    Com conta existente ainda sem primeiro acesso concluido, marca a
    pendencia uma vez; depois que ela cadastra, nunca reabre.
    Retorna o e-mail designado normalizado, ou None.
    """
    email = os.environ.get("FIRST_ACCESS_ADMIN_EMAIL", "").strip().lower()
    if not email or is_placeholder(email) or email.endswith("@exemplo.com"):
        return None

    user = User.query.filter(func.lower(User.email) == email).first()
    if user is None:
        user = User(name="Administradora", email=email, role="admin")
        user.is_active_flag = True
        user.set_password(secrets.token_urlsafe(48))
        user.password_setup_pending = True
        db.session.add(user)
        db.session.commit()
        logger.info("Primeiro acesso da administradora aguardando cadastro: %s", email)
        return email

    changed = False
    if user.email != email:
        user.email = email
        changed = True
    if user.role != "admin":
        user.role = "admin"
        changed = True
    if not user.is_active_flag:
        user.is_active_flag = True
        changed = True
    if user.password_setup_completed_at is None and not user.password_setup_pending:
        user.password_setup_pending = True
        changed = True
    if changed:
        db.session.commit()
    return email


def _bootstrap_admin_user():
    """Cria o admin inicial somente com credenciais explícitas e seguras."""
    _disable_known_default_users()
    first_access_email = _bootstrap_first_access_admin()

    admin_email = os.environ.get("INIT_ADMIN_EMAIL", "").strip()
    admin_password = os.environ.get("INIT_ADMIN_PASSWORD", "")
    if not admin_email or not admin_password:
        return
    if first_access_email and admin_email.lower() == first_access_email:
        return  # ela cadastra a propria senha no primeiro acesso
    if (
        is_placeholder(admin_email)
        or is_placeholder(admin_password)
        or admin_email.lower().endswith("@exemplo.com")
        or admin_password in _WEAK_PASSWORDS
        or len(admin_password) < 12
    ):
        logger.warning("Admin inicial não criado: configure e-mail real e senha forte.")
        return

    if not User.query.filter_by(email=admin_email).first():
        admin = User(name="Administrador", email=admin_email, role="admin")
        admin.set_password(admin_password)
        db.session.add(admin)
        db.session.commit()
        logger.info("Administrador inicial criado: %s", admin_email)


def create_app(config_class=Config):
    app = Flask(__name__, instance_relative_config=False)
    # Atrás do proxy do Render: o Host interno chega como
    # sl-presentes.onrender.com mesmo no domínio customizado, e o
    # Flask-WTF rejeita o POST ("referrer does not match the host").
    # ProxyFix faz o Flask enxergar proto/host originais do visitante.
    from werkzeug.middleware.proxy_fix import ProxyFix

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.config.from_object(config_class)
    app.config["UPLOAD_FOLDER"].mkdir(parents=True, exist_ok=True)

    from pathlib import Path
    instance_path = Path(app.instance_path)
    instance_path.mkdir(parents=True, exist_ok=True)

    if not app.config.get('SQLALCHEMY_DATABASE_URI'):
        db_path = instance_path / "sl-presentes.db"
        app.config['SQLALCHEMY_DATABASE_URI'] = f"sqlite:///{db_path}"

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    mail.init_app(app)
    migrate.init_app(app, db)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Faça login para continuar."
    login_manager.login_message_category = "warning"

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    # Blueprints
    from routes.shop import shop_bp
    from routes.auth import auth_bp
    from routes.cart import cart_bp
    from routes.account import account_bp
    from routes.admin import admin_bp
    from routes.central import central_bp

    # Somente leitura (GET/OPTIONS) com Bearer validado no servidor:
    # CSRF de formulário não se aplica a esse endpoint.
    csrf.exempt(central_bp)
    app.register_blueprint(central_bp)
    app.register_blueprint(shop_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(cart_bp, url_prefix="/cart")
    app.register_blueprint(account_bp, url_prefix="/account")
    app.register_blueprint(admin_bp, url_prefix="/admin")

    @app.context_processor
    def inject_globals():
        from flask import session

        cart = session.get("cart", {})
        cart_count = sum(item["qty"] for item in cart.values()) if cart else 0

        try:
            from models.category import Category
            categories = Category.query.order_by(Category.name).all()
        except:
            categories = []

        return {
            "STORE_NAME": app.config["STORE_NAME"],
            "STORE_TAGLINE": app.config["STORE_TAGLINE"],
            "CURRENCY": app.config["CURRENCY"],
            "WHATSAPP_NUMBER": app.config["STORE_WHATSAPP_NUMBER"],
            "nav_categories": categories,
            "cart_count": cart_count,
        }

    @app.get("/healthz")
    def healthz():
        try:
            db.session.execute(text("SELECT 1"))
            database_status = "ok"
            status_code = 200
        except Exception:
            database_status = "error"
            status_code = 503

        # Verificar se admin foi criado
        admin_exists = False
        try:
            from models.user import User
            admin_exists = User.query.filter_by(role="admin").first() is not None
        except:
            pass

        payload = {
            "status": "ok" if database_status == "ok" else "error",
            "app_env": app.config.get("APP_ENV", "unknown"),
            "database": database_status,
            "admin_configured": admin_exists,
        }

        response = jsonify(payload)
        response.status_code = status_code
        # Publico e somente leitura: permite a tela de loading estatica
        # (GitHub Pages) ler o status enquanto a loja acorda.
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Cache-Control"] = "no-store"
        return response

    # Error handlers
    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(e):
        return render_template("errors/500.html"), 500

    # Jinja filters
    @app.template_filter("brl")
    def brl_filter(value):
        """Formata valor para moeda brasileira"""
        if value is None:
            return "R$ 0,00"
        try:
            return (
                f"R$ {float(value):,.2f}".replace(",", "X")
                .replace(".", ",")
                .replace("X", ".")
            )
        except (ValueError, TypeError):
            return "R$ 0,00"

    @app.template_filter("timeago")
    def timeago_filter(date):
        """Formato amigável de tempo"""
        if not date:
            return "Recentemente"

        now = datetime.utcnow()
        diff = now - date

        if diff.days > 30:
            months = diff.days // 30
            return f"{months} {'mês' if months == 1 else 'meses'} atrás"
        elif diff.days > 7:
            weeks = diff.days // 7
            return f"{weeks} {'semana' if weeks == 1 else 'semanas'} atrás"
        elif diff.days > 0:
            return f"{diff.days} {'dia' if diff.days == 1 else 'dias'} atrás"
        elif diff.seconds > 3600:
            hours = diff.seconds // 3600
            return f"{hours} {'hora' if hours == 1 else 'horas'} atrás"
        elif diff.seconds > 60:
            minutes = diff.seconds // 60
            return f"{minutes} {'minuto' if minutes == 1 else 'minutos'} atrás"
        else:
            return "Agora mesmo"

    # Criar usuários padrão dentro do contexto da aplicação
    with app.app_context():
        _ensure_user_password_setup_columns()
        db.create_all()
        _bootstrap_admin_user()
        # Pedidos de visitante: user_id/cpf deixam de ser obrigatórios.
        # No Postgres existente, create_all não altera colunas; ajuste leve.
        if db.engine.dialect.name == "postgresql":
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE orders ALTER COLUMN user_id DROP NOT NULL"))
                conn.execute(text("ALTER TABLE orders ALTER COLUMN cpf DROP NOT NULL"))
                conn.execute(text(
                    "ALTER TABLE products ADD COLUMN IF NOT EXISTS "
                    "fulfillment_type VARCHAR(20) NOT NULL DEFAULT 'estoque'"
                ))
        # Catálogo: importar com python import_catalogo.py.
        # No Render Free, executar uma vez pelo Build Command e reverter depois.

    return app


# Cria a aplicação para o gunicorn
application = create_app()

if __name__ == "__main__":
    application.run(
        debug=application.config.get("DEBUG", False),
        host="0.0.0.0",
        port=5000,
    )
