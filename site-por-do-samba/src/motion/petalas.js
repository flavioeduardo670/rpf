/* petalas.js — pétalas de rosa caindo em três camadas de canvas.
   Atrás do nome: pequenas, lentas, escuras (quase sombra). Entre o nome e o pandeiro: dark cream.
   Na frente: poucas, maiores, mais rápidas, em creme. Cores saem da paleta (troca com ?tema=).
   data-forma no .hero: petala | coracao | confete. No celular ~metade; com movimento reduzido, nenhuma;
   param quando o hero sai da tela. */

const lerCor = (nome) => getComputedStyle(document.documentElement).getPropertyValue(`--cor-${nome}`).trim() || '#fff';

function escurece(hex, f) {
  const n = parseInt(hex.replace('#', ''), 16);
  const r = Math.round(((n >> 16) & 255) * f), g = Math.round(((n >> 8) & 255) * f), b = Math.round((n & 255) * f);
  return `rgb(${r},${g},${b})`;
}

function desenha(ctx, forma, s) {
  ctx.beginPath();
  if (forma === 'coracao') {
    ctx.moveTo(0, s * 0.35);
    ctx.bezierCurveTo(-s * 0.9, -s * 0.2, -s * 0.5, -s * 0.9, 0, -s * 0.4);
    ctx.bezierCurveTo(s * 0.5, -s * 0.9, s * 0.9, -s * 0.2, 0, s * 0.35);
  } else if (forma === 'confete') {
    ctx.rect(-s * 0.5, -s * 0.25, s, s * 0.5);
  } else {
    // pétala: gota com um chanfro na ponta
    ctx.moveTo(0, -s * 0.55);
    ctx.bezierCurveTo(s * 0.55, -s * 0.5, s * 0.6, s * 0.3, 0, s * 0.55);
    ctx.bezierCurveTo(-s * 0.6, s * 0.3, -s * 0.55, -s * 0.5, -s * 0.12, -s * 0.55);
    ctx.lineTo(0, -s * 0.42);
  }
  ctx.closePath();
  ctx.fill();
}

class Camada {
  constructor(canvas, conf) {
    this.cv = canvas;
    this.ctx = canvas.getContext('2d');
    this.conf = conf;
    this.ps = [];
  }
  medir() {
    const dpr = Math.min(devicePixelRatio || 1, 2);
    const { width, height } = this.cv.getBoundingClientRect();
    this.w = width; this.h = height;
    this.cv.width = Math.round(width * dpr);
    this.cv.height = Math.round(height * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const celular = width < 760;
    const n = Math.round(this.conf.n * (celular ? 0.5 : 1));
    while (this.ps.length < n) this.ps.push(this.nova(true));
    this.ps.length = n;
  }
  nova(espalha) {
    const { tam, vel } = this.conf;
    return {
      x: Math.random() * this.w,
      y: espalha ? Math.random() * this.h : -30,
      s: tam[0] + Math.random() * (tam[1] - tam[0]),
      vy: vel[0] + Math.random() * (vel[1] - vel[0]),
      vx: -0.2 + Math.random() * 0.5,
      a: Math.random() * Math.PI * 2,
      va: -0.02 + Math.random() * 0.04,
      giro: Math.random() * Math.PI * 2,
      vg: 0.02 + Math.random() * 0.05,
      osc: Math.random() * Math.PI * 2,
    };
  }
  passo(dt, forma) {
    const { ctx } = this;
    ctx.clearRect(0, 0, this.w, this.h);
    const frente = this.conf.cor, verso = this.conf.verso;
    for (let i = 0; i < this.ps.length; i++) {
      const p = this.ps[i];
      p.osc += 0.02 * dt;
      p.x += (p.vx + Math.sin(p.osc) * 0.4) * dt;
      p.y += p.vy * dt;
      p.a += p.va * dt;
      p.giro += p.vg * dt;
      if (p.y > this.h + 30 || p.x < -40 || p.x > this.w + 40) this.ps[i] = this.nova(false);
      const vira = Math.cos(p.giro); // vira mostrando o verso
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.a);
      ctx.scale(1, Math.max(0.12, Math.abs(vira)));
      ctx.fillStyle = vira >= 0 ? frente : verso;
      desenha(ctx, forma, p.s);
      ctx.restore();
    }
  }
}

export function petalas(reduz) {
  const hero = document.querySelector('.hero');
  if (!hero || reduz) return;
  const forma = hero.dataset.forma || 'petala';
  const hero_c = lerCor('hero'), acento = lerCor('acento'), papel = lerCor('papel');
  const camadas = [
    new Camada(hero.querySelector('.petalas--tras'), { n: 34, tam: [6, 10], vel: [0.35, 0.7], cor: escurece(hero_c, 0.72), verso: escurece(hero_c, 0.55) }),
    new Camada(hero.querySelector('.petalas--meio'), { n: 20, tam: [10, 15], vel: [0.6, 1.0], cor: acento, verso: escurece(acento, 0.78) }),
    new Camada(hero.querySelector('.petalas--frente'), { n: 9, tam: [16, 24], vel: [1.1, 1.7], cor: papel, verso: escurece(acento, 0.85) }),
  ].filter((c) => c.cv);

  const medir = () => camadas.forEach((c) => c.medir());
  medir();
  addEventListener('resize', medir);

  let visivel = true, ultimo = performance.now(), raf = 0;
  const loop = (t) => {
    const dt = Math.min(3, (t - ultimo) / 16.67);
    ultimo = t;
    camadas.forEach((c) => c.passo(dt, forma));
    raf = visivel ? requestAnimationFrame(loop) : 0;
  };
  new IntersectionObserver(([e]) => {
    visivel = e.isIntersecting;
    if (visivel && !raf) { ultimo = performance.now(); raf = requestAnimationFrame(loop); }
  }).observe(hero);
  raf = requestAnimationFrame(loop);
}
