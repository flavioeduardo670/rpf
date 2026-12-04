/* loader.js — a abertura.
   As partes do desenho dizem no HTML a ordem (data-passo) e o jeito de entrar (data-jeito: sobe | estala | cai | desce).
   As legendas são os <span> de .loader__legenda, um por passo. Trocar o desenho não mexe aqui. */
import { gsap } from 'gsap';

const JEITOS = {
  sobe: (el) => gsap.fromTo(el, { opacity: 0, y: 70 }, { opacity: 1, y: 0, duration: 0.6, ease: 'back.out(1.6)' }),
  estala: (el) => {
    gsap.set(el, { opacity: 1 });
    return gsap.fromTo(el.children, { scale: 0, transformOrigin: '50% 50%' }, { scale: 1, duration: 0.35, ease: 'back.out(4)', stagger: 0.08 });
  },
  cai: (el) => gsap.fromTo(el, { opacity: 1, y: -320 }, { y: 0, duration: 0.9, ease: 'bounce.out' }),
  desce: (el) => gsap.fromTo(el, { opacity: 0, y: -70 }, { opacity: 1, y: 0, duration: 0.55, ease: 'power3.out' }),
};

export function abertura(pronto /* Promise: fontes e artes */) {
  const loader = document.querySelector('.loader');
  if (!loader) return Promise.resolve();
  const desenho = loader.querySelector('.loader__desenho');
  const legendas = [...loader.querySelectorAll('.loader__legenda span')];
  const partes = [...loader.querySelectorAll('[data-passo]')];
  const passos = [...new Set(partes.map((p) => Number(p.dataset.passo)))].sort((a, b) => a - b);

  const tl = gsap.timeline();
  passos.forEach((n, i) => {
    const lbl = `passo${i}`;
    tl.addLabel(lbl, i === 0 ? 0.1 : '+=0.18');
    tl.call(() => legendas.forEach((s, j) => (s.style.display = j === Math.min(i, legendas.length - 1) ? 'inline' : 'none')), null, lbl);
    partes.filter((p) => Number(p.dataset.passo) === n).forEach((p) => {
      const jeito = JEITOS[p.dataset.jeito] || JEITOS.sobe;
      tl.add(jeito(p), lbl);
    });
  });
  tl.to(desenho, { rotation: 5, duration: 0.12, yoyo: true, repeat: 3, ease: 'sine.inOut', transformOrigin: '50% 60%' });

  const minimo = new Promise((r) => setTimeout(r, 2600));
  const montou = new Promise((r) => tl.eventCallback('onComplete', r));

  return Promise.all([minimo, montou, pronto]).then(
    () =>
      new Promise((resolve) => {
        gsap.to(loader, {
          yPercent: -100,
          y: -90,
          duration: 1.05,
          ease: 'power3.inOut',
          onComplete: () => (loader.style.display = 'none'),
        });
        gsap.delayedCall(0.45, resolve);
      }),
  );
}

export function someAbertura() {
  const loader = document.querySelector('.loader');
  if (loader) loader.style.display = 'none';
}
