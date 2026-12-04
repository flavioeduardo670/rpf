from django.urls import path

from . import faturamento, views

# O webhook do PIX (/financeiro/pix/webhook/...) continua no núcleo (core/urls.py).
urlpatterns = [
    path('', views.financeiro_home, name='financeiro'),
    path('aluguel/', views.financeiro, name='financeiro_aluguel'),
    path('faturamento/', faturamento.faturamento, name='financeiro_faturamento'),
    path('faturamento/<int:evento_id>/lancar/', faturamento.lancar_faturamento, name='lancar_faturamento'),
    path('prestacao-contas/', views.financeiro_prestacao_contas, name='financeiro_prestacao_contas'),
    path('prestacao-contas/rateio.pdf', views.exportar_rateio_prestacao_contas_pdf, name='exportar_rateio_prestacao_contas_pdf'),
    path('prestacao-contas/morador/<int:morador_id>/', views.financeiro_prestacao_contas_morador, name='financeiro_prestacao_contas_morador'),
    path('prestacao-contas/morador/<int:morador_id>/pdf/', views.exportar_extrato_morador_pdf, name='exportar_extrato_morador_pdf'),
    path('prestacao-contas/morador/<int:morador_id>/boleto/', views.exportar_boleto_aluguel_morador_pdf, name='exportar_boleto_aluguel_morador_pdf'),
    path('registros/', views.financeiro_registros_mensais, name='financeiro_registros_mensais'),
    path('fluxo-caixa/', views.financeiro_fluxo_caixa, name='financeiro_fluxo_caixa'),
    path('registros/salvar/', views.salvar_registro_financeiro, name='salvar_registro_financeiro'),
    path('exportar/', views.exportar_financeiro_csv, name='exportar_financeiro_csv'),
    path('notas/<int:nota_id>/pagar/', views.pagar_nota, name='pagar_nota'),
    path('parcelas/<int:parcela_id>/pagar/', views.pagar_parcela, name='pagar_parcela'),
    path('moradores/<int:morador_id>/comprovante/', views.anexar_comprovante_pagamento, name='anexar_comprovante_pagamento'),
    path('moradores/<int:morador_id>/confirmar-pagamento/', views.confirmar_pagamento_aluguel_morador, name='confirmar_pagamento_aluguel_morador'),
    path('comprovantes/<int:comprovante_id>/ver/', views.ver_comprovante_pagamento, name='ver_comprovante_pagamento'),
    path('parcelas/<int:parcela_id>/editar/', views.editar_parcela, name='editar_parcela'),
    path('parcelas/<int:parcela_id>/rateio/', views.editar_rateio_parcela, name='editar_rateio_parcela'),
]
