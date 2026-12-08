"""Demanda (S&OP): cálculos, importação, telas e permissões."""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from core.models import Morador, Organizacao, Vinculo
from core.organizacao_atual import na_organizacao
from modulos.melhoria.models import Ideia

from .calculos import aderencia, curva_abc, faixa_aderencia, prever, soma_meses, wmape
from .importacao import ErroDeImportacao, _mes, _versao, importar
from .models import ItemPlano, Produto, Venda
from .simulacao import gerar


class CalculosTests(SimpleTestCase):
    def test_wmape_pesa_pelo_volume(self):
        # Erro de 10 em 100 e de 50 em 50 → 60/150 = 40%
        self.assertAlmostEqual(wmape([(100, 110), (50, 100)]), 40.0)
        self.assertIsNone(wmape([]))
        self.assertIsNone(wmape([(0, 10)]))

    def test_aderencia_e_faixas(self):
        self.assertAlmostEqual(aderencia(93, 100), 93.0)
        self.assertIsNone(aderencia(10, 0))
        self.assertEqual([faixa_aderencia(v) for v in (100, 85, 115, 70, 130)], ['boa', 'atencao', 'atencao', 'ruim', 'ruim'])

    def test_curva_abc(self):
        curva = curva_abc({'a': 700, 'b': 150, 'c': 100, 'd': 50})
        self.assertEqual(curva, {'a': 'A', 'b': 'A', 'c': 'B', 'd': 'C'})

    def test_soma_meses(self):
        self.assertEqual(soma_meses(date(2026, 11, 1), 2), date(2027, 1, 1))
        self.assertEqual(soma_meses(date(2026, 1, 1), -1), date(2025, 12, 1))

    def test_previsao_escolhe_metodo_que_acerta(self):
        constante = prever([100] * 8)
        self.assertAlmostEqual(constante['previsao'], 100, delta=0.01)
        self.assertAlmostEqual(constante['erro_teste'], 0, delta=0.01)
        crescente = prever([100, 110, 120, 130, 140, 150, 160, 170])
        self.assertEqual(crescente['metodo'], 'holt')
        self.assertGreater(crescente['previsao'], 170)
        self.assertIsNone(prever([1, 2, 3]))

    def test_simulacao_tem_planos_revisoes_e_mes_seguinte(self):
        vendas, planos = gerar(date(2026, 11, 1))
        self.assertEqual(len({m for _c, m, _q in vendas}), 18)
        self.assertIn(date(2026, 12, 1), {m for _c, m, v, _q in planos if v == 0})
        self.assertEqual(max(v for _c, _m, v, _q in planos), 4)


class ImportacaoFormatosTests(SimpleTestCase):
    def test_meses_e_tipos(self):
        for texto in ('2026-10', '10/2026', 'out/26', 'outubro 2026', '2026-10-01', '01/10/2026'):
            self.assertEqual(_mes(texto), date(2026, 10, 1), texto)
        self.assertEqual((_versao('real'), _versao('S&OP'), _versao('rev3'), _versao('Revisão 2')), (None, 0, 3, 2))
        with self.assertRaises(ErroDeImportacao):
            _mes('13/2026')
        with self.assertRaises(ErroDeImportacao):
            _versao('previsto')


class DemandaBase(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='industria', modulos=[])
        self.org.refresh_from_db()

    def _pessoa(self, nome, ver=True, editar=False):
        user = User.objects.create_user(nome, password='x')
        Vinculo.objects.filter(usuario=user).delete()
        Vinculo.objects.create(usuario=user, organizacao=self.org)
        Morador.objects.create(nome=nome, user=user, acesso_demanda_visualizar=ver, acesso_demanda_editar=editar)
        return user

    def _carregar_demo(self):
        vendas, planos = gerar(date(2026, 11, 1))
        with na_organizacao(self.org):
            produtos = {c: Produto.objects.create(marca=c[0], categoria=c[1], volume_ml=c[2]) for c in {c for c, *_ in vendas}}
            Venda.objects.bulk_create(Venda(produto=produtos[c], mes=m, quantidade=q) for c, m, q in vendas)
            ItemPlano.objects.bulk_create(ItemPlano(produto=produtos[c], mes=m, versao=v, quantidade=q) for c, m, v, q in planos)


