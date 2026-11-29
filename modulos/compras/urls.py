from django.urls import path

from . import nfce, views

urlpatterns = [
    path('', views.compras, name='compras'),
    path('qrcode/', nfce.compras_qrcode, name='compras_qrcode'),
    path('qrcode/receber/', nfce.compras_nfce_receber, name='compras_nfce_receber'),
    path('editar/<int:nota_id>/', views.editar_nota_compra, name='editar_nota_compra'),
    path('exportar/', views.exportar_compras_csv, name='exportar_compras_csv'),
]
