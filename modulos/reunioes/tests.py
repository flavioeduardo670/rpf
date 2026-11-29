"""O módulo Reuniões saiu do core: mesmas rotas e telas, agora no app próprio."""
from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import resolve, reverse

from core.models import Reuniao


class ModuloReunioesTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        self.reuniao = Reuniao.objects.create(tipo='geral', data=date(2026, 12, 1), horario_marcado=time(19, 0), local='Sala')

    def test_rotas_continuam_com_os_mesmos_enderecos(self):
        self.assertEqual(reverse('reunioes'), '/reunioes/')
        self.assertEqual(reverse('editar_ata_reuniao', args=[1]), '/reunioes/1/ata/')
        self.assertEqual(resolve('/reunioes/').func.__module__, 'modulos.reunioes.views')

    def test_telas_abrem_com_os_templates_do_modulo(self):
        lista = self.client.get(reverse('reunioes'))
        self.assertTemplateUsed(lista, 'reunioes/reunioes.html')
        ata = self.client.get(reverse('adicionar_ata_reuniao', args=[self.reuniao.id]), follow=True)
        self.assertEqual(ata.status_code, 200)
