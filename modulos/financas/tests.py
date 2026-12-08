"""Financeiro da indústria: rateio, parcelas, baixa, DRE, orçado × realizado, telas e permissões."""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import Morador, Organizacao, Vinculo
from core.organizacao_atual import na_organizacao

from . import servicos
from .models import CentroCusto, ContaBancaria, ContaContabil, Orcamento, Titulo


class FinancasBase(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='industria', modulos=[], tema='industria')
        self.org.refresh_from_db()
        with na_organizacao(self.org):
            self.fabrica = CentroCusto.objects.create(codigo='2', nome='Fábrica', tipo='produtivo')
            self.linha = CentroCusto.objects.create(codigo='2.1', nome='Linha 200 ml', tipo='produtivo', pai=self.fabrica)
            self.adm = CentroCusto.objects.create(codigo='4', nome='Administração', tipo='administrativo')
            self.receita = ContaContabil.objects.create(codigo='1.1', nome='Venda de sucos', grupo='receita')
            self.impostos = ContaContabil.objects.create(codigo='2.1', nome='Impostos', grupo='deducoes')
            self.mp = ContaContabil.objects.create(codigo='3.1', nome='Polpas', grupo='materia_prima')
            self.energia = ContaContabil.objects.create(codigo='4.1', nome='Energia', grupo='custo_producao')
            self.banco = ContaBancaria.objects.create(nome='Banco', saldo_inicial=Decimal('1000'), data_saldo_inicial=date(2026, 1, 1))

    def _pessoa(self, nome, ver=True, editar=False):
        user = User.objects.create_user(nome, password='x')
        Vinculo.objects.filter(usuario=user).delete()
        Vinculo.objects.create(usuario=user, organizacao=self.org)
        Morador.objects.create(nome=nome, user=user, acesso_financas_visualizar=ver, acesso_financas_editar=editar)
        return user


class ServicosTests(FinancasBase):
    def test_dividir_nao_perde_centavo(self):
        partes = servicos.dividir(Decimal('100'), [1, 1, 1])
        self.assertEqual(sum(partes), Decimal('100'))
        self.assertEqual(partes, [Decimal('33.33'), Decimal('33.33'), Decimal('33.34')])
        with self.assertRaises(servicos.LancamentoInvalido):
            servicos.dividir(Decimal('10'), [])

    def test_parcelas_pela_condicao(self):
        base = date(2026, 3, 1)
        p = servicos.parcelas(Decimal('900'), '30/60/90', base)
        self.assertEqual([v for _d, v, _n in p], [Decimal('300.00')] * 3)
        self.assertEqual(p[2][0], date(2026, 5, 30))
        self.assertEqual(p[0][2], '1/3')
        self.assertEqual(servicos.parcelas(Decimal('50'), 'à vista', base), [(base, Decimal('50.00'), '')])

    def test_lancar_exige_rateio_que_bate(self):
        with na_organizacao(self.org):
            with self.assertRaises(servicos.LancamentoInvalido):
                servicos.lancar('pagar', 'x', date(2026, 3, 1), 100, [(self.linha, self.mp, 90)])
            with self.assertRaises(servicos.LancamentoInvalido):
                servicos.lancar('pagar', 'x', date(2026, 3, 1), 100, [])
            t = servicos.lancar('pagar', 'Polpa', date(2026, 3, 10), 100, [(self.linha, self.mp, 60), (self.adm, self.energia, 40)])
        self.assertEqual(t.rateios.count(), 2)
        self.assertEqual(t.competencia, date(2026, 3, 1))

    def test_baixa_parcial_e_total(self):
        with na_organizacao(self.org):
            t = servicos.lancar('pagar', 'Polpa', date(2099, 3, 10), 100, [(self.linha, self.mp, 100)])
            servicos.baixar(t, self.banco, '40', date(2026, 3, 10))
            t.refresh_from_db()
            self.assertEqual((t.status, t.saldo, t.situacao), ('aberto', Decimal('60.00'), 'parcial'))
            with self.assertRaises(servicos.LancamentoInvalido):
                servicos.baixar(t, self.banco, '61', date(2026, 3, 10))
            servicos.baixar(t, self.banco, '60', date(2026, 3, 11))
            t.refresh_from_db()
            self.assertEqual(t.status, 'pago')
            self.assertEqual(self.banco.saldo(), Decimal('900.00'))
            with self.assertRaises(servicos.LancamentoInvalido):
                servicos.baixar(t, self.banco, '1')

    def test_dre_e_orcado_realizado_somam_filhos_no_pai(self):
        mes = date(2026, 3, 1)
        with na_organizacao(self.org):
            servicos.lancar('receber', 'Vendas', date(2026, 3, 20), 1000, [(self.adm, self.receita, 1000)])
            servicos.lancar('pagar', 'Impostos', date(2026, 3, 20), 100, [(self.adm, self.impostos, 100)])
            servicos.lancar('pagar', 'Polpa', date(2026, 3, 15), 500, [(self.linha, self.mp, 500)])
            servicos.lancar('pagar', 'Energia', date(2026, 3, 15), 50, [(self.fabrica, self.energia, 50)])
            Orcamento.objects.create(centro=self.linha, conta=self.mp, mes=mes, valor=400)
            Orcamento.objects.create(centro=self.fabrica, conta=self.energia, mes=mes, valor=100)
            Orcamento.objects.create(centro=self.adm, conta=self.receita, mes=mes, valor=5000)
            dre = {l['chave']: l['total'] for l in servicos.dre([mes])['linhas']}
            linhas = {l['centro'].codigo: l for l in servicos.orcado_realizado(mes, mes)}
        self.assertEqual(dre['receita_liquida'], Decimal('900'))
        self.assertEqual(dre['resultado'], Decimal('350'))
        self.assertEqual((linhas['2.1']['real'], linhas['2.1']['situacao']), (Decimal('500'), 'estourado'))
        self.assertEqual((linhas['2']['real'], linhas['2']['orcado']), (Decimal('550'), Decimal('500')))
        self.assertEqual(linhas['4']['situacao'], 'sem_orcamento')  # receita não entra no orçamento de gasto

    def test_alcada_do_centro(self):
        resp = self._pessoa('resp')
        with na_organizacao(self.org):
            CentroCusto.objects.filter(pk=self.linha.pk).update(responsavel=resp, limite_aprovacao=Decimal('2000'))
            self.linha.refresh_from_db()
        self.assertTrue(self.linha.pode_aprovar(resp, Decimal('2000')))
        self.assertFalse(self.linha.pode_aprovar(resp, Decimal('2000.01')))
        self.assertFalse(self.adm.pode_aprovar(resp, Decimal('1')))


