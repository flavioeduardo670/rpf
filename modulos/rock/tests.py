"""O módulo de eventos (rock) saiu do core: mesmos endereços e telas, agora no app próprio."""
from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import resolve, reverse

from core.models import RockEvento


class ModuloRockTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        self.evento = RockEvento.objects.create(nome='Junino', tipo='nosso', data=date(2026, 12, 20))

    def test_rotas_continuam_nos_mesmos_enderecos(self):
        self.assertEqual(reverse('rock'), '/rock/')
        self.assertEqual(reverse('comprar_rocks'), '/rock/comprar/')
        self.assertEqual(reverse('lotes_rock', args=[self.evento.id]), f'/rock/{self.evento.id}/lotes/')
        self.assertEqual(resolve('/rock/').func.__module__, 'modulos.rock.views')

    def test_webhook_do_pix_continua_no_nucleo(self):
        self.assertEqual(reverse('webhook_pix'), '/rock/pix/webhook/')
        self.assertEqual(resolve('/rock/pix/webhook/').func.__module__, 'core.views.pix')

    def test_telas_abrem_com_os_templates_do_modulo(self):
        self.assertTemplateUsed(self.client.get(reverse('rock')), 'rock/rock.html')
        self.assertTemplateUsed(self.client.get(reverse('editar_rock', args=[self.evento.id])), 'rock/editar_rock.html')
        self.assertTemplateUsed(self.client.get(reverse('lotes_rock', args=[self.evento.id])), 'rock/lotes_rock.html')
        self.assertTemplateUsed(self.client.get(reverse('ingressos_rock', args=[self.evento.id])), 'rock/ingressos_rock.html')
