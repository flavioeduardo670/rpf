from django.urls import path

from . import views

urlpatterns = [
    path('', views.painel, name='suprimentos'),
    path('nova/', views.nova, name='suprimentos_nova'),
    path('pedidos/', views.pedidos, name='suprimentos_pedidos'),
    path('requisicoes/<int:requisicao_id>/', views.requisicao, name='suprimentos_requisicao'),
    path('requisicoes/<int:requisicao_id>/decidir/', views.decidir, name='suprimentos_decidir'),
    path('requisicoes/<int:requisicao_id>/cancelar/', views.cancelar, name='suprimentos_cancelar'),
    path('requisicoes/<int:requisicao_id>/cotar/', views.cotar, name='suprimentos_cotar'),
    path('requisicoes/<int:requisicao_id>/cotacoes/<int:cotacao_id>/pedido/', views.emitir, name='suprimentos_emitir'),
    path('requisicoes/<int:requisicao_id>/receber/', views.receber, name='suprimentos_receber'),
]
