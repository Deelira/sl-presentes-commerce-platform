from datetime import datetime
from secrets import token_hex
from urllib.parse import quote

from flask import Blueprint, current_app, render_template, redirect, url_for, request, flash, jsonify, session
from services import cart as cart_service
from models import db
from models.order import Order, OrderItem
from models.product import Product
from services.reservations import release_expired_reservations

cart_bp = Blueprint("cart", __name__)


def _brl(value):
    """Formata valor para moeda brasileira (R$ 1.234,56)."""
    try:
        return (
            f"R$ {float(value):,.2f}".replace(",", "X")
            .replace(".", ",")
            .replace("X", ".")
        )
    except (ValueError, TypeError):
        return "R$ 0,00"


def _cupom_cfg():
    """Cupom demonstrável configurado por ambiente (ver config.py)."""
    codigo = (current_app.config.get("CUPOM_CODIGO") or "").strip().upper()
    try:
        percentual = float(str(current_app.config.get("CUPOM_PERCENTUAL") or "0").replace(",", "."))
    except ValueError:
        percentual = 0
    ativo = bool(current_app.config.get("CUPOM_ATIVO")) and bool(codigo) and percentual > 0
    return {"codigo": codigo, "percentual": percentual, "ativo": ativo}


def _desconto(total):
    """Desconto do cupom aplicado na sessão (0 se nenhum/inválido)."""
    cfg = _cupom_cfg()
    aplicado = (session.get("cupom") or "").strip().upper()
    if not cfg["ativo"] or aplicado != cfg["codigo"] or total <= 0:
        return 0.0
    return round(min(total, total * cfg["percentual"] / 100), 2)


@cart_bp.route("/")
def view():
    release_expired_reservations()
    cart_service.sync_with_database()

    items = cart_service.items()
    total = cart_service.total()

    desconto = _desconto(total)
    return render_template(
        "shop/cart.html",
        items=items,
        total=total,
        desconto=desconto,
        total_final=round(total - desconto, 2),
        cupom_aplicado=session.get("cupom", ""),
        cupom_demo=_cupom_cfg(),
        presente=session.get("presente", {}),
    )


@cart_bp.route("/add/<int:product_id>", methods=["POST"])
def add(product_id):
    release_expired_reservations()
    qty = int(request.form.get("qty", 1))

    if qty <= 0:
        flash("Quantidade inválida.", "danger")
        return redirect(request.referrer or url_for("shop.home"))

    product = db.session.get(Product, product_id)
    if not product:
        flash("Produto não encontrado.", "danger")
        return redirect(request.referrer or url_for("shop.home"))

    if not product.is_active or product.stock <= 0:
        flash(
            f"'{product.name}' está ESGOTADO e não pode ser adicionado ao carrinho.",
            "danger",
        )
        return redirect(request.referrer or url_for("shop.products"))

    ja_no_carrinho = cart_service.get_quantity(product_id)
    if ja_no_carrinho + qty > product.stock:
        flash(
            f"⚠️ Só temos {product.stock} unidade(s) de '{product.name}' em estoque.",
            "warning",
        )
        return redirect(
            request.referrer or url_for("shop.product_detail", slug=product.slug)
        )

    # Carrinho não reserva: a reserva de 2h só nasce ao fechar no WhatsApp.
    cart_service.add(product_id, qty)
    cart_service.update_stock_info(product_id, product.stock)

    # Mensagem informativa
    flash(f"✅ {qty}x '{product.name}' adicionado ao carrinho!", "success")

    return redirect(request.referrer or url_for("cart.view"))


@cart_bp.route("/update/<int:product_id>", methods=["POST"])
def update(product_id):
    release_expired_reservations()
    qty = int(request.form.get("qty", 1))
    product = db.session.get(Product, product_id)
    if not product:
        flash("Produto não encontrado.", "danger")
        return redirect(url_for("cart.view"))
    if cart_service.get_quantity(product_id) == 0:
        flash("Produto não está no carrinho.", "warning")
        return redirect(url_for("cart.view"))
    if qty <= 0:
        cart_service.remove(product_id)
        flash(f"'{product.name}' removido do carrinho.", "info")
        return redirect(url_for("cart.view"))
    if qty > product.stock:
        flash(f"⚠️ Só temos {product.stock} unidade(s) de '{product.name}'.", "warning")
        return redirect(url_for("cart.view"))
    cart_service.update(product_id, qty)
    cart_service.update_stock_info(product_id, product.stock)
    flash("✅ Carrinho atualizado!", "success")
    return redirect(url_for("cart.view"))


@cart_bp.route("/remove/<int:product_id>", methods=["POST"])
def remove(product_id):
    product = db.session.get(Product, product_id)
    cart_service.remove(product_id)
    if product:
        flash(f"'{product.name}' removido do carrinho.", "info")
    return redirect(url_for("cart.view"))


@cart_bp.route("/clear", methods=["POST"])
def clear():
    cart_service.clear()
    flash("Carrinho esvaziado com sucesso.", "info")
    return redirect(url_for("cart.view"))


@cart_bp.route("/check-stock", methods=["GET"])
def check_stock():
    """Verifica se todos os itens no carrinho têm estoque disponível"""
    release_expired_reservations()
    cart_service.sync_with_database()

    items = cart_service.items()
    stock_issues = []

    for item in items:
        product = db.session.get(Product, item["id"])

        if not product:
            stock_issues.append(
                {
                    "name": item.get("name", "Produto desconhecido"),
                    "available": 0,
                    "requested": item.get("qty", 0),
                    "issue": "Produto não encontrado no sistema",
                }
            )
            continue

        available = product.stock
        if item.get("qty", 0) > available:
            stock_issues.append(
                {
                    "name": product.name,
                    "available": available,
                    "requested": item.get("qty", 0),
                    "issue": "Estoque insuficiente",
                }
            )

    return jsonify(
        {
            "has_issues": len(stock_issues) > 0,
            "issues": stock_issues,
            "total_items": len(items),
        }
    )


