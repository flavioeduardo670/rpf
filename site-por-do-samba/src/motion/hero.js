/* hero.js — entrada e parallax do hero.
   Cada peça é UMA linha na tabela PECAS (pelo data-peca do HTML):
   - entra: de onde ela vem na entrada (gsap.from)
   - par:   quanto ela anda (y, em px) e gira (r, em graus) enquanto o hero sai da tela
   Tirar um recorte é só apagar o bloco dele no HTML. */
import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { arrastavel } from './arrasta.js';

const PECAS = {
  'pandeiro':    { entra: { y: '-110vh', rotation: -40, duration: 1.3, ease: 'elastic.out(1, 0.55)' }, par: { y: -160, r: 10 } },
  'copos':       { entra: { x: '-60vw', rotation: -30, duration: 1.1, ease: 'back.out(1.4)' },        par: { y: -260, r: -12 } },
  'garrafa':     { entra: { x: '50vw', rotation: 40, duration: 1.1, ease: 'back.out(1.4)' },          par: { y: -340, r: 16 } },
  'bilhete':     { entra: { x: '40vw', y: '-30vh', rotation: 50, duration: 1.1, ease: 'back.out(1.3)' }, par: { y: -200, r: -10 } },
  'baqueta-esq': { entra: { x: '-35vw', rotation: -35, duration: 1, ease: 'back.out(1.5)' },           par: { y: -300, r: -8 } },
  'baqueta-dir': { entra: { x: '35vw', rotation: 35, duration: 1, ease: 'back.out(1.5)' },            par: { y: -140, r: 8 } },
  'etiqueta':    { entra: { scale: 0, rotation: -40, duration: 0.6, ease: 'back.out(3)' },             par: { y: -90, r: 0 } },
  'selo':        { entra: { scale: 0, duration: 0.6, ease: 'back.out(3)' },                            par: { y: -120, r: 0 } },
};

const hero = () => document.querySelector('.hero');
const alvoEntrada = (el) => el.querySelector(':scope > .recorte__in') || el;

/* Etiqueta colada no pé do nome, à esquerda (medida do nome: acompanha nome curto ou comprido). */
export function posicionaEtiqueta() {
  const h = hero(), nome = h?.querySelector('.hero__samba'), et = h?.querySelector('.hero__etiqueta');
  if (!nome || !et) return;
  const H = h.getBoundingClientRect(), N = nome.getBoundingClientRect();
  const celular = innerWidth <= 760;
  et.style.left = `${Math.max(12, N.left - H.left + N.width * (celular ? 0.0 : 0.02))}px`;
  et.style.top = `${N.bottom - H.top - (celular ? 4 : N.height * 0.12)}px`;
}

/* Estado de antes da entrada: tudo fora (a abertura cobre a tela enquanto isso). */
export function preparaHero() {
  const h = hero();
  if (!h) return;
  gsap.set(h.querySelectorAll('.hero__samba > span'), { yPercent: 115, opacity: 0 });
  gsap.set(h.querySelector('.hero__pre'), { y: 40, opacity: 0 });
  gsap.set(document.querySelectorAll('.hero__rodape > *, .nav'), { opacity: 0, y: 20 });
  h.querySelectorAll('[data-peca]').forEach((el) => gsap.set(alvoEntrada(el), { opacity: 0 }));
}

export function entradaHero() {
  const h = hero();
  if (!h) return gsap.timeline();
  const tl = gsap.timeline();
  tl.to(h.querySelector('.hero__pre'), { y: 0, opacity: 1, duration: 0.6, ease: 'power3.out' }, 0);
  tl.to(h.querySelectorAll('.hero__samba > span'), { yPercent: 0, opacity: 1, duration: 0.8, ease: 'back.out(1.8)', stagger: 0.07 }, 0.05);
  let t = 0.35;
  h.querySelectorAll('[data-peca]').forEach((el) => {
    const conf = PECAS[el.dataset.peca];
    const alvo = alvoEntrada(el);
    if (!conf) { tl.to(alvo, { opacity: 1, duration: 0.4 }, t); return; }
    const { duration = 1, ease = 'power3.out', ...de } = conf.entra;
    tl.set(alvo, { opacity: 1 }, t);
    tl.from(alvo, { ...de, duration, ease, clearProps: 'scale' }, t);
    t += el.dataset.peca === 'pandeiro' ? 0.25 : 0.09;
  });
  tl.to(document.querySelectorAll('.hero__rodape > *, .nav'), { opacity: 1, y: 0, duration: 0.6, ease: 'power3.out', stagger: 0.08, clearProps: 'transform' }, 0.6);
  return tl;
}

export function heroPronto() {
  const h = hero();
  if (!h) return;
  gsap.set([...h.querySelectorAll('.hero__samba > span, .hero__pre, .hero__rodape > *'), document.querySelector('.nav')], { clearProps: 'all' });
  h.querySelectorAll('[data-peca]').forEach((el) => gsap.set(alvoEntrada(el), { opacity: 1 }));
}

export function parallaxHero(reduz) {
  const h = hero();
  if (!h || reduz) return;
  const base = { trigger: h, start: 'top top', end: 'bottom top', scrub: true };
  h.querySelectorAll('[data-peca]').forEach((el) => {
    const conf = PECAS[el.dataset.peca];
    if (!conf) return;
    gsap.to(el, { y: conf.par.y, rotation: `+=${conf.par.r}`, ease: 'none', scrollTrigger: base });
  });
  gsap.to(h.querySelector('.hero__sol'), { y: () => innerHeight * 0.35, ease: 'none', scrollTrigger: base });
  gsap.to(h.querySelector('.hero__nome'), { y: -60, ease: 'none', scrollTrigger: base });
}

export function arrastaHero() {
  const h = hero();
  if (!h || !matchMedia('(hover: hover) and (pointer: fine)').matches) return;
  h.querySelectorAll('[data-arrasta]').forEach((el) => arrastavel(el, { limite: h }));
}

export { ScrollTrigger };
