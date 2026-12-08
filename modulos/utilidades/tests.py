"""Utilidades: API dos aparelhos, alertas, ligação com a melhoria contínua e telas."""
import json
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Morador, Organizacao, Vinculo
from core.organizacao_atual import na_organizacao
from modulos.melhoria.models import Ideia

from .graficos import svg_serie
from .models import Alerta, ChaveDispositivo, Leitura, Sensor
from .servicos import registrar_leitura

API = '/utilidades/api/leituras/'


class UtilidadesBase(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='industria', modulos=[])
        self.org.refresh_from_db()
        with na_organizacao(self.org):
            self.cloro = Sensor.objects.create(codigo='cloro', nome='Cloro livre', grandeza='cloro_livre',
                                               limite_min=Decimal('0.5'), limite_max=Decimal('2'))
            self.registro, self.chave = ChaveDispositivo.gerar('Gateway')

    def _enviar(self, corpo, chave=None):
        return self.client.post(API, data=json.dumps(corpo), content_type='application/json',
                                HTTP_AUTHORIZATION=f'Bearer {chave or self.chave}')

    def _pessoa(self, nome, ver=True, editar=False, papel='membro'):
        user = User.objects.create_user(nome, password='x')
        Vinculo.objects.filter(usuario=user).delete()
        Vinculo.objects.create(usuario=user, organizacao=self.org, papel=papel)
        Morador.objects.create(nome=nome, user=user, acesso_utilidades_visualizar=ver, acesso_utilidades_editar=editar)
        return user


class ApiTests(UtilidadesBase):
    def test_recebe_lote_e_atualiza_o_sensor(self):
        resposta = self._enviar([{'sensor': 'cloro', 'valor': 1.2}, {'sensor': 'cloro', 'valor': '1,3'}])
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json(), {'aceitas': 2, 'erros': []})
        self.cloro.refresh_from_db()
        self.assertEqual(self.cloro.ultimo_valor, Decimal('1.300'))
        self.assertEqual(self.cloro.unidade, 'mg/L')
        self.registro.refresh_from_db()
        self.assertIsNotNone(self.registro.ultimo_uso)

    def test_formatos_aceitos(self):
        self.assertEqual(self._enviar({'sensor': 'cloro', 'valor': 1}).json()['aceitas'], 1)
        self.assertEqual(self._enviar({'leituras': [{'sensor': 'cloro', 'valor': 1}]}).json()['aceitas'], 1)

    def test_chave_errada_ou_desativada(self):
        self.assertEqual(self._enviar({'sensor': 'cloro', 'valor': 1}, chave='erp_naoexiste').status_code, 401)
        self.assertEqual(self.client.post(API, data='{}', content_type='application/json').status_code, 401)
        ChaveDispositivo.todas_as_organizacoes.update(ativa=False)
        self.assertEqual(self._enviar({'sensor': 'cloro', 'valor': 1}).status_code, 401)
        self.assertFalse(Leitura.todas_as_organizacoes.exists())

    def test_erros_por_leitura(self):
        resposta = self._enviar([
            {'sensor': 'cloro', 'valor': 1}, {'sensor': 'nao-existe', 'valor': 1},
            {'sensor': 'cloro', 'valor': 'abc'}, {'sensor': 'cloro', 'valor': 1, 'em': '2999-01-01T00:00:00'}, 'texto',
        ])
        dados = resposta.json()
        self.assertEqual(dados['aceitas'], 1)
        self.assertEqual([e['indice'] for e in dados['erros']], [1, 2, 3, 4])
        self.assertEqual(self._enviar([{'sensor': 'x', 'valor': 1}]).status_code, 422)
        self.assertEqual(self.client.post(API, data='{', content_type='application/json',
                                          HTTP_AUTHORIZATION=f'Bearer {self.chave}').status_code, 400)

    def test_modulo_desligado_recusa(self):
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='moradia', modulos=[])
        self.assertEqual(self._enviar({'sensor': 'cloro', 'valor': 1}).status_code, 404)

    def test_chave_de_outra_organizacao_nao_ve_sensor_alheio(self):
        outra = Organizacao.objects.create(nome='Outra', nome_curto='O', slug='outra', segmento='industria')
        with na_organizacao(outra):
            _r, chave_outra = ChaveDispositivo.gerar('Outro gateway')
        resposta = self._enviar({'sensor': 'cloro', 'valor': 1}, chave=chave_outra)
        self.assertEqual(resposta.json()['aceitas'], 0)
        self.assertFalse(Leitura.todas_as_organizacoes.exists())

    def test_limite_do_lote(self):
        self.assertEqual(self._enviar([{'sensor': 'cloro', 'valor': 1}] * 501).status_code, 413)


