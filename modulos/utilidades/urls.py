from django.urls import path

from . import views

urlpatterns = [
    path('', views.painel, name='utilidades'),
    path('api/leituras/', views.api_leituras, name='utilidades_api_leituras'),
    path('sensores/<int:sensor_id>/', views.sensor, name='utilidades_sensor'),
    path('alertas/', views.alertas, name='utilidades_alertas'),
    path('alertas/<int:alerta_id>/reconhecer/', views.reconhecer_alerta, name='utilidades_reconhecer_alerta'),
    path('configurar/', views.configurar, name='utilidades_configurar'),
    path('configurar/sensores/<int:sensor_id>/', views.configurar, name='utilidades_editar_sensor'),
    path('configurar/chaves/nova/', views.gerar_chave, name='utilidades_gerar_chave'),
    path('configurar/chaves/<int:chave_id>/desativar/', views.desativar_chave, name='utilidades_desativar_chave'),
]
