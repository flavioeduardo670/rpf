"""O módulo Calendário saiu do core: mesmo endereço e tela, agora no app próprio."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import resolve, reverse

from core.models import EventoCalendario


class ModuloCalendarioTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))

    def test_rota_continua_no_mesmo_endereco(self):
        self.assertEqual(reverse('calendario'), '/calendario/')
        self.assertEqual(resolve('/calendario/').func.__module__, 'modulos.calendario.views')

    def test_tela_abre_e_anota_evento(self):
        self.assertTemplateUsed(self.client.get(reverse('calendario')), 'calendario/calendario.html')
        resposta = self.client.post(reverse('calendario'), {
            'acao': 'criar_manual', 'titulo': 'Faxina', 'data': '2026-12-05', 'dia_todo': 'on', 'cor': '#000000',
        })
        self.assertEqual(resposta.status_code, 302)
        self.assertTrue(EventoCalendario.objects.filter(titulo='Faxina').exists())
