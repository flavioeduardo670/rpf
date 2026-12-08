from django.urls import path

from . import views

urlpatterns = [
    path('', views.painel, name='melhoria'),
    path('ideias/', views.ideias, name='melhoria_ideias'),
    path('ideias/<int:ideia_id>/', views.avaliar_ideia, name='melhoria_avaliar_ideia'),
    path('ideias/<int:ideia_id>/projeto/', views.ideia_para_projeto, name='melhoria_ideia_para_projeto'),
    path('projetos/', views.projetos, name='melhoria_projetos'),
    path('projetos/novo/', views.novo_projeto, name='melhoria_novo_projeto'),
    path('projetos/<int:projeto_id>/', views.projeto, name='melhoria_projeto'),
    path('projetos/<int:projeto_id>/editar/', views.editar_projeto, name='melhoria_editar_projeto'),
    path('projetos/<int:projeto_id>/pareto/', views.adicionar_pareto, name='melhoria_adicionar_pareto'),
    path('projetos/<int:projeto_id>/causas/', views.adicionar_causa, name='melhoria_adicionar_causa'),
    path('projetos/<int:projeto_id>/acoes/', views.adicionar_acao, name='melhoria_adicionar_acao'),
    path('projetos/<int:projeto_id>/acoes/<int:acao_id>/status/', views.status_acao, name='melhoria_status_acao'),
    path('projetos/<int:projeto_id>/remover/<str:tipo>/<int:item_id>/', views.remover_item, name='melhoria_remover_item'),
    path('projetos/<int:projeto_id>/aprovacao/pedir/', views.pedir_aprovacao, name='melhoria_pedir_aprovacao'),
    path('projetos/<int:projeto_id>/aprovacao/decidir/', views.decidir, name='melhoria_decidir'),
]
