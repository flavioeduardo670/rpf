"""Loja de ingressos: cadastro do cliente, compra com um nome por ingresso, PIX, ingresso com QR Code e email."""
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import AcessoUsuario, IngressoRock, LoteIngressoRock, Organizacao, PedidoIngressoRock, PerfilCliente, RockEvento, Vinculo
from core.services.rock import confirmar_pagamento_pedido

COBRANCA = {'txid': 'RPF00000001', 'payload_pix': '00020126PIXTESTE', 'status_gateway': 'pendente'}
CADASTRO = {
    'nome': 'Carla Dias', 'email': 'Carla@Example.com', 'telefone': '31 99999-0000', 'cpf': '529.982.247-25', 'aceite': 'on',
    'senha': 'Ingresso#2026', 'senha_confirmacao': 'Ingresso#2026',
}


class LojaTestCase(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        self.slug = self.org.slug
        futuro = date.today() + timedelta(days=10)
        self.rock = RockEvento.objects.create(nome='Rock Junino', tipo='nosso', data=futuro)
        self.lote = LoteIngressoRock.objects.create(rock_evento=self.rock, nome='1º lote', quantidade_total=50, preco=Decimal('30.00'))
        RockEvento.objects.create(nome='Aluguel da casa', tipo='aluguel', data=futuro)
        passado = RockEvento.objects.create(nome='Rock Antigo', tipo='nosso', data=date.today() - timedelta(days=5))
        LoteIngressoRock.objects.create(rock_evento=passado, nome='único', quantidade_total=10, preco=Decimal('10.00'))

    def url(self, nome, **kwargs):
        return reverse(nome, kwargs={'org': self.slug, **kwargs})

    def cadastrar(self, **extra):
        return self.client.post(self.url('loja_cadastro'), {**CADASTRO, **extra})


class CadastroClienteTests(LojaTestCase):
    def test_cliente_fica_fora_das_organizacoes(self):
        self.assertRedirects(self.cadastrar(), self.url('loja_vitrine'))
        cliente = User.objects.get(username='carla@example.com')
        self.assertEqual(PerfilCliente.objects.get(usuario=cliente).cpf, '52998224725')
        self.assertFalse(Vinculo.objects.filter(usuario=cliente).exists())
        self.assertFalse(AcessoUsuario.todas_as_organizacoes.filter(user=cliente).exists())
        # Logado, mas o sistema interno manda de volta para a loja.
        self.assertRedirects(self.client.get(reverse('home')), '/ingressos/', fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse('financeiro')), '/ingressos/', fetch_redirect_response=False)

    def test_cpf_invalido_e_email_repetido(self):
        self.assertContains(self.cadastrar(cpf='111.111.111-11'), 'CPF inválido')
        self.cadastrar()
        self.client.logout()
        self.assertContains(self.cadastrar(cpf='111.444.777-35'), 'já tem cadastro')

    def test_entrar_com_email(self):
        self.cadastrar()
        self.client.logout()
        resposta = self.client.post(self.url('loja_entrar'), {'email': 'CARLA@example.com', 'senha': CADASTRO['senha']})
        self.assertRedirects(resposta, self.url('loja_vitrine'))


class VitrineEComprasTests(LojaTestCase):
    def test_vitrine_so_com_proximos_eventos_proprios(self):
        resposta = self.client.get(self.url('loja_vitrine'))
        self.assertContains(resposta, 'Rock Junino')
        self.assertNotContains(resposta, 'Aluguel da casa')
        self.assertNotContains(resposta, 'Rock Antigo')

    def test_comprar_exige_conta(self):
        resposta = self.client.post(self.url('loja_evento', evento_id=self.rock.pk), {'lote': self.lote.pk, 'nome_1': 'Ana'})
        self.assertTrue(resposta['Location'].startswith(self.url('loja_entrar')))

    @patch('modulos.rock.loja.criar_cobranca_pix', return_value=COBRANCA)
    def test_compra_pagamento_ingressos_e_email(self, _pix):
        self.cadastrar()
        resposta = self.client.post(self.url('loja_evento', evento_id=self.rock.pk), {
            'lote': self.lote.pk, 'nome_1': 'Carla Dias', 'nome_2': '  João   Silva ',
        })
        pedido = PedidoIngressoRock.objects.get()
        self.assertRedirects(resposta, self.url('loja_pedido', pedido_id=pedido.pk))
        self.assertEqual(pedido.nomes_ingressos, ['Carla Dias', 'João Silva'])
        self.assertEqual(pedido.valor_total, Decimal('60.00'))
        self.assertEqual((pedido.email, pedido.cpf), ('carla@example.com', '52998224725'))
        self.assertContains(self.client.get(self.url('loja_pedido', pedido_id=pedido.pk)), 'PIX copia e cola')

        with self.captureOnCommitCallbacks(execute=True):
            confirmar_pagamento_pedido(pedido)

        ingressos = list(IngressoRock.objects.filter(pedido=pedido).order_by('id'))
        self.assertEqual([i.nome for i in ingressos], ['Carla Dias', 'João Silva'])
        self.assertTrue(all(len(i.codigo) == 32 and i.quantidade_ingressos == 1 for i in ingressos))
        self.lote.refresh_from_db()
        self.assertEqual(self.lote.quantidade_vendida, 2)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['carla@example.com'])
        self.assertEqual(len(mail.outbox[0].attachments), 2)
        self.assertIn('Pagamento confirmado', mail.outbox[0].body)
        pedido.refresh_from_db()
        self.assertIsNotNone(pedido.email_enviado_em)

        self.assertContains(self.client.get(self.url('loja_meus_ingressos')), 'João Silva')
        self.assertContains(self.client.get(self.url('loja_ingresso', codigo=ingressos[0].codigo)), 'Carla Dias')
        qr = self.client.get(self.url('loja_ingresso_qr', codigo=ingressos[0].codigo))
        self.assertEqual(qr['Content-Type'], 'image/png')

        # Confirmar de novo (webhook repetido) não duplica ingressos nem email.
        with self.captureOnCommitCallbacks(execute=True):
            confirmar_pagamento_pedido(pedido)
        self.assertEqual(IngressoRock.objects.filter(pedido=pedido).count(), 2)
        self.assertEqual(len(mail.outbox), 1)

    @patch('modulos.rock.loja.criar_cobranca_pix', return_value=COBRANCA)
    def test_pedido_de_outro_cliente_nao_abre(self, _pix):
        self.cadastrar()
        self.client.post(self.url('loja_evento', evento_id=self.rock.pk), {'lote': self.lote.pk, 'nome_1': 'Carla'})
        pedido = PedidoIngressoRock.objects.get()
        self.client.logout()
        self.cadastrar(email='outro@example.com', cpf='111.444.777-35')
        self.assertEqual(self.client.get(self.url('loja_pedido', pedido_id=pedido.pk)).status_code, 404)

    def test_mais_ingressos_que_o_lote_tem(self):
        self.cadastrar()
        self.lote.quantidade_total = 1
        self.lote.save()
        resposta = self.client.post(self.url('loja_evento', evento_id=self.rock.pk), {'lote': self.lote.pk, 'nome_1': 'A', 'nome_2': 'B'})
        self.assertContains(resposta, 'Só restam 1 ingressos')

    def test_loja_some_com_modulo_desligado(self):
        Organizacao.objects.update(modulos=['moradores', 'financeiro'])
        self.assertEqual(self.client.get(self.url('loja_vitrine')).status_code, 404)


