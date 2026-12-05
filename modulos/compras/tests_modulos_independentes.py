"""Cada módulo funciona sozinho: some o pedaço que depende de um módulo desligado."""
from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import NotaFiscal, Organizacao, Produto, RockEvento

NOTA = {
    'descricao': 'Detergente', 'fornecedor': 'Mercado', 'categoria_compra': 'geral', 'tipo_item': 'Bem de Consumo',
    'quantidade': '2', 'qualidade': '', 'parcelado': '', 'quantidade_parcelas': '1', 'valor': '5.00',
    'data_emissao': '2026-12-01', 'data_vencimento': '2026-12-10', 'status': 'pendente', 'data_pagamento': '',
    'forma_pagamento': '', 'observacao': '',
}


class ModulosIndependentesTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))

    def ligar(self, *modulos):
        Organizacao.objects.update(modulos=['moradores', *modulos])

    def test_compras_com_tudo_ligado_mostra_estoque_e_cobranca(self):
        pagina = self.client.get(reverse('compras'))
        for campo in ('setor_estoque', 'local_estoque', 'adicionar_estoque', 'cobrar_no_aluguel', 'rock_evento'):
            self.assertContains(pagina, f'name="{campo}"', msg_prefix=campo)
        self.assertNotContains(pagina, 'class="col-modulo-off"')

    def test_compras_sem_almoxarifado_financeiro_e_rock(self):
        self.ligar('compras')
        pagina = self.client.get(reverse('compras'))
        for campo in ('setor_estoque', 'comodo_estoque', 'local_estoque', 'adicionar_estoque', 'cobrar_no_aluguel', 'rock_evento'):
            self.assertNotContains(pagina, f'name="{campo}"', msg_prefix=campo)
        self.assertContains(pagina, 'class="col-modulo-off"', count=4)  # setor, local, estoque?, cobrar? (ainda sem linhas)
        resposta = self.client.post(reverse('compras'), NOTA)
        self.assertEqual(resposta.status_code, 302)
        nota = NotaFiscal.objects.get()
        self.assertFalse(nota.adicionar_estoque)
        self.assertFalse(nota.cobrar_no_aluguel)
        self.assertFalse(Produto.objects.exists())

    def test_nota_antiga_mantem_o_que_tinha(self):
        self.ligar('compras')
        nota = NotaFiscal.objects.create(descricao='Antiga', fornecedor='X', valor=10, data_emissao=date(2026, 11, 1), data_vencimento=date(2026, 11, 10),
                                         setor='compras', adicionar_estoque=True, cobrar_no_aluguel=True)
        self.client.post(reverse('editar_nota_compra', args=[nota.pk]), {**NOTA, 'descricao': 'Antiga editada'})
        nota.refresh_from_db()
        self.assertEqual(nota.descricao, 'Antiga editada')
        self.assertTrue(nota.adicionar_estoque)
        self.assertTrue(nota.cobrar_no_aluguel)

    def test_rock_sem_almoxarifado_nao_tem_bebidas_do_estoque(self):
        self.ligar('rock')
        pagina = self.client.get(reverse('rock'))
        self.assertNotContains(pagina, 'Bebidas e itens')
        resposta = self.client.post(reverse('rock'), {'nome': 'Rock sem estoque', 'tipo': 'nosso', 'data': '2026-12-20',
                                                      'quantidade_pessoas': '0', 'valor_arrecadado': '0', 'comissao_percentual': '1',
                                                      'dias_tema': '7'})
        self.assertEqual(resposta.status_code, 302, getattr(resposta, 'context', None) and resposta.context['evento_form'].errors)
        evento = RockEvento.objects.get(nome='Rock sem estoque')
        self.assertEqual(self.client.get(reverse('editar_rock', args=[evento.pk])).status_code, 200)
        self.assertNotContains(self.client.get(reverse('editar_rock', args=[evento.pk])), 'Bebidas e itens')
        self.ligar('rock', 'almoxarifado')
        self.assertContains(self.client.get(reverse('rock')), 'Bebidas e itens')
