"""Produção: previsto × real, apontamentos, API das balanças, telas e permissões."""
import json
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Morador, Organizacao, Vinculo
from core.organizacao_atual import na_organizacao
from modulos.melhoria.models import Ideia
from modulos.utilidades.models import ChaveDispositivo

from .models import Consumo, ItemReceita, Linha, Lote, MateriaPrima, Receita
from .servicos import ApontamentoInvalido, balanco, encerrar_lote, registrar_consumo, resumo
from .simulacao import carregar


class ProducaoBase(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='industria', modulos=[])
        self.org.refresh_from_db()
        with na_organizacao(self.org):
            self.acucar = MateriaPrima.objects.create(codigo='acucar', nome='Açúcar', unidade='kg', custo_unitario=Decimal('4'))
            self.polpa = MateriaPrima.objects.create(codigo='polpa', nome='Polpa', unidade='kg', custo_unitario=Decimal('6'))
            self.aroma = MateriaPrima.objects.create(codigo='aroma', nome='Aroma', unidade='kg', custo_unitario=Decimal('80'))
            self.linha = Linha.objects.create(codigo='linha-200', nome='Linha 200 ml')
            self.receita = Receita.objects.create(nome='Néctar teste', volume_base=Decimal('1000'))
            ItemReceita.objects.create(receita=self.receita, materia_prima=self.acucar, quantidade=Decimal('100'), tolerancia=Decimal('2'))
            ItemReceita.objects.create(receita=self.receita, materia_prima=self.polpa, quantidade=Decimal('400'), tolerancia=Decimal('2'))
            self.lote = Lote.objects.create(receita=self.receita, linha=self.linha, volume_planejado=Decimal('2000'))

    def _pessoa(self, nome, ver=True, editar=False):
        user = User.objects.create_user(nome, password='x')
        Vinculo.objects.filter(usuario=user).delete()
        Vinculo.objects.create(usuario=user, organizacao=self.org)
        Morador.objects.create(nome=nome, user=user, acesso_producao_visualizar=ver, acesso_producao_editar=editar)
        return user


class BalancoTests(ProducaoBase):
    def test_previsto_proporcional_e_situacoes(self):
        with na_organizacao(self.org):
            registrar_consumo(self.lote, self.acucar, '210,5')  # previsto 200 → +5,25%
            registrar_consumo(self.lote, self.aroma, 1)  # fora da receita
            linhas = {l['materia'].codigo: l for l in balanco(self.lote)}
        self.assertEqual(linhas['acucar']['previsto'], Decimal('200.000'))
        self.assertEqual(linhas['acucar']['situacao'], 'acima')
        self.assertEqual(linhas['acucar']['custo_desvio'], Decimal('42.000'))
        self.assertEqual(linhas['polpa']['situacao'], 'sem_registro')
        self.assertEqual(linhas['aroma']['situacao'], 'fora_da_receita')
        situacao = resumo(list(linhas.values()))
        self.assertEqual(len(situacao['fora']), 2)
        self.assertFalse(situacao['dentro'])

    def test_apontamento_invalido(self):
        with na_organizacao(self.org):
            for quantidade in ('abc', '0', '-3', 'nan'):
                with self.assertRaises(ApontamentoInvalido, msg=quantidade):
                    registrar_consumo(self.lote, self.acucar, quantidade)
            encerrar_lote(self.lote, 2000)
            with self.assertRaises(ApontamentoInvalido):
                registrar_consumo(self.lote, self.acucar, 1)

    def test_encerrar_dentro_nao_abre_ideia(self):
        with na_organizacao(self.org):
            registrar_consumo(self.lote, self.acucar, 190)
            registrar_consumo(self.lote, self.polpa, 760)
            situacao = encerrar_lote(self.lote, 1900)  # previsto passa a 190 e 760
        self.assertTrue(situacao['dentro'])
        self.assertFalse(Ideia.todas_as_organizacoes.exists())

    def test_encerrar_fora_abre_uma_ideia_por_receita(self):
        with na_organizacao(self.org):
            for _ in range(2):
                lote = Lote.objects.create(receita=self.receita, linha=self.linha, volume_planejado=Decimal('1000'))
                registrar_consumo(lote, self.acucar, 110)
                registrar_consumo(lote, self.polpa, 400)
                encerrar_lote(lote, 1000)
        ideia = Ideia.todas_as_organizacoes.get()
        self.assertEqual(ideia.area, 'producao')
        self.assertIn('Açúcar: +10,0%', ideia.descricao)
        self.assertEqual(ideia.lotes_producao.count(), 2)


