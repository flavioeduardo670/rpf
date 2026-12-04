/* fecho.js — o ingresso sai da impressora (revela de cima para baixo) conforme o fecho entra,
   os copos entram girando e "SAMBA" sobe pelo pé da página. */
import { gsap } from 'gsap';

export function fecho(reduz) {
  const sec = document.querySelector('.fecho');
  if (!sec || reduz) return;
  const papel = sec.querySelector('.ingresso__papel');

  gsap.fromTo(papel,
    { clipPath: 'inset(0% 0% 100% 0%)', y: -30 },
    { clipPath: 'inset(0% 0% 0% 0%)', y: 0, ease: 'none',
      scrollTrigger: { trigger: sec.querySelector('.ingresso'), start: 'top 85%', end: 'bottom 75%', scrub: 0.5 } });

  gsap.from(sec.querySelector('.fecho__arte .arte'), {
    rotation: -40, x: -160, opacity: 0, duration: 1.1, ease: 'back.out(1.5)',
    scrollTrigger: { trigger: sec.querySelector('.fecho__grade'), start: 'top 70%', toggleActions: 'play none none reverse' },
  });

  gsap.from(sec.querySelector('.fecho__gigante span'), {
    yPercent: 55, ease: 'none',
    scrollTrigger: { trigger: sec.querySelector('.fecho__gigante'), start: 'top bottom', end: 'bottom bottom', scrub: true },
  });
}