class LojaComVariasOrganizacoesTests(LojaTestCase):
    def test_cliente_usa_a_loja_mesmo_com_varias_organizacoes(self):
        Organizacao.objects.create(nome='Casa Verde', nome_curto='CV', slug='casa-verde')
        self.cadastrar()
        self.assertEqual(self.client.get(self.url('loja_vitrine')).status_code, 200)
        self.assertEqual(self.client.get(reverse('home')).status_code, 302)  # não cai na tela "sem organização"


@override_settings(LOJA_HOSTS={'ingressos.exemplo.com.br': 'portao-dos-fundos'}, ALLOWED_HOSTS=['ingressos.exemplo.com.br', 'testserver'])
class LojaPorSubdominioTests(LojaTestCase):
    def test_subdominio_abre_a_loja(self):
        resposta = self.client.get('/', HTTP_HOST='ingressos.exemplo.com.br')
        self.assertContains(resposta, 'Rock Junino')
        resposta = self.client.get(f'/evento/{self.rock.pk}/', HTTP_HOST='ingressos.exemplo.com.br')
        self.assertContains(resposta, 'Comprar ingressos')


class PixIndisponivelTests(LojaTestCase):
    @patch('modulos.rock.loja.criar_cobranca_pix', return_value={'txid': 'RPF1', 'payload_pix': '', 'status_gateway': ''})
    def test_sem_pix_nao_cria_pedido(self, _pix):
        self.cadastrar()
        resposta = self.client.post(self.url('loja_evento', evento_id=self.rock.pk), {'lote': self.lote.pk, 'nome_1': 'Carla'}, follow=True)
        self.assertContains(resposta, 'Não foi possível gerar o PIX')
        self.assertFalse(PedidoIngressoRock.objects.exists())


class VitrineJsonTests(LojaTestCase):
    """O site da festa (página estática) lê os lotes daqui."""

    def test_lista_proximos_rocks_com_lotes(self):
        LoteIngressoRock.objects.create(rock_evento=self.rock, nome='Casal', quantidade_total=5, quantidade_vendida=5, preco=Decimal('50.00'))
        resposta = self.client.get(self.url('loja_vitrine_json'))
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta['Access-Control-Allow-Origin'], '*')
        dados = resposta.json()
        self.assertEqual([evento['nome'] for evento in dados['eventos']], ['Rock Junino'])
        evento = dados['eventos'][0]
        self.assertTrue(evento['url_compra'].endswith(self.url('loja_evento', evento_id=self.rock.pk)))
        self.assertTrue(evento['url_compra'].startswith('http'))
        self.assertEqual(evento['lotes'], [
            {'id': self.lote.pk, 'nome': '1º lote', 'preco': '30.00', 'meia_entrada': False, 'disponivel': 50, 'esgotado': False},
            {'id': evento['lotes'][1]['id'], 'nome': 'Casal', 'preco': '50.00', 'meia_entrada': False, 'disponivel': 0, 'esgotado': True},
        ])

    def test_filtra_um_evento(self):
        outro = RockEvento.objects.create(nome='Pôr do Samba', tipo='nosso', data=date.today() + timedelta(days=20))
        dados = self.client.get(self.url('loja_vitrine_json'), {'evento': outro.pk}).json()
        self.assertEqual([evento['nome'] for evento in dados['eventos']], ['Pôr do Samba'])
        self.assertEqual(dados['eventos'][0]['lotes'], [])

    def test_link_do_site_ja_escolhe_o_lote(self):
        caro = LoteIngressoRock.objects.create(rock_evento=self.rock, nome='Camarote', quantidade_total=5, preco=Decimal('90.00'))
        resposta = self.client.get(self.url('loja_evento', evento_id=self.rock.pk), {'lote': caro.pk})
        self.assertContains(resposta, f'value="{caro.pk}" selected')
