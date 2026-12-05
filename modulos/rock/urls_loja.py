from django.urls import path

from . import legal, loja

# Loja de ingressos: /ingressos/<organização>/... (páginas dos clientes, fora do sistema interno).
urlpatterns = [
    path('', loja.loja_inicio, name='loja_inicio'),
    path('<slug:org>/', loja.vitrine, name='loja_vitrine'),
    path('<slug:org>/eventos.json', loja.vitrine_json, name='loja_vitrine_json'),
    path('<slug:org>/cadastro/', loja.cadastro, name='loja_cadastro'),
    path('<slug:org>/privacidade/', legal.privacidade, name='loja_privacidade'),
    path('<slug:org>/termos/', legal.termos, name='loja_termos'),
    path('<slug:org>/entrar/', loja.entrar, name='loja_entrar'),
    path('<slug:org>/entrar/link/<str:token>/', loja.link_entrar, name='loja_link_entrar'),
    path('<slug:org>/conta/', loja.conta, name='loja_conta'),
    path('<slug:org>/conta/foto.jpg', loja.conta_foto, name='loja_conta_foto'),
    path('<slug:org>/sair/', loja.sair, name='loja_sair'),
    path('<slug:org>/evento/<int:evento_id>/', loja.evento, name='loja_evento'),
    path('<slug:org>/evento/<int:evento_id>/capa.jpg', loja.capa_evento, name='loja_capa_evento'),
    path('<slug:org>/pedido/<int:pedido_id>/', loja.pedido, name='loja_pedido'),
    path('<slug:org>/meus-ingressos/', loja.meus_ingressos, name='loja_meus_ingressos'),
    path('<slug:org>/ingresso/<str:codigo>/', loja.ingresso, name='loja_ingresso'),
    path('<slug:org>/ingresso/<str:codigo>/qr.png', loja.ingresso_qr, name='loja_ingresso_qr'),
]