@cart_bp.route("/summary", methods=["GET"])
def summary():
    """Retorna resumo do carrinho (para AJAX)"""
    return jsonify(
        {
            "total_items": cart_service.count(),
            "total_value": cart_service.total(),
            "item_count": len(cart_service.items()),
        }
    )


@cart_bp.route("/cupom", methods=["POST"])
def cupom():
    """Aplica/remove o cupom demonstrável da vitrine."""
    codigo = (request.form.get("cupom") or "").strip().upper()
    cfg = _cupom_cfg()
    if not codigo:
        session.pop("cupom", None)
        flash("Cupom removido.", "info")
    elif cfg["ativo"] and codigo == cfg["codigo"]:
        session["cupom"] = codigo
        flash(f"Cupom {codigo} aplicado: {cfg['percentual']:g}% de desconto no pedido.", "success")
    else:
        session.pop("cupom", None)
        flash("Esse cupom não está valendo agora. Confira o código.", "warning")
    session.modified = True
    return redirect(url_for("cart.view"))


@cart_bp.route("/whatsapp", methods=["POST"])
def whatsapp():
    """Cria pedido de visitante, reserva por 2h e abre o WhatsApp.

    Sem conta: nome/telefone chegam pela conversa do WhatsApp. O estoque
    só é baixado aqui; se a loja não confirmar em 2h, a reserva expira e
    o produto volta (release_expired_reservations).
    """
    release_expired_reservations()
    cart_service.sync_with_database()
    items = cart_service.items()
    if not items:
        flash("Seu carrinho está vazio ou os itens esgotaram.", "warning")
        return redirect(url_for("cart.view"))

    presente = {
        "kit": (request.form.get("kit") or "").strip(),
        "cartao_para": (request.form.get("cartao_para") or "").strip(),
        "cartao_de": (request.form.get("cartao_de") or "").strip(),
        "cartao_mensagem": (request.form.get("cartao_mensagem") or "").strip(),
    }
    session["presente"] = presente
    session.modified = True

    # Trava as linhas dos produtos para duas clientes não reservarem a
    # mesma unidade ao mesmo tempo (Postgres; no SQLite é ignorado).
    products = {}
    for item in items:
        product = (
            Product.query.filter_by(id=item["id"]).with_for_update().first()
        )
        if not product or not product.is_active or item["qty"] > product.stock:
            db.session.rollback()
            flash(
                f"⚠️ '{item['name']}' não tem estoque suficiente agora.",
                "warning",
            )
            return redirect(url_for("cart.view"))
        products[item["id"]] = product

    total = round(
        sum(float(products[i["id"]].price) * i["qty"] for i in items), 2
    )
    desconto = _desconto(total)
    total_final = round(total - desconto, 2)
    code = f"SLP-{datetime.utcnow():%y%m%d}-{token_hex(3).upper()}"

    order = Order(
        code=code,
        user_id=None,
        status="pendente",
        total=total_final,
        customer_name="Cliente WhatsApp",
        cpf=None,
        payment_method="WhatsApp",
        payment_note="Reserva de 2 horas aguardando confirmação no WhatsApp.",
    )
    db.session.add(order)
    for item in items:
        product = products[item["id"]]
        product.stock -= item["qty"]
        db.session.add(
            OrderItem(
                order=order,
                product_id=product.id,
                product_name=product.name,
                sku=product.sku,
                unit_price=float(product.price),
                supplier_price=float(product.supplier_price or 0),
                quantity=item["qty"],
            )
        )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash("Não foi possível reservar seu pedido. Tente novamente.", "danger")
        return redirect(url_for("cart.view"))

    lines = [
        "Olá! Quero fazer um pedido na SL Presentes:",
        f"Pedido: {code}",
        "",
    ]
    for item in items:
        product = products[item["id"]]
        price = float(product.price)
        lines.append(
            f"• {item['qty']}x {product.name} — {_brl(price)} cada "
            f"(subtotal {_brl(price * item['qty'])})"
        )
    lines.append("")
    lines.append(f"Subtotal: {_brl(total)}")
    if desconto > 0:
        lines.append(f"Cupom {session.get('cupom', '')}: − {_brl(desconto)}")
    lines.append(f"Total: {_brl(total_final)}")
    lines.append("Reserva válida por 2 horas, aguardando confirmação da loja.")
    if presente.get("kit"):
        lines.append("")
        lines.append(
            f"Kit presenteável: {presente['kit']} "
            "(valor da embalagem a confirmar com a loja)"
        )
    if presente.get("cartao_mensagem") or presente.get("cartao_para"):
        lines.append("")
        lines.append("Cartão de mensagem:")
        if presente.get("cartao_para"):
            lines.append(f"Para: {presente['cartao_para']}")
        lines.append(f"Mensagem: {presente.get('cartao_mensagem', '')}")
        if presente.get("cartao_de"):
            lines.append(f"De: {presente['cartao_de']}")

    # Pedido criado: limpa o carrinho para não duplicar a reserva.
    cart_service.clear()
    session.pop("cupom", None)
    message = "\n".join(lines)
    number = current_app.config.get("STORE_WHATSAPP_NUMBER", "")
    return redirect(f"https://wa.me/{number}?text={quote(message)}")
