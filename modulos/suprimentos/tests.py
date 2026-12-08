"""Compras da indústria: alçada, mapa de cotação, pedido, recebimento ligado ao financeiro e permissões."""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import Morador, Organizacao, Vinculo
from core.organizacao_atual import na_organizacao
from modulos.financas.models import CentroCusto, ContaContabil, Parceiro, Titulo
from modulos.producao.models import MateriaPrima

from . import servicos
from .models import ItemRequisicao, Pedido, Requisicao


class ComprasBase(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='industria', modulos=[])
        self.org.refresh_from_db()
        self.operador = self._pessoa('operador')
        self.comprador = self._pessoa('comprador', editar=True)
        with na_organizacao(self.org):
            self.centro = CentroCusto.objects.create(codigo='2.1', nome='Linha 200 ml', tipo='produtivo',
                                                     responsavel=self.operador, limite_aprovacao=Decimal('500'))
            self.conta = ContaContabil.objects.create(codigo='3.2', nome='Açúcar e insumos', grupo='materia_prima')
            self.acucar = MateriaPrima.objects.create(codigo='acucar', nome='Açúcar', unidade='kg', custo_unitario=Decimal('4'))
            self.fornecedores = [Parceiro.objects.create(nome=f'Fornecedor {n}') for n in 'ABC']

    def _pessoa(self, nome, ver=True, editar=False):
        user = User.objects.create_user(nome, password='x')
        Vinculo.objects.filter(usuario=user).delete()
        Vinculo.objects.create(usuario=user, organizacao=self.org)
        Morador.objects.create(nome=nome, user=user, acesso_suprimentos_visualizar=ver, acesso_suprimentos_editar=editar)
        return user

    def _requisicao(self, quantidade='100', preco='4'):
        with na_organizacao(self.org):
            req = Requisicao.objects.create(solicitante=self.operador, centro=self.centro, conta=self.conta, justificativa='Lote de sábado')
            ItemRequisicao.objects.create(requisicao=req, materia_prima=self.acucar, descricao='Açúcar cristal',
                                          quantidade=Decimal(quantidade), unidade='kg', preco_estimado=Decimal(preco))
        return req


