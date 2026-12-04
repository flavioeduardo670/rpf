/* ingressos.js — os cards atravessam da direita para a esquerda na frente de "INGRESSOS", balançando.
   Qualquer número de cards funciona: a distância da rolagem é medida da fila.
   No celular o primeiro card já entra inteiro. */
import { gsap } from 'gsap';

const BASE = [-4, 3, -2, 4, -3, 2];

export function ingressos(reduz) {
  const sec = document.querySelector('.ingressos');
  if (!sec) return;
  const palco = sec.querySelector('.ingressos__palco');
  const fila = sec.querySelector('.ingressos__fila');
  const cards = [...fila.children];
  cards.forEach((c, i) => gsap.set(c, { rotation: BASE[i % BASE.length] }));

  const celular = () => innerWidth <= 760;
  const inicio = () => (celular() ? 0 : innerWidth * 0.55);
  const fim = () => -(fila.scrollWidth - innerWidth);

  gsap.fromTo(fila, { x: inicio }, {
    x: fim,
    ease: 'none',
    scrollTrigger: {
      trigger: sec,
      start: 'top top',
      end: () => `+=${Math.max(inicio() - fim(), innerHeight * 0.6)}`,
      pin: palco,
      scrub: 0.6,
      invalidateOnRefresh: true,
      anticipatePin: 1,
      onUpdate: (self) => {
        if (reduz) return;
        const v = gsap.utils.clamp(-1, 1, self.getVelocity() / 2500);
        cards.forEach((c, i) => gsap.to(c, {
          rotation: BASE[i % BASE.length] + Math.sin(self.progress * 9 + i * 1.3) * 3 - v * 6,
          duration: 0.5, ease: 'power2.out', overwrite: 'auto',
        }));
      },
    },
  });

  if (!reduz) {
    gsap.from(sec.querySelector('.ingressos__fundo span'), {
      yPercent: 40, opacity: 0, duration: 1, ease: 'power3.out',
      scrollTrigger: { trigger: sec, start: 'top 75%', toggleActions: 'play none none reverse' },
    });
  }
}
