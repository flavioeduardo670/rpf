/* faixas.js — faixas que correm sozinhas.
   Os itens estão no HTML uma vez só; o JS repete o bastante para emendar.
   Uma faixa vazia com data-faixa="-1" usa os itens da primeira, na ordem inversa e no sentido contrário. */
import { gsap } from 'gsap';
import { mini } from './ilustra.js';

export function faixas(reduz) {
  const todas = [...document.querySelectorAll('.faixa')];
  const modelo = todas.find((f) => f.querySelector('.faixa__trilho li'));

  todas.forEach((faixa) => {
    const trilho = faixa.querySelector('.faixa__trilho');
    if (!trilho.children.length && modelo) {
      [...modelo.querySelectorAll('.faixa__trilho li')].reverse().forEach((li) => trilho.appendChild(li.cloneNode(true)));
    }
    trilho.querySelectorAll('li').forEach((li) => {
      if (li.dataset.mini && !li.querySelector('.mini')) li.insertAdjacentHTML('beforeend', mini(li.dataset.mini));
    });

    const originais = [...trilho.children];
    const larguraSet = trilho.scrollWidth;
    if (!larguraSet) return;
    const copias = Math.ceil((Math.max(innerWidth, 1600) * 1.2) / larguraSet) + 1;
    for (let i = 0; i < copias; i++) originais.forEach((li) => {
      const c = li.cloneNode(true);
      c.setAttribute('aria-hidden', 'true');
      trilho.appendChild(c);
    });

    if (reduz) return;
    const dir = Number(faixa.dataset.faixa) || 1;
    const dur = larguraSet / 70;
    if (dir > 0) gsap.fromTo(trilho, { x: 0 }, { x: -larguraSet, duration: dur, ease: 'none', repeat: -1 });
    else gsap.fromTo(trilho, { x: -larguraSet }, { x: 0, duration: dur, ease: 'none', repeat: -1 });
  });
}