class ImportacaoTests(DemandaBase):
    def test_importa_csv_cria_produtos_e_substitui_repetidos(self):
        csv = ('marca;categoria;ml;mes;tipo;quantidade\n'
               'Vale Verde;Néctar;1000;2026-10;real;15.230,5\n'
               'Vale Verde;Néctar;1000;2026-10;sop;14800\n'
               'Vale Verde;Néctar;1000ml;10/2026;rev1;15100\n'
               'Vale Verde;Néctar;1000;2026-10;real;15300\n'
               ';;;;;\n'
               'Vale Verde;Néctar;abc;2026-10;real;1\n')
        with na_organizacao(self.org):
            resultado = importar(SimpleUploadedFile('sop.csv', csv.encode('utf-8')))
            self.assertEqual(resultado['produtos_novos'], 1)
            self.assertEqual((resultado['vendas'], resultado['planos']), (2, 2))
            self.assertEqual(resultado['erros'][0][0], 7)
            self.assertEqual(Venda.objects.get().quantidade, Decimal('15300'))
            self.assertEqual(ItemPlano.objects.count(), 2)

    def test_importa_excel(self):
        from io import BytesIO

        from openpyxl import Workbook

        livro = Workbook()
        livro.active.append(['Marca', 'Categoria', 'ML', 'Mês', 'Tipo', 'Quantidade'])
        livro.active.append(['Chá Leve', 'Chá', 250, date(2026, 9, 1), 'sop', 3000])
        arquivo = BytesIO()
        livro.save(arquivo)
        with na_organizacao(self.org):
            resultado = importar(SimpleUploadedFile('sop.xlsx', arquivo.getvalue()))
        self.assertEqual(resultado['planos'], 1)

    def test_colunas_faltando(self):
        with na_organizacao(self.org), self.assertRaises(ErroDeImportacao):
            importar(SimpleUploadedFile('x.csv', b'marca;mes\nA;2026-10\n'))

    def test_tela_de_importacao(self):
        self.client.force_login(self._pessoa('editor', editar=True))
        csv = 'marca;categoria;ml;mes;tipo;quantidade\nA;B;1000;2026-10;real;10\n'
        resposta = self.client.post(reverse('demanda_importar'), {'arquivo': SimpleUploadedFile('a.csv', csv.encode())}, follow=True)
        self.assertContains(resposta, '1 vendas e 0 linhas de plano importadas')
        self.assertEqual(self.client.get(reverse('demanda_modelo')).status_code, 200)


class TelasTests(DemandaBase):
    def test_telas_com_dados(self):
        self._carregar_demo()
        self.client.force_login(self._pessoa('leitor'))
        acuracia = self.client.get(reverse('demanda'))
        self.assertContains(acuracia, 'Curva A')
        self.assertContains(acuracia, 'Total geral')
        self.assertContains(acuracia, 'NOV/26')
        self.assertNotContains(acuracia, 'abrir ideia')  # só quem edita
        revisoes = self.client.get(reverse('demanda_revisoes'))
        self.assertContains(revisoes, 'Real × Rev4')
        self.assertContains(revisoes, 'não ficaram mais certos')
        previsao = self.client.get(reverse('demanda_previsao'))
        self.assertContains(previsao, 'DEZ/26')
        self.assertIsNotNone(previsao.context['wmape_modelo'])
        self.assertEqual(self.client.get(reverse('demanda_importar')).status_code, 403)

    def test_telas_sem_dados(self):
        self.client.force_login(self._pessoa('leitor'))
        for rota in ('demanda', 'demanda_revisoes', 'demanda_previsao'):
            self.assertContains(self.client.get(reverse(rota)), 'Ainda não há dados')

    def test_sem_acesso_e_modulo_desligado(self):
        self.client.force_login(self._pessoa('sem', ver=False))
        self.assertEqual(self.client.get(reverse('demanda')).status_code, 403)
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='moradia', modulos=[])
        self.assertEqual(self.client.get(reverse('demanda')).status_code, 404)

    def test_abrir_ideia_de_melhoria(self):
        self._carregar_demo()
        self.client.force_login(self._pessoa('editor', editar=True))
        self.assertContains(self.client.get(reverse('demanda')), 'abrir ideia')
        produto = Produto.todas_as_organizacoes.get(marca='Mistura')
        self.client.post(reverse('demanda_abrir_ideia', args=[produto.pk]), {'resumo': 'MAPE 168%', 'voltar': 'https://fora.example'})
        ideia = Ideia.todas_as_organizacoes.get()
        self.assertIn('Mistura', ideia.titulo)
        self.assertEqual(ideia.area, 'logistica')
