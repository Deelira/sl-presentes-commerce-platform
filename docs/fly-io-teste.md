# Teste gratuito da SL Presentes no Fly.io

Objetivo: testar a loja sempre acordada em paralelo, sem desligar o Render,
sem alterar DNS e **sem pagar nada**. Se o Fly.io passar do crédito gratuito
ou exigir cobrança, parar e reavaliar. Cartão, se cadastrado, é só para
liberar o crédito gratuito mensal; não há compra aprovada.

## Desenho do teste

- App Flask/Gunicorn via `Dockerfile`, porta interna `8080`.
- Uma Machine `shared-cpu-1x`, 512 MB, `min_machines_running = 1` e
  `auto_stop_machines = "off"`: não dorme por inatividade.
- Health check HTTP em `/healthz`.
- Região inicial: `iad` (Ashburn, EUA), por custo. Estimativa pesquisada em
  2026-12-19: cerca de US$ 3,69/mês para 512 MB sempre ligada, dentro do
  crédito gratuito de US$ 5/mês do plano Free com cartão cadastrado.
- São Paulo (`gru`) foi estimada em cerca de US$ 5,97/mês para 512 MB,
  acima do crédito gratuito. Portanto, **não usar `gru` neste teste**.
- Egress e outros usos também consomem o crédito. Acompanhar o painel de
  Billing durante o teste e parar antes de estourar US$ 5. Segundo a
  documentação do Fly, ao esgotar o crédito a organização pode sair do Free
  e o mês inteiro pode ser cobrado; por isso o monitoramento é obrigatório.
- Não criar volume, Postgres gerenciado, IP dedicado ou segunda Machine no
  teste: tudo isso consome crédito e pode estourar o limite.

## Variáveis necessárias (sem valores neste arquivo)

Configurar como secrets do Fly, copiando do ambiente atual pelo fluxo
seguro, sem colar segredos em chat, Git ou logs:

- `DATABASE_URL` — inicialmente pode apontar para um banco de teste; para
  validar produção, usar a connection string do Neon após a restauração.
- `SECRET_KEY`
- `FLASK_ENV=production`
- `WHATSAPP_NUMBER`
- `PIX_KEY`
- `PIX_RECEIVER_NAME`
- `PIX_CITY`
- `INIT_ADMIN_EMAIL` e `INIT_ADMIN_PASSWORD` somente se forem necessários
  para criar o admin no banco novo; preferir restaurar o banco existente.
- `INIT_DEMO_ENABLED=false`
- `CUPOM_ATIVO`, `CUPOM_CODIGO`, `CUPOM_PERCENTUAL` somente se o cupom for
  usado.
- `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS`, `MAIL_USE_SSL`,
  `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_DEFAULT_SENDER` somente se o
  e-mail transacional estiver ativo.

Não configurar importação automática de catálogo na inicialização.

## Banco: Neon Free

Plano pesquisado em 2026-12-19: Neon Free sem prazo de trial, 1 GB de
Postgres por projeto, 100 CU-hours/mês e 5 GB de transferência pública/mês.
O compute suspende após 5 minutos de inatividade e acorda na próxima
consulta; a loja em si continua acordada no Fly, mas a primeira consulta ao
banco após ociosidade pode ter uma pequena espera. Se o limite mensal for
atingido, o compute suspende até o próximo período, sem cobrança no Free.

Passo a passo seguro:

1. Criar conta/projeto Neon Free em região próxima de `iad` (ex.: AWS
   us-east-1, se disponível), sem cartão e sem upgrade.
2. Fazer backup do Postgres atual do Render com `pg_dump` pela conexão
   externa, usando credenciais pelo fluxo seguro e sem expor valores.
   Exemplo de formato, sem credenciais reais:
   `pg_dump --format=custom --no-owner --no-privileges "$RENDER_DATABASE_URL" > sl-presentes.dump`
3. Restaurar no Neon:
   `pg_restore --no-owner --no-privileges --dbname "$NEON_DATABASE_URL" sl-presentes.dump`
4. Conferir contagens de produtos, pedidos, usuários/admin e categorias.
5. Configurar `DATABASE_URL` do Fly com a URL do Neon usando SSL
   (`sslmode=require` quando a URL fornecida não trouxer esse parâmetro).
6. Subir o app de teste no endereço `*.fly.dev`, sem DNS da loja.
7. Testar home, coleção de Natal, produto, carrinho, Pix em estoque,
   bloqueio de Pix em encomenda e botão “Finalizar diretamente com
   Socorro Lira”, sem criar pedido real nem enviar mensagem.