class AlertaTests(UtilidadesBase):
    def _ler(self, valor, minutos):
        with na_organizacao(self.org):
            self.cloro.refresh_from_db()
            return registrar_leitura(self.cloro, Decimal(str(valor)), timezone.now() - timedelta(minutes=minutos))

    def test_abre_acompanha_e_encerra_alerta(self):
        self._ler(1.0, 30)
        self._ler(0.4, 20)
        self._ler(0.3, 15)
        alerta = Alerta.todas_as_organizacoes.get()
        self.assertEqual((alerta.tipo, alerta.valor_extremo, alerta.leituras_fora), ('abaixo', Decimal('0.300'), 2))
        self.assertIsNone(alerta.fim)
        self._ler(1.1, 10)
        alerta.refresh_from_db()
        self.assertIsNotNone(alerta.fim)
        self.assertEqual(alerta.status, 'encerrado')
        self.assertEqual(Leitura.todas_as_organizacoes.filter(fora_da_faixa=True).count(), 2)

    def test_alerta_vira_ideia_uma_vez_por_sensor(self):
        self._ler(0.3, 30)
        self._ler(1.0, 25)
        self._ler(2.5, 20)  # outro desvio: junta-se à mesma ideia na fila
        ideias = Ideia.todas_as_organizacoes.all()
        self.assertEqual(ideias.count(), 1)
        ideia = ideias.get()
        self.assertEqual((ideia.area, ideia.prioridade), ('qualidade', 75))
        self.assertEqual(Alerta.todas_as_organizacoes.filter(ideia=ideia).count(), 2)

    def test_sem_melhoria_nao_cria_ideia(self):
        Organizacao.objects.filter(pk=self.org.pk).update(modulos=['moradores', 'utilidades'])
        self._ler(0.3, 10)
        self.assertTrue(Alerta.todas_as_organizacoes.exists())
        self.assertFalse(Ideia.todas_as_organizacoes.exists())

    def test_leitura_atrasada_nao_mexe_no_alerta(self):
        self._ler(1.0, 5)
        self._ler(0.2, 60)
        self.assertFalse(Alerta.todas_as_organizacoes.exists())
        self.cloro.refresh_from_db()
        self.assertEqual(self.cloro.ultimo_valor, Decimal('1.000'))


class TelasTests(UtilidadesBase):
    def test_permissoes_e_telas(self):
        leitor = self._pessoa('leitor')
        self._enviar([{'sensor': 'cloro', 'valor': 0.3}])
        self.client.force_login(leitor)
        for rota, args in (('utilidades', []), ('utilidades_alertas', []), ('utilidades_sensor', [self.cloro.pk])):
            self.assertEqual(self.client.get(reverse(rota, args=args)).status_code, 200, rota)
        painel = self.client.get(reverse('utilidades'))
        self.assertContains(painel, 'ut-cartao--abaixo')
        self.assertContains(painel, 'Alertas em curso')
        self.assertEqual(self.client.get(reverse('utilidades_configurar')).status_code, 403)
        self.assertEqual(self.client.post(reverse('utilidades_sensor', args=[self.cloro.pk]), {'valor': '1'}).status_code, 403)

        self.client.force_login(self._pessoa('sem', ver=False))
        self.assertEqual(self.client.get(reverse('utilidades')).status_code, 403)

    def test_editor_cadastra_sensor_gera_chave_e_registra_leitura_manual(self):
        self.client.force_login(self._pessoa('editor', editar=True))
        resposta = self.client.post(reverse('utilidades_configurar'), {
            'sensor-nome': 'pH', 'sensor-codigo': 'ph', 'sensor-sistema': 'agua', 'sensor-grandeza': 'ph',
            'sensor-limite_min': '6.5', 'sensor-limite_max': '8', 'sensor-minutos_sem_sinal': 15, 'sensor-ativo': 'on',
        })
        self.assertRedirects(resposta, reverse('utilidades_configurar'))
        self.assertTrue(Sensor.todas_as_organizacoes.filter(codigo='ph').exists())
        self.client.post(reverse('utilidades_gerar_chave'), {'nome': 'CLP'})
        pagina = self.client.get(reverse('utilidades_configurar'))
        chave = pagina.context['nova_chave']
        self.assertTrue(chave.startswith('erp_'))
        self.assertIsNone(self.client.get(reverse('utilidades_configurar')).context['nova_chave'])  # só uma vez
        self.assertEqual(self._enviar({'sensor': 'ph', 'valor': 7}, chave=chave).json()['aceitas'], 1)
        self.client.post(reverse('utilidades_sensor', args=[self.cloro.pk]), {'valor': '0,4'})
        self.assertTrue(Alerta.todas_as_organizacoes.filter(sensor=self.cloro).exists())

    def test_grafico(self):
        agora = timezone.now()
        svg = svg_serie([(agora - timedelta(hours=1), 1.0, False), (agora, 0.3, True)], Decimal('0.5'), Decimal('2'))
        self.assertIn('<polyline', svg)
        self.assertIn('<circle', svg)
        self.assertEqual(svg_serie([]), '')


class DemoTests(TestCase):
    def test_demo_cria_sensores_com_historico_e_alertas(self):
        from io import StringIO

        from django.core.management import call_command

        call_command('criar_demo_industria', senha='x', stdout=StringIO())
        demo = Organizacao.objects.get(slug='demo-industria')
        self.assertEqual(Sensor.todas_as_organizacoes.filter(organizacao=demo).count(), 8)
        self.assertGreater(Leitura.todas_as_organizacoes.filter(organizacao=demo).count(), 5000)
        self.assertTrue(Alerta.todas_as_organizacoes.filter(organizacao=demo, sensor__codigo='cloro-reservatorio').exists())
        self.assertTrue(Alerta.todas_as_organizacoes.filter(organizacao=demo, sensor__codigo='pressao-ar-rede').exists())
        self.assertTrue(ChaveDispositivo.todas_as_organizacoes.filter(organizacao=demo, ativa=True).exists())
