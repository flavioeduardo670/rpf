from django.urls import path

from . import views

# Os avisos do Mercado Pago (/rock/pix/webhook/...) continuam no núcleo
# (core/urls.py): o mesmo webhook atende o financeiro.
urlpatterns = [
    path('', views.rock, name='rock'),
    path('comprar/', views.comprar_rocks, name='comprar_rocks'),
    path('painel/', views.painel_rock, name='painel_rock'),
    path('faturamento/', views.faturamento_rock, name='faturamento_rock'),
    path('faturamento/<int:evento_id>/lancar/', views.lancar_faturamento, name='lancar_faturamento'),
    path('clientes/', views.clientes_loja, name='clientes_loja'),
    path('clientes/<int:perfil_id>/foto.jpg', views.clientes_loja_foto, name='clientes_loja_foto'),
    path('editar/<int:evento_id>/', views.editar_rock, name='editar_rock'),
    path('<int:evento_id>/lotes/', views.lotes_rock, name='lotes_rock'),
    path('<int:evento_id>/ingressos/', views.ingressos_rock, name='ingressos_rock'),
    path('<int:evento_id>/ingressos/pdf/', views.exportar_ingressos_rock_pdf, name='exportar_ingressos_rock_pdf'),
    path('<int:evento_id>/vendas/', views.vendas_rock, name='vendas_rock'),
    path('<int:evento_id>/portaria/', views.portaria, name='portaria_rock'),
    path('<int:evento_id>/portaria/registrar/', views.portaria_registrar, name='portaria_rock_registrar'),
]
