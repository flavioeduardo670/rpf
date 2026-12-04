# Pôr do Samba — site (edição Dia dos Namorados)

Landing page de venda de ingressos. Vite sem framework + GSAP + Lenis.
Mora no mesmo repositório do ERP e sobe no Render como **site estático** (ver `render.yaml` na raiz).

## Como o site e o ERP conversam

- O site é só a vitrine. **As vendas acontecem no ERP**, na loja de ingressos (`/ingressos/<organização>/`): cadastro do comprador, PIX do Mercado Pago, ingresso com QR Code por email, lista de presença e portaria.
- Ao abrir, o site lê `https://rpf-njbs.onrender.com/ingressos/portao-dos-fundos/eventos.json` (atributo `data-loja-api` do `<body>`) e monta os cards com os **lotes, preços e disponibilidade** cadastrados no ERP (Rock → lotes). Lote sem vaga aparece como "Esgotado".
- Cada botão "Comprar" leva para a página do evento no ERP já com o lote escolhido (`?lote=<id>`), com UTM para saber qual botão vendeu.
- Qual rock: `data-evento="<id>"` no `<body>`. Vazio = o próximo rock (tipo "Nosso Rock") com "samba" no nome.
- Se o ERP não responder (ou o rock ainda não existir), o site mostra os cards de exemplo do HTML, e os botões avisam que as vendas ainda não abriram.

Para abrir as vendas: no ERP, crie o rock (tipo **Nosso Rock**, nome com "Pôr do Samba", data e horários) e cadastre os lotes. O site passa a mostrar sozinho, sem novo deploy.

## Rodar

```powershell
npm.cmd install
npm.cmd run dev      # http://localhost:5193
npm.cmd run build    # gera dist/
```

Endereços úteis:
- `?pronto` abre sem a abertura;
- `?tema=claro` e `?tema=noite` mostram as paletas extras;
- `?loja-api=http://localhost:8002/ingressos/portao-dos-fundos/eventos.json` usa o ERP local.

## Onde trocar cada coisa

| O quê | Onde |
|---|---|
| API do ERP, id do rock, WhatsApp, Meta Pixel, Google Analytics | atributos do `<body>` no `index.html` |
| Lotes, preços, data e horário da festa | **no ERP** (o site lê de lá) |
| Textos, line-up, perguntas | `index.html` (o que está entre `[colchetes]`) |
| Cores | `src/styles/tokens.css` |
| Desenho da abertura | o `<svg>` dentro de `.loader` no `index.html` |
| Recortes do topo | os `<symbol id="arte-…">` no fim do `index.html` e a tabela `PECAS` de `src/motion/hero.js` |
| Fotos do line-up, do mural e o panorama | hoje são ilustrações de `src/motion/ilustra.js`; para usar foto, troque o `data-cena` por um `<img src="./img/…">` e coloque o arquivo em `public/img/` |

## Ainda provisório

- Fotos (são ilustrações), imagem de compartilhamento (og:image) e rótulo genérico na garrafa.
- Textos entre `[colchetes]`: line-up, horários, local, perguntas rápidas.
