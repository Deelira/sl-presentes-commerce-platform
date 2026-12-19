# Catálogo ampliado de Natal 2026 — somente para revisão

Arquivos de revisão (não importados e não ativos em produção):

- `revisao-natal-2026-boticario.json`
- `revisao-natal-2026-natura.json`

## Regra comercial definida

- Kits novos de Natal entram como **encomenda** (`fulfillment_type="encomenda"` quando aprovados/importados).
- Antes de qualquer Pix, a cliente confirma **disponibilidade e prazo no WhatsApp**.
- Produtos atuais em estoque podem seguir com Pix direto.
- Carrinho misto (estoque + encomenda): o Pix direto é bloqueado e o pedido inteiro é confirmado no WhatsApp, para não cobrar antes da confirmação da encomenda.

## Preços e disponibilidade

Preços regulares/promocionais foram consultados nos sites oficiais em 19/12/2026. Promoções, estoque e prazos podem mudar; reconferir cada item aprovado antes de publicar. A observação de cada item registra a necessidade de confirmar com a revendedora.

## Apresentação das imagens

Não alterar embalagem, rótulo ou produto. A identidade própria da SL Presentes fica na apresentação da loja: fundo/moldura natalina discreta via CSS no filtro de Natal, selo “Encomenda” e layout dos cards. As URLs de imagem oficial, quando acessíveis na fonte, ficam registradas apenas para revisão/aprovação de uso.

## Resumo da coleta

- O Boticário: 34 itens, promoções de R$ 32,80 a R$ 472,90 (Perfumaria 13, Masculino 11, Corpo e Banho 10). A listagem oficial não expôs imagem por produto; imagens ficaram `null` e a maioria das URLs aponta para a listagem oficial onde o preço foi visto. Reconferir item a item antes de publicar.
- Natura: 33 itens, promoções de R$ 71,91 a R$ 279,90 (Corpo e Banho 15, Perfumaria 9, Masculino 6, Cabelos 2, Infantil 1), com URLs individuais oficiais e imagem oficial em parte dos itens.

## Revisão ao vivo de 19/12/2026 (concluída)

Documento de aprovação: `APROVACAO-NATAL-2026.md`.

- Mantidos para aprovação: **55** (24 O Boticário, R$ 32,80–R$ 472,90; 31 Natura, R$ 71,91–R$ 288,80), todos `encomenda`.
- Removidos por indisponibilidade aparente no site oficial: **12** (10 Boticário em `revisao-boticario-removidos.json`; 2 Natura na lista `removidos` do JSON Natura).
- Preço alterado: 1 (Essencial Masculino Natura, R$ 279,90 → R$ 288,80).
- Pendências: imagens oficiais de 24 Boticário + 1 Natura; URL exata do Combo Clímax Her Code; reconfirmar Malbec Cuidados e Malbec Gold.
