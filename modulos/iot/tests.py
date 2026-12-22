"""Módulo de IoT: API dos aparelhos, comandos, telas, permissões e separação por organização."""
import json
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Morador, Organizacao, Vinculo
from core.modulos import MODULOS
from core.organizacao_atual import na_organizacao

from .models import Aparelho, Comando, Evento
from .servicos import enviar_comando

API = '/iot/api/sincronizar/'


class BaseIot(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        self.campainha = Aparelho.objects.create(nome='Campainha da entrada', tipo='campainha')
        self.chave = self.campainha.gerar_chave()
        self.dono = User.objects.create_superuser('dono', 'dono@example.com', 'x')

    def sincronizar(self, corpo=None, chave=None, bruto=None):
        return self.client.post(
            API, data=bruto if bruto is not None else json.dumps(corpo or {}), content_type='application/json',
            headers={'Authorization': f'Bearer {chave or self.chave}'},
        )


class ApiTests(BaseIot):
    def test_evento_gravado_e_contato_registrado(self):
        resposta = self.sincronizar({'eventos': [{'tipo': 'tocou', 'dados': {'bateria': 90}}]})
        self.assertEqual(resposta.json(), {'comandos': [], 'erros': [], 'proxima_em': 3})
        evento = Evento.objects.get()
        self.assertEqual((evento.aparelho, evento.descricao, evento.dados), (self.campainha, 'Alguém tocou', {'bateria': 90}))
        self.campainha.refresh_from_db()
        self.assertFalse(self.campainha.sem_sinal)

    def test_corpo_vazio_so_marca_presenca(self):
        self.assertEqual(self.sincronizar(bruto='').status_code, 200)
        self.assertEqual(Evento.objects.count(), 0)

    def test_reenvio_com_o_mesmo_id_nao_duplica(self):
        for _ in range(2):
            self.assertEqual(self.sincronizar({'eventos': [{'tipo': 'tocou', 'id': 'boot7-1'}]}).json()['erros'], [])
        self.assertEqual(Evento.objects.count(), 1)

    def test_evento_atrasado_guarda_a_hora_certa(self):
        self.sincronizar({'eventos': [{'tipo': 'tocou', 'ha_segundos': 3600}]})
        atraso = (timezone.now() - Evento.objects.get().em).total_seconds()
        self.assertAlmostEqual(atraso, 3600, delta=30)

    def test_item_ruim_nao_derruba_os_outros(self):
        ruins = [
            'texto', {}, {'tipo': 'explodiu'}, {'tipo': ['tocou']}, {'tipo': 'tocou', 'ha_segundos': -1},
            {'tipo': 'tocou', 'ha_segundos': 10**9}, {'tipo': 'tocou', 'dados': []}, {'tipo': 'tocou', 'id': 'x' * 65},
            {'tipo': 'tocou', 'id': None},
        ]
        resposta = self.sincronizar({'eventos': [*ruins, {'tipo': 'tocou'}], 'resultados': [{'comando': 'x', 'ok': True}]})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(len(resposta.json()['erros']), len(ruins) + 1)
        self.assertEqual(Evento.objects.count(), 1)

    def test_mensagem_que_o_banco_recusaria_responde_400(self):
        for bruto in ('{quebrado', '[]', '{"eventos": 3}', '{"eventos": [{"tipo":"tocou","dados":{"v":NaN}}]}',
                      '{"eventos": [{"tipo":"tocou","dados":{"v":1e999}}]}',
                      '{"eventos": [{"tipo":"tocou","dados":{"v":"\\u0000"}}]}',
                      '{"eventos": [{"tipo":"tocou","dados":{"v":"\\ud800"}}]}', b'\xff'):
            self.assertEqual(self.sincronizar(bruto=bruto).status_code, 400, bruto)
        self.assertEqual(self.sincronizar({'x': 'a' * 20000}).status_code, 413)
        self.assertEqual(Evento.objects.count(), 0)

    def test_chave_errada_trocada_ou_desativada_e_recusada(self):
        self.assertEqual(self.client.post(API).status_code, 401)
        self.assertEqual(self.sincronizar(chave='iot_' + 'a' * 32).status_code, 401)
        self.assertEqual(self.sincronizar(chave='chavé').status_code, 401)
        nova = self.campainha.gerar_chave()
        self.assertEqual(self.sincronizar().status_code, 401)
        self.assertEqual(self.sincronizar(chave=nova).status_code, 200)
        Aparelho.objects.update(ativo=False)
        self.assertEqual(self.sincronizar(chave=nova).status_code, 401)

    def test_aparelho_sem_chave_nunca_e_encontrado(self):
        Aparelho.objects.create(nome='Sem chave')
        self.assertEqual(self.sincronizar(chave='iot_').status_code, 401)

    def test_modulo_desligado_recusa(self):
        Organizacao.objects.update(modulos=['financeiro'])
        self.assertEqual(self.sincronizar().status_code, 403)

    def test_so_aceita_post(self):
        self.assertEqual(self.client.get(API).status_code, 405)

    def test_tipo_outro_aceita_qualquer_nome_de_evento(self):
        teste = Aparelho.objects.create(nome='Protótipo', tipo='outro')
        resposta = self.sincronizar({'eventos': [{'tipo': 'choveu'}, {'tipo': '<b>'}]}, chave=teste.gerar_chave())
        self.assertEqual(len(resposta.json()['erros']), 1)
        self.assertEqual(Evento.objects.get().descricao, 'choveu')


class ComandoTests(BaseIot):
    def test_comando_entregue_uma_vez_e_confirmado(self):
        comando = enviar_comando(self.campainha, 'tocar', self.dono)
        self.assertEqual(self.sincronizar().json()['comandos'], [{'id': comando.pk, 'acao': 'tocar'}])
        self.assertEqual(self.sincronizar().json()['comandos'], [])
        self.sincronizar({'resultados': [{'comando': comando.pk, 'ok': True}]})
        comando.refresh_from_db()
        self.assertEqual((comando.status, comando.situacao), ('executado', 'Feito'))

    def test_falha_guarda_o_motivo_e_nao_muda_depois(self):
        comando = enviar_comando(self.campainha, 'tocar', self.dono)
        self.sincronizar()
        self.sincronizar({'resultados': [{'comando': comando.pk, 'ok': False, 'detalhe': 'relé travado'}]})
        self.sincronizar({'resultados': [{'comando': comando.pk, 'ok': True}]})
        comando.refresh_from_db()
        self.assertEqual((comando.status, comando.detalhe), ('falhou', 'relé travado'))

    def test_comando_vencido_nao_e_entregue(self):
        comando = enviar_comando(self.campainha, 'tocar', self.dono)
        Comando.objects.update(expira_em=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.sincronizar().json()['comandos'], [])
        comando.refresh_from_db()
        self.assertIn('Expirou', comando.situacao)

    def test_cliques_repetidos_viram_um_comando(self):
        enviar_comando(self.campainha, 'tocar', self.dono)
        enviar_comando(self.campainha, 'tocar', self.dono)
        self.assertEqual(Comando.objects.count(), 1)

    def test_mudar_de_ideia_mantem_a_ordem_dos_pedidos(self):
        luz = Aparelho.objects.create(nome='Luz', tipo='interruptor')
        for acao in ('ligar', 'desligar', 'ligar'):
            enviar_comando(luz, acao, self.dono)
        comandos = self.sincronizar(chave=luz.gerar_chave()).json()['comandos']
        self.assertEqual([c['acao'] for c in comandos], ['ligar', 'desligar', 'ligar'])

    def test_aparelho_nao_ve_nem_confirma_comando_de_outro(self):
        comando = enviar_comando(self.campainha, 'tocar', self.dono)
        outra = Aparelho.objects.create(nome='Campainha dos fundos').gerar_chave()
        self.assertEqual(self.sincronizar(chave=outra).json()['comandos'], [])
        self.sincronizar()  # entregue ao dono certo
        self.sincronizar({'resultados': [{'comando': comando.pk, 'ok': True}]}, chave=outra)
        comando.refresh_from_db()
        self.assertEqual(comando.status, 'entregue')


class TelasTests(BaseIot):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.dono)

    def test_cadastro_mostra_a_chave_uma_unica_vez(self):
        resposta = self.client.post(reverse('iot_novo_aparelho'), {
            'nome': 'Fundos', 'tipo': 'campainha', 'local': 'Portão', 'minutos_sem_sinal': 2,
        })
        aparelho = Aparelho.objects.get(nome='Fundos')
        self.assertRedirects(resposta, aparelho.get_absolute_url(), fetch_redirect_response=False)
        pagina = self.client.get(aparelho.get_absolute_url())
        chave = pagina.context['chave_nova']
        self.assertContains(pagina, chave)
        self.assertEqual(self.sincronizar(chave=chave).status_code, 200)
        self.assertNotContains(self.client.get(aparelho.get_absolute_url()), chave)

    def test_trocar_a_chave_pela_tela(self):
        self.client.post(reverse('iot_trocar_chave', args=[self.campainha.pk]))
        self.assertEqual(self.sincronizar().status_code, 401)

    def test_painel_e_parcial(self):
        self.sincronizar({'eventos': [{'tipo': 'tocou'}]})
        for endereco in ('/iot/', '/iot/?parcial=1'):
            pagina = self.client.get(endereco)
            self.assertContains(pagina, 'Alguém tocou')
            self.assertContains(pagina, 'Conectado')
        self.assertNotContains(pagina, '<html')

    def test_tocar_pela_tela(self):
        endereco = reverse('iot_comandar', args=[self.campainha.pk])
        resposta = self.client.post(endereco, {'acao': 'tocar', 'voltar': 'https://malicioso.example/'})
        self.assertRedirects(resposta, '/iot/')
        self.assertEqual(Comando.objects.get().criado_por, self.dono)
        self.client.post(endereco, {'acao': 'explodir'})
        Aparelho.objects.update(ativo=False)
        self.client.post(endereco, {'acao': 'tocar'})
        self.assertEqual(Comando.objects.count(), 1)

    def test_pagina_abre_depois_de_apagar_quem_pediu(self):
        ex_morador = User.objects.create_user('ex', password='x')
        enviar_comando(self.campainha, 'tocar', ex_morador)
        endereco = self.campainha.get_absolute_url()
        self.assertContains(self.client.get(endereco), '<td>ex</td>')
        ex_morador.delete()
        self.assertContains(self.client.get(endereco), '<td>-</td>')

    def test_editar_nao_troca_o_tipo(self):
        self.client.post(self.campainha.get_absolute_url(), {
            'nome': 'Nova', 'tipo': 'interruptor', 'minutos_sem_sinal': 5, 'ativo': 'on',
        })
        self.campainha.refresh_from_db()
        self.assertEqual((self.campainha.nome, self.campainha.tipo), ('Nova', 'campainha'))

    def test_zero_minutos_e_recusado(self):
        self.client.post(self.campainha.get_absolute_url(), {'nome': 'Nova', 'minutos_sem_sinal': 0, 'ativo': 'on'})
        self.campainha.refresh_from_db()
        self.assertEqual(self.campainha.minutos_sem_sinal, 2)

    def test_modulo_pode_ser_ligado_em_qualquer_segmento(self):
        for segmento, _nome in Organizacao.SEGMENTO_CHOICES:
            Organizacao.objects.update(segmento=segmento, modulos=['iot'])
            self.assertEqual(self.client.get('/iot/').status_code, 200, segmento)
        self.assertFalse(MODULOS['iot'][2])
        Organizacao.objects.update(modulos=['financeiro'])
        self.assertEqual(self.client.get('/iot/').status_code, 404)


