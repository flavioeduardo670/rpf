from django.urls import path

from . import views

urlpatterns = [
    path('', views.manutencao, name='manutencao'),
    path('lista/', views.lista_os, name='lista_os'),
    path('editar/<int:numero>/', views.editar_os, name='editar_os'),
    path('transferir/<int:numero>/', views.transferir_situacao_os, name='transferir_situacao_os'),
]
