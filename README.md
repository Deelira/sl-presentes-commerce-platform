# SL Presentes — Vitrine com pedido via WhatsApp

Vitrine em **Flask + SQLAlchemy + PostgreSQL/SQLite**, com catálogo de produtos, painel administrativo e pedido pelo WhatsApp. Sem pagamento online: o cliente monta o pedido no carrinho e envia para o WhatsApp da loja, onde o atendimento e o pagamento são combinados.

## Funcionalidades

### 🛍️ Loja Virtual
- Catálogo de produtos com categorias
- Busca por produtos (com autocomplete)
- Carrinho de compras (gratuito, sem login)
- Pedido via WhatsApp: o carrinho monta a mensagem com itens e total e abre a conversa com a loja
- Produto sem estoque aparece como indisponível
- Histórico de pedidos do cliente

### 👑 Painel Administrativo
- Gestão completa de produtos (CRUD)
- Upload de imagens para produtos
- Controle de estoque (entrada/saída manual)
- Gestão de categorias e fornecedores
- Gerenciamento de pedidos (status: pendente, pago, enviado, entregue, cancelado)
- Dashboard com métricas (vendas, lucro, produtos mais vendidos)
- Gestão de usuários clientes
- Pedidos recentes e atividade do sistema

### 👤 Área do Cliente
- Login/registro com validação
- Perfil do usuário
- Histórico completo de pedidos
- Acompanhamento de status do pedido
- Recuperação de senha (email)

## Stack Tecnológico

- **Backend**: Python 3.10+, Flask 3
- **Banco de Dados**: PostgreSQL (produção) / SQLite (desenvolvimento)
- **ORM**: SQLAlchemy 2.0, Flask-Migrate
- **Autenticação**: Flask-Login
- **Formulários**: Flask-WTF
- **Frontend**: Jinja2, Bootstrap 5, CSS/JS personalizado
- **Integrações**: OpenAI (descrições automáticas)
- **Servidor**: Gunicorn + Nginx (produção)

## Instalação Local

### 1. Clone o repositório

bash  
git clone https://github.com/Deelira/sl-presentes-commerce-platform.git  
cd sl-presentes-commerce-platform  

### 2. Crie o ambiente virtual
python -m venv venv  
source venv/bin/activate          # Linux/Mac  
venv/Scripts/activate           # Windows  

### 3. Instale dependências
pip install -r requirements.txt  

### 4. Configure variáveis de ambiente
cp .env.example .env  

# Edite .env com suas configurações

SECRET_KEY=sua-chave-secreta-aqui  
DATABASE_URL=sqlite:///instance/app.db  # ou postgresql://...  
INIT_ADMIN_EMAIL=admin@exemplo.com  
INIT_ADMIN_PASSWORD=admin123  

### 5. Inicialize o banco de dados
# Cria tabelas e usuários padrão. O catálogo começa zerado: os produtos
# reais são cadastrados depois, pelo painel admin.
python init_db.py  

### 6. Execute o sistema
python app.py  

Contas de teste (criadas automaticamente)  
Tipo	Email	Senha  
Admin	admin@exemplo.com	admin123  
Cliente	cliente@exemplo.com	cliente123  


# Recriar banco com dados de exemplo (só com a flag explícita)
INIT_DEMO_ENABLED=true python init_db.py  

# Criar migrações do banco
flask db init  
flask db migrate -m "mensagem"  
flask db upgrade  

# Rodar em modo debug
python app.py  

# Produção com Gunicorn
gunicorn -w 4 -b 0.0.0.0:8000 "app:create_app()"  

# Testar conexão com banco
python -c "from app import create_app; app=create_app(); print('OK')"
## Novidades 15/12/2026 — vitrine que presenteia

- **Kit presenteável** no carrinho: caixa com laço ou sacola com papel de seda (valor da embalagem a confirmar no WhatsApp, sem preço inventado).
- **Cartão de mensagem** no pedido: para quem, de quem e a mensagem vão junto na mensagem do WhatsApp.
- **Avise-me quando voltar**: produto esgotado ganha botão que abre o WhatsApp da loja com o pedido de aviso pronto.
- **Busca por ocasião**: Aniversário, Dia das Mães, Dia dos Namorados, Natal, Amigo secreto, Para ele, Para ela e Autocuidado (palavras-chave em nome/descrição; escrever a ocasião na descrição do produto ajuda).
- **Cupom demonstrável**: `BEMVINDA10` (10%), trocável/desligável por ambiente (`CUPOM_CODIGO`, `CUPOM_PERCENTUAL`, `CUPOM_ATIVO`) sem mexer no código.
- **Recuperação de carrinho**: itens guardados neste aparelho; se o carrinho esvaziar, a página oferece recolocar tudo.
- Exemplos Boticário/Natura continuam sinalizados como demonstração. Sem pagamento online: pedido e pagamento seguem pelo WhatsApp.
