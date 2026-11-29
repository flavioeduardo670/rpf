"""Compras saiu do core: mesmos endereços e telas, agora no app próprio."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import resolve, reverse


class ModuloComprasTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))

    def test_rotas_continuam_nos_mesmos_enderecos(self):
        self.assertEqual(reverse('compras'), '/compras/')
        self.assertEqual(reverse('compras_qrcode'), '/compras/qrcode/')
        self.assertEqual(reverse('compras_nfce_receber'), '/compras/qrcode/receber/')
        self.assertEqual(resolve('/compras/').func.__module__, 'modulos.compras.views')
        self.assertEqual(resolve('/compras/qrcode/').func.__module__, 'modulos.compras.nfce')

    def test_app_instalavel_continua_no_nucleo(self):
        self.assertEqual(resolve('/manifest.webmanifest').func.__module__, 'core.views.pwa')
        self.assertEqual(self.client.get('/manifest.webmanifest').status_code, 200)

    def test_telas_abrem_com_os_templates_do_modulo(self):
        self.assertTemplateUsed(self.client.get(reverse('compras')), 'compras/compras.html')
        self.assertTemplateUsed(self.client.get(reverse('compras_qrcode')), 'compras/compras_qrcode.html')
        self.assertEqual(self.client.get(reverse('exportar_compras_csv')).status_code, 200)