class TelasTests(FinancasBase):
    PAGINAS = ['financas', 'financas_titulos', 'financas_titulo_novo', 'financas_centros', 'financas_dre', 'financas_fluxo', 'financas_cadastros']

    def test_paginas_abrem_com_menu_lateral(self):
        self.client.force_login(self._pessoa('ana', editar=True))
        for nome in self.PAGINAS:
            resposta = self.client.get(reverse(nome))
            self.assertEqual(resposta.status_code, 200, nome)
        self.assertContains(resposta, 'class="lat"')
        self.assertContains(self.client.get(reverse('financas_centro', args=[self.linha.pk])), 'Linha 200 ml')

    def test_lancar_pela_tela_com_rateio(self):
        self.client.force_login(self._pessoa('ana', editar=True))
        dados = {'tipo': 'pagar', 'descricao': 'Manutenção', 'valor': '1000', 'vencimento': '2026-03-10', 'parcelas': '2',
                 'r-TOTAL_FORMS': '2', 'r-INITIAL_FORMS': '0', 'r-MIN_NUM_FORMS': '0', 'r-MAX_NUM_FORMS': '1000',
                 'r-0-centro': self.linha.pk, 'r-0-conta': self.energia.pk, 'r-0-percentual': '70',
                 'r-1-centro': self.adm.pk, 'r-1-conta': self.energia.pk, 'r-1-percentual': '20'}
        self.client.post(reverse('financas_titulo_novo'), dados)
        self.assertFalse(Titulo.todas_as_organizacoes.exists())  # soma 90%
        dados['r-1-percentual'] = '30'
        self.client.post(reverse('financas_titulo_novo'), dados)
        titulos = Titulo.todas_as_organizacoes.order_by('vencimento')
        self.assertEqual([t.valor for t in titulos], [Decimal('500.00')] * 2)
        self.assertEqual(sorted(r.valor for r in titulos[0].rateios.all()), [Decimal('150.00'), Decimal('350.00')])

    def test_so_ver_nao_lanca_e_modulo_desligado(self):
        self.client.force_login(self._pessoa('leitor'))
        self.assertEqual(self.client.get(reverse('financas')).status_code, 200)
        self.assertEqual(self.client.get(reverse('financas_titulo_novo')).status_code, 403)
        self.client.force_login(self._pessoa('sem', ver=False))
        self.assertEqual(self.client.get(reverse('financas')).status_code, 403)
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='moradia', modulos=[])
        self.assertEqual(self.client.get(reverse('financas')).status_code, 404)
