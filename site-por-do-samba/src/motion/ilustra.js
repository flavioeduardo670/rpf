/* ilustra.js — ilustrações em SVG no lugar das fotos (até chegarem as reais).
   Tudo pinta com as cores da paleta (var(--cor-*)), então ?tema= troca junto.
   Para usar uma foto: troque o <figure data-cena> / <div data-cena> por um <img> e apague o data-cena. */

let uid = 0;
const c = (nome) => `var(--cor-${nome})`;
const st = (fill, extra = '') => `style="fill:${fill};${extra}"`;

// Céu por hora: [topo, horizonte, sol (cy ou null), cor do morro]
const CEUS = {
  15: ['soft', 'papel', 90, 'fria'],
  16: ['warm', 'acento', 170, 'fria'],
  17: ['quente', 'acento', 300, 'tinta'],
  22: ['tinta', 'fria', null, 'tinta'],
};

function ceu(h, w = 300, hgt = 400) {
  const [topo, base, sol, morro] = CEUS[h] || CEUS[17];
  const id = `g${++uid}`;
  let s = `<defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" style="stop-color:${c(topo)}"/><stop offset="1" style="stop-color:${c(base)}"/></linearGradient></defs>
    <rect width="${w}" height="${hgt}" fill="url(#${id})"/>`;
  if (sol !== null) {
    const r = h === 17 ? 90 : 46;
    s += `<circle cx="${w * 0.62}" cy="${sol}" r="${r}" ${st(c(h === 17 ? 'acento' : 'papel'), 'stroke:var(--cor-tinta);stroke-width:5')}/>`;
    if (h === 17) for (let i = 0; i < 4; i++) s += `<rect x="0" y="${sol + 18 + i * 16}" width="${w}" height="${5 + i}" ${st(c('quente'))}/>`;
  } else {
    for (let i = 0; i < 18; i++) {
      const x = (i * 97) % w, y = (i * 53) % (hgt * 0.5) + 10;
      s += `<circle cx="${x}" cy="${y}" r="${1.5 + (i % 3)}" ${st(c('papel'))}/>`;
    }
    s += `<circle cx="${w * 0.75}" cy="70" r="26" ${st(c('papel'))}/><circle cx="${w * 0.75 + 12}" cy="62" r="24" ${st(c('tinta'))}/>`;
  }
  s += `<path d="M0 ${hgt * 0.74} C ${w * 0.25} ${hgt * 0.66} ${w * 0.45} ${hgt * 0.7} ${w * 0.6} ${hgt * 0.76} S ${w * 0.9} ${hgt * 0.7} ${w} ${hgt * 0.72} V ${hgt} H 0 Z" ${st(c(morro))}/>`;
  return s;
}

function pessoa(x, y, s, cor = 'tinta', bracos = false) {
  const f = c(cor);
  let p = `<circle cx="${x}" cy="${y - s * 1.55}" r="${s * 0.42}" ${st(f)}/>`;
  p += `<path d="M${x - s * 0.62} ${y} C ${x - s * 0.62} ${y - s * 0.95} ${x - s * 0.5} ${y - s * 1.12} ${x} ${y - s * 1.12} C ${x + s * 0.5} ${y - s * 1.12} ${x + s * 0.62} ${y - s * 0.95} ${x + s * 0.62} ${y} Z" ${st(f)}/>`;
  if (bracos) p += `<path d="M${x - s * 0.5} ${y - s * 0.9} L ${x - s * 0.95} ${y - s * 1.9} M${x + s * 0.5} ${y - s * 0.9} L ${x + s * 0.95} ${y - s * 1.9}" style="stroke:${f};stroke-width:${s * 0.22};stroke-linecap:round"/>`;
  return p;
}

const coracao = (x, y, s, cor = 'hero') =>
  `<path transform="translate(${x} ${y}) scale(${s})" d="M0 14 C -12 6 -16 0 -16 -5 C -16 -10 -12 -13 -8 -13 C -4 -13 -1 -10 0 -7 C 1 -10 4 -13 8 -13 C 12 -13 16 -10 16 -5 C 16 0 12 6 0 14 Z" ${st(c(cor), 'stroke:var(--cor-tinta);stroke-width:' + 3 / s)}/>`;

