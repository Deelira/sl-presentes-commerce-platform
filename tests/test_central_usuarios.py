"""GET /api/central/usuarios: trava da central + contrato, sem rede.

Roda em subprocesso porque importar app.py cria a aplicacao; o banco e
um SQLite temporario e a validacao da sessao Supabase e mockada em
routes.central. O CSRF fica LIGADO de proposito: GET/OPTIONS do
endpoint nao podem ser bloqueados por ele.
"""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SCENARIO = textwrap.dedent(
    """
    import json
    from datetime import datetime

    from app import application
    from models import db
    from models.order import Order
    from models.user import User
    import routes.central as central

    application.config["TESTING"] = True
    assert application.config.get("WTF_CSRF_ENABLED", True) is not False

    SESSOES = {
        "token-central": "alisson@lira.com.br",
        "token-outro": "outra-pessoa@exemplo.com",
    }
    central.validar_sessao_central = lambda token: SESSOES.get(token)

    with application.app_context():
        cliente = User(name="Maria Cliente", email="maria@exemplo.com",
                       phone="(83) 98888-1111", role="cliente",
                       cpf="111.222.333-44",
                       created_at=datetime(2026, 12, 10, 12, 0))
        cliente.is_active_flag = True
        cliente.set_password("senha-que-nao-pode-vazar")
        admin = User(name="Administradora", email="admin@loja.com.br",
                     phone=None, role="admin",
                     created_at=datetime(2026, 12, 1, 12, 0))
        admin.is_active_flag = False
        admin.set_password("outra-senha")
        db.session.add_all([cliente, admin])
        db.session.commit()

        pedidos = [
            # Visitante com 2 pedidos: mesmo telefone, mascara/DDI variando.
            Order(code="SLP-V1", user_id=None, customer_name="Joao Visitante",
                  phone="(83) 97777-2222", cpf="555.666.777-88",
                  address="Rua Secreta", number="123", complement="Apto 9",
                  cep="58900-000", city="Cajazeiras", state="PB",
                  payment_data={"segredo": "nao-vazar"},
                  created_at=datetime(2026, 12, 15, 10, 0)),
            Order(code="SLP-V2", user_id=None, customer_name="Joao V.",
                  phone="+55 83 97777-2222", city="Sousa", state="PB",
                  created_at=datetime(2026, 12, 20, 10, 0)),
            # Visitante sem telefone: agrupa por nome+cidade+UF.
            Order(code="SLP-V3", user_id=None, customer_name="Ana Sem Fone",
                  phone=None, city="Patos", state="PB",
                  created_at=datetime(2026, 12, 18, 10, 0)),
            # Pedido de visitante com telefone de quem ja tem cadastro:
            # nao duplica a pessoa na lista.
            Order(code="SLP-V4", user_id=None, customer_name="Maria Cliente",
                  phone="83 98888-1111", city="Cajazeiras", state="PB",
                  created_at=datetime(2026, 12, 21, 10, 0)),
            # Pedido com conta nao entra como visitante.
            Order(code="SLP-C1", user_id=cliente.id,
                  customer_name="Maria Cliente", phone="(83) 98888-1111",
                  city="Cajazeiras", state="PB",
                  created_at=datetime(2026, 12, 22, 10, 0)),
        ]
        db.session.add_all(pedidos)
        db.session.commit()

    client = application.test_client()
    URL = "/api/central/usuarios"
    ORIGEM = "https://alissonlira.com.br"

    def get(token=None, origem=ORIGEM):
        headers = {}
        if origem:
            headers["Origin"] = origem
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return client.get(URL, headers=headers)

    # Sem token / token invalido: 401 generico, no-store, CORS da central.
    for resp in (get(), get("token-lixo")):
        assert resp.status_code == 401, resp.get_data(as_text=True)
        assert resp.get_json() == {"erro": "Não autorizado."}
        assert resp.headers["Cache-Control"] == "no-store"
        assert resp.headers["Access-Control-Allow-Origin"] == ORIGEM

    # Login valido de outra pessoa: 403 generico.
    resp = get("token-outro")
    assert resp.status_code == 403
    assert resp.get_json() == {"erro": "Acesso negado."}

    # Origem fora da lista: 403 e sem cabecalho CORS.
    resp = get("token-central", origem="https://evil.example")
    assert resp.status_code == 403
    assert "Access-Control-Allow-Origin" not in resp.headers

    # Preflight sem token e com CSRF ligado: 204 com CORS do www.
    resp = client.options(URL, headers={
        "Origin": "https://www.alissonlira.com.br",
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    })
    assert resp.status_code == 204, resp.get_data(as_text=True)
    assert resp.headers["Access-Control-Allow-Origin"] == \\
        "https://www.alissonlira.com.br"
    assert "Authorization" in resp.headers["Access-Control-Allow-Headers"]
    assert resp.headers["Cache-Control"] == "no-store"

    # Lista completa com o token da central.
    resp = get("token-central")
    assert resp.status_code == 200, resp.get_data(as_text=True)
    assert resp.headers["Cache-Control"] == "no-store"
    usuarios = resp.get_json()["usuarios"]
    por_nome = {u["nome"]: u for u in usuarios}
    assert set(por_nome) == {"Maria Cliente", "Administradora",
                             "Joao V.", "Ana Sem Fone"}, usuarios
    # Mais recente primeiro (referencia: cadastro ou ultimo pedido).
    assert [u["nome"] for u in usuarios] == [
        "Joao V.", "Ana Sem Fone", "Maria Cliente", "Administradora"]

    maria = por_nome["Maria Cliente"]
    assert maria == {
        "nome": "Maria Cliente", "email": "maria@exemplo.com",
        "telefone": "(83) 98888-1111", "tipo": "cliente", "ativo": True,
        "cadastrado_em": "2026-12-10T12:00:00Z", "origem": "cadastro",
    }, maria
    assert por_nome["Administradora"]["ativo"] is False
    assert por_nome["Administradora"]["tipo"] == "admin"

    joao = por_nome["Joao V."]  # nome/cidade do pedido mais recente
    assert joao == {
        "nome": "Joao V.", "email": None, "telefone": "+55 83 97777-2222",
        "tipo": "visitante", "ativo": None, "cadastrado_em": None,
        "origem": "pedido_visitante", "cidade": "Sousa", "uf": "PB",
        "ultimo_pedido_em": "2026-12-20T10:00:00Z",
        "quantidade_pedidos": 2,
    }, joao
    ana = por_nome["Ana Sem Fone"]
    assert ana["telefone"] is None and ana["quantidade_pedidos"] == 1
    assert ana["cidade"] == "Patos" and ana["uf"] == "PB"

    # Nada sensivel vaza no corpo.
    corpo = resp.get_data(as_text=True)
    for proibido in ("cpf", "111.222.333-44", "555.666.777-88",
                     "Rua Secreta", "58900-000", "payment_data",
                     "nao-vazar", "password", "senha"):
        assert proibido not in corpo, proibido

    # Sem Origin (chamada fora do navegador) com token valido funciona.
    resp = get("token-central", origem=None)
    assert resp.status_code == 200
    assert "Access-Control-Allow-Origin" not in resp.headers

    # A validacao real monta a chamada certa (urlopen mockado, sem rede).
    capturado = {}

    class RespostaFalsa:
        status = 200

        def read(self):
            return json.dumps({"email": "Alisson@Lira.com.br"}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def urlopen_falso(requisicao, timeout=None):
        capturado["url"] = requisicao.full_url
        capturado["headers"] = {k.lower(): v for k, v in
                                requisicao.header_items()}
        capturado["timeout"] = timeout
        return RespostaFalsa()

    # Recarrega a funcao real (o mock acima substituiu no modulo).
    import importlib
    importlib.reload(central)
    central.urllib.request.urlopen = urlopen_falso
    with application.app_context():
        assert central.validar_sessao_central("tok123") == \\
            "alisson@lira.com.br"
    assert capturado["url"] == \\
        "https://xlwtwfnfkpsuktjhlraf.supabase.co/auth/v1/user"
    assert capturado["headers"]["authorization"] == "Bearer tok123"
    assert capturado["headers"]["apikey"] == central.SUPABASE_ANON_KEY_PADRAO
    assert capturado["timeout"] == 5

    def urlopen_quebrado(requisicao, timeout=None):
        raise OSError("sem rede")

    central.urllib.request.urlopen = urlopen_quebrado
    with application.app_context():
        assert central.validar_sessao_central("tok123") is None

    print("cenario ok")
    """
)


def test_central_usuarios(tmp_path):
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{tmp_path}/teste.db",
        "SECRET_KEY": "teste-central-usuarios",
        "FLASK_ENV": "development",
    }
    for var in ("INIT_ADMIN_EMAIL", "INIT_ADMIN_PASSWORD",
                "FIRST_ACCESS_ADMIN_EMAIL"):
        env.pop(var, None)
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
