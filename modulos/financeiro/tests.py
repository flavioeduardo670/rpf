"""O financeiro saiu do core: mesmos endereços e telas, agora no app próprio."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import resolve, reverse


class ModuloFinanceiroTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))

    def test_rotas_continuam_nos_mesmos_enderecos(self):
        self.assertEqual(reverse('financeiro'), '/financeiro/')
        self.assertEqual(reverse('financeiro_aluguel'), '/financeiro/aluguel/')
        self.assertEqual(reverse('confirmar_pagamento_aluguel_morador', args=[2]), '/financeiro/moradores/2/confirmar-pagamento/')
        self.assertEqual(resolve('/financeiro/aluguel/').func.__module__, 'modulos.financeiro.views')

    def test_webhook_do_pix_continua_no_nucleo(self):
        self.assertEqual(resolve('/financeiro/pix/webhook/').func.__module__, 'core.views.pix')
        self.assertEqual(resolve('/financeiro/pix/webhook/portao/').func.__module__, 'core.views.pix')

    def test_telas_abrem_com_os_templates_do_modulo(self):
        for rota, template in [
            ('financeiro', 'financeiro/financeiro_home.html'),
            ('financeiro_aluguel', 'financeiro/financeiro.html'),
            ('financeiro_prestacao_contas', 'financeiro/financeiro_prestacao_contas.html'),
            ('financeiro_registros_mensais', 'financeiro/financeiro_registros_mensais.html'),
            ('financeiro_fluxo_caixa', 'financeiro/financeiro_fluxo_caixa.html'),
        ]:
            self.assertTemplateUsed(self.client.get(reverse(rota)), template)
