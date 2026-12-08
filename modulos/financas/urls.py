from django.urls import path

from . import views

urlpatterns = [
    path('', views.painel, name='financas'),
    path('titulos/', views.titulos, name='financas_titulos'),
    path('titulos/novo/', views.titulo_novo, name='financas_titulo_novo'),
    path('titulos/<int:titulo_id>/', views.titulo, name='financas_titulo'),
    path('titulos/<int:titulo_id>/baixar/', views.baixar, name='financas_baixar'),
    path('titulos/<int:titulo_id>/cancelar/', views.cancelar, name='financas_cancelar'),
    path('centros/', views.centros, name='financas_centros'),
    path('centros/<int:centro_id>/', views.centro, name='financas_centro'),
    path('dre/', views.dre, name='financas_dre'),
    path('fluxo/', views.fluxo, name='financas_fluxo'),
    path('cadastros/', views.cadastros, name='financas_cadastros'),
]
