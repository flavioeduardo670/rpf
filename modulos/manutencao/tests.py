"""O módulo Ordens de serviço saiu do core: mesmos endereços e telas, agora no app próprio."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import resolve, reverse


class ModuloManutencaoTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))

    def test_rotas_continuam_nos_mesmos_enderecos(self):
        self.assertEqual(reverse('manutencao'), '/os/')
        self.assertEqual(reverse('lista_os'), '/os/lista/')
        self.assertEqual(reverse('editar_os', args=[3]), '/os/editar/3/')
        self.assertEqual(resolve('/os/lista/').func.__module__, 'modulos.manutencao.views')

    def test_telas_abrem_com_os_templates_do_modulo(self):
        self.assertTemplateUsed(self.client.get(reverse('manutencao')), 'manutencao/manutencao.html')
        self.assertTemplateUsed(self.client.get(reverse('lista_os')), 'manutencao/lista_os.html')

    def test_configurar_formularios_continua_listando_os_da_manutencao(self):
        resposta = self.client.get(reverse('configurar_formularios'))
        self.assertContains(resposta, 'Manutencao - Ordem de Servico')
