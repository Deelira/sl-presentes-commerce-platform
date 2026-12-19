from datetime import datetime, timedelta
from secrets import token_hex
from urllib.parse import quote

from flask import Blueprint, abort, current_app, render_template, redirect, url_for, request, flash, jsonify, session
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from services import cart as cart_service
from models import db
from models.order import Order, OrderItem
from models.product import Product
from services.reservations import release_expired_reservations
from services.pix import build_pix_payload, normalize_txid, pix_configured, qr_svg_data_uri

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
        pix_enabled=pix_configured(current_app.config),
        has_encomenda=any(i.get("fulfillment_type") == "encomenda" for i in items),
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


def _presente_from_form():
    presente = {
        "kit": (request.form.get("kit") or "").strip(),
        "cartao_para": (request.form.get("cartao_para") or "").strip(),
        "cartao_de": (request.form.get("cartao_de") or "").strip(),
        "cartao_mensagem": (request.form.get("cartao_mensagem") or "").strip(),
    }
    session["presente"] = presente
    session.modified = True
    return presente


def _create_guest_order(payment_method):
    """Cria pedido visitante e reserva estoque por 2h.

    Retorna (contexto, None) ou (None, resposta_de_erro). Carrinho não
    reserva; a baixa só acontece aqui, igual para Pix e WhatsApp.
    """
    release_expired_reservations()
    cart_service.sync_with_database()
    items = cart_service.items()
    if not items:
        flash("Seu carrinho está vazio ou os itens esgotaram.", "warning")
        return None, redirect(url_for("cart.view"))

    presente = _presente_from_form()
    products = {}
    for item in items:
        product = Product.query.filter_by(id=item["id"]).with_for_update().first()
        if not product or not product.is_active or item["qty"] > product.stock:
            db.session.rollback()
            flash(f"⚠️ '{item['name']}' não tem estoque suficiente agora.", "warning")
            return None, redirect(url_for("cart.view"))
        products[item["id"]] = product

    has_encomenda = any(getattr(products[i["id"]], "is_encomenda", False) for i in items)
    if payment_method == "Pix" and has_encomenda:
        db.session.rollback()
        flash(
            "Este pedido tem item de encomenda: confirme disponibilidade e prazo "
            "no WhatsApp antes de pagar. Finalize diretamente com Socorro Lira no WhatsApp para ela confirmar.",
            "warning",
        )
        return None, redirect(url_for("cart.view"))

    total = round(sum(float(products[i["id"]].price) * i["qty"] for i in items), 2)
    desconto = _desconto(total)
    total_final = round(total - desconto, 2)
    code = f"SLP-{datetime.utcnow():%y%m%d}-{token_hex(3).upper()}"
    if payment_method == "Pix":
        note = "Pix manual aguardando comprovante no WhatsApp; reserva de 2 horas."
    elif has_encomenda:
        note = "Encomenda: confirmar disponibilidade e prazo no WhatsApp antes do pagamento; reserva de 2 horas."
    else:
        note = "Reserva de 2 horas aguardando confirmação no WhatsApp."

    order = Order(
        code=code,
        user_id=None,
        status="pendente",
        total=total_final,
        customer_name=f"Cliente {payment_method}",
        cpf=None,
        payment_method=payment_method,
        payment_note=note,
        payment_data={
            "presente": presente,
            "has_encomenda": has_encomenda,
            **({"txid": normalize_txid(code)} if payment_method == "Pix" else {}),
        },
    )
    db.session.add(order)
    for item in items:
        product = products[item["id"]]
        product.stock -= item["qty"]
        db.session.add(OrderItem(
            order=order,
            product_id=product.id,
            product_name=product.name,
            sku=product.sku,
            unit_price=float(product.price),
            supplier_price=float(product.supplier_price or 0),
            quantity=item["qty"],
        ))
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash("Não foi possível reservar seu pedido. Tente novamente.", "danger")
        return None, redirect(url_for("cart.view"))

    cupom = session.get("cupom", "")
    cart_service.clear()
    session.pop("cupom", None)
    return {
        "order": order, "items": items, "products": products,
        "presente": presente, "total": total, "desconto": desconto,
        "total_final": total_final, "cupom": cupom,
        "has_encomenda": has_encomenda,
    }, None


