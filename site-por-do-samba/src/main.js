/* main.js — ordem de tudo:
   1. desenha as ilustrações (no lugar das fotos) e prepara o hero escondido;
   2. espera as fontes das palavras gigantes e mede cada uma (data-fit);
   3. cria as faixas e as animações presas à rolagem;
   4. roda a abertura com a rolagem parada; só então libera a rolagem e toca a entrada do hero.
   ?pronto abre com tudo no lugar; prefers-reduced-motion pula abertura, entrada, pétalas e parallax. */
import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { criaSmooth } from './motion/smooth.js';
import { ajusta, fontesProntas } from './motion/fit.js';
import { ilustraTudo } from './motion/ilustra.js';
import { abertura, someAbertura } from './motion/loader.js';
import { preparaHero, entradaHero, heroPronto, parallaxHero, arrastaHero, posicionaEtiqueta } from './motion/hero.js';
import { petalas } from './motion/petalas.js';
import { faixas } from './motion/faixas.js';
import { tarde } from './motion/tarde.js';
import { panorama } from './motion/panorama.js';
import { ingressos } from './motion/ingressos.js';
import { mural } from './motion/mural.js';
import { fecho } from './motion/fecho.js';
import { vendas } from './motion/vendas.js';
import { cursor } from './motion/cursor.js';
import { carregaLoja, aplicaLoja } from './motion/loja.js';

gsap.registerPlugin(ScrollTrigger);

const raiz = document.documentElement;
const pronto = raiz.classList.contains('pronto');
const reduz = raiz.classList.contains('reduz');
const comAbertura = !pronto && !reduz;

if (comAbertura) {
  history.scrollRestoration = 'manual';
  scrollTo(0, 0);
}

async function inicia() {
  ilustraTudo();
  if (comAbertura) preparaHero();

  const lenis = criaSmooth();
  if (comAbertura) lenis.stop();

  const fontes = fontesProntas();
  const [, evento] = await Promise.all([fontes, carregaLoja()]);
  aplicaLoja(evento); // lotes e link de compra do ERP, antes de medir a fila dos cards
  ajusta();
  posicionaEtiqueta();

  faixas(reduz);
  parallaxHero(reduz);
  tarde(lenis, reduz);
  panorama(reduz);
  ingressos(reduz);
  mural(reduz);
  fecho(reduz);
  vendas();
  cursor();
  arrastaHero();
  ScrollTrigger.refresh();

  if (comAbertura) {
    await abertura(fontes);
    lenis.start();
    entradaHero();
  } else {
    someAbertura();
    heroPronto();
  }
  petalas(reduz);

  let t;
  addEventListener('resize', () => {
    clearTimeout(t);
    t = setTimeout(() => { ajusta(); posicionaEtiqueta(); ScrollTrigger.refresh(); }, 200);
  });
}

inicia();