class PermissaoTests(BaseIot):
    def entrar(self, **acessos):
        user = User.objects.create_user('ana', password='x')
        Morador.objects.create(nome='Ana', user=user, **acessos)
        self.client.force_login(user)

    def test_sem_acesso(self):
        self.entrar()
        self.assertEqual(self.client.get('/iot/').status_code, 403)

    def test_quem_so_ve_nao_comanda_nem_configura(self):
        self.entrar(acesso_iot_visualizar=True)
        self.assertNotContains(self.client.get('/iot/'), 'name="acao"')
        self.assertNotContains(self.client.get(self.campainha.get_absolute_url()), 'Trocar a chave')
        self.assertEqual(self.client.get(reverse('iot_novo_aparelho')).status_code, 403)
        for rota in ('iot_comandar', 'iot_trocar_chave', 'iot_aparelho'):
            self.assertEqual(self.client.post(reverse(rota, args=[self.campainha.pk]), {'acao': 'tocar'}).status_code, 403)
        self.assertEqual(Comando.objects.count(), 0)

    def test_quem_edita_comanda(self):
        self.entrar(acesso_iot_editar=True)
        self.assertContains(self.client.get('/iot/'), 'name="acao"')
        self.client.post(reverse('iot_comandar', args=[self.campainha.pk]), {'acao': 'tocar'})
        self.assertEqual(Comando.objects.count(), 1)


