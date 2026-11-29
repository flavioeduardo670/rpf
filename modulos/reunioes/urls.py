from django.urls import path

from . import views

# Os nomes das rotas continuam os mesmos de quando o módulo vivia no core.
urlpatterns = [
    path('', views.reunioes, name='reunioes'),
    path('<int:reuniao_id>/ata/adicionar/', views.adicionar_ata_reuniao, name='adicionar_ata_reuniao'),
    path('<int:reuniao_id>/ata/', views.editar_ata_reuniao, name='editar_ata_reuniao'),
    path('<int:reuniao_id>/ata/pdf/', views.baixar_ata_pdf, name='baixar_ata_pdf'),
]
