/* smooth.js — rolagem suave (Lenis) ligada ao relógio do GSAP e ao ScrollTrigger.
   No toque o Lenis não suaviza (rolagem nativa), então o snap do ScrollTrigger funciona. */
import Lenis from 'lenis';
import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';

export function criaSmooth() {
  const lenis = new Lenis({ lerp: 0.11, anchors: { offset: 0 }, autoRaf: false });
  lenis.on('scroll', ScrollTrigger.update);
  gsap.ticker.add((t) => lenis.raf(t * 1000));
  gsap.ticker.lagSmoothing(0);
  return lenis;
}
