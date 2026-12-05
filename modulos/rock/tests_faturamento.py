"""Faturamento por operação: nosso rock integral, festas de terceiros com comissão, aluguéis."""
import io
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from core.models import IngressoRock, LoteIngressoRock, Morador, Organizacao, RockEvento
from core.services.faturamento import faturamento_da_operacao, montar_faturamento


def ingressos(evento, quantidade, preco):
    IngressoRock.objects.create(rock_evento=evento, nome='X', quantidade_ingressos=quantidade, valor_unitario=Decimal(preco), status_pagamento='pago')


class RegraDeFaturamentoTests(TestCase):
    def test_cada_tipo(self):
        mil = Decimal('1000.00')
        nosso = RockEvento(tipo='nosso', valor_arrecadado=Decimal('300'))
        casa = RockEvento(tipo='aluguel', valor_arrecadado=Decimal('800'), comissao_percentual=Decimal('1'))
        plataforma = RockEvento(tipo='plataforma', valor_arrecadado=Decimal('999'), comissao_percentual=Decimal('2.5'))
        equipamento = RockEvento(tipo='equipamento', valor_arrecadado=Decimal('250'))
        self.assertEqual(faturamento_da_operacao(nosso, mil)['faturamento'], Decimal('1300.00'))
        f = faturamento_da_operacao(casa, mil)
        self.assertEqual((f['aluguel'], f['comissao'], f['faturamento'], f['repasse']), (Decimal('800'), Decimal('10.00'), Decimal('810.00'), Decimal('990.00')))
        # Só a plataforma: o "valor arrecadado" não conta, só a comissão.
        f = faturamento_da_operacao(plataforma, mil)
        self.assertEqual((f['faturamento'], f['repasse'], f['regra']), (Decimal('25.00'), Decimal('975.00'), '2,5% por ingresso'))
        self.assertEqual(faturamento_da_operacao(equipamento, Decimal('0'))['faturamento'], Decimal('250'))
        self.assertEqual(faturamento_da_operacao(casa, mil)['regra'], 'Aluguel + 1% por ingresso')

    def test_comissao_padrao_e_1_por_cento(self):
        self.assertEqual(RockEvento(tipo='plataforma').comissao_percentual, Decimal('1.00'))


