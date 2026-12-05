from django.urls import path
from django.views.generic import RedirectView

from . import artes, orcamentos, views

# Os avisos do Mercado Pago (/rock/pix/webhook/...) continuam no núcleo
# (core/urls.py): o mesmo webhook atende o financeiro.
urlpatterns = [
    path('', views.rock, name='rock'),
    path('comprar/', views.comprar_rocks, name='comprar_rocks'),
    path('orcamentos/', orcamentos.orcamentos, name='orcamentos'),
    path('orcamentos/novo/', orcamentos.orcamento, name='orcamento_novo'),
    path('orcamentos/<int:orcamento_id>/', orcamentos.orcamento, name='orcamento'),
    path('orcamentos/<int:orcamento_id>/status/', orcamentos.orcamento_status, name='orcamento_status'),
    path('orcamentos/<int:orcamento_id>/pdf/', orcamentos.orcamento_pdf, name='orcamento_pdf'),
    path('painel/', views.painel_rock, name='painel_rock'),
    # O faturamento mudou para o Financeiro; o endereço antigo continua levando para lá.
    path('faturamento/', RedirectView.as_view(pattern_name='financeiro_faturamento', query_string=True, permanent=True)),
    path('clientes/', views.clientes_loja, name='clientes_loja'),
    path('clientes/<int:perfil_id>/foto.jpg', views.clientes_loja_foto, name='clientes_loja_foto'),
    path('editar/<int:evento_id>/', views.editar_rock, name='editar_rock'),
    path('<int:evento_id>/lotes/', views.lotes_rock, name='lotes_rock'),
    path('<int:evento_id>/ingressos/', views.ingressos_rock, name='ingressos_rock'),
    path('<int:evento_id>/ingressos/pdf/', views.exportar_ingressos_rock_pdf, name='exportar_ingressos_rock_pdf'),
    path('<int:evento_id>/vendas/', views.vendas_rock, name='vendas_rock'),
    path('<int:evento_id>/portaria/', views.portaria, name='portaria_rock'),
    path('<int:evento_id>/lotes/salvar/', views.salvar_lote_rock, name='salvar_lote_rock'),
    path('<int:evento_id>/planilha.xlsx', views.exportar_planilha_rock, name='exportar_planilha_rock'),
    path('<int:evento_id>/agenda.ics', views.agenda_rock, name='agenda_rock'),
    path('<int:evento_id>/arte/', artes.arte_rock, name='arte_rock'),
    path('arte/<int:arte_id>.jpg', artes.arte_imagem, name='arte_rock_imagem'),
    path('<int:evento_id>/portaria/registrar/', views.portaria_registrar, name='portaria_rock_registrar'),
]