8. Observar Billing do Fly e uso do Neon por alguns dias.
9. Só depois, com aprovação explícita, decidir se troca o CNAME
   `sl-presentes` para o Fly. Até lá, Render continua sendo produção.

Atenção: enquanto Render e Fly apontarem para bancos diferentes, pedidos e
estoque divergem. Para o teste, usar cópia restaurada e não divulgar o
endereço `*.fly.dev`. Na virada definitiva, repetir backup/restore numa
janela curta ou pausar pedidos durante a troca.

## Checklist que depende de Alisson

- [ ] Criar conta no Fly.io (ou autorizar o login pelo fluxo seguro).
- [ ] Cartão de crédito no Fly somente para liberar os US$ 5 gratuitos/mês.
      Alisson informou que só tem débito: o Fly pede cartão de crédito e pode
      fazer pré-autorização temporária geralmente menor que US$ 10; débito
      pode ser recusado. Sem cartão de crédito aceito, não seguir com Fly
      como loja permanente — sem cartão, o crédito é só US$ 1 por 7 dias e a
      Machine para após 5 minutos de execução contínua.
- [ ] Confirmar o nome do app no Fly (`sl-presentes-teste` pode já existir;
      se existir, escolher outro nome de teste).
- [ ] Criar conta/projeto no Neon Free ou autorizar o login pelo fluxo
      seguro.
- [ ] Autorizar a leitura segura das variáveis atuais do Render para copiar
      os secrets ao Fly, sem exibir valores no chat.
- [ ] Aprovar, numa etapa posterior e separada, qualquer troca de DNS.

## Comandos previstos depois das contas

```bash
fly auth login
fly launch --no-deploy --copy-config --name sl-presentes-teste --region iad
fly secrets set DATABASE_URL=... SECRET_KEY=... WHATSAPP_NUMBER=... PIX_KEY=... PIX_RECEIVER_NAME=... PIX_CITY=...
fly deploy --ha=false
fly status
fly logs
```

Não executar `fly deploy` sem confirmar no painel que a conta está no plano
Free, com crédito mensal ativo, e que a Machine será uma só, de 512 MB, em
`iad`.

## Alternativas gratuitas sem cartão de crédito

Pesquisa em 2026-12-19. Não usar ping/keep-alive para burlar o spin-down do
Render: além de frágil, consome as horas gratuitas e pode violar as regras
da plataforma.

- **Railway Free**: sem cartão, US$ 5 de uso/mês, 1 projeto, até 3 serviços
  de até 1 vCPU/0,5 GB. Porém serviços dormem após 5–10 minutos sem tráfego
  de saída e acordam na requisição; domínio próprio aparece nos recursos
  do Trial/Hobby, não como garantia do Free. Serve para teste paralelo,
  não resolve “sem dormir” nem domínio da loja no Free.
- **Vercel Hobby**: sem cartão e com domínio próprio, mas os termos limitam
  o Hobby a uso pessoal/não comercial. Loja que vende não deve ficar nele.
  Além disso, Flask viraria função serverless, com cold start e adaptação.
- **PythonAnywhere Beginner**: sem cartão e app Flask fica carregado entre
  visitas, mas só no subdomínio `pythonanywhere.com`, sem domínio próprio,
  com 1 worker, expiração mensal do web app se não renovar e internet de
  saída restrita a allowlist — o que pode impedir conectar no Neon/Postgres
  externo. Não serve como endereço profissional da loja.
- **Cloudflare Pages/Workers Free**: sem cartão, domínio próprio e sem
  proibição comercial clara nos termos pesquisados; arquivos estáticos não
  dormem. O preço é arquitetural: não roda o Flask atual. Exigiria gerar a
  vitrine estática e mover carrinho/pedidos/estoque/admin para Workers +
  D1/KV ou outra API, respeitando 100 mil requisições/dia e CPU curta por
  requisição no Free. É a alternativa gratuita mais durável sem cartão,
  mas é uma reescrita, não uma migração simples.
- **Koyeb**: nas regras atuais pesquisadas pede cartão com pré-autorização
  e o serviço gratuito escala a zero após 1 hora; não resolve o caso.

Conclusão: sem cartão de crédito e sem pagar, não há PaaS gratuito simples
que rode o Flask atual sempre acordado, com domínio próprio e uso comercial.
As opções reais são: testar Fly apenas se um cartão de crédito for aceito;
usar Railway/PythonAnywhere só como teste com limitações; ou planejar a
vitrine estática no Cloudflare mantendo o Render como backend/admin durante
a transição.
