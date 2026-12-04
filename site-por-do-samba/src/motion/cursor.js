/* cursor.js — selo "Bora, mozão?" que segue o cursor sobre fotos, cards e polaroids (só com mouse). */
import { gsap } from 'gsap';

export function cursor() {
  const selo = document.querySelector('.bora');
  if (!selo || !matchMedia('(hover: hover) and (pointer: fine)').matches) return;
  const qx = gsap.quickTo(selo, 'x', { duration: 0.35, ease: 'power3.out' });
  const qy = gsap.quickTo(selo, 'y', { duration: 0.35, ease: 'power3.out' });
  const alvos = '[data-bora], .card';
  let dentro = false;
  addEventListener('pointermove', (e) => {
    qx(e.clientX + 40);
    qy(e.clientY + 30);
    const sobre = !!e.target.closest?.(alvos) && !e.target.closest('.botao, a, button');
    if (sobre !== dentro) {
      dentro = sobre;
      gsap.to(selo, { scale: sobre ? 1 : 0, rotation: sobre ? -12 : -40, duration: 0.35, ease: sobre ? 'back.out(2.5)' : 'power2.in' });
    }
  }, { passive: true });
}
