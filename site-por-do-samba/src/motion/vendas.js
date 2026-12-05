/* vendas.js — tudo o que ajuda a vender:
   - um link de compra só (body[data-link-ingresso]) com UTM por botão (utm_content = data-comprar);
   - WhatsApp de vendas (body[data-whatsapp]) e "Manda pro mozão";
   - contagem regressiva real até a festa (body[data-data-festa]);
   - botão fixo no celular;
   - Meta Pixel / GA4 só se houver ID (body[data-pixel], body[data-ga]). */
import { ScrollTrigger } from 'gsap/ScrollTrigger';

const b = document.body.dataset;

function aviso(msg) {
  const el = document.querySelector('.aviso-toast');
  if (!el) return;
  el.textContent = msg;
  el.classList.add('visivel');
  clearTimeout(aviso.t);
  aviso.t = setTimeout(() => el.classList.remove('visivel'), 3200);
}

function comUtm(url, onde, lote) {
  try {
    const u = new URL(url);
    if (lote) u.searchParams.set('lote', lote);
    if (!/wa\.me|whatsapp/.test(u.host)) {
      u.searchParams.set('utm_source', 'site');
      u.searchParams.set('utm_medium', 'botao');
      u.searchParams.set('utm_content', onde);
    }
    return u.toString();
  } catch { return url; }
}

function mede(onde) {
  if (window.fbq) window.fbq('track', 'InitiateCheckout', { content_name: onde });
  if (window.gtag) window.gtag('event', 'begin_checkout', { item_list_name: onde });
}

function instalaMedicao() {
  if (b.pixel) {
    /* eslint-disable */
    !function(f,e,v,n,t,s){if(f.fbq)return;n=f.fbq=function(){n.callMethod?n.callMethod.apply(n,arguments):n.queue.push(arguments)};if(!f._fbq)f._fbq=n;n.push=n;n.loaded=!0;n.version='2.0';n.queue=[];t=e.createElement(v);t.async=!0;t.src='https://connect.facebook.net/en_US/fbevents.js';s=e.getElementsByTagName(v)[0];s.parentNode.insertBefore(t,s)}(window,document,'script');
    /* eslint-enable */
    window.fbq('init', b.pixel);
    window.fbq('track', 'PageView');
  }
  if (b.ga) {
    const s = document.createElement('script');
    s.async = true;
    s.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(b.ga)}`;
    document.head.appendChild(s);
    window.dataLayer = window.dataLayer || [];
    window.gtag = function () { window.dataLayer.push(arguments); };
    window.gtag('js', new Date());
    window.gtag('config', b.ga);
  }
}

export function vendas() {
  instalaMedicao();
  const link = (b.linkIngresso || '').trim();

  document.querySelectorAll('[data-comprar]').forEach((a) => {
    const onde = a.dataset.comprar;
    if (link) {
      a.href = comUtm(link, onde, a.dataset.lote);
      a.addEventListener('click', () => mede(onde));
    } else if (a.getAttribute('href') === '#') {
      a.addEventListener('click', (e) => {
        e.preventDefault();
        aviso('As vendas ainda não abriram. Os lotes aparecem aqui assim que forem cadastrados no sistema.');
      });
    }
  });

  const zap = (b.whatsapp || '').replace(/\D/g, '');
  document.querySelectorAll('[data-zap]').forEach((a) => {
    if (zap) {
      a.href = `https://wa.me/${zap}?text=${encodeURIComponent('Oi! Quero saber do Pôr do Samba de 12 de junho.')}`;
      a.target = '_blank';
      a.rel = 'noopener';
    } else {
      a.addEventListener('click', (e) => { e.preventDefault(); aviso('WhatsApp de vendas ainda não configurado (data-whatsapp no <body>).'); });
    }
  });

  document.querySelectorAll('[data-mozao]').forEach((a) => {
    const site = location.href.split('#')[0].split('?')[0];
    a.href = `https://wa.me/?text=${encodeURIComponent(`Bora no Pôr do Samba dia 12 de junho? Dia dos Namorados com samba e pôr do sol ♥ ${site}`)}`;
    a.target = '_blank';
    a.rel = 'noopener';
  });

  document.querySelectorAll('[data-mapa]').forEach((a) => {
    if ((a.getAttribute('href') || '').startsWith('[')) {
      a.addEventListener('click', (e) => { e.preventDefault(); aviso('Link do mapa ainda não configurado.'); });
    } else { a.target = '_blank'; a.rel = 'noopener'; }
  });

  // contagem regressiva real
  const data = new Date(b.dataFesta || '');
  const conta = () => {
    const dias = Math.ceil((data - new Date()) / 86400000);
    const txt = isNaN(dias) ? '' : dias > 1 ? `faltam ${dias} dias` : dias === 1 ? 'é amanhã' : dias === 0 ? 'é hoje!' : '';
    document.querySelectorAll('[data-contagem]').forEach((el) => (el.textContent = txt));
  };
  conta();
  setInterval(conta, 3600000);

  // botão fixo no celular: aparece depois do hero, some sobre os ingressos e no fecho
  const fixo = document.querySelector('.cta-fixo');
  if (fixo) {
    const estado = { passouHero: false, ingressos: false, fecho: false };
    const atualiza = () => fixo.classList.toggle('visivel', estado.passouHero && !estado.ingressos && !estado.fecho);
    ScrollTrigger.create({ trigger: '.hero', start: 'bottom 30%', onToggle: (s) => { estado.passouHero = s.isActive || s.progress === 1; atualiza(); }, end: 'max' });
    ScrollTrigger.create({ trigger: '.ingressos', start: 'top 60%', end: 'bottom 40%', onToggle: (s) => { estado.ingressos = s.isActive; atualiza(); } });
    ScrollTrigger.create({ trigger: '.fecho', start: 'top 80%', end: 'max', onToggle: (s) => { estado.fecho = s.isActive; atualiza(); } });
  }
}