class DuasOrganizacoesTests(BaseIot):
    def setUp(self):
        super().setUp()
        self.verde = Organizacao.objects.create(
            nome='Casa Verde', nome_curto='CV', slug='casa-verde', segmento='mercado', modulos=['iot'])
        with na_organizacao(self.verde):
            self.da_verde = Aparelho.objects.create(nome='Campainha da Verde')
        self.chave_verde = self.da_verde.gerar_chave()

    def test_evento_vai_para_a_organizacao_da_chave(self):
        # A primeira organização está com o módulo desligado: não pode atrapalhar a outra.
        Organizacao.objects.filter(pk=self.org.pk).update(modulos=['financeiro'])
        self.assertEqual(self.sincronizar({'eventos': [{'tipo': 'tocou'}]}, chave=self.chave_verde).status_code, 200)
        self.assertEqual(Evento.objects.get().organizacao, self.verde)

    def test_tela_nao_mostra_nem_comanda_aparelho_alheio(self):
        user = User.objects.create_user('bia', password='x')
        Vinculo.objects.filter(usuario=user).delete()
        Vinculo.objects.create(usuario=user, organizacao=self.verde, papel='gestor')
        self.client.force_login(user)
        pagina = self.client.get('/iot/')
        self.assertContains(pagina, 'Campainha da Verde')
        self.assertNotContains(pagina, 'Campainha da entrada')
        self.assertEqual(self.client.get(self.campainha.get_absolute_url()).status_code, 404)
        for rota in ('iot_comandar', 'iot_trocar_chave'):
            self.assertEqual(self.client.post(reverse(rota, args=[self.campainha.pk]), {'acao': 'tocar'}).status_code, 404)
