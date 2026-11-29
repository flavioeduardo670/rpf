from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path('login/', auth_views.LoginView.as_view(template_name='core/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('acessos/', views.gerenciar_acessos, name='gerenciar_acessos'),
    path('organizacao/trocar/', views.trocar_organizacao, name='trocar_organizacao'),
    path('', views.home, name='home'),
    path('perfil/', views.perfil, name='perfil'),
    path('moradores/', views.moradores, name='moradores'),
    path('moradores/exportar/', views.exportar_moradores_csv, name='exportar_moradores_csv'),
    path('financeiro/', views.financeiro_home, name='financeiro'),
    path('financeiro/aluguel/', views.financeiro, name='financeiro_aluguel'),
    path('financeiro/prestacao-contas/', views.financeiro_prestacao_contas, name='financeiro_prestacao_contas'),
    path('financeiro/prestacao-contas/rateio.pdf', views.exportar_rateio_prestacao_contas_pdf, name='exportar_rateio_prestacao_contas_pdf'),
    path('financeiro/prestacao-contas/morador/<int:morador_id>/', views.financeiro_prestacao_contas_morador, name='financeiro_prestacao_contas_morador'),
    path('financeiro/prestacao-contas/morador/<int:morador_id>/pdf/', views.exportar_extrato_morador_pdf, name='exportar_extrato_morador_pdf'),
    path('financeiro/prestacao-contas/morador/<int:morador_id>/boleto/', views.exportar_boleto_aluguel_morador_pdf, name='exportar_boleto_aluguel_morador_pdf'),
    path('financeiro/registros/', views.financeiro_registros_mensais, name='financeiro_registros_mensais'),
    path('financeiro/fluxo-caixa/', views.financeiro_fluxo_caixa, name='financeiro_fluxo_caixa'),
    path('financeiro/registros/salvar/', views.salvar_registro_financeiro, name='salvar_registro_financeiro'),
    path('financeiro/exportar/', views.exportar_financeiro_csv, name='exportar_financeiro_csv'),
    path('financeiro/notas/<int:nota_id>/pagar/', views.pagar_nota, name='pagar_nota'),
    path('financeiro/parcelas/<int:parcela_id>/pagar/', views.pagar_parcela, name='pagar_parcela'),
    path(
        'financeiro/moradores/<int:morador_id>/comprovante/',
        views.anexar_comprovante_pagamento,
        name='anexar_comprovante_pagamento',
    ),
    path(
        'financeiro/moradores/<int:morador_id>/confirmar-pagamento/',
        views.confirmar_pagamento_aluguel_morador,
        name='confirmar_pagamento_aluguel_morador',
    ),
    path(
        'financeiro/comprovantes/<int:comprovante_id>/ver/',
        views.ver_comprovante_pagamento,
        name='ver_comprovante_pagamento',
    ),
    path('financeiro/parcelas/<int:parcela_id>/editar/', views.editar_parcela, name='editar_parcela'),
    path('financeiro/parcelas/<int:parcela_id>/rateio/', views.editar_rateio_parcela, name='editar_rateio_parcela'),
    path('configuracoes/formularios/', views.configurar_formularios, name='configurar_formularios'),
    path('configuracoes/listas/', views.configurar_listas, name='configurar_listas'),
    path('configuracoes/casa/', views.configurar_listas, name='configurar_casa'),
    path('manifest.webmanifest', views.pwa_manifest, name='pwa_manifest'),
    path('sw.js', views.pwa_service_worker, name='pwa_service_worker'),
    path('rock/pix/webhook/', views.webhook_pix, name='webhook_pix'),
    path('financeiro/pix/webhook/', views.webhook_pix, name='webhook_pix_financeiro'),
    # Um endereço por cliente: o Mercado Pago avisa no da organização dona do pagamento.
    path('rock/pix/webhook/<slug:organizacao>/', views.webhook_pix, name='webhook_pix_organizacao_rock'),
    path('financeiro/pix/webhook/<slug:organizacao>/', views.webhook_pix, name='webhook_pix_organizacao'),
]
