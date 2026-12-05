"""Conta do cliente da loja: entrar sem senha (link no email), ficar conectado, dados salvos e a lista da equipe."""
import re
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from core.models import LoteIngressoRock, Morador, Organizacao, PedidoIngressoRock, PerfilCliente, RockEvento
from core.services.clientes_loja import DURACAO_SESSAO_CLIENTE, pessoas_frequentes

CADASTRO = {'nome': 'Carla  Dias', 'email': 'carla@example.com', 'telefone': '31 99999-0000', 'cpf': '529.982.247-25', 'aceite': 'on'}
COBRANCA = {'txid': 'RPF00000001', 'payload_pix': '00020126PIXTESTE', 'status_gateway': 'pendente'}


class ContaTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.org = Organizacao.objects.get()
        self.rock = RockEvento.objects.create(nome='Pôr do Samba', tipo='nosso', data=date.today() + timedelta(days=30))
        self.lote = LoteIngressoRock.objects.create(rock_evento=self.rock, nome='Casal', quantidade_total=50, preco=Decimal('70.00'))

    def url(self, nome, **kwargs):
        return reverse(nome, kwargs={'org': self.org.slug, **kwargs})

    def cadastrar(self, **extra):
        return self.client.post(self.url('loja_cadastro'), {**CADASTRO, **extra})

    def link_do_email(self):
        return re.search(r'https?://\S+/entrar/link/\S+/', mail.outbox[-1].body).group(0)


class CadastroEConexaoTests(ContaTestCase):
    def test_cadastro_sem_senha_fica_conectado_um_ano(self):
        self.cadastrar()
        cliente = User.objects.get(username='carla@example.com')
        self.assertFalse(cliente.has_usable_password())
        self.assertEqual((cliente.first_name, cliente.last_name), ('Carla', 'Dias'))
        self.assertEqual(PerfilCliente.objects.get(usuario=cliente).organizacao_origem, self.org)
        self.assertEqual(self.client.session.get_expiry_age(), DURACAO_SESSAO_CLIENTE)

    def test_cadastro_com_senha_exige_confirmacao(self):
        resposta = self.cadastrar(senha='Ingresso#2026', senha_confirmacao='outra')
        self.assertContains(resposta, 'As senhas não são iguais')
        self.cadastrar(senha='Ingresso#2026', senha_confirmacao='Ingresso#2026')
        self.assertTrue(User.objects.get(username='carla@example.com').check_password('Ingresso#2026'))


class LinkNoEmailTests(ContaTestCase):
    def setUp(self):
        super().setUp()
        self.cadastrar()
        self.client.logout()
        mail.outbox.clear()

    def pedir_link(self, email='carla@example.com', **extra):
        return self.client.post(self.url('loja_entrar'), {'modo': 'link', 'email': email, **extra})

    def test_link_entra_uma_vez_e_volta_para_o_evento(self):
        destino = self.url('loja_evento', evento_id=self.rock.pk)
        self.assertContains(self.pedir_link('CARLA@example.com', next=destino), 'Enviamos um link')
        self.assertEqual(mail.outbox[0].to, ['carla@example.com'])
        link = self.link_do_email()

        # Abrir o link (ou o leitor de email abrir) não entra nem gasta o link.
        self.assertContains(self.client.get(link), 'Toque para entrar')
        self.assertNotIn('_auth_user_id', self.client.session)
        resposta = self.client.post(link)
        self.assertRedirects(resposta, destino)
        self.assertEqual(self.client.session.get_expiry_age(), DURACAO_SESSAO_CLIENTE)

        # Usado uma vez: não vale de novo.
        self.client.logout()
        resposta = self.client.post(link, follow=True)
        self.assertContains(resposta, 'venceu ou já foi usado')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_email_sem_conta_recebe_convite_e_a_tela_e_igual(self):
        resposta = self.pedir_link('novo@example.com')
        self.assertContains(resposta, 'Enviamos um link')
        self.assertIn('ainda não tem cadastro', mail.outbox[0].body)
        self.assertNotIn('/entrar/link/', mail.outbox[0].body)

    def test_um_email_por_minuto(self):
        self.pedir_link()
        self.assertContains(self.pedir_link(), 'Acabamos de mandar')
        self.assertEqual(len(mail.outbox), 1)

    def test_link_falso_ou_de_conta_da_equipe(self):
        resposta = self.client.get(self.url('loja_link_entrar', token='falso'), follow=True)
        self.assertContains(resposta, 'venceu ou já foi usado')
        User.objects.create_user('equipe@example.com', email='equipe@example.com', password='x')
        self.pedir_link('equipe@example.com')
        self.assertNotIn('/entrar/link/', mail.outbox[-1].body)

    def test_senha_continua_valendo(self):
        cliente = User.objects.get(username='carla@example.com')
        cliente.set_password('Ingresso#2026')
        cliente.save()
        resposta = self.client.post(self.url('loja_entrar'), {'modo': 'senha', 'email': 'carla@example.com', 'senha': 'Ingresso#2026'})
        self.assertRedirects(resposta, self.url('loja_vitrine'))
        self.assertEqual(self.client.session.get_expiry_age(), DURACAO_SESSAO_CLIENTE)


