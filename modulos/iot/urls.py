from django.urls import path

from . import api, views

urlpatterns = [
    path('', views.painel, name='iot'),
    path('alertas/novo/', views.novo_alerta, name='iot_novo_alerta'),
    path('alertas/<int:alerta_id>/atender/', views.atender_alerta, name='iot_atender_alerta'),
    path('aparelhos/novo/', views.novo_aparelho, name='iot_novo_aparelho'),
    path('aparelhos/<int:aparelho_id>/', views.aparelho, name='iot_aparelho'),
    path('aparelhos/<int:aparelho_id>/chave/', views.trocar_chave, name='iot_trocar_chave'),
    path('aparelhos/<int:aparelho_id>/comando/', views.comandar, name='iot_comandar'),
    path('api/sincronizar/', api.sincronizar, name='iot_api_sincronizar'),
]
