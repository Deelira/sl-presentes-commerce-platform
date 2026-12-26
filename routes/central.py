"""Endpoint somente leitura para a central do Alisson listar os usuários.

GET /api/central/usuarios

Segurança (mesma regra nos sistemas ligados à central):
- CORS apenas para https://alissonlira.com.br e
  https://www.alissonlira.com.br (OPTIONS de preflight incluído);
- exige ``Authorization: Bearer <access_token>`` de uma sessão Supabase
  da conta antiga da central, validado no servidor chamando
  ``GET /auth/v1/user`` com a anon key pública da central;
- só o e-mail exato da central é aceito; qualquer outro login válido
  recebe 403 e token ausente/inválido recebe 401, sempre com erro
  genérico (sem detalhe que ajude a sondar o endpoint);
- respostas com ``Cache-Control: no-store``.

Retorna ``{"usuarios": [...]}`` com os usuários cadastrados e os
visitantes que fizeram pedido sem conta, agregados por telefone.
Nunca expõe CPF, endereço completo, senha/hash nem payment_data:
a consulta seleciona somente as colunas devolvidas.
"""
import json
from datetime import datetime
import re
import urllib.error
import urllib.request

from flask import Blueprint, current_app, jsonify, request

from models import db
from models.order import Order
from models.user import User

central_bp = Blueprint("central", __name__)

ORIGENS_PERMITIDAS = {
    "https://alissonlira.com.br",
    "https://www.alissonlira.com.br",
}
# Conta antiga do Supabase, onde vive o login da central. A anon key é
# pública (vai no JavaScript da central); quem autoriza é o access_token
# da sessão validado em /auth/v1/user + o e-mail exato abaixo.
SUPABASE_URL_PADRAO = "https://xlwtwfnfkpsuktjhlraf.supabase.co"
SUPABASE_ANON_KEY_PADRAO = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Inhsd3R3Zm5ma3BzdWt0amhscmFmIiw"
    "icm9sZSI6ImFub24iLCJpYXQiOjE3OTcyMDQzNzYsImV4cCI6MjExMjc4MDM3Nn0."
    "DLoYZyDZ_XPxQNxi18AHWFb4iXtd4M3XQC3ZCZlpp-Q"
)
EMAIL_AUTORIZADO_PADRAO = "alisson@lira.com.br"


