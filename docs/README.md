# Tela de loading da SL Presentes

Página estática (GitHub Pages) que esconde a página padrão do Render
enquanto a loja acorda. Não é tela de login.

- Mostra a logomarca oficial transparente em verde/dourado/creme, com
  “Aguarde enquanto separamos os melhores produtos para você” e animação
  de produtos sendo colocados numa vitrine.
- Consulta `GET https://sl-presentes.onrender.com/healthz` a cada 2,5 s
  (CORS público somente nessa rota) e redireciona quando `status: "ok"`.
- Preserva o destino: `?dest=/produtos%3Focasiao%3Dnatal` ou caminho
  direto (`/produtos?ocasiao=natal` cai no `404.html`, que é a mesma
  tela e redireciona ao mesmo caminho no Render).
- Botão “Entrar na loja” após 18 s; para de tentar após 75 s.

## Publicação

GitHub Pages a partir deste repositório (branch `main`, raiz), com
domínio personalizado `sl-presentes.alissonlira.com.br` (arquivo `CNAME`).
A troca de DNS é etapa separada e aprovada: o CNAME atual
`sl-presentes -> sl-presentes.onrender.com` passa a apontar para
`deelira.github.io`. A loja Flask continua no Render em
`https://sl-presentes.onrender.com`.