function luzes(w, y0, n) {
  let s = `<path d="M0 ${y0} Q ${w / 2} ${y0 + 40} ${w} ${y0}" style="fill:none;stroke:var(--cor-tinta);stroke-width:3"/>`;
  for (let i = 1; i < n; i++) {
    const t = i / n, x = w * t, y = y0 + 40 * 4 * t * (1 - t) * 0.5 * 2;
    s += `<circle cx="${x}" cy="${y + 6}" r="6" ${st(c('acento'), 'stroke:var(--cor-tinta);stroke-width:2')}/>`;
  }
  return s;
}

const CENAS = {
  roda(h) {
    let s = ceu(h) + luzes(300, 40, 9);
    s += `<ellipse cx="150" cy="352" rx="130" ry="26" ${st(c('fria'))}/>`;
    [40, 92, 150, 208, 260].forEach((x, i) => (s += pessoa(x, 370 - (i % 2) * 8, 30, 'tinta', i === 2)));
    s += `<circle cx="150" cy="300" r="22" ${st(c('acento'), 'stroke:var(--cor-tinta);stroke-width:4')}/>`;
    return s;
  },
  copos(h) {
    let s = ceu(h);
    s += `<g transform="translate(-20 60) scale(0.92)"><use href="#arte-copos" width="380" height="320"/></g>`;
    s += coracao(150, 70, 1.6);
    return s;
  },
  palco(h) {
    let s = ceu(h);
    s += `<path d="M20 170 L150 90 L280 170 Z" ${st(c('papel'), 'stroke:var(--cor-tinta);stroke-width:5')}/>`;
    for (let i = 0; i < 6; i++) s += `<path d="M${30 + i * 42} 170 l18 26 l18 -26 Z" ${st(c(i % 2 ? 'hero' : 'acento'), 'stroke:var(--cor-tinta);stroke-width:3')}/>`;
    s += `<rect x="20" y="170" width="260" height="140" ${st(c('fria'))}/>`;
    s += `<rect x="10" y="300" width="280" height="30" ${st(c('tinta'))}/>`;
    s += pessoa(90, 300, 30, 'papel') + pessoa(150, 300, 34, 'papel', true) + pessoa(210, 300, 30, 'papel');
    s += `<circle cx="150" cy="262" r="16" ${st(c('acento'), 'stroke:var(--cor-tinta);stroke-width:3')}/>`;
    for (let i = 0; i < 7; i++) s += `<circle cx="${20 + i * 44}" cy="${388 - (i % 2) * 6}" r="${18}" ${st(c('tinta'))}/>`;
    return s;
  },
  casal(h) {
    let s = ceu(h);
    s += pessoa(128, 400, 62) + pessoa(176, 400, 58);
    s += coracao(152, 220, 2.1);
    return s;
  },
};

export function cena(tipo, h) {
  const fn = CENAS[tipo] || CENAS.casal;
  return `<svg viewBox="0 0 300 400" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${fn(Number(h))}</svg>`;
}

/* Miniaturas redondas das faixas (viewBox 40x40) */
const MINIS = {
  pandeiro: `<rect width="40" height="40" ${st(c('soft'))}/><circle cx="20" cy="20" r="14" ${st(c('acento'), 'stroke:var(--cor-tinta);stroke-width:3')}/><circle cx="20" cy="20" r="10" ${st(c('papel'), 'stroke:var(--cor-tinta);stroke-width:2')}/>${coracao(20, 20, 0.45)}`,
  copo: `<rect width="40" height="40" ${st(c('acento'))}/><path d="M11 10 H29 L27 32 H13 Z" ${st(c('papel'), 'stroke:var(--cor-tinta);stroke-width:2.5')}/><path d="M24 8 A6 6 0 0 1 33 12 Z" ${st(c('soft'), 'stroke:var(--cor-tinta);stroke-width:2')}/>`,
  garrafa: `<rect width="40" height="40" ${st(c('warm'))}/><path d="M17 5 H23 V12 C23 15 27 16 27 20 V35 H13 V20 C13 16 17 15 17 12 Z" ${st(c('fria'), 'stroke:var(--cor-tinta);stroke-width:2.5')}/><rect x="13" y="22" width="14" height="7" ${st(c('papel'))}/>`,
  sol: `<rect width="40" height="40" ${st(c('quente'))}/><circle cx="20" cy="24" r="11" ${st(c('acento'), 'stroke:var(--cor-tinta);stroke-width:2.5')}/><rect y="26" width="40" height="14" ${st(c('tinta'))}/>`,
  coracao: `<rect width="40" height="40" ${st(c('papel'))}/>${coracao(20, 20, 0.85)}`,
  rosa: `<rect width="40" height="40" ${st(c('soft'))}/><path d="M20 22 V36" style="stroke:var(--cor-tinta);stroke-width:3"/><circle cx="20" cy="16" r="9" ${st(c('quente'), 'stroke:var(--cor-tinta);stroke-width:2.5')}/><path d="M16 16 a4 4 0 1 1 8 0" style="fill:none;stroke:var(--cor-tinta);stroke-width:2"/>`,
};
export const mini = (nome) => `<span class="mini" aria-hidden="true"><svg viewBox="0 0 40 40">${MINIS[nome] || MINIS.coracao}</svg></span>`;