class FluxoTests(ComprasBase):
    def test_numeracao_sequencial(self):
        a, b = self._requisicao(), self._requisicao()
        self.assertTrue(a.numero.startswith('RC-'))
        self.assertEqual(int(b.numero[-4:]), int(a.numero[-4:]) + 1)

    def test_alcada_do_responsavel_do_centro(self):
        dentro, fora = self._requisicao('100'), self._requisicao('200')  # R$ 400 e R$ 800; alçada R$ 500
        with na_organizacao(self.org):
            self.assertTrue(servicos.pode_aprovar(self.operador, dentro))
            self.assertFalse(servicos.pode_aprovar(self.operador, fora))
            with self.assertRaises(servicos.CompraInvalida):
                servicos.decidir(fora, self.operador, True)
            with self.assertRaises(servicos.CompraInvalida):
                servicos.decidir(dentro, self.operador, False, motivo=' ')  # reprovar exige motivo
            servicos.decidir(dentro, self.operador, True)
        self.assertEqual(dentro.status, 'aprovada')
        self.assertIn('gestão', servicos.quem_aprova(fora))

    def test_mapa_destaca_menor_preco_e_exige_tres_cotacoes(self):
        req = self._requisicao()
        with na_organizacao(self.org):
            with self.assertRaises(servicos.CompraInvalida):
                servicos.registrar_cotacao(req, self.fornecedores[0], {})  # ainda não aprovada
            servicos.decidir(req, self.operador, True)
            item = req.itens.get()
            with self.assertRaises(servicos.CompraInvalida):
                servicos.registrar_cotacao(req, self.fornecedores[0], {})  # falta preço
            servicos.registrar_cotacao(req, self.fornecedores[0], {item.pk: '4,20'})
            servicos.registrar_cotacao(req, self.fornecedores[1], {item.pk: '3.50'}, frete=Decimal('20'))
            m = servicos.mapa(req)
        self.assertEqual(m['faltam'], 1)
        self.assertEqual([c['total'] for c in m['colunas']], [Decimal('420.00'), Decimal('370.00')])
        self.assertEqual([c['melhor'] for c in m['colunas']], [False, True])
        self.assertEqual(m['colunas'][0]['acima'], Decimal('20.00'))
        self.assertEqual([c['menor'] for c in m['linhas'][0]['celulas']], [False, True])

    def test_recebimento_gera_titulos_e_atualiza_custo(self):
        req = self._requisicao()
        with na_organizacao(self.org):
            servicos.decidir(req, self.operador, True)
            item = req.itens.get()
            cot = servicos.registrar_cotacao(req, self.fornecedores[2], {item.pk: '3.90'}, condicao_pagamento='30/60')
            pedido = servicos.emitir_pedido(req, cot, self.comprador)
            with self.assertRaises(servicos.CompraInvalida):
                servicos.receber(pedido, '  ')
            titulos = servicos.receber(pedido, 'NF 123', self.comprador, date(2026, 3, 1))
            with self.assertRaises(servicos.CompraInvalida):
                servicos.receber(pedido, 'NF 123')
        self.assertEqual(req.status, 'recebida')
        self.assertEqual([(t.vencimento, t.valor, t.parcela) for t in titulos],
                         [(date(2026, 3, 31), Decimal('195.00'), '1/2'), (date(2026, 4, 30), Decimal('195.00'), '2/2')])
        rateio = titulos[0].rateios.get()
        self.assertEqual((rateio.centro, rateio.conta), (self.centro, self.conta))
        self.assertEqual(titulos[0].pedido, pedido)
        self.acucar.refresh_from_db()
        self.assertEqual(self.acucar.custo_unitario, Decimal('3.90'))

    def test_sem_financeiro_ligado_recebe_sem_titulo(self):
        Organizacao.objects.filter(pk=self.org.pk).update(modulos=['suprimentos', 'producao', 'moradores'])
        req = self._requisicao()
        with na_organizacao(self.org):
            servicos.decidir(req, self.operador, True)
            cot = servicos.registrar_cotacao(req, self.fornecedores[0], {req.itens.get().pk: '4'})
            self.assertEqual(servicos.receber(servicos.emitir_pedido(req, cot, self.comprador), 'NF 9'), [])
        self.assertFalse(Titulo.todas_as_organizacoes.exists())


class TelasTests(ComprasBase):
    def test_operador_pede_e_aprova_na_alcada_mas_nao_cota(self):
        self.client.force_login(self.operador)
        self.assertEqual(self.client.get(reverse('suprimentos')).status_code, 200)
        dados = {'centro': self.centro.pk, 'conta': self.conta.pk, 'prioridade': 'normal', 'justificativa': 'Reposição',
                 'i-TOTAL_FORMS': '1', 'i-INITIAL_FORMS': '0', 'i-MIN_NUM_FORMS': '0', 'i-MAX_NUM_FORMS': '1000',
                 'i-0-materia_prima': self.acucar.pk, 'i-0-quantidade': '50', 'i-0-unidade': 'kg', 'i-0-preco_estimado': '4'}
        resposta = self.client.post(reverse('suprimentos_nova'), dados)
        req = Requisicao.todas_as_organizacoes.get()
        self.assertRedirects(resposta, req.get_absolute_url())
        self.assertEqual(req.itens.get().descricao, 'Açúcar')  # vem da matéria-prima
        self.client.post(reverse('suprimentos_decidir', args=[req.pk]), {'decisao': 'aprovar'})
        req.refresh_from_db()
        self.assertEqual(req.status, 'aprovada')
        self.assertEqual(self.client.post(reverse('suprimentos_cotar', args=[req.pk]), {}).status_code, 403)
        self.assertEqual(self.client.get(reverse('suprimentos_requisicao', args=[req.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('suprimentos_pedidos')).status_code, 200)

    def test_sem_acesso_e_modulo_desligado(self):
        self.client.force_login(self._pessoa('sem', ver=False))
        self.assertEqual(self.client.get(reverse('suprimentos')).status_code, 403)
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='moradia', modulos=[])
        self.assertEqual(self.client.get(reverse('suprimentos')).status_code, 404)
        self.assertFalse(Pedido.todas_as_organizacoes.exists())
