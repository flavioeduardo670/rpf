"""App instalável (PWA): manifesto e service worker, para qualquer organização."""
from django.http import HttpResponse
from django.urls import reverse


def pwa_manifest(request):
    import json

    from django.conf import settings

    from core.models import Organizacao

    from core.temas import tema_da_organizacao

    organizacao = Organizacao.atual()
    tema = tema_da_organizacao(organizacao)
    manifest = {
        'name': f'{organizacao.nome} - {settings.PRODUTO_NOME}',
        'short_name': organizacao.nome_curto,
        'start_url': reverse('home'),
        'scope': '/',
        'display': 'standalone',
        'background_color': tema['cor'],
        'theme_color': tema['cor'],
        'icons': [
            {'src': tema['icone_192'], 'sizes': '192x192', 'type': 'image/png'},
            {'src': tema['icone_512'], 'sizes': '512x512', 'type': 'image/png'},
        ],
    }
    if 'compras' in organizacao.modulos_ativos:
        # "Compartilhar → <app>" para importar a nota da SEFAZ só faz sentido com Compras ligado.
        manifest['share_target'] = {
            'action': reverse('compras_nfce_receber'),
            'method': 'POST',
            'enctype': 'application/x-www-form-urlencoded',
            'params': {'title': 'title', 'text': 'text', 'url': 'url'},
        }
    return HttpResponse(json.dumps(manifest, ensure_ascii=False), content_type='application/manifest+json')


def pwa_service_worker(request):
    # Necessário para o celular oferecer "Instalar app"; não guarda nada em cache.
    codigo = "self.addEventListener('install',()=>self.skipWaiting());" \
             "self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));" \
             "self.addEventListener('fetch',()=>{});"
    resposta = HttpResponse(codigo, content_type='application/javascript')
    resposta['Service-Worker-Allowed'] = '/'
    resposta['Cache-Control'] = 'no-cache'
    return resposta
