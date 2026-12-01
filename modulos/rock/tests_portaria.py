"""Portaria: entrada pelo QR Code do ingresso, sem deixar o mesmo ingresso entrar duas vezes."""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import IngressoRock, Morador, RockEvento

CODIGO = 'a1b2c3d4e5f60718293a4b5c6d7e8f90'


class PortariaTests(TestCase):
    def setUp(self):
        self.rock = RockEvento.objects.create(nome='Rock Junino', tipo='nosso', data=date(2026, 12, 20))
        self.outro = RockEvento.objects.create(nome='Rock de Verão', tipo='nosso', data=date(2027, 1, 20))
        self.ana = IngressoRock.objects.create(rock_evento=self.rock, nome='Ana', status_pagamento='pago', codigo=CODIGO, valor_unitario=Decimal('30'))
        self.bia = IngressoRock.objects.create(rock_evento=self.rock, nome='Bia', status_pagamento='pendente', codigo='f' * 32)
        self.lista = IngressoRock.objects.create(rock_evento=self.rock, nome='Grupo da lista', quantidade_ingressos=3, status_pagamento='pago')
        self.do_outro = IngressoRock.objects.create(rock_evento=self.outro, nome='Caio', status_pagamento='pago', codigo='e' * 32)
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        self.url = reverse('portaria_rock_registrar', args=[self.rock.pk])

    def registrar(self, **dados):
        return self.client.post(self.url, dados).json()

    def test_qr_code_libera_uma_vez(self):
        primeira = self.registrar(codigo=CODIGO)
        self.assertEqual((primeira['resultado'], primeira['nome']), ('ok', 'Ana'))
        self.assertEqual(primeira['total_entraram'], 1)
        self.assertEqual(primeira['total_pagos'], 4)
        segunda = self.registrar(codigo=CODIGO)
        self.assertEqual(segunda['resultado'], 'ja_entrou')
        self.assertIn('Já entrou', segunda['mensagem'])

    def test_link_do_ingresso_e_codigo_curto_tambem_valem(self):
        self.assertEqual(self.registrar(codigo=f'https://site/ingressos/x/ingresso/{CODIGO}/')['resultado'], 'ok')
        self.ana.presente_em = None
        self.ana.save()
        self.assertEqual(self.registrar(codigo=CODIGO[:8].upper())['resultado'], 'ok')

    def test_recusas(self):
        self.assertEqual(self.registrar(codigo='f' * 32)['resultado'], 'nao_pago')
        self.assertEqual(self.registrar(codigo='e' * 32)['resultado'], 'outro_evento')
        self.assertEqual(self.registrar(codigo='0' * 32)['resultado'], 'nao_encontrado')
        self.assertEqual(self.registrar(codigo='xyz')['resultado'], 'nao_encontrado')

    def test_entrada_pela_lista_sem_qr(self):
        resposta = self.registrar(ingresso=self.lista.pk)
        self.assertEqual((resposta['resultado'], resposta['quantidade']), ('ok', 3))
        self.assertEqual(resposta['total_entraram'], 3)

    def test_pagina_e_permissoes(self):
        pagina = self.client.get(reverse('portaria_rock', args=[self.rock.pk]))
        self.assertContains(pagina, 'Entraram')
        self.assertContains(pagina, 'Abrir câmera')
        # Quem só vê o rock não registra entradas.
        so_ve = User.objects.create_user('ve', password='x')
        Morador.objects.create(nome='Vê', user=so_ve, acesso_rock_visualizar=True)
        self.client.force_login(so_ve)
        self.assertNotContains(self.client.get(reverse('portaria_rock', args=[self.rock.pk])), 'Abrir câmera')
        self.assertEqual(self.client.post(self.url, {'codigo': CODIGO}).status_code, 403)
        self.ana.refresh_from_db()
        self.assertIsNone(self.ana.presente_em)
