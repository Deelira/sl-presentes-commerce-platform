from urllib.parse import quote

from flask import Blueprint, current_app, render_template, redirect, url_for, request, flash, jsonify, session
from services import cart as cart_service
from models import db
from models.product import Product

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
    # 🔥 Sincroniza carrinho com banco antes de mostrar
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
    qty = int(request.form.get("qty", 1))

    if qty <= 0:
        flash("Quantidade inválida.", "danger")
        return redirect(request.referrer or url_for("shop.home"))

    product = db.session.get(Product, product_id)
    if not product:
        flash("Produto não encontrado.", "danger")
        return redirect(request.referrer or url_for("shop.home"))

    # O estoque exibido já é o disponível: só entra no carrinho o que
    # ainda não foi reservado por ninguém.
    if product.stock <= 0:
        flash(
            f"'{product.name}' está ESGOTADO e não pode ser adicionado ao carrinho.",
            "danger",
        )
        return redirect(request.referrer or url_for("shop.products"))

    # Verifica se a quantidade adicional cabe no estoque restante
    if qty > product.stock:
        flash(
            f"⚠️ Você tentou adicionar {qty}x '{product.name}', mas só temos {product.stock} unidade(s) em estoque.",
            "warning",
        )
        return redirect(
            request.referrer or url_for("shop.product_detail", slug=product.slug)
        )

    # Reserva as unidades no estoque antes de colocar no carrinho
    product.stock -= qty
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash("Não foi possível reservar o estoque. Tente novamente.", "danger")
        return redirect(
            request.referrer or url_for("shop.product_detail", slug=product.slug)
        )

    cart_service.add(product_id, qty)
    # Máximo que o cliente pode ter = restante + o total já reservado no carrinho
    cart_service.update_stock_info(
        product_id, product.stock + cart_service.get_quantity(product_id)
    )

    # Mensagem informativa
    if product.stock == 0:
        flash(
            f"✅ {qty}x '{product.name}' adicionado! Você garantiu a(s) última(s) unidade(s).",
            "success",
        )
    else:
        flash(f"✅ {qty}x '{product.name}' adicionado ao carrinho!", "success")

    return redirect(request.referrer or url_for("cart.view"))


@cart_bp.route("/update/<int:product_id>", methods=["POST"])
def update(product_id):
    qty = int(request.form.get("qty", 1))

    product = db.session.get(Product, product_id)
    if not product:
        flash("Produto não encontrado.", "danger")
        return redirect(url_for("cart.view"))

    current_qty = cart_service.get_quantity(product_id)
    if current_qty == 0:
        flash("Produto não está no carrinho.", "warning")
        return redirect(url_for("cart.view"))

    if qty <= 0:
        # Remove do carrinho e devolve a reserva ao estoque
        product.stock += current_qty
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            flash("Não foi possível atualizar a reserva. Tente novamente.", "danger")
            return redirect(url_for("cart.view"))
        cart_service.remove(product_id)
        flash(f"'{product.name}' removido do carrinho.", "info")
        return redirect(url_for("cart.view"))

    # Ajusta a reserva pela diferença entre a quantidade nova e a atual
    delta = qty - current_qty
    if delta > 0:
        if delta > product.stock:
            flash(
                f"⚠️ Só é possível adicionar mais {product.stock} unidade(s) de '{product.name}'.",
                "warning",
            )
            return redirect(url_for("cart.view"))
        product.stock -= delta
    elif delta < 0:
        product.stock += -delta

    if delta != 0:
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            flash("Não foi possível atualizar a reserva. Tente novamente.", "danger")
            return redirect(url_for("cart.view"))
        # Máximo que o cliente pode ter = restante + o total reservado
        cart_service.update_stock_info(product_id, product.stock + qty)

    cart_service.update(product_id, qty)
    flash("✅ Carrinho atualizado!", "success")
    return redirect(url_for("cart.view"))