def _order_message(ctx, intro):
    order = ctx["order"]
    lines = [intro, f"Pedido: {order.code}", ""]
    for item in ctx["items"]:
        product = ctx["products"][item["id"]]
        price = float(product.price)
        suffix = " (encomenda)" if getattr(product, "is_encomenda", False) else ""
        lines.append(
            f"• {item['qty']}x {product.name}{suffix} — {_brl(price)} cada "
            f"(subtotal {_brl(price * item['qty'])})"
        )
    lines.append("")
    lines.append(f"Subtotal: {_brl(ctx['total'])}")
    if ctx["desconto"] > 0:
        lines.append(f"Cupom {ctx['cupom']}: − {_brl(ctx['desconto'])}")
    lines.append(f"Total: {_brl(ctx['total_final'])}")
    if ctx["has_encomenda"]:
        lines.append("Item(ns) de encomenda: pode confirmar disponibilidade e prazo antes do pagamento?")
    lines.append("Reserva válida por 2 horas, aguardando confirmação da loja.")
    presente = ctx["presente"]
    if presente.get("kit"):
        lines.extend(["", f"Kit presenteável: {presente['kit']} (valor da embalagem a confirmar com a loja)"])
    if presente.get("cartao_mensagem") or presente.get("cartao_para"):
        lines.extend(["", "Cartão de mensagem:"])
        if presente.get("cartao_para"):
            lines.append(f"Para: {presente['cartao_para']}")
        lines.append(f"Mensagem: {presente.get('cartao_mensagem', '')}")
        if presente.get("cartao_de"):
            lines.append(f"De: {presente['cartao_de']}")
    return "\n".join(lines)


def _whatsapp_url(message):
    number = current_app.config.get("STORE_WHATSAPP_NUMBER", "")
    return f"https://wa.me/{number}?text={quote(message)}"


@cart_bp.route("/whatsapp", methods=["POST"])
def whatsapp():
    ctx, error = _create_guest_order("WhatsApp")
    if error:
        return error
    return redirect(_whatsapp_url(_order_message(ctx, "Olá! Quero fazer um pedido na SL Presentes:")))


def _pix_serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="sl-pix-payment")


@cart_bp.route("/pix", methods=["POST"])
def pix():
    if not pix_configured(current_app.config):
        flash("Pix ainda não está configurado. Finalize pelo WhatsApp.", "warning")
        return redirect(url_for("cart.view"))
    ctx, error = _create_guest_order("Pix")
    if error:
        return error
    token = _pix_serializer().dumps(ctx["order"].code)
    return redirect(url_for("cart.pix_payment", token=token))


@cart_bp.route("/pagamento/pix/<token>")
def pix_payment(token):
    try:
        code = _pix_serializer().loads(token, max_age=60 * 60 * 24)
    except (BadSignature, SignatureExpired):
        abort(404)
    release_expired_reservations()
    order = Order.query.filter_by(code=code, payment_method="Pix").first_or_404()
    payload = qr_image = None
    if order.status == "pendente" and pix_configured(current_app.config):
        payload = build_pix_payload(
            key=current_app.config["PIX_KEY"],
            receiver_name=current_app.config["PIX_RECEIVER_NAME"],
            city=current_app.config["PIX_CITY"],
            amount=order.total,
            order_code=order.code,
        )
        qr_image = qr_svg_data_uri(payload)
    expires_at = (order.created_at + timedelta(hours=2) - timedelta(hours=3)) if order.created_at else None
    message = (
        f"Olá! Acabei de pagar o pedido {order.code} via Pix "
        f"({_brl(order.total)}). Vou enviar o comprovante aqui para confirmação."
    )
    return render_template(
        "shop/pix_payment.html",
        order=order,
        payload=payload,
        qr_image=qr_image,
        receiver_name=current_app.config.get("PIX_RECEIVER_NAME"),
        expires_at=expires_at,
        whatsapp_url=_whatsapp_url(message),
    )
