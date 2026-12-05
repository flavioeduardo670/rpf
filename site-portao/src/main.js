// Site oficial da República Portão dos Fundos.
// Os rocks, preços, links de compra e contatos vêm do JSON da loja do ERP (data-loja-api no <body>).
const DIAS = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'];
const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
const reais = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });

const $ = (sel, raiz = document) => raiz.querySelector(sel);
const $$ = (sel, raiz = document) => [...raiz.querySelectorAll(sel)];

function urlDaApi() {
  const local = new URLSearchParams(location.search).get('loja-api');
  if (local && /^https?:\/\//.test(local)) return local;
  return document.body.dataset.lojaApi;
}

function dataLocal(iso) {
  const [a, m, d] = iso.split('-').map(Number);
  return new Date(a, m - 1, d);
}

function horario(ev) {
  if (!ev.horario_inicio) return '';
  return ev.horario_fim ? `${ev.horario_inicio} às ${ev.horario_fim}` : `a partir das ${ev.horario_inicio}`;
}

function el(tag, attrs = {}, ...filhos) {
  const no = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') no.className = v;
    else no.setAttribute(k, v);
  }
  for (const f of filhos) if (f !== null && f !== undefined && f !== '') no.append(f);
  return no;
}

// ---------- Rocks ----------
function lotePrincipal(ev) {
  const abertos = ev.lotes.filter((l) => !l.esgotado);
  return { lote: abertos[0] || null, esgotado: ev.lotes.length > 0 && abertos.length === 0 };
}

function cartaoDoRock(ev) {
  const dia = dataLocal(ev.data);
  const { lote, esgotado } = lotePrincipal(ev);
  const selo = ev.da_casa
    ? el('span', { class: 'rock__selo' }, 'Rock da casa')
    : el('span', { class: 'rock__selo rock__selo--terceiros' }, ev.organizador ? `Na Portão · ${ev.organizador}` : 'Na Portão');

  let preco;
  if (lote) {
    preco = el('p', { class: 'rock__preco' }, el('small', {}, 'a partir de'), el('strong', {}, reais.format(Number(lote.preco))),
      el('span', { class: 'rock__lote' }, lote.disponivel <= 20 ? `${lote.nome} · últimos ${lote.disponivel}` : lote.nome));
  } else if (esgotado) {
    preco = el('p', { class: 'rock__preco' }, el('small', {}, 'ingressos'), el('strong', {}, 'Esgotado'));
  } else {
    preco = el('p', { class: 'rock__preco' }, el('small', {}, 'ingressos'), el('strong', {}, 'Em breve'));
  }
  const botao = el('a', {
    class: 'botao botao--preto botao--pequeno', href: ev.url_compra,
    'aria-label': `${lote ? 'Comprar ingresso' : 'Ver evento'}: ${ev.nome}`,
  }, lote ? 'Comprar' : 'Ver evento');

  return el('article', { class: `rock revelar${esgotado ? ' rock--esgotado' : ''}` },
    el('p', { class: 'rock__data' },
      el('span', { class: 'rock__dia' }, String(dia.getDate()).padStart(2, '0')),
      el('span', { class: 'rock__mes' }, MESES[dia.getMonth()]),
      el('span', { class: 'rock__semana' }, DIAS[dia.getDay()])),
    selo,
    el('h3', { class: 'rock__nome' }, ev.nome),
    el('p', { class: 'rock__hora' }, horario(ev)),
    el('div', { class: 'rock__rodape' }, preco, botao));
}

function mostrarRocks(eventos, loja) {
  const lista = $('[data-rocks]');
  lista.replaceChildren();
  if (!eventos.length) {
    const vazio = el('div', { class: 'rocks__vazio' },
      el('strong', {}, 'Nenhum rock à venda agora'),
      el('p', {}, 'O próximo já está sendo preparado. Siga a Portão para saber primeiro.'));
    const insta = loja?.contato?.instagram;
    if (insta) vazio.append(el('a', { class: 'botao botao--ouro botao--pequeno', href: `https://instagram.com/${insta}`, target: '_blank', rel: 'noopener' }, `@${insta}`));
    lista.append(vazio);
    return;
  }
  eventos.forEach((ev) => lista.append(cartaoDoRock(ev)));
  observar($$('.rock.revelar', lista));
}

function mostrarProximo(eventos) {
  const ev = eventos.find((e) => e.da_casa) || eventos[0];
  if (!ev) return;
  const dia = dataLocal(ev.data);
  $('[data-proximo-nome]').textContent = ev.nome;
  $('[data-proximo-data]').textContent = `${DIAS[dia.getDay()]}, ${dia.getDate()} de ${MESES[dia.getMonth()]}${ev.horario_inicio ? ` · ${ev.horario_inicio}` : ''}`;
  $('[data-proximo-link]').href = ev.url_compra;
  $('[data-proximo]').hidden = false;
}

// ---------- Contato ----------
let whatsapp = '';

function linkWhatsapp(texto) {
  return `https://wa.me/55${whatsapp.replace(/^55(?=\d{10,11}$)/, '')}?text=${encodeURIComponent(texto)}`;
}

