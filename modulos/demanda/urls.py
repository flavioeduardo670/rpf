from django.urls import path

from . import views

urlpatterns = [
    path('', views.acuracia, name='demanda'),
    path('revisoes/', views.revisoes, name='demanda_revisoes'),
    path('previsao/', views.previsao, name='demanda_previsao'),
    path('importar/', views.importar_planilha, name='demanda_importar'),
    path('importar/modelo.csv', views.baixar_modelo, name='demanda_modelo'),
    path('produtos/<int:produto_id>/ideia/', views.abrir_ideia, name='demanda_abrir_ideia'),
]
