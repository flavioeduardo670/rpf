"""Página interna do rock: próximos rocks, painel com abas, lotes editáveis, planilha Excel e agenda."""
import io
from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from core.models import IngressoRock, LoteIngressoRock, Morador, RockEvento


class PaginaDoRockTests(TestCase):
    def setUp(self):
        hoje = date.today()
        self.proximo = RockEvento.objects.create(nome='Rock Junino', tipo='nosso', data=hoje + timedelta(days=5), horario_inicio=time(22, 0), horario_fim=time(4, 0))
        self.depois = RockEvento.objects.create(nome='Rock de Verão', tipo='nosso', data=hoje + timedelta(days=40))
        self.antigo = RockEvento.objects.create(nome='Rock Antigo', tipo='nosso', data=hoje - timedelta(days=30))
        self.lote = LoteIngressoRock.objects.create(rock_evento=self.proximo, nome='1º lote', quantidade_total=50, quantidade_vendida=2, preco=Decimal('30.00'))
        IngressoRock.objects.create(rock_evento=self.proximo, nome='Ana', status_pagamento='pago', valor_unitario=Decimal('30'), observacao='Lote: 1º lote')
        IngressoRock.objects.create(rock_evento=self.proximo, nome='Bia', status_pagamento='pendente', valor_unitario=Decimal('30'))
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))

    def test_proximos_e_painel_do_proximo_rock(self):
        pagina = self.client.get(reverse('rock'))
        self.assertContains(pagina, 'Próximos rocks')
        self.assertContains(pagina, 'Rock de Verão')
        self.assertContains(pagina, 'Rocks anteriores (1)')
        self.assertEqual(pagina.context['painel']['evento'], self.proximo)
        self.assertEqual(pagina.context['painel']['pessoas_pagas'], 1)
        self.assertEqual(pagina.context['painel']['arrecadado'], Decimal('30'))
        self.assertContains(pagina, reverse('loja_evento', kwargs={'org': 'portao-dos-fundos', 'evento_id': self.proximo.pk}))
        escolhido = self.client.get(reverse('rock') + f'?rock={self.antigo.pk}')
        self.assertEqual(escolhido.context['painel']['evento'], self.antigo)

    def test_lotes_criar_editar_e_limites(self):
        url = reverse('salvar_lote_rock', args=[self.proximo.pk])
        self.client.post(url, {'nome': '2º lote', 'quantidade_total': 30, 'preco': '40.00'})
        novo = LoteIngressoRock.objects.get(nome='2º lote')
        self.assertEqual((novo.rock_evento, novo.preco), (self.proximo, Decimal('40.00')))
        self.client.post(url, {'lote': self.lote.pk, 'nome': '1º lote', 'quantidade_total': 60, 'preco': '35.00'})
        self.lote.refresh_from_db()
        self.assertEqual((self.lote.quantidade_total, self.lote.preco), (60, Decimal('35.00')))
        # Menos que o já vendido não pode; lote com venda não é excluído.
        self.client.post(url, {'lote': self.lote.pk, 'nome': '1º lote', 'quantidade_total': 1, 'preco': '35.00'})
        self.client.post(url, {'excluir': self.lote.pk})
        self.lote.refresh_from_db()
        self.assertEqual(self.lote.quantidade_total, 60)
        self.client.post(url, {'excluir': novo.pk})
        self.assertFalse(LoteIngressoRock.objects.filter(pk=novo.pk).exists())

    def test_quem_so_ve_nao_mexe_nos_lotes(self):
        so_ve = User.objects.create_user('ve', password='x')
        Morador.objects.create(nome='Vê', user=so_ve, acesso_rock_visualizar=True)
        self.client.force_login(so_ve)
        self.assertEqual(self.client.get(reverse('rock')).status_code, 200)
        resposta = self.client.post(reverse('salvar_lote_rock', args=[self.proximo.pk]), {'nome': 'X', 'quantidade_total': 1, 'preco': '1'})
        self.assertEqual(resposta.status_code, 403)
        self.assertFalse(LoteIngressoRock.objects.filter(nome='X').exists())

    def test_planilha_excel_com_abas(self):
        resposta = self.client.get(reverse('exportar_planilha_rock', args=[self.proximo.pk]))
        self.assertEqual(resposta['Content-Type'], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        livro = load_workbook(io.BytesIO(resposta.content))
        self.assertEqual(livro.sheetnames, ['Resumo', 'Lista', 'Lotes', 'Gastos'])
        lista = [linha for linha in livro['Lista'].iter_rows(values_only=True)]
        self.assertEqual(lista[0][0], 'Nome')
        self.assertEqual([l[0] for l in lista[1:]], ['Ana', 'Bia'])
        self.assertEqual(lista[1][3], '1º lote')
        lotes = list(livro['Lotes'].iter_rows(values_only=True))
        self.assertEqual(lotes[1][:5], ('1º lote', 50, 2, 48, 30.0))
        modelo = load_workbook(io.BytesIO(self.client.get(reverse('exportar_planilha_rock', args=[self.proximo.pk]) + '?modelo=1').content))
        self.assertEqual(modelo['Lista'].max_row, 1)  # só o cabeçalho

    def test_agenda_ics(self):
        resposta = self.client.get(reverse('agenda_rock', args=[self.proximo.pk]))
        self.assertTrue(resposta['Content-Type'].startswith('text/calendar'))
        texto = resposta.content.decode()
        self.assertIn('SUMMARY:Rock Junino', texto)
        # 22h em São Paulo = 01h UTC do dia seguinte; termina às 4h (vira o dia).
        dia_seguinte = self.proximo.data + timedelta(days=1)
        self.assertIn(f'DTSTART:{dia_seguinte:%Y%m%d}T010000Z', texto)
        self.assertIn(f'DTEND:{dia_seguinte:%Y%m%d}T070000Z', texto)
        sem_hora = self.client.get(reverse('agenda_rock', args=[self.depois.pk])).content.decode()
        self.assertIn(f'DTSTART;VALUE=DATE:{self.depois.data:%Y%m%d}', sem_hora)