class PaginaDeFaturamentoTests(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        ano = date.today().year
        self.nosso = RockEvento.objects.create(nome='Rock da Casa', tipo='nosso', data=date(ano, 3, 10), valor_arrecadado=Decimal('200'))
        ingressos(self.nosso, 10, '50')  # 500
        self.casa = RockEvento.objects.create(nome='Formatura Agro', tipo='aluguel', data=date(ano, 3, 20), valor_arrecadado=Decimal('1500'),
                                              organizador='Comissão Agro', comissao_percentual=Decimal('1'))
        ingressos(self.casa, 100, '40')  # 4000 -> 40 de comissão
        self.plataforma = RockEvento.objects.create(nome='Festa do DCE', tipo='plataforma', data=date(ano, 5, 2), organizador='DCE')
        ingressos(self.plataforma, 200, '30')  # 6000 -> 60
        self.som = RockEvento.objects.create(nome='Som para aniversário', tipo='equipamento', data=date(ano, 5, 9), valor_arrecadado=Decimal('350'))
        self.ano = ano

    def test_totais(self):
        dados = montar_faturamento(ano=self.ano)
        t = dados['totais']
        self.assertEqual(t['faturamento'], Decimal('700') + Decimal('1540') + Decimal('60') + Decimal('350'))
        self.assertEqual((t['comissao'], t['aluguel'], t['repasse']), (Decimal('100.00'), Decimal('1850'), Decimal('9900.00')))
        por_tipo = {p['codigo']: p['faturamento'] for p in dados['por_tipo']}
        self.assertEqual(por_tipo, {'nosso': Decimal('700'), 'aluguel': Decimal('1540.00'), 'plataforma': Decimal('60.00'), 'equipamento': Decimal('350'), 'contratada': Decimal('0')})
        maio = next(m for m in dados['por_mes'] if m['mes'] == 5)
        self.assertEqual(maio['total'], Decimal('410.00'))
        self.assertEqual(len(dados['por_mes']), 12)
        self.assertEqual(montar_faturamento(ano=self.ano, mes=3)['totais']['operacoes'], 2)

    def test_tela_planilha_e_painel(self):
        so_ve = User.objects.create_user('ve', password='x')
        Morador.objects.create(nome='Vê', user=so_ve, acesso_financeiro_visualizar=True, acesso_rock_visualizar=True)
        self.client.force_login(so_ve)
        url = reverse('financeiro_faturamento')
        pagina = self.client.get(url, {'ano': self.ano})
        self.assertContains(pagina, 'R$&nbsp;2.650,00')
        self.assertContains(pagina, 'Comissão Agro')
        self.assertContains(pagina, 'Aluguel + 1% por ingresso')
        planilha = self.client.get(url, {'ano': self.ano, 'formato': 'xlsx'})
        livro = load_workbook(io.BytesIO(planilha.content))
        self.assertEqual(livro.sheetnames, ['Resumo', 'Operações', 'Por mês'])
        operacoes = list(livro['Operações'].iter_rows(min_row=3, values_only=True))
        cabecalho = [c.value for c in livro['Operações'][2]]
        dce = next(r for r in operacoes if r[1] == 'Festa do DCE')
        self.assertEqual(dce[cabecalho.index('Faturamento')], 60)
        # O painel de resultados usa a mesma regra (a festa de terceiros não vira receita nossa).
        painel = self.client.get(reverse('painel_rock'), {'ano': self.ano})
        self.assertContains(painel, 'R$&nbsp;2.650,00')

    def test_equipamento_nao_tem_botoes_de_ingresso(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        # Na página do rock, o painel da operação escolhida só tem lista/lotes/vendas se ela vende ingresso.
        som = self.client.get(reverse('rock') + f'?rock={self.som.pk}').content.decode()
        self.assertNotIn(reverse('salvar_lote_rock', args=[self.som.pk]), som)
        self.assertNotIn(reverse('vendas_rock', args=[self.som.pk]), som)
        self.assertIn('não vende ingresso', som)
        casa = self.client.get(reverse('rock') + f'?rock={self.casa.pk}').content.decode()
        self.assertIn(reverse('salvar_lote_rock', args=[self.casa.pk]), casa)
        self.assertIn(reverse('vendas_rock', args=[self.casa.pk]), casa)


class LojaComTerceirosTests(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        futuro = date.today() + timedelta(days=15)
        self.festa = RockEvento.objects.create(nome='Festa do DCE', tipo='plataforma', data=futuro, organizador='DCE UFV')
        LoteIngressoRock.objects.create(rock_evento=self.festa, nome='Pista', quantidade_total=100, preco=Decimal('25'))
        RockEvento.objects.create(nome='Aluguel sem lote', tipo='aluguel', data=futuro)
        RockEvento.objects.create(nome='Som e luz', tipo='equipamento', data=futuro)
        Organizacao.objects.filter(pk=self.org.pk).update(whatsapp='(31) 99999-0000', instagram='@portao', endereco_publico='Centro')

    def test_festa_de_terceiros_a_venda_com_organizador(self):
        dados = self.client.get(reverse('loja_vitrine_json', kwargs={'org': self.org.slug})).json()
        self.assertEqual([e['nome'] for e in dados['eventos']], ['Festa do DCE'])
        self.assertEqual((dados['eventos'][0]['organizador'], dados['eventos'][0]['da_casa']), ('DCE UFV', False))
        self.assertEqual(dados['loja']['contato']['whatsapp'], '31999990000')
        self.assertEqual(dados['loja']['contato']['instagram'], 'portao')
        pagina = self.client.get(reverse('loja_evento', kwargs={'org': self.org.slug, 'evento_id': self.festa.pk}))
        self.assertContains(pagina, 'Organização: DCE UFV')


class LancarValoresTests(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        passado = date.today() - timedelta(days=10)
        self.casa = RockEvento.objects.create(nome='CAFIS', tipo='aluguel', data=passado)
        self.feito = RockEvento.objects.create(nome='CCP', tipo='aluguel', data=passado, valor_arrecadado=Decimal('900'))
        self.futuro = RockEvento.objects.create(nome='Rock que vem', tipo='nosso', data=date.today() + timedelta(days=10))
        self.url = reverse('lancar_faturamento', args=[self.casa.pk])

    def test_aviso_de_operacoes_sem_valor(self):
        dados = montar_faturamento()
        self.assertEqual([l['nome'] for l in dados['totais']['sem_valor']], ['CAFIS'])
        self.assertEqual(dados['totais']['a_realizar'], 1)
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        pagina = self.client.get(reverse('financeiro_faturamento'), {'ano': ''})
        self.assertContains(pagina, '1 operação já aconteceu sem valor lançado')
        self.assertContains(pagina, 'A realizar')
        self.assertContains(pagina, self.url)

    def test_quem_so_ve_nao_lanca(self):
        so_ve = User.objects.create_user('ve', password='x')
        # Quem edita o Rock mas só vê o Financeiro também não lança: a página é do Financeiro.
        Morador.objects.create(nome='Vê', user=so_ve, acesso_financeiro_visualizar=True, acesso_rock_editar=True)
        self.client.force_login(so_ve)
        pagina = self.client.get(reverse('financeiro_faturamento'), {'ano': ''})
        self.assertContains(pagina, 'sem valor lançado')
        self.assertNotContains(pagina, self.url)
        self.assertEqual(self.client.post(self.url, {'tipo': 'aluguel', 'comissao_percentual': '1', 'valor_arrecadado': '500'}).status_code, 403)

    def test_lancar_salva_e_volta_para_o_filtro(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        voltar = reverse('financeiro_faturamento') + '?ano=&tipo=aluguel'
        resposta = self.client.post(self.url, {
            'tipo': 'aluguel', 'organizador': 'Comissão CAFIS', 'organizador_contato': '31 9999-0000',
            'comissao_percentual': '2', 'valor_arrecadado': '750.50', 'voltar': voltar,
        })
        self.assertRedirects(resposta, voltar + f'#op-{self.casa.pk}', fetch_redirect_response=False)
        self.casa.refresh_from_db()
        self.assertEqual((self.casa.valor_arrecadado, self.casa.comissao_percentual, self.casa.organizador), (Decimal('750.50'), Decimal('2'), 'Comissão CAFIS'))
        self.assertEqual(montar_faturamento()['totais']['sem_valor'], [])

    def test_valor_invalido_e_voltar_externo(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        resposta = self.client.post(self.url, {'tipo': 'aluguel', 'comissao_percentual': '150', 'valor_arrecadado': '10', 'voltar': 'https://mal.example/'})
        self.assertRedirects(resposta, reverse('financeiro_faturamento') + f'#op-{self.casa.pk}', fetch_redirect_response=False)
        self.casa.refresh_from_db()
        self.assertEqual(self.casa.valor_arrecadado, Decimal('0'))
        self.assertEqual(self.client.get(self.url).status_code, 405)


class FaturamentoNoFinanceiroTests(TestCase):
    def setUp(self):
        self.url = reverse('financeiro_faturamento')

    def test_card_do_financeiro_abre_o_faturamento_e_menu_marca_financeiro(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        financeiro = self.client.get(reverse('financeiro')).content.decode()
        self.assertIn(f'href="{self.url}"', financeiro)
        self.assertNotIn('Em breve', financeiro.split('Faturamento', 1)[1].split('</article>', 1)[0])
        pagina = self.client.get(self.url).content.decode()
        self.assertIn(f'href="{reverse("financeiro")}" aria-current="page">Financeiro</a>', pagina)
        # Não tem mais item próprio no menu do topo nem atalho na inicial.
        self.assertNotIn('rpf-menu__link" href="' + self.url, pagina)
        self.assertNotContains(self.client.get(reverse('home')), self.url)

    def test_endereco_antigo_leva_para_o_financeiro(self):
        resposta = self.client.get('/rock/faturamento/?ano=2026&tipo=aluguel')
        self.assertEqual(resposta.status_code, 301)
        self.assertEqual(resposta['Location'], self.url + '?ano=2026&tipo=aluguel')

    def test_permissao_e_do_financeiro(self):
        so_rock = User.objects.create_user('rock', password='x')
        Morador.objects.create(nome='Rock', user=so_rock, acesso_rock_editar=True)
        self.client.force_login(so_rock)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertNotContains(self.client.get(reverse('rock')), self.url)

        so_fin = User.objects.create_user('fin', password='x')
        Morador.objects.create(nome='Fin', user=so_fin, acesso_financeiro_editar=True)
        self.client.force_login(so_fin)
        pagina = self.client.get(self.url, {'ano': ''})
        self.assertEqual(pagina.status_code, 200)
        self.assertNotContains(pagina, reverse('painel_rock'))