function formatarTelefone(digitos) {
  const d = digitos.replace(/^55(?=\d{10,11}$)/, '');
  if (d.length === 11) return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;
  if (d.length === 10) return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`;
  return digitos;
}

function mostrarContato(loja) {
  const c = loja.contato || {};
  whatsapp = c.whatsapp || '';
  let algum = false;
  const preencher = (chave, texto, href) => {
    const item = $(`[data-contato="${chave}"]`);
    if (!texto) return;
    const valor = $('[data-valor]', item);
    valor.textContent = texto;
    if (href) valor.href = href;
    item.hidden = false;
    algum = true;
  };
  if (whatsapp) preencher('whatsapp', formatarTelefone(whatsapp), linkWhatsapp('Olá, Portão!'));
  if (c.instagram) preencher('instagram', `@${c.instagram}`, `https://instagram.com/${c.instagram}`);
  if (c.email) preencher('email', c.email, `mailto:${c.email}`);
  const endereco = [c.endereco, c.cidade].filter(Boolean).join(' · ');
  if (endereco) preencher('endereco', endereco);
  $('[data-contatos-vazio]').hidden = algum;

  // Botões de orçamento/morar: WhatsApp com a mensagem pronta; sem WhatsApp, email; senão, a seção de contato.
  $$('[data-whatsapp]').forEach((a) => {
    if (whatsapp) {
      a.href = linkWhatsapp(a.dataset.whatsapp);
      a.target = '_blank';
      a.rel = 'noopener';
    } else if (c.email) {
      a.href = `mailto:${c.email}?subject=${encodeURIComponent('Contato pelo site')}&body=${encodeURIComponent(a.dataset.whatsapp)}`;
    }
  });

  // Área do cliente da loja.
  if (loja.url_conta) $$('[data-conta]').forEach((a) => { a.href = loja.url_conta; a.hidden = false; });
  const ingressos = $('[data-conta-ingressos]');
  if (loja.url_ingressos) ingressos.href = loja.url_ingressos;

  // Termos de compra e Política de privacidade ficam na loja (com os dados de quem vende).
  [['[data-termos]', loja.url_termos], ['[data-privacidade]', loja.url_privacidade]].forEach(([seletor, url]) => {
    if (url) $$(seletor).forEach((a) => { a.href = url; a.hidden = false; });
  });
}

// ---------- Carregar ----------
async function carregar() {
  const aviso = $('[data-rocks-aviso]');
  try {
    const resposta = await fetch(urlDaApi(), { headers: { Accept: 'application/json' } });
    if (!resposta.ok) throw new Error(`HTTP ${resposta.status}`);
    const dados = await resposta.json();
    const eventos = dados.eventos || [];
    mostrarRocks(eventos, dados.loja);
    mostrarProximo(eventos);
    if (dados.loja) mostrarContato(dados.loja);
  } catch (erro) {
    console.warn('Loja indisponível:', erro);
    $('[data-rocks]').replaceChildren(el('div', { class: 'rocks__vazio' },
      el('strong', {}, 'Não deu para carregar os rocks'),
      el('p', {}, 'O sistema de ingressos pode estar acordando. Tente de novo em alguns segundos.'),
      el('button', { class: 'botao botao--ouro botao--pequeno', type: 'button', 'data-tentar': '' }, 'Tentar de novo')));
    $('[data-tentar]').addEventListener('click', () => { aviso.hidden = true; carregar(); });
  }
}

// ---------- Menu e animações ----------
function menu() {
  const botao = $('[data-menu]');
  const nav = $('#navegacao');
  const fechar = () => { nav.classList.remove('aberto'); botao.setAttribute('aria-expanded', 'false'); };
  botao.addEventListener('click', () => {
    const abrir = !nav.classList.contains('aberto');
    nav.classList.toggle('aberto', abrir);
    botao.setAttribute('aria-expanded', String(abrir));
  });
  nav.addEventListener('click', (e) => { if (e.target.closest('a')) fechar(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') fechar(); });

  // Marca a seção visível no menu.
  const links = $$('a[href^="#"]:not([href="#"])', nav);
  const espiao = new IntersectionObserver((entradas) => {
    entradas.forEach((en) => {
      if (!en.isIntersecting) return;
      links.forEach((a) => {
        if (a.getAttribute('href') === `#${en.target.id}`) a.setAttribute('aria-current', 'true');
        else a.removeAttribute('aria-current');
      });
    });
  }, { rootMargin: '-45% 0px -50% 0px' });
  links.forEach((a) => { const s = document.querySelector(a.getAttribute('href')); if (s) espiao.observe(s); });
}

let revelador = null;
function observar(itens) {
  if (document.documentElement.classList.contains('reduz') || !('IntersectionObserver' in window)) {
    itens.forEach((i) => i.classList.add('visivel'));
    return;
  }
  revelador ||= new IntersectionObserver((entradas) => {
    entradas.forEach((en) => {
      if (en.isIntersecting) { en.target.classList.add('visivel'); revelador.unobserve(en.target); }
    });
  }, { rootMargin: '0px 0px -8% 0px' });
  itens.forEach((i) => revelador.observe(i));
}

$$('.secao__topo, .oferta, .cartao, .passos li, .contatos').forEach((i) => i.classList.add('revelar'));
observar($$('.revelar'));
menu();
carregar();
