from flask import Blueprint, flash, redirect, url_for

account_bp = Blueprint("account", __name__)


@account_bp.route("/")
@account_bp.route("/pedido/<code>")
@account_bp.route("/editar", methods=["GET", "POST"])
def index(code=None):
    """Sem área do cliente: pedidos são acompanhados pelo WhatsApp."""
    flash("Não precisa de conta: seu pedido é acompanhado pelo WhatsApp.", "info")
    return redirect(url_for("shop.products"))