/* Ícones dos cards de ingresso (viewBox 200x200) */
const pulseira = (x, y, rot, cor) =>
  `<g transform="translate(${x} ${y}) rotate(${rot})"><rect x="-70" y="-18" width="140" height="36" rx="18" ${st(c(cor), 'stroke:var(--cor-tinta);stroke-width:5')}/><text x="-8" y="5" text-anchor="middle" style="fill:var(--cor-tinta);font:400 12px 'Dela Gothic One',sans-serif">PÔR DO SAMBA</text><rect x="52" y="-12" width="12" height="24" rx="3" ${st(c('tinta'))}/></g>`;
const ICONES = {
  pulseira: `<rect width="200" height="200" ${st(c('hero'))}/>${pulseira(100, 100, -12, 'papel')}`,
  casal: `<rect width="200" height="200" ${st(c('hero'))}/>${pulseira(100, 80, -14, 'papel')}${pulseira(100, 124, 10, 'acento')}${coracao(150, 46, 1.5, 'quente')}`,
  galera: `<rect width="200" height="200" ${st(c('fria'))}/>${[44, 82, 120, 158].map((x, i) => pessoa(x, 176, 30, i % 2 ? 'papel' : 'acento')).join('')}${coracao(100, 50, 1.6)}`,
  camarote: `<rect width="200" height="200" ${st(c('tinta'))}/><path d="M20 120 Q 100 160 180 120" style="fill:none;stroke:var(--cor-hero);stroke-width:12"/><rect x="14" y="90" width="14" height="90" ${st(c('acento'))}/><rect x="172" y="90" width="14" height="90" ${st(c('acento'))}/><circle cx="21" cy="86" r="11" ${st(c('acento'))}/><circle cx="179" cy="86" r="11" ${st(c('acento'))}/>${pessoa(84, 200, 30, 'papel')}${pessoa(118, 200, 28, 'papel')}${coracao(100, 52, 1.5)}`,
};
export const icone = (nome) => `<svg viewBox="0 0 200 200" aria-hidden="true">${ICONES[nome] || ICONES.pulseira}</svg>`;

