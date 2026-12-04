/* panorama.js — a foto 3:1 do local corre da direita para a esquerda enquanto a seção fica presa.
   A distância de rolagem é a sobra da foto (largura da foto − largura da tela).
   As etiquetas presas em pontos da foto estalam quando entram na tela. */
import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';

export function panorama(reduz) {
  const sec = document.querySelector('.panorama');
  if (!sec) return;
  const palco = sec.querySelector('.panorama__palco');
  const trilho = sec.querySelector('.panorama__trilho');
  const sobra = () => Math.max(0, trilho.offsetWidth - palco.clientWidth);

  const corre = gsap.to(trilho, {
    x: () => -sobra(),
    ease: 'none',
    scrollTrigger: {
      trigger: sec,
      start: 'top top',
      end: () => `+=${Math.max(sobra(), innerHeight * 0.5)}`,
      pin: palco,
      scrub: true,
      invalidateOnRefresh: true,
      anticipatePin: 1,
    },
  });

  sec.querySelectorAll('.etiqueta-ponto').forEach((et) => {
    if (reduz) return;
    gsap.from(et, {
      scale: 0, rotation: -20, duration: 0.5, ease: 'back.out(3)',
      scrollTrigger: { trigger: et, containerAnimation: corre, start: 'left 88%', toggleActions: 'play none none reverse' },
    });
  });

  if (!reduz) {
    gsap.from(sec.querySelectorAll('.panorama__kicker, .panorama__titulo, .panorama__legenda'), {
      y: 60, opacity: 0, duration: 0.8, ease: 'power3.out', stagger: 0.1,
      scrollTrigger: { trigger: sec, start: 'top 60%', toggleActions: 'play none none reverse' },
    });
  }
}
