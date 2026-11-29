from django.urls import path

from . import views

urlpatterns = [
    path('', views.almoxarifado, name='almoxarifado'),
    path('editar/<int:produto_id>/', views.editar_produto, name='editar_produto'),
    path('exportar/', views.exportar_estoque_csv, name='exportar_estoque_csv'),
    path('consumo/', views.registrar_consumo, name='registrar_consumo'),
    path('consumo/historico/', views.consumo_historico, name='consumo_historico'),
    path('consumo/exportar/', views.exportar_consumo_csv, name='exportar_consumo_csv'),
]
