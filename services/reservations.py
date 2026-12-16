"""Reservas de pedidos WhatsApp sem conta de cliente."""

from datetime import datetime, timedelta

from models import db
from models.order import Order
from models.product import Product

RESERVATION_HOURS = 2


def release_expired_reservations():
    """Cancela reservas WhatsApp vencidas e devolve o estoque.

    A expiração é preguiçosa: roda nas visitas à loja/carrinho/admin,
    sem precisar de job no plano gratuito.
    """
    cutoff = datetime.utcnow() - timedelta(hours=RESERVATION_HOURS)
    expired = (
        Order.query.filter(
            Order.status == "pendente",
            Order.payment_method == "WhatsApp",
            Order.created_at <= cutoff,
        )
        .all()
    )
    if not expired:
        return 0
    for order in expired:
        for item in order.items:
            product = db.session.get(Product, item.product_id)
            if product:
                product.stock += item.quantity
        order.status = "cancelado"
        order.payment_note = "Reserva expirada após 2 horas sem confirmação."
    db.session.commit()
    return len(expired)
