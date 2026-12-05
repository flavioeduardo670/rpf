"""Proteção jurídica da loja: páginas legais, aceite no cadastro, meia-entrada e direitos LGPD."""
import json
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User

from core.models import Organizacao, PedidoIngressoRock, PerfilCliente
from core.services.ingressos import registrar_entrada
from core.services.rock import confirmar_pagamento_pedido
from modulos.rock.legal import TERMOS_VERSAO

from .tests_loja import CADASTRO, COBRANCA, LojaTestCase


class PaginasLegaisTests(LojaTestCase):
    def test_paginas_mostram_quem_vende_e_as_regras(self):
        Organizacao.objects.update(razao_social='Associação Portão', documento='12.345.678/0001-90',
                                   endereco_publico='Rua A, 10', cidade='Ouro Preto', email_contato='contato@example.com')
        termos = self.client.get(self.url('loja_termos'))
        for trecho in ('Associação Portão', '12.345.678/0001-90', 'Rua A, 10, Ouro Preto', 'id="reembolso"',
                       '7 dias', '48 horas antes', 'Lei 12.933/2013', 'maiores de 18 anos'):
            self.assertContains(termos, trecho, msg_prefix=trecho)
        privacidade = self.client.get(self.url('loja_privacidade'))
        for trecho in ('Controlador', 'Operador', 'id="cookies"', 'sessionid', 'contato@example.com', 'ANPD'):
            self.assertContains(privacidade, trecho, msg_prefix=trecho)

    def test_rodape_em_todas_as_paginas_da_loja(self):
        vitrine = self.client.get(self.url('loja_vitrine'))
        self.assertContains(vitrine, self.url('loja_termos'))
        self.assertContains(vitrine, self.url('loja_privacidade'))
        self.assertContains(vitrine, 'só os cookies necessários')


class AceiteNoCadastroTests(LojaTestCase):
    def test_sem_aceite_nao_cria_conta(self):
        dados = {k: v for k, v in CADASTRO.items() if k != 'aceite'}
        resposta = self.client.post(self.url('loja_cadastro'), dados)
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'é preciso aceitar')
        self.assertFalse(User.objects.filter(username='carla@example.com').exists())

    def test_aceite_fica_registrado_com_a_versao(self):
        self.cadastrar()
        perfil = PerfilCliente.objects.get()
        self.assertIsNotNone(perfil.termos_aceitos_em)
        self.assertEqual(perfil.termos_versao, TERMOS_VERSAO)


class MeiaEntradaTests(LojaTestCase):
    @patch('modulos.rock.loja.criar_cobranca_pix', return_value=COBRANCA)
    def test_lote_de_meia_na_loja_no_ingresso_e_na_portaria(self, _pix):
        meia = self.lote.__class__.objects.create(rock_evento=self.rock, nome='Meia', quantidade_total=20,
                                                  preco=Decimal('15.00'), meia_entrada=True)
        self.assertContains(self.client.get(self.url('loja_evento', evento_id=self.rock.pk)), 'meia-entrada (documento na entrada)')
        self.cadastrar()
        self.client.post(self.url('loja_evento', evento_id=self.rock.pk), {'lote': meia.pk, 'nome_1': 'Carla Dias'})
        pedido = PedidoIngressoRock.objects.get()
        confirmar_pagamento_pedido(pedido)
        ingresso = pedido.ingressos.get()
        self.assertContains(self.client.get(self.url('loja_ingresso', codigo=ingresso.codigo)), 'Meia-entrada')
        self.assertIn('MEIA-ENTRADA', registrar_entrada(self.rock, texto=ingresso.codigo)['mensagem'])

    def test_cota_de_40_por_cento(self):
        self.assertEqual(self.rock.cota_meia_entrada['falta'], 20)  # 50 inteiras, 0 de meia
        self.lote.__class__.objects.create(rock_evento=self.rock, nome='Meia', quantidade_total=40, preco=Decimal('15.00'), meia_entrada=True)
        self.assertEqual(self.rock.cota_meia_entrada, {'total': 90, 'meia': 40, 'minimo': 36, 'falta': 0})


class DireitosDoTitularTests(LojaTestCase):
    def setUp(self):
        super().setUp()
        self.cadastrar()
        self.cliente = User.objects.get(username='carla@example.com')

    def test_baixar_meus_dados(self):
        resposta = self.client.post(self.url('loja_conta'), {'acao': 'baixar_dados'})
        self.assertEqual(resposta['Content-Type'], 'application/json; charset=utf-8')
        dados = json.loads(resposta.content)
        self.assertEqual(dados['conta']['email'], 'carla@example.com')
        self.assertEqual(dados['perfil']['cpf'], '52998224725')
        self.assertEqual(dados['perfil']['termos_versao'], TERMOS_VERSAO)

    def test_excluir_conta_apaga_dados_pessoais_e_guarda_compras_pagas(self):
        passado = date.today() - timedelta(days=30)
        self.rock.data = passado
        self.rock.save(update_fields=['data'])
        pago = PedidoIngressoRock.objects.create(rock_evento=self.rock, lote=self.lote, usuario=self.cliente, nome_comprador='Carla Dias',
                                                 email='carla@example.com', cpf='52998224725', quantidade=1, valor_total=Decimal('30'), status='pago')
        self.assertContains(self.client.post(self.url('loja_conta'), {'acao': 'excluir_conta', 'confirmacao': 'nao'}, follow=True), 'digite EXCLUIR')
        resposta = self.client.post(self.url('loja_conta'), {'acao': 'excluir_conta', 'confirmacao': 'excluir'})
        self.assertRedirects(resposta, self.url('loja_vitrine'))
        self.cliente.refresh_from_db()
        perfil = PerfilCliente.objects.get(usuario=self.cliente)
        self.assertFalse(self.cliente.is_active)
        self.assertEqual((self.cliente.email, self.cliente.first_name), ('', ''))
        self.assertNotIn('carla', self.cliente.username)
        self.assertEqual((perfil.telefone, perfil.foto), ('', None))
        self.assertNotEqual(perfil.cpf, '52998224725')
        self.assertTrue(PedidoIngressoRock.objects.filter(pk=pago.pk).exists())  # prazo legal
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_nao_exclui_com_ingresso_pago_para_evento_futuro(self):
        PedidoIngressoRock.objects.create(rock_evento=self.rock, lote=self.lote, usuario=self.cliente, nome_comprador='Carla Dias',
                                          quantidade=1, valor_total=Decimal('30'), status='pago')
        resposta = self.client.post(self.url('loja_conta'), {'acao': 'excluir_conta', 'confirmacao': 'EXCLUIR'}, follow=True)
        self.assertContains(resposta, 'ingresso pago para um evento que ainda vai acontecer')
        self.cliente.refresh_from_db()
        self.assertTrue(self.cliente.is_active)