class CompraComDadosSalvosTests(ContaTestCase):
    @patch('modulos.rock.loja.criar_cobranca_pix', return_value=COBRANCA)
    def test_compra_comecada_sem_login_volta_preenchida(self, _pix):
        url_evento = self.url('loja_evento', evento_id=self.rock.pk)
        resposta = self.client.post(url_evento, {'lote': self.lote.pk, 'nome_1': 'Carla Dias', 'nome_2': 'Bruno'})
        self.assertTrue(resposta['Location'].startswith(self.url('loja_entrar')))
        self.cadastrar(next=url_evento)
        pagina = self.client.get(url_evento)
        self.assertContains(pagina, '"Bruno"')
        self.assertContains(pagina, f'value="{self.lote.pk}" selected')
        # Só uma vez: depois a página volta ao normal.
        self.assertNotContains(self.client.get(url_evento), '"Bruno"')

    def test_pessoas_que_ja_foram_aparecem_para_escolher(self):
        self.cadastrar()
        cliente = User.objects.get(username='carla@example.com')
        for nomes, status in ((['Carla Dias', 'João Silva'], 'pago'), (['João  Silva', 'Bia'], 'estornado'), (['Zeca'], 'aguardando_pagamento')):
            PedidoIngressoRock.objects.create(rock_evento=self.rock, lote=self.lote, usuario=cliente, nome_comprador='Carla Dias',
                                              nomes_ingressos=nomes, quantidade=len(nomes), valor_total=Decimal('10'), status=status)
        self.assertEqual(pessoas_frequentes(cliente), ['João Silva', 'Bia'])
        pagina = self.client.get(self.url('loja_evento', evento_id=self.rock.pk))
        self.assertContains(pagina, 'data-pessoa="João Silva"')
        self.assertNotContains(pagina, 'data-pessoa="Zeca"')


class MinhaContaTests(ContaTestCase):
    def setUp(self):
        super().setUp()
        self.cadastrar()

    def test_editar_dados_e_criar_senha(self):
        url = self.url('loja_conta')
        self.assertContains(self.client.get(url), 'Criar senha')
        self.client.post(url, {'acao': 'dados', 'nome': 'Carla Dias Souza', 'email': 'carla.nova@example.com', 'telefone': '31 98888-0000', 'cpf': '52998224725'})
        cliente = User.objects.get(pk=User.objects.get(email='carla.nova@example.com').pk)
        self.assertEqual((cliente.username, cliente.last_name, cliente.perfil_cliente.telefone), ('carla.nova@example.com', 'Dias Souza', '31 98888-0000'))
        self.client.post(url, {'acao': 'senha', 'new_password1': 'Samba#Junho27', 'new_password2': 'Samba#Junho27'})
        cliente.refresh_from_db()
        self.assertTrue(cliente.check_password('Samba#Junho27'))
        self.assertIn('_auth_user_id', self.client.session)  # continua conectado

    def test_cpf_e_email_de_outra_conta(self):
        outro = User.objects.create_user('outro@example.com', email='outro@example.com')
        PerfilCliente.objects.create(usuario=outro, cpf='11144477735')
        resposta = self.client.post(self.url('loja_conta'), {'acao': 'dados', 'nome': 'Carla', 'email': 'outro@example.com', 'telefone': '1', 'cpf': '111.444.777-35'})
        self.assertContains(resposta, 'Este email já é de outra conta')
        self.assertContains(resposta, 'Este CPF já é de outra conta')

    def test_conta_exige_login(self):
        self.client.logout()
        self.assertTrue(self.client.get(self.url('loja_conta'))['Location'].startswith(self.url('loja_entrar')))

    def test_vitrine_json_traz_links_da_conta(self):
        loja = self.client.get(self.url('loja_vitrine_json')).json()['loja']
        self.assertTrue(loja['url_conta'].endswith(self.url('loja_conta')))
        self.assertTrue(loja['url_cadastro'].endswith(self.url('loja_cadastro')))

    def test_visual_da_festa(self):
        Organizacao.objects.filter(pk=self.org.pk).update(tema_loja='por_do_samba')
        pagina = self.client.get(self.url('loja_conta'))
        self.assertContains(pagina, 'loja-tema-por-do-samba')
        self.assertContains(pagina, 'por-do-samba/tema.css')


class ClientesDaEquipeTests(ContaTestCase):
    def test_lista_busca_e_exporta(self):
        self.cadastrar()
        cliente = User.objects.get(username='carla@example.com')
        PedidoIngressoRock.objects.create(rock_evento=self.rock, lote=self.lote, usuario=cliente, nome_comprador='Carla Dias',
                                          nomes_ingressos=['Carla Dias'], quantidade=1, valor_total=Decimal('70.00'), status='pago')
        self.client.logout()
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        url = reverse('clientes_loja')
        pagina = self.client.get(url)
        self.assertContains(pagina, 'Carla Dias')
        self.assertContains(pagina, '***.982.247-**')
        self.assertContains(pagina, 'R$&nbsp;70,00')
        self.assertNotContains(self.client.get(url + '?q=ninguem'), 'Carla Dias')
        self.assertContains(self.client.get(url + '?q=99999'), 'Carla Dias')
        csv = self.client.get(url + '?formato=csv')
        self.assertEqual(csv['Content-Type'], 'text/csv; charset=utf-8')
        self.assertIn('52998224725', csv.content.decode('utf-8'))

    def test_quem_so_ve_nao_exporta(self):
        so_ve = User.objects.create_user('ve', password='x')
        Morador.objects.create(nome='Vê', user=so_ve, acesso_rock_visualizar=True)
        self.client.force_login(so_ve)
        self.assertNotContains(self.client.get(reverse('clientes_loja')), 'Exportar planilha')
        self.assertEqual(self.client.get(reverse('clientes_loja') + '?formato=csv').status_code, 403)
