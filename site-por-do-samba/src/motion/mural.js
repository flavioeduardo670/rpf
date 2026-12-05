/* mural.js — polaroids caem girando quando o mural entra, só depois de as fotos estarem carregadas
   (senão o card cai vazio e a foto pisca no meio da queda). Com mouse, cada uma se arrasta e vem
   para a frente; ao soltar, assenta com um giro novo. No celular: duas colunas, sem arrastar. */
import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { arrastavel } from './arrasta.js';

const carregadas = (raiz) =>
  Promise.all([...raiz.querySelectorAll('img')].map((img) =>
    img.complete ? Promise.resolve() : new Promise((r) => { img.onload = img.onerror = r; })));

export function mural(reduz) {
  const sec = document.querySelector('.mural');
  if (!sec) return;
  const pols = [...sec.querySelectorAll('.polaroid')];

  if (!reduz) {
    gsap.set(pols, { opacity: 0 });
    ScrollTrigger.create({
      trigger: sec.querySelector('.mural__quadro'),
      start: 'top 75%',
      once: true,
      onEnter: () => carregadas(sec).then(() => {
        gsap.fromTo(pols,
          { y: () => -innerHeight * 0.9, rotation: () => gsap.utils.random(-50, 50), opacity: 1 },
          { y: 0, rotation: 0, duration: 1.1, ease: 'bounce.out', stagger: 0.12 });
      }),
    });
  }

  if (matchMedia('(hover: hover) and (pointer: fine)').matches && innerWidth > 760) {
    pols.forEach((p) => arrastavel(p, {
      limite: sec,
      frente: true,
      aoSoltar: (el) => gsap.to(el, { rotation: gsap.utils.random(-9, 9), duration: 0.6, ease: 'back.out(2)' }),
    }));
  }
}
