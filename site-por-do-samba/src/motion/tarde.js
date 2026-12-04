/* tarde.js — "A tarde a dois" (line-up), seção presa contada em horários.
   Cada <article class="hora"> diz no HTML o fundo e o texto pelo nome do papel
   (data-cor="hero", data-texto="papel"); as pílulas saem das próprias horas. Qualquer número de horas funciona.

   Descendo (roda/trackpad): cada gesto leva exatamente à hora seguinte (~0,9 s) e a inércia que sobra
   do mesmo gesto é ignorada. Quem chega rolando rápido de cima para na primeira hora.
   Subindo: rolagem livre. No toque: encaixa na hora mais próxima. */
import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';

const cor = (nome) => getComputedStyle(document.documentElement).getPropertyValue(`--cor-${nome}`).trim();
const PAUSA_GESTO = 200; // ms sem evento de roda = gesto novo

export function tarde(lenis, reduz) {
  const sec = document.querySelector('.tarde');
  if (!sec) return;
  const palco = sec.querySelector('.tarde__palco');
  const horas = [...sec.querySelectorAll('.hora')];
  const n = horas.length;
  const pilulas = sec.querySelector('.tarde__pilulas');
  const nav = document.querySelector('.nav');
  if (!n) return;

  // pílulas a partir das horas
  horas.forEach((h, i) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.innerHTML = `<span>${h.dataset.rotulo || h.querySelector('.hora__num')?.textContent || i + 1}</span>`;
    b.setAttribute('aria-label', `${h.dataset.rotulo}: ${h.querySelector('.hora__titulo')?.textContent || ''}`);
    b.addEventListener('click', () => vai(i, 1.1));
    pilulas.appendChild(b);
  });
  const botoes = [...pilulas.children];

  let atual = -1;
  let st = null;
  let animando = false;
  let ultimoGesto = 0;
  const toque = matchMedia('(hover: none), (pointer: coarse)').matches;

  function mostra(i, imediato = false) {
    if (i === atual) return;
    const velho = horas[atual];
    const novo = horas[i];
    const desce = i > atual;
    atual = i;
    const fundo = cor(novo.dataset.cor || 'warm');
    const texto = cor(novo.dataset.texto || 'tinta');
    const d = imediato ? 0 : 1;

    gsap.to([sec, palco], { backgroundColor: fundo, color: texto, duration: 0.8 * d, ease: 'power2.inOut', overwrite: true });
    sec.style.setProperty('--cor-fundo-tarde', fundo);
    botoes.forEach((b, j) => b.setAttribute('aria-current', j === i ? 'true' : 'false'));
    nav?.classList.toggle('nav-escuro', novo.dataset.cor === 'tinta' && st?.isActive);

    novo.classList.add('ativa');
    const blocoN = novo.querySelector('.hora__bloco');
    const fotosN = novo.querySelectorAll('.foto');
    gsap.killTweensOf([blocoN, ...fotosN]);
    if (imediato || reduz) {
      gsap.set(blocoN, { y: 0, opacity: 1 });
      gsap.set(fotosN, { rotation: 0, opacity: 1, filter: 'blur(0px)', scale: 1, x: 0 });
    } else {
      gsap.fromTo(blocoN, { y: desce ? 90 : -90, opacity: 0 }, { y: 0, opacity: 1, duration: 0.7, ease: 'power3.out', delay: 0.12 });
      gsap.fromTo(fotosN,
        { rotation: (k) => (k ? 1 : -1) * (desce ? -28 : 28), opacity: 0, filter: 'blur(14px)', scale: 0.85, x: (k) => (k ? 60 : -60) },
        { rotation: 0, opacity: 1, filter: 'blur(0px)', scale: 1, x: 0, duration: 0.8, ease: 'back.out(1.4)', stagger: 0.08, delay: 0.1 });
    }
    if (velho) {
      const blocoV = velho.querySelector('.hora__bloco');
      const fotosV = velho.querySelectorAll('.foto');
      gsap.killTweensOf([blocoV, ...fotosV]);
      gsap.to(blocoV, { y: desce ? -90 : 90, opacity: 0, duration: 0.45 * d, ease: 'power2.in' });
      gsap.to(fotosV, {
        rotation: (k) => (k ? 1 : -1) * (desce ? 30 : -30), opacity: 0, filter: 'blur(14px)', scale: 0.85,
        x: (k) => (k ? 80 : -80), duration: 0.5 * d, ease: 'power2.in',
        onComplete: () => { if (horas[atual] !== velho) velho.classList.remove('ativa'); },
      });
    }
  }

  horas.forEach((h) => gsap.set(h.querySelectorAll('.foto, .hora__bloco'), { opacity: 0 }));

  st = ScrollTrigger.create({
    trigger: sec,
    start: 'top top',
    end: () => `+=${(n - 1) * innerHeight}`,
    pin: palco,
    anticipatePin: 1,
    invalidateOnRefresh: true,
    snap: toque ? { snapTo: 1 / (n - 1), duration: { min: 0.2, max: 0.5 }, ease: 'power1.inOut', delay: 0.05 } : false,
    onUpdate: (self) => mostra(Math.round(self.progress * (n - 1))),
    onToggle: (self) => nav?.classList.toggle('nav-escuro', self.isActive && horas[atual]?.dataset.cor === 'tinta'),
    onEnter: (self) => {
      // chegou de cima: para na primeira hora, mesmo vindo rápido
      if (toque || reduz || animando) return;
      const alvo = lenis.targetScroll;
      if (alvo <= self.start + 4) return; // já parou na primeira hora
      if (alvo >= self.end - 4) return;   // pulo de link/menu para depois da seção: deixa passar
      ultimoGesto = performance.now();
      lenis.scrollTo(self.start, { duration: 0.5, force: true });
    },
  });
  mostra(0, true);

  const posicao = (i) => st.start + ((st.end - st.start) * i) / (n - 1);
  function vai(i, duracao = 0.9) {
    i = gsap.utils.clamp(0, n - 1, i);
    animando = true;
    lenis.scrollTo(posicao(i), {
      duration: duracao,
      easing: (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
      force: true,
      onComplete: () => (animando = false),
    });
    setTimeout(() => (animando = false), duracao * 1000 + 150);
  }

  if (import.meta.env.DEV) window.__tarde = { get st() { return st; }, lenis, get estado() { return { animando, ultimoGesto, atual }; } };
  if (toque) return;

  // Roda/trackpad: intercepta antes do Lenis (fase de captura) só quando é para baixo dentro da seção.
  addEventListener('wheel', (e) => {
    if (e.deltaY <= 0) return; // subindo: livre
    const agora = performance.now();
    const y = lenis.scroll;
    const dentro = y >= st.start - 2 && y < st.end - 2;
    const mesmoGesto = agora - ultimoGesto < PAUSA_GESTO;
    const naUltima = Math.round(st.progress * (n - 1)) >= n - 1;

    if (!dentro && !(naUltima && mesmoGesto && y < st.end + 40)) return;
    if (naUltima && !mesmoGesto && !animando) return; // última hora + gesto novo: segue a página

    e.preventDefault();
    e.stopImmediatePropagation();
    if (!mesmoGesto && !animando) {
      const daqui = Math.round(((y - st.start) / (st.end - st.start)) * (n - 1));
      vai(daqui + 1);
    }
    ultimoGesto = agora;
  }, { capture: true, passive: false });
}
