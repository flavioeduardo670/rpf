# Site oficial da República Portão dos Fundos

Página estática (Vite, sem framework) com:

- **Rocks**: os eventos à venda na loja de ingressos do ERP (rocks da casa e festas de terceiros que vendem pela nossa plataforma), com preço do lote mais barato disponível e botão de compra.
- **Som e luz**: aluguel de som e canhão de luz, com botão de orçamento pelo WhatsApp.
- **Sua festa**: aluguel da casa e venda de ingressos pela plataforma (1% por ingresso).
- **Morar**: como entrar na república.
- **Contato**: WhatsApp, Instagram, email e endereço.

## De onde vêm os dados

Tudo vem do JSON público da loja: `https://rpf-njbs.onrender.com/ingressos/portao-dos-fundos/eventos.json`
(atributo `data-loja-api` do `<body>` em `index.html`).

- Rocks, lotes e links de compra: cadastrados no ERP (Rock → lotes).
- Contatos: **ERP → Minha organização** (WhatsApp, Instagram, endereço público, email de contato).
  Campo vazio = o item some do site. Sem WhatsApp, os botões de orçamento abrem email.

Textos fixos (descrição do som e luz, passos para morar) ficam em `index.html`.

## Rodar e publicar

```powershell
npm.cmd install
npm.cmd run dev
```

Para testar com o ERP local: `http://localhost:5197/?loja-api=http://localhost:8000/ingressos/portao-dos-fundos/eventos.json`

Publicação: serviço estático `portao` no `render.yaml` (Render), que só reconstrói quando `site-portao/**` muda.
