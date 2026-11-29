"""O almoxarifado saiu do core: mesmos endereços e telas, agora no app próprio."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import resolve, reverse


class ModuloAlmoxarifadoTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))

    def test_rotas_continuam_nos_mesmos_enderecos(self):
        self.assertEqual(reverse('almoxarifado'), '/almoxarifado/')
        self.assertEqual(reverse('consumo_historico'), '/almoxarifado/consumo/historico/')
        self.assertEqual(resolve('/almoxarifado/').func.__module__, 'modulos.almoxarifado.views')

    def test_telas_abrem_com_os_templates_do_modulo(self):
        self.assertTemplateUsed(self.client.get(reverse('almoxarifado')), 'almoxarifado/almoxarifado.html')
        self.assertTemplateUsed(self.client.get(reverse('registrar_consumo')), 'almoxarifado/registrar_consumo.html')
        self.assertTemplateUsed(self.client.get(reverse('consumo_historico')), 'almoxarifado/consumo_historico.html')
        self.assertEqual(self.client.get(reverse('exportar_estoque_csv')).status_code, 200)
