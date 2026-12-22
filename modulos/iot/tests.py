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

from .models import Alerta, Aparelho, Comando, Evento
from .servicos import DadosInvalidos, abrir_alerta, enviar_comando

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
        resposta = self.sincronizar({'eventos': [{'tipo': 'atendido', 'dados': {'bateria': 90}}]})
        self.assertEqual(resposta.json(), {'comandos': [], 'alertas_abertos': 0, 'mensagem': '', 'erros': [], 'proxima_em': 3})
        evento = Evento.objects.get()
        self.assertEqual((evento.aparelho, evento.descricao, evento.dados), (self.campainha, 'Botão apertado', {'bateria': 90}))
        self.campainha.refresh_from_db()
        self.assertFalse(self.campainha.sem_sinal)

    def test_corpo_vazio_so_marca_presenca(self):
        self.assertEqual(self.sincronizar(bruto='').status_code, 200)
        self.assertEqual(Evento.objects.count(), 0)

    def test_reenvio_com_o_mesmo_id_nao_duplica(self):
        for _ in range(2):
            self.assertEqual(self.sincronizar({'eventos': [{'tipo': 'atendido', 'id': 'boot7-1'}]}).json()['erros'], [])
        self.assertEqual(Evento.objects.count(), 1)

    def test_evento_atrasado_guarda_a_hora_certa(self):
        self.sincronizar({'eventos': [{'tipo': 'atendido', 'ha_segundos': 3600}]})
        atraso = (timezone.now() - Evento.objects.get().em).total_seconds()
        self.assertAlmostEqual(atraso, 3600, delta=30)

    def test_item_ruim_nao_derruba_os_outros(self):
        ruins = [
            'texto', {}, {'tipo': 'explodiu'}, {'tipo': ['atendido']}, {'tipo': 'atendido', 'ha_segundos': -1},
            {'tipo': 'atendido', 'ha_segundos': 10**9}, {'tipo': 'atendido', 'dados': []}, {'tipo': 'atendido', 'id': 'x' * 65},
            {'tipo': 'atendido', 'id': None},
        ]
        resposta = self.sincronizar({'eventos': [*ruins, {'tipo': 'atendido'}], 'resultados': [{'comando': 'x', 'ok': True}]})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(len(resposta.json()['erros']), len(ruins) + 1)
        self.assertEqual(Evento.objects.count(), 1)

    def test_mensagem_que_o_banco_recusaria_responde_400(self):
        for bruto in ('{quebrado', '[]', '{"eventos": 3}', '{"eventos": [{"tipo":"atendido","dados":{"v":NaN}}]}',
                      '{"eventos": [{"tipo":"atendido","dados":{"v":1e999}}]}',
                      '{"eventos": [{"tipo":"atendido","dados":{"v":"\\u0000"}}]}',
                      '{"eventos": [{"tipo":"atendido","dados":{"v":"\\ud800"}}]}', b'\xff'):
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

    def test_detalhe_nulo_fica_vazio_e_codigo_zero_e_guardado(self):
        for enviado, guardado in ((None, ''), (0, '0')):
            comando = enviar_comando(self.campainha, 'tocar', self.dono)
            self.sincronizar()
            self.sincronizar({'resultados': [{'comando': comando.pk, 'ok': True, 'detalhe': enviado}]})
            comando.refresh_from_db()
            self.assertEqual((comando.status, comando.detalhe), ('executado', guardado))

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