/* Panorama 3:1 do local ao pôr do sol (3000 x 1000): palco → pista → bar → horizonte */
export function panorama() {
  let r = 7;
  const rnd = () => ((r = (r * 16807) % 2147483647) / 2147483647);
  const W = 3000, H = 1000;
  const id = `pan${++uid}`;
  let s = `<defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" style="stop-color:var(--cor-fria)"/><stop offset=".45" style="stop-color:var(--cor-quente)"/><stop offset=".8" style="stop-color:var(--cor-acento)"/></linearGradient></defs>
    <rect width="${W}" height="${H}" fill="url(#${id})"/>`;
  // sol listrado no horizonte
  s += `<circle cx="2480" cy="700" r="210" ${st(c('acento'), 'stroke:var(--cor-tinta);stroke-width:8')}/>`;
  for (let i = 0; i < 5; i++) s += `<rect x="2240" y="${640 + i * 34}" width="480" height="${8 + i * 3}" ${st(c('quente'))}/>`;
  // morros
  s += `<path d="M0 720 C 400 640 700 690 1000 700 S 1700 640 2100 690 S 2700 760 3000 690 V ${H} H 0 Z" ${st(c('fria'))}/>`;
  s += `<path d="M0 800 C 500 760 900 790 1400 780 S 2400 800 3000 770 V ${H} H 0 Z" ${st(c('tinta'))}/>`;
  // varal de luzes
  for (let k = 0; k < 3; k++) {
    const x0 = k * 1000, y0 = 120 + (k % 2) * 30;
    s += `<path d="M${x0} ${y0} Q ${x0 + 500} ${y0 + 140} ${x0 + 1000} ${y0}" style="fill:none;stroke:var(--cor-tinta);stroke-width:5"/>`;
    for (let i = 1; i < 14; i++) {
      const t = i / 14, x = x0 + 1000 * t, y = (1 - t) * (1 - t) * y0 + 2 * (1 - t) * t * (y0 + 140) + t * t * y0;
      s += `<circle cx="${x}" cy="${y + 12}" r="11" ${st(c(i % 3 ? 'acento' : 'papel'), 'stroke:var(--cor-tinta);stroke-width:4')}/>`;
    }
  }
  // palco (esquerda)
  s += `<path d="M120 420 L460 250 L800 420 Z" ${st(c('papel'), 'stroke:var(--cor-tinta);stroke-width:10')}/>`;
  for (let i = 0; i < 9; i++) s += `<path d="M${140 + i * 74} 420 l32 46 l32 -46 Z" ${st(c(i % 2 ? 'hero' : 'acento'), 'stroke:var(--cor-tinta);stroke-width:6')}/>`;
  s += `<rect x="120" y="420" width="680" height="330" ${st(c('fria'))}/><rect x="90" y="740" width="740" height="60" ${st(c('tinta'))}/>`;
  s += pessoa(280, 740, 70, 'papel') + pessoa(460, 740, 78, 'papel', true) + pessoa(640, 740, 70, 'papel');
  s += `<circle cx="460" cy="640" r="34" ${st(c('acento'), 'stroke:var(--cor-tinta);stroke-width:6')}/>`;
  s += `<text x="460" y="520" text-anchor="middle" style="fill:var(--cor-papel);font:400 56px 'Dela Gothic One',sans-serif">PÔR DO SAMBA</text>`;
  // bar (meio)
  s += `<rect x="1330" y="430" width="420" height="80" rx="10" ${st(c('hero'), 'stroke:var(--cor-tinta);stroke-width:8')}/>`;
  s += `<text x="1540" y="488" text-anchor="middle" style="fill:var(--cor-papel);font:400 44px 'Dela Gothic One',sans-serif">OPEN BAR</text>`;
  s += `<rect x="1360" y="510" width="16" height="200" ${st(c('tinta'))}/><rect x="1704" y="510" width="16" height="200" ${st(c('tinta'))}/>`;
  s += `<rect x="1330" y="640" width="420" height="120" ${st(c('papel'), 'stroke:var(--cor-tinta);stroke-width:8')}/>`;
  // público: casais com coração aqui e ali
  for (let fila = 0; fila < 3; fila++) {
    for (let x = 760 + fila * 40; x < 2350; x += 70 + rnd() * 50) {
      if (x > 1300 && x < 1780 && fila === 0) continue;
      const y = 790 + fila * 60 + rnd() * 20;
      const tam = 46 + fila * 10 + rnd() * 10;
      s += pessoa(x, y, tam, 'tinta', rnd() > 0.82);
      if (rnd() > 0.86) { s += pessoa(x + tam * 0.75, y, tam * 0.94); s += coracao(x + tam * 0.38, y - tam * 2.6, 1.6); x += tam; }
    }
  }
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${s}</svg>`;
}

export function ilustraTudo() {
  document.querySelectorAll('[data-cena]').forEach((el) => {
    el.insertAdjacentHTML('afterbegin', cena(el.dataset.cena, el.dataset.ceu));
  });
  document.querySelectorAll('.card[data-icone] .card__img').forEach((el) => {
    el.innerHTML = icone(el.closest('.card').dataset.icone);
  });
  document.querySelectorAll('[data-panorama]').forEach((el) => (el.innerHTML = panorama()));
}