def validar_sessao_central(token):
    """Valida o access_token no Supabase e devolve o e-mail da sessão.

    Retorna None para token inválido/expirado ou qualquer falha de rede
    (fail-closed). Isolada numa função para os testes mockarem sem rede.
    """
    base = current_app.config.get("CENTRAL_SUPABASE_URL", SUPABASE_URL_PADRAO)
    anon_key = current_app.config.get(
        "CENTRAL_SUPABASE_ANON_KEY", SUPABASE_ANON_KEY_PADRAO
    )
    requisicao = urllib.request.Request(
        f"{base.rstrip('/')}/auth/v1/user",
        headers={
            "Authorization": f"Bearer {token}",
            "apikey": anon_key,
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(requisicao, timeout=5) as resposta:
            if resposta.status != 200:
                return None
            dados = json.loads(resposta.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None
    email = dados.get("email") if isinstance(dados, dict) else None
    return email.strip().lower() if isinstance(email, str) and email.strip() else None


def _resposta(corpo, status, origem):
    resposta = jsonify(corpo) if corpo is not None else current_app.response_class()
    resposta.status_code = status
    resposta.headers["Cache-Control"] = "no-store"
    resposta.headers["X-Content-Type-Options"] = "nosniff"
    if origem in ORIGENS_PERMITIDAS:
        resposta.headers["Access-Control-Allow-Origin"] = origem
        resposta.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
        resposta.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
        resposta.headers["Access-Control-Max-Age"] = "600"
        resposta.headers["Vary"] = "Origin"
    return resposta


def _erro_generico(status, origem):
    mensagem = "Não autorizado." if status == 401 else "Acesso negado."
    resposta = _resposta({"erro": mensagem}, status, origem)
    if status == 401:
        resposta.headers["WWW-Authenticate"] = "Bearer"
    return resposta


def _iso(data):
    """ISO 8601; datas naive do banco são UTC (datetime.utcnow)."""
    if data is None:
        return None
    texto = data.isoformat()
    return texto if data.tzinfo is not None else f"{texto}Z"


def _telefone_normalizado(telefone):
    digitos = re.sub(r"\D", "", telefone or "")
    if len(digitos) > 11 and digitos.startswith("55"):
        digitos = digitos[2:]
    return digitos


def _usuarios_cadastrados():
    linhas = (
        db.session.query(
            User.name, User.email, User.phone, User.role,
            User.is_active_flag, User.created_at,
        )
        .order_by(User.created_at.desc())
        .all()
    )
    usuarios = []
    telefones_cadastrados = set()
    for nome, email, telefone, tipo, ativo, cadastrado_em in linhas:
        normalizado = _telefone_normalizado(telefone)
        if normalizado:
            telefones_cadastrados.add(normalizado)
        usuarios.append({
            "nome": nome,
            "email": email,
            "telefone": telefone,
            "tipo": tipo,
            "ativo": bool(ativo),
            "cadastrado_em": _iso(cadastrado_em),
            "origem": "cadastro",
            "_referencia": cadastrado_em,
        })
    return usuarios, telefones_cadastrados


def _visitantes_agregados(telefones_cadastrados):
    """Pedidos sem conta (user_id nulo), uma linha por pessoa.

    Agrupa pelo telefone normalizado (sem DDI/máscara); pedido sem
    telefone agrupa por nome+cidade+UF. Nome/cidade/UF vêm do pedido
    mais recente. Quem já tem cadastro com o mesmo telefone não se
    repete como visitante.
    """
    linhas = (
        db.session.query(
            Order.customer_name, Order.phone, Order.city, Order.state,
            Order.created_at,
        )
        .filter(Order.user_id.is_(None))
        .order_by(Order.created_at.asc())
        .all()
    )
    grupos = {}
    for nome, telefone, cidade, uf, criado_em in linhas:
        normalizado = _telefone_normalizado(telefone)
        if normalizado and normalizado in telefones_cadastrados:
            continue
        if normalizado:
            chave = ("telefone", normalizado)
        elif nome and nome.strip():
            chave = ("nome", nome.strip().lower(),
                     (cidade or "").strip().lower(), (uf or "").strip().upper())
        else:
            continue  # sem telefone e sem nome não identifica ninguém
        grupo = grupos.setdefault(chave, {"quantidade_pedidos": 0})
        grupo["quantidade_pedidos"] += 1
        # Linhas em ordem crescente: a última sobrescreve com o mais recente.
        grupo.update({
            "nome": (nome or "").strip() or None,
            "telefone": telefone,
            "cidade": cidade,
            "uf": uf,
            "ultimo_pedido_em": _iso(criado_em),
            "_referencia": criado_em,
        })
    return [{
        "nome": grupo["nome"],
        "email": None,
        "telefone": grupo["telefone"],
        "tipo": "visitante",
        "ativo": None,
        "cadastrado_em": None,
        "origem": "pedido_visitante",
        "cidade": grupo["cidade"],
        "uf": grupo["uf"],
        "ultimo_pedido_em": grupo["ultimo_pedido_em"],
        "quantidade_pedidos": grupo["quantidade_pedidos"],
        "_referencia": grupo["_referencia"],
    } for grupo in grupos.values()]


@central_bp.route("/api/central/usuarios", methods=["GET", "OPTIONS"])
def listar_usuarios_central():
    origem = request.headers.get("Origin")
    if origem is not None and origem not in ORIGENS_PERMITIDAS:
        return _erro_generico(403, origem)
    if request.method == "OPTIONS":
        # Preflight do navegador não carrega Authorization.
        return _resposta(None, 204, origem)

    cabecalho = request.headers.get("Authorization", "")
    esquema, _, token = cabecalho.partition(" ")
    token = token.strip()
    if esquema.lower() != "bearer" or not token:
        return _erro_generico(401, origem)

    email = validar_sessao_central(token)
    if not email:
        return _erro_generico(401, origem)
    autorizado = current_app.config.get(
        "CENTRAL_EMAIL_AUTORIZADO", EMAIL_AUTORIZADO_PADRAO
    )
    if email != autorizado.strip().lower():
        return _erro_generico(403, origem)

    cadastrados, telefones = _usuarios_cadastrados()
    usuarios = cadastrados + _visitantes_agregados(telefones)
    usuarios.sort(key=lambda u: u["_referencia"] or datetime.min, reverse=True)
    for usuario in usuarios:
        del usuario["_referencia"]
    return _resposta({"usuarios": usuarios}, 200, origem)

