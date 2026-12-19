import os
import tempfile

os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault(
    "DATABASE_URL", "sqlite:///" + os.path.join(tempfile.gettempdir(), "sl-test-import.db")
)

import pytest

from app import create_app
from config import Config
from models import db
from models.category import Category
from models.order import Order
from models.product import Product
from services.pix import build_pix_payload, crc16_ccitt, normalize_txid


class TestConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    PIX_KEY = "chave-aleatoria-de-teste"
    PIX_RECEIVER_NAME = "SL Presentes Teste"
    PIX_CITY = "João Pessoa"


@pytest.fixture()
def client():
    app = create_app(TestConfig)
    with app.app_context():
        db.drop_all()
        db.create_all()
        cat = Category(name="Perfumaria", slug="perfumaria")
        db.session.add(cat)
        db.session.flush()
        db.session.add_all([
            Product(sku="EST-1", name="Kit Presente Natal Estoque", slug="kit-natal-estoque",
                    description="kit presente de natal", price=100.0, stock=2,
                    is_active=True, category_id=cat.id, fulfillment_type="estoque"),
            Product(sku="ENC-1", name="Kit Presente Natal Encomenda", slug="kit-natal-encomenda",
                    description="Coleção Natal 2026 SL Presentes. Sob encomenda", price=80.0, stock=1,
                    is_active=True, category_id=cat.id, fulfillment_type="encomenda"),
        ])
        db.session.commit()
        yield app.test_client()
        db.session.remove()
        db.drop_all()


def test_pix_payload_crc_valor_e_txid():
    payload = build_pix_payload(
        key="chave-aleatoria", receiver_name="SL Presentes", city="João Pessoa",
        amount=123.4, order_code="SLP-261219-ABC123",
    )
    assert "br.gov.bcb.pix" in payload
    assert "5406123.40" in payload
    assert normalize_txid("SLP-261219-ABC123") in payload
    assert payload[-4:] == crc16_ccitt(payload[:-4])


def test_home_e_filtro_natal_com_decoracao(client):
    home = client.get("/").get_data(as_text=True)
    assert "christmas-hero" in home and "christmas-hero__media" in home
    assert "christmas-garland" not in home
    assert "SL Presentes Logo Modernizada" not in home
    assert "ocasiao=natal" in home
    natal = client.get("/produtos?ocasiao=natal").get_data(as_text=True)
    assert "christmas-catalog" in natal and "christmas-collection-head" in natal
    assert "christmas-garland" not in natal
    assert "Presentes de" in natal and "Natal" in natal
    assert "ENCOMENDA" in natal
    assert "Sob encomenda — confirmar prazo" not in natal


def test_pix_estoque_cria_pedido_e_pagina_com_qr(client):
    client.post("/cart/add/1", data={"qty": 1})
    cart = client.get("/cart/").get_data(as_text=True)
    assert "Pagar com Pix" in cart and "Finalizar diretamente com Socorro Lira" in cart
    response = client.post("/cart/pix")
    assert response.status_code == 302
    assert "/cart/pagamento/pix/" in response.headers["Location"]
    page = client.get(response.headers["Location"]).get_data(as_text=True)
    assert "QR Code Pix" in page and "Pix copia e cola" in page
    assert "Já paguei" in page and "wa.me" in page
    order = Order.query.one()
    assert order.payment_method == "Pix" and order.status == "pendente"
    assert db.session.get(Product, 1).stock == 1


def test_encomenda_bloqueia_pix_e_direciona_whatsapp(client):
    client.post("/cart/add/1", data={"qty": 1})
    client.post("/cart/add/2", data={"qty": 1})
    cart = client.get("/cart/").get_data(as_text=True)
    assert "Pagar com Pix" not in cart
    assert "confirmar disponibilidade e prazo" in cart
    response = client.post("/cart/pix")
    assert response.status_code == 302
    assert Order.query.count() == 0
    assert db.session.get(Product, 1).stock == 2
    assert db.session.get(Product, 2).stock == 1
    # WhatsApp segue disponível para o pedido misto inteiro.
    response = client.post("/cart/whatsapp")
    assert response.status_code == 302
    assert response.headers["Location"].startswith("https://wa.me/")
    order = Order.query.one()
    assert order.payment_method == "WhatsApp"
    assert order.payment_data["has_encomenda"] is True


def test_whatsapp_estoque_continua_funcionando(client):
    client.post("/cart/add/1", data={"qty": 1})
    response = client.post("/cart/whatsapp")
    assert response.status_code == 302
    assert "wa.me" in response.headers["Location"]
    assert Order.query.one().payment_method == "WhatsApp"
    assert db.session.get(Product, 1).stock == 1


def test_importacao_preserva_estoque_e_adiciona_55_encomendas(client):
    from import_catalogo import import_catalog
    existing = db.session.get(Product, 1)
    existing.sku = "SLP-001"
    existing.stock = 0
    db.session.commit()
    result = import_catalog(reset_stock=False)
    assert result["created"] == 73
    assert Product.query.count() == 75  # + fixture fora do catálogo, desativada
    assert Product.query.filter_by(is_active=True).count() == 72
    assert Product.query.filter_by(fulfillment_type="encomenda", is_active=True).count() == 55
    assert Product.query.filter_by(sku="SLP-001").one().stock == 0
    assert Product.query.filter_by(sku="SLP-011").one().is_active is False
    assert Product.query.filter_by(sku="SLP-018").one().is_active is False


def test_grade_natal_nao_colapsa_com_colunas_bootstrap(client):
    """Filhos da grade têm col-* (width %); a célula da grade deve mandar."""
    css = client.get("/static/css/style.css").get_data(as_text=True)
    assert ".christmas-catalog .row.g-3 > *" in css
    assert "width: auto; max-width: none; padding: 0; margin: 0;" in css


def test_logo_e_cards_originais_sem_redesenho_natalino(client):
    css = client.get("/static/css/style.css").get_data(as_text=True)
    # Logomarca oficial: gradiente original, sem override natalino.
    assert "background: linear-gradient(135deg, #fff, var(--neon));" in css
    assert "christmas-hero) .logo" not in css
    assert "christmas-catalog) .logo" not in css
    # Cards no padrão original: sem moldura/passe-partout/serifada natalina.
    assert ".christmas-catalog .card-neo" not in css
    assert "christmas-hero) .card-neo" not in css
    assert "christmas-photo-soon" not in css


def test_paleta_natalina_unificada_e_logomarca_no_hero():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    css = (root / "static/css/style.css").read_text(encoding="utf-8").lower()
    for rosa in ("#ff69b4", "#d43f7a", "#ff9bd2", "#ffb8e0", "#ff6b8b"):
        assert rosa not in css
    assert "--bg: #071f18" in css
    home = (root / "templates/shop/home.html").read_text(encoding="utf-8")
    navbar = (root / "templates/partials/navbar.html").read_text(encoding="utf-8")
    assert "sl-presentes-logo-natal.svg" in home
    assert "sl-presentes-logo-natal.svg" in navbar