class ApiTests(ProducaoBase):
    def setUp(self):
        super().setUp()
        with na_organizacao(self.org):
            _chave, self.segredo = ChaveDispositivo.gerar('Balança 1')

    def _post(self, corpo, segredo=None):
        return self.client.post(reverse('producao_api_consumos'), json.dumps(corpo), content_type='application/json',
                                HTTP_AUTHORIZATION=f'Bearer {segredo or self.segredo}')

    def test_aponta_pela_linha_e_pelo_lote(self):
        resposta = self._post([{'linha': 'linha-200', 'materia': 'acucar', 'quantidade': 50.5},
                               {'lote': self.lote.codigo, 'materia': 'polpa', 'quantidade': '120'},
                               {'linha': 'linha-x', 'materia': 'acucar', 'quantidade': 1},
                               {'linha': 'linha-200', 'materia': 'sal', 'quantidade': 1}])
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json()['aceitos'], 2)
        self.assertEqual([e['indice'] for e in resposta.json()['erros']], [2, 3])
        self.assertEqual(set(Consumo.todas_as_organizacoes.values_list('origem', flat=True)), {'balanca'})

    def test_erros(self):
        self.assertEqual(self._post({'linha': 'linha-200'}, segredo='errada').status_code, 401)
        self.assertEqual(self._post({'linha': 'linha-200', 'materia': 'acucar', 'quantidade': 0}).status_code, 422)
        self.assertEqual(self._post([{}] * 201).status_code, 413)
        resposta = self.client.post(reverse('producao_api_consumos'), 'x{', content_type='application/json',
                                    HTTP_AUTHORIZATION=f'Bearer {self.segredo}')
        self.assertEqual(resposta.status_code, 400)
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='moradia', modulos=[])
        self.assertEqual(self._post({'linha': 'linha-200', 'materia': 'acucar', 'quantidade': 1}).status_code, 404)


class TelasTests(ProducaoBase):
    def test_painel_com_demonstracao(self):
        with na_organizacao(self.org):
            Lote.objects.all().delete()
            Receita.objects.all().delete()
            Linha.objects.all().delete()
            MateriaPrima.objects.all().delete()
            aberto = carregar(timezone.now(), dias=10)
        self.client.force_login(self._pessoa('leitor'))
        painel = self.client.get(reverse('producao'))
        self.assertContains(painel, 'Em produção agora')
        self.assertContains(painel, 'Açúcar cristal')
        self.assertGreater(painel.context['kpis']['pct_automatico'], 50)
        self.assertNotContains(painel, 'Abrir lote')
        self.assertContains(self.client.get(reverse('producao_lote', args=[aberto.pk])), 'Previsto × real')
        self.assertContains(self.client.get(reverse('producao_receitas')), 'Garrafa PET 200 ml')
        self.assertEqual(self.client.get(reverse('producao_apontamento')).status_code, 403)

    def test_fluxo_de_quem_edita(self):
        user = self._pessoa('operador', editar=True)
        self.client.force_login(user)
        self.client.post(reverse('producao_apontamento'), {'lote': self.lote.pk, 'codigo': 'ACUCAR ', 'quantidade': '12,5'})
        self.client.post(reverse('producao_apontamento'), {'lote': self.lote.pk, 'codigo': 'nada', 'quantidade': '1'})
        self.client.post(reverse('producao_apontar_no_lote', args=[self.lote.pk]), {'materia_prima': self.polpa.pk, 'quantidade': '10'})
        origens = dict(Consumo.todas_as_organizacoes.values_list('materia_prima__codigo', 'origem'))
        self.assertEqual(origens, {'acucar': 'coletor', 'polpa': 'manual'})
        # Uma linha só tem um lote aberto por vez.
        self.client.post(reverse('producao_novo_lote'), {'receita': self.receita.pk, 'linha': self.linha.pk, 'volume_planejado': '1000'})
        self.assertEqual(Lote.todas_as_organizacoes.count(), 1)
        self.client.post(reverse('producao_encerrar', args=[self.lote.pk]), {'volume_produzido': '2000'})
        self.lote.refresh_from_db()
        self.assertEqual(self.lote.status, 'encerrado')
        resposta = self.client.post(reverse('producao_novo_lote'), {'receita': self.receita.pk, 'linha': self.linha.pk, 'volume_planejado': '1000'})
        self.assertEqual(Lote.todas_as_organizacoes.count(), 2)
        self.assertRedirects(resposta, Lote.todas_as_organizacoes.filter(status='aberto').get().get_absolute_url())

    def test_sem_acesso_e_modulo_desligado(self):
        self.client.force_login(self._pessoa('sem', ver=False))
        self.assertEqual(self.client.get(reverse('producao')).status_code, 403)
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='moradia', modulos=[])
        self.assertEqual(self.client.get(reverse('producao')).status_code, 404)