@cart_bp.route("/remove/<int:product_id>", methods=["POST"])
def remove(product_id):
    product = db.session.get(Product, product_id)
    qty = cart_service.get_quantity(product_id)
    if product and qty > 0:
        # Devolve a reserva ao estoque
        product.stock += qty
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            flash("Não foi possível devolver a reserva. Tente novamente.", "danger")
            return redirect(url_for("cart.view"))
    cart_service.remove(product_id)
    if product:
        flash(f"'{product.name}' removido do carrinho.", "info")
    return redirect(url_for("cart.view"))


@cart_bp.route("/clear", methods=["POST"])
def clear():
    """Limpa todo o carrinho e devolve as reservas ao estoque"""
    for item in cart_service.items():
        product = db.session.get(Product, item["id"])
        if product:
            product.stock += item["qty"]
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash("Não foi possível esvaziar o carrinho. Tente novamente.", "danger")
        return redirect(url_for("cart.view"))
    cart_service.clear()
    flash("Carrinho esvaziado com sucesso.", "info")
    return redirect(url_for("cart.view"))


@cart_bp.route("/check-stock", methods=["GET"])
def check_stock():
    """Verifica se todos os itens no carrinho têm estoque disponível"""
    # Sincroniza antes de verificar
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

        # O estoque já vem descontado da reserva deste carrinho: o
        # disponível para o cliente é o restante + o que ele já reservou.
        available = product.stock + item.get("qty", 0)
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


@cart_bp.route("/whatsapp", methods=["GET", "POST"])
def whatsapp():
    """Monta o pedido e redireciona para o WhatsApp da loja. Não exige login."""
    # Sincroniza com o banco e verifica o estoque antes de montar a mensagem
    cart_service.sync_with_database()

    items = cart_service.items()
    if not items:
        flash("Seu carrinho está vazio.", "warning")
        return redirect(url_for("cart.view"))

    stock_issues = []
    for item in items:
        product = db.session.get(Product, item["id"])
        if not product:
            stock_issues.append(
                f"'{item.get('name', 'Produto desconhecido')}' não foi encontrado."
            )
            continue
        # O estoque já vem descontado da reserva deste carrinho: o
        # disponível para o cliente é o restante + o que ele já reservou.
        available = product.stock + item.get("qty", 0)
        if item.get("qty", 0) > available:
            stock_issues.append(
                f"'{product.name}' só tem {available} unidade(s) em estoque."
            )

    if stock_issues:
        for issue in stock_issues:
            flash(f"⚠️ {issue}", "warning")
        return redirect(url_for("cart.view"))

    # O estoque permanece descontado: as unidades já foram reservadas ao
    # entrar no carrinho, e o pedido foi feito. O carrinho é mantido para
    # o cliente poder reenviar o pedido, se precisar.
    total = cart_service.total()
    desconto = _desconto(total)
    total_final = round(total - desconto, 2)

    # Kit presenteável + cartão de mensagem (formulário do carrinho).
    # Guardado na sessão para a recuperação do carrinho manter a escolha.
    presente = session.get("presente", {})
    if request.method == "POST":
        presente = {
            "kit": (request.form.get("kit") or "").strip(),
            "cartao_para": (request.form.get("cartao_para") or "").strip(),
            "cartao_de": (request.form.get("cartao_de") or "").strip(),
            "cartao_mensagem": (request.form.get("cartao_mensagem") or "").strip(),
        }
        session["presente"] = presente
        session.modified = True

    lines = ["Olá! Quero fazer um pedido na SL Presents:", ""]
    for item in items:
        subtotal = item["price"] * item["qty"]
        lines.append(
            f"• {item['qty']}x {item['name']} — {_brl(item['price'])} cada "
            f"(subtotal {_brl(subtotal)})"
        )
    lines.append("")
    lines.append(f"Subtotal: {_brl(total)}")
    if desconto > 0:
        lines.append(
            f"Cupom {session.get('cupom', '')}: − {_brl(desconto)}"
        )
    lines.append(f"Total: {_brl(total_final)}")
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

    message = "\n".join(lines)
    number = current_app.config.get("STORE_WHATSAPP_NUMBER", "")
    url = f"https://wa.me/{number}?text={quote(message)}"
    return redirect(url)
