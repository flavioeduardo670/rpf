from django.urls import path

from . import views

urlpatterns = [
    path('', views.painel, name='producao'),
    path('api/consumos/', views.api_consumos, name='producao_api_consumos'),
    path('apontar/', views.apontamento, name='producao_apontamento'),
    path('receitas/', views.receitas, name='producao_receitas'),
    path('lotes/novo/', views.novo_lote, name='producao_novo_lote'),
    path('lotes/<int:lote_id>/', views.lote, name='producao_lote'),
    path('lotes/<int:lote_id>/consumo/', views.apontar_no_lote, name='producao_apontar_no_lote'),
    path('lotes/<int:lote_id>/encerrar/', views.encerrar, name='producao_encerrar'),
]
