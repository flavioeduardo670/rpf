/* arrasta.js — arrastar com mouse, com inércia ao soltar.
   Só com mouse (no toque a página rola normalmente). O elemento não muda de camada,
   a não ser que se peça (frente: true, usado pelas polaroids). */
import { gsap } from 'gsap';

export function arrastavel(el, { limite, frente = false, aoSoltar } = {}) {
  let ativo = false, sx = 0, sy = 0, ox = 0, oy = 0, hist = [], faixa = null;
  let z = 10;

  el.addEventListener('pointerdown', (e) => {
    if (e.pointerType !== 'mouse' || e.button !== 0) return;
    e.preventDefault();
    ativo = true;
    el.setPointerCapture(e.pointerId);
    el.classList.add('segurando');
    gsap.killTweensOf(el, 'x,y');
    ox = gsap.getProperty(el, 'x');
    oy = gsap.getProperty(el, 'y');
    sx = e.clientX;
    sy = e.clientY;
    hist = [{ x: e.clientX, y: e.clientY, t: performance.now() }];
    if (frente) el.style.zIndex = String((arrastavel.z = (arrastavel.z || 20) + 1));
    if (limite) {
      const r = el.getBoundingClientRect();
      const L = limite.getBoundingClientRect();
      const cx = r.left + r.width / 2 - ox, cy = r.top + r.height / 2 - oy;
      faixa = { x0: L.left - cx, x1: L.right - cx, y0: L.top - cy, y1: L.bottom - cy };
    }
  });

  const prende = (x, y) =>
    faixa ? [gsap.utils.clamp(faixa.x0, faixa.x1, x), gsap.utils.clamp(faixa.y0, faixa.y1, y)] : [x, y];

  el.addEventListener('pointermove', (e) => {
    if (!ativo) return;
    const [x, y] = prende(ox + e.clientX - sx, oy + e.clientY - sy);
    gsap.set(el, { x, y });
    const t = performance.now();
    hist.push({ x: e.clientX, y: e.clientY, t });
    while (hist.length > 2 && t - hist[0].t > 100) hist.shift();
  });

  const solta = (e) => {
    if (!ativo) return;
    ativo = false;
    el.classList.remove('segurando');
    try { el.releasePointerCapture(e.pointerId); } catch {}
    const a = hist[0], b = hist[hist.length - 1];
    const dt = Math.max(16, b.t - a.t);
    const lim = gsap.utils.clamp(-2.2, 2.2);
    const vx = lim((b.x - a.x) / dt), vy = lim((b.y - a.y) / dt); // px/ms, com teto
    const [x, y] = prende(gsap.getProperty(el, 'x') + vx * 260, gsap.getProperty(el, 'y') + vy * 260);
    gsap.to(el, { x, y, duration: 0.9, ease: 'power3.out' });
    aoSoltar && aoSoltar(el);
  };
  el.addEventListener('pointerup', solta);
  el.addEventListener('pointercancel', solta);
  el.addEventListener('dragstart', (e) => e.preventDefault());
  return () => z;
}
