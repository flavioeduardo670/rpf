/* loja.js — lotes, preços e link de compra vêm do ERP (loja de ingressos do RPF).

   body[data-loja-api]: endereço do JSON da loja (…/ingressos/<organização>/eventos.json).
   body[data-evento]:   id do rock no ERP. Vazio = o primeiro próximo rock com "samba" no nome.
   ?loja-api=<url> na barra de endereço troca a API (para testar com o ERP local).

   O ERP cuida de tudo depois do clique: cadastro, PIX, ingresso com QR Code, lista e portaria.
   Se a API não responder, o site fica com os cards do HTML (os de exemplo). */
import { icone } from './ilustra.js';

const b = document.body.dataset;
const brl = (v) => Number(v).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
const semAcento = (s) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

export function carregaLoja(teto = 3000) {
  const api = new URLSearchParams(location.search).get('loja-api') || (b.lojaApi || '').trim();
  if (!api) return Promise.resolve(null);
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), teto);
  const url = new URL(api, location.href);
  if (/^\d+$/.test(b.evento || '')) url.searchParams.set('evento', b.evento);
  return fetch(url, { signal: ctrl.signal, credentials: 'omit' })
    .then((r) => (r.ok ? r.json() : null))
    .then((dados) => {
      aplicaConta(dados?.loja);
      const eventos = dados?.eventos || [];
      return (/^\d+$/.test(b.evento || '') ? eventos[0] : eventos.find((e) => semAcento(e.nome).includes('samba'))) || null;
    })
    .catch(() => null)
    .finally(() => clearTimeout(t));
}

/* "Minha conta": cadastro, dados salvos e ingressos ficam no ERP (a pessoa entra uma vez e fica conectada lá). */
function aplicaConta(loja) {
  /* Termos (com reembolso e meia-entrada) e privacidade ficam na loja, com os dados de quem vende. */
  [['[data-termos]', loja?.url_termos], ['[data-privacidade]', loja?.url_privacidade]].forEach(([seletor, url]) => {
    if (url) document.querySelectorAll(seletor).forEach((a) => { a.href = url; a.hidden = false; });
  });
  if (!loja?.url_conta) return;
  document.querySelectorAll('[data-conta]').forEach((a) => {
    a.href = loja.url_conta;
    a.hidden = false;
  });
}

function iconeDoLote(nome) {
  const n = semAcento(nome);
  if (/casal|dupla|par\b/.test(n)) return 'casal';
  if (/galera|combo|grupo|amigos/.test(n)) return 'galera';
  if (/camarote|vip|area/.test(n)) return 'camarote';
  return 'pulseira';
}

function card(lote, atual) {
  const li = document.createElement('li');
  li.className = 'card' + (lote.esgotado ? ' card--esgotado' : '');
  li.dataset.icone = iconeDoLote(lote.nome);
  const situacao = (lote.esgotado ? 'esgotado' : lote.disponivel <= 20 ? `últimos ${lote.disponivel}` : 'à venda')
    + (lote.meia_entrada ? ' · meia-entrada, com documento' : '');
  li.innerHTML = `
    ${lote.esgotado ? '<span class="card__carimbo">Esgotado</span>' : atual ? '<span class="card__selo">Lote atual</span>' : ''}
    <div class="card__img">${icone(li.dataset.icone)}</div>
    <h3 class="card__nome"></h3>
    <p class="card__preco">${brl(lote.preco)}</p>
    <p class="card__qtd">${situacao}</p>
    ${lote.esgotado ? '' : `<a class="botao botao--escuro" data-comprar="card-lote-${lote.id}" data-lote="${lote.id}" href="#">Comprar</a>`}`;
  li.querySelector('.card__nome').textContent = lote.nome;
  return li;
}

/* Põe os dados do ERP na página (antes das animações medirem a fila). */
export function aplicaLoja(evento) {
  if (!evento) return false;
  document.documentElement.dataset.loja = 'ok';
  b.linkIngresso = evento.url_compra;
  if (evento.data) b.dataFesta = `${evento.data}T${evento.horario_inicio || '15:00'}:00-03:00`;

  const lotes = evento.lotes || [];
  const atual = lotes.find((l) => !l.esgotado);

  const fila = document.querySelector('.ingressos__fila');
  if (fila && lotes.length) {
    fila.replaceChildren(...lotes.map((l) => card(l, l === atual)));
  }

  const status = document.querySelector('[data-status-lote]');
  if (status) status.textContent = atual ? `${atual.nome} · ${brl(atual.preco)} · ` : lotes.length ? 'Ingressos esgotados · ' : '';
  const fixo = document.querySelector('.cta-fixo');
  if (fixo) fixo.textContent = atual ? `Comprar ingresso · ${brl(atual.preco)}` : 'Ver ingressos';
  const linha = document.querySelector('[data-lote-atual]');
  if (linha && atual) {
    linha.querySelector('dt').textContent = atual.nome;
    linha.querySelector('dd').textContent = brl(atual.preco);
  }
  return true;
}