class AlertaTests(BaseIot):
    def abertos(self):
        return list(Alerta.objects.filter(atendido_em__isnull=True).values_list('motivo', flat=True))

    def test_alerta_toca_e_o_botao_encerra(self):
        abrir_alerta(self.campainha, 'Chegou entrega', usuario=self.dono)
        resposta = self.sincronizar().json()
        self.assertEqual([c['acao'] for c in resposta['comandos']], ['tocar'])
        self.assertEqual(resposta['alertas_abertos'], 1)
        self.assertEqual(self.sincronizar({'eventos': [{'tipo': 'atendido'}]}).json()['alertas_abertos'], 0)
        alerta = Alerta.objects.get()
        self.assertEqual((alerta.atendido_como, alerta.atendido_por), ('botao', None))
        self.assertIsNotNone(alerta.atendido_em)

    def test_botao_encerra_todos_mas_so_do_proprio_aparelho(self):
        fundos = Aparelho.objects.create(nome='Fundos')
        abrir_alerta(self.campainha, 'A')
        abrir_alerta(self.campainha, 'B')
        abrir_alerta(fundos, 'C')
        self.sincronizar({'eventos': [{'tipo': 'atendido'}]})
        self.assertEqual(self.abertos(), ['C'])

    def test_botao_antigo_nao_encerra_alerta_novo(self):
        abrir_alerta(self.campainha, 'Novo')
        self.sincronizar({'eventos': [{'tipo': 'atendido', 'ha_segundos': 60}]})
        self.assertEqual(self.abertos(), ['Novo'])

    def test_reenvio_do_botao_nao_encerra_alerta_seguinte(self):
        self.sincronizar({'eventos': [{'tipo': 'atendido', 'id': 'b1'}]})
        abrir_alerta(self.campainha, 'Seguinte')
        self.sincronizar({'eventos': [{'tipo': 'atendido', 'id': 'b1'}]})
        self.assertEqual(self.abertos(), ['Seguinte'])

    def test_mesmo_motivo_aberto_toca_de_novo_sem_duplicar(self):
        for _ in range(2):
            abrir_alerta(self.campainha, 'Entrega')
            self.assertEqual(len(self.sincronizar().json()['comandos']), 1)
        self.assertEqual(self.abertos(), ['Entrega'])

    def test_atendido_antes_de_tocar_cancela_o_toque(self):
        abrir_alerta(self.campainha, 'Entrega')
        resposta = self.sincronizar({'eventos': [{'tipo': 'atendido'}]}).json()
        self.assertEqual((resposta['comandos'], self.abertos()), ([], []))
        self.assertEqual(Comando.objects.get().situacao, 'Cancelado')

    def test_tela_mostra_o_alerta_mais_recente_e_volta_ao_normal(self):
        self.assertEqual(self.sincronizar().json()['mensagem'], '')
        abrir_alerta(self.campainha, 'Chegou entrega')
        self.assertEqual(self.sincronizar().json()['mensagem'], 'Chegou entrega')
        self.assertEqual(self.sincronizar().json()['mensagem'], 'Chegou entrega')  # vem sempre, não uma vez só
        abrir_alerta(self.campainha, 'Reunião às 20h: não faltem!')
        self.assertEqual(self.sincronizar().json()['mensagem'], 'Reunião às 20h: não faltem!')
        self.assertEqual(self.sincronizar({'eventos': [{'tipo': 'atendido'}]}).json()['mensagem'], '')

    def test_mensagem_vai_numa_linha_e_com_limite(self):
        abrir_alerta(self.campainha, 'Atenc\u0327a\u0303o\n' + 'x' * 200)  # acentos soltos, como no macOS
        mensagem = self.sincronizar().json()['mensagem']
        self.assertTrue(mensagem.startswith('Atenção xxx'))
        self.assertLessEqual(len(mensagem), 80)
        abrir_alerta(self.campainha, ' ')
        self.assertEqual(self.sincronizar().json()['mensagem'], 'Alerta')

    def test_outra_origem_sem_usuario(self):
        with na_organizacao(self.org):
            alerta = abrir_alerta(self.campainha, 'Reunião em 10 minutos', origem='reunioes')
        self.assertEqual((alerta.origem, alerta.criado_por, alerta.organizacao), ('reunioes', None, self.org))

    def test_aparelho_que_nao_serve_para_alerta(self):
        with self.assertRaises(DadosInvalidos):
            abrir_alerta(Aparelho.objects.create(nome='Luz', tipo='interruptor'), 'X')
        self.assertEqual(Alerta.objects.count(), 0)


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
        self.sincronizar({'eventos': [{'tipo': 'atendido'}]})
        for endereco in ('/iot/', '/iot/?parcial=1'):
            pagina = self.client.get(endereco)
            self.assertContains(pagina, 'Botão apertado')
            self.assertContains(pagina, 'Conectado')
        self.assertNotContains(pagina, '<html')

    def test_comando_direto_pela_tela(self):
        luz = Aparelho.objects.create(nome='Luz', tipo='interruptor')
        endereco = reverse('iot_comandar', args=[luz.pk])
        resposta = self.client.post(endereco, {'acao': 'ligar', 'voltar': 'https://malicioso.example/'})
        self.assertRedirects(resposta, '/iot/')
        self.assertEqual(Comando.objects.get().criado_por, self.dono)
        self.client.post(endereco, {'acao': 'explodir'})
        Aparelho.objects.update(ativo=False)
        self.client.post(endereco, {'acao': 'desligar'})
        self.assertEqual(Comando.objects.count(), 1)

    def test_campainha_so_toca_por_alerta(self):
        self.client.post(reverse('iot_comandar', args=[self.campainha.pk]), {'acao': 'tocar'})
        self.assertEqual(Comando.objects.count(), 0)

    def test_abrir_e_atender_alerta_pela_tela(self):
        self.client.post(reverse('iot_novo_alerta'), {'motivo': 'Chegou entrega', 'aparelho': self.campainha.pk})
        alerta = Alerta.objects.get()
        self.assertContains(self.client.get('/iot/?parcial=1'), 'aria-label="Atender: Chegou entrega"')
        self.client.post(reverse('iot_atender_alerta', args=[alerta.pk]))
        alerta.refresh_from_db()
        self.assertEqual((alerta.atendido_como, alerta.atendido_por), ('sistema', self.dono))
        self.assertContains(self.client.get('/iot/'), 'No sistema, por dono')

    def test_alerta_sem_motivo_nao_abre(self):
        self.client.post(reverse('iot_novo_alerta'), {'motivo': ' ', 'aparelho': self.campainha.pk})
        self.assertEqual((Alerta.objects.count(), Comando.objects.count()), (0, 0))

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
        alerta = abrir_alerta(self.campainha, 'Entrega')
        self.entrar(acesso_iot_visualizar=True)
        pagina = self.client.get('/iot/')
        self.assertContains(pagina, 'Entrega')
        self.assertNotContains(pagina, '<form method="post" action="/iot/')
        self.assertNotContains(self.client.get(self.campainha.get_absolute_url()), 'Trocar a chave')
        self.assertEqual(self.client.get(reverse('iot_novo_aparelho')).status_code, 403)
        enderecos = [reverse(r, args=[self.campainha.pk]) for r in ('iot_comandar', 'iot_trocar_chave', 'iot_aparelho')]
        enderecos += [reverse('iot_novo_alerta'), reverse('iot_atender_alerta', args=[alerta.pk])]
        for endereco in enderecos:
            self.assertEqual(self.client.post(endereco, {'motivo': 'X'}).status_code, 403, endereco)
        alerta.refresh_from_db()
        self.assertIsNone(alerta.atendido_em)

    def test_quem_edita_abre_alerta(self):
        self.entrar(acesso_iot_editar=True)
        self.assertContains(self.client.get('/iot/'), 'Novo alerta')
        self.client.post(reverse('iot_novo_alerta'), {'motivo': 'Entrega', 'aparelho': self.campainha.pk})
        self.assertEqual(Comando.objects.get().acao, 'tocar')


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
        self.assertEqual(self.sincronizar({'eventos': [{'tipo': 'atendido'}]}, chave=self.chave_verde).status_code, 200)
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
        alerta = abrir_alerta(self.campainha, 'Da Portão')
        self.assertNotContains(self.client.get('/iot/'), 'Da Portão')
        self.assertEqual(self.client.post(reverse('iot_atender_alerta', args=[alerta.pk])).status_code, 404)
        self.client.post(reverse('iot_novo_alerta'), {'motivo': 'Invasão', 'aparelho': self.campainha.pk})
        self.assertEqual(Alerta.objects.count(), 1)
