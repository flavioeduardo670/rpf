/* fit.js — palavras gigantes de borda a borda.
   Cada [data-fit="0.95"] ganha o font-size que faz a largura dela ser 95% da largura do pai. */
export function ajusta() {
  document.querySelectorAll('[data-fit]').forEach((el) => {
    const alvo = parseFloat(el.dataset.fit) || 0.95;
    el.style.fontSize = '100px';
    const w = el.getBoundingClientRect().width;
    const pai = el.parentElement.clientWidth;
    if (w > 0) el.style.fontSize = `${(100 * pai * alvo) / w}px`;
  });
}

/* Espera as fontes das palavras gigantes (com teto, para nunca travar a abertura). */
export function fontesProntas(teto = 3500) {
  const cargas = [
    document.fonts.load('400 100px "Dela Gothic One"', 'PÔR DO SAMBA INGRESSOS'),
    document.fonts.load('700 16px "Zen Kaku Gothic New"', 'Comprar'),
    document.fonts.load('400 16px "Zen Kaku Gothic New"', 'Roda'),
  ];
  return Promise.race([
    Promise.allSettled(cargas).then(() => document.fonts.ready),
    new Promise((r) => setTimeout(r, teto)),
  ]);
}
