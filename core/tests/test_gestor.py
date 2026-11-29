"""Papel de gestor: administrador local da própria organização."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import Morador, Organizacao, Vinculo
from core.services.pix_gateway import credenciais_mercado_pago


class GestorTests(TestCase):
    def setUp(self):
        self.portao = Organizacao.objects.get()
        self.gestor = User.objects.create_user('gestora', password='x')
        Vinculo.objects.filter(usuario=self.gestor).delete()
        Vinculo.objects.create(usuario=self.gestor, organizacao=self.portao, papel='gestor')
        Morador.objects.create(nome='Gestora', user=self.gestor)  # sem nenhuma permissão marcada
        self.membro = User.objects.create_user('membro', password='x')
        Vinculo.objects.get_or_create(usuario=self.membro, organizacao=self.portao)
        Morador.objects.create(nome='Membro', user=self.membro)

    def test_gestor_abre_administracao_e_todos_os_modulos(self):
        self.client.force_login(self.gestor)
        for rota in ('gerenciar_acessos', 'configurar_casa', 'configurar_formularios', 'minha_organizacao',
                     'financeiro', 'financeiro_aluguel', 'compras', 'almoxarifado', 'manutencao', 'rock',
                     'reunioes', 'calendario'):
            self.assertEqual(self.client.get(reverse(rota)).status_code, 200, rota)

    def test_menu_e_rodape_do_gestor(self):
        self.client.force_login(self.gestor)
        inicio = self.client.get(reverse('home'))
        self.assertContains(inicio, reverse('minha_organizacao'))
        self.assertContains(inicio, reverse('gerenciar_acessos'))
        self.assertContains(inicio, '>Financeiro</a>', html=False)
        self.assertNotContains(inicio, reverse('admin:index'))  # Admin do Django é só da plataforma

    def test_membro_comum_nao_administra(self):
        self.client.force_login(self.membro)
        for rota in ('gerenciar_acessos', 'configurar_casa', 'minha_organizacao'):
            self.assertEqual(self.client.get(reverse(rota)).status_code, 403, rota)
        self.assertNotContains(self.client.get(reverse('home')), f'href="{reverse("minha_organizacao")}"')

    def test_gestor_so_vale_na_propria_organizacao(self):
        verde = Organizacao.objects.create(nome='Casa Verde', nome_curto='CV', slug='casa-verde')
        Vinculo.objects.create(usuario=self.gestor, organizacao=verde)  # só membro lá
        self.client.force_login(self.gestor)
        self.client.post(reverse('trocar_organizacao'), {'organizacao': verde.pk})
        self.assertEqual(self.client.get(reverse('minha_organizacao')).status_code, 403)
        self.assertEqual(self.client.get(reverse('financeiro')).status_code, 403)


class MinhaOrganizacaoTests(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        gestor = User.objects.create_user('gestora', password='x')
        Vinculo.objects.filter(usuario=gestor).delete()
        Vinculo.objects.create(usuario=gestor, organizacao=self.org, papel='gestor')
        self.client.force_login(gestor)

    def _dados(self, **extra):
        dados = {
            'nome': 'República Portão dos Fundos', 'nome_curto': 'RPF', 'razao_social': '', 'documento': '',
            'cidade': 'Ouro Preto', 'nome_recebedor_pix': '', 'email_contato': '',
            'modulos': ['moradores', 'financeiro', 'compras', 'rock', 'calendario'],
        }
        dados.update(extra)
        return dados

    def test_salva_dados_modulos_e_vocabulario(self):
        resposta = self.client.post(reverse('minha_organizacao'), self._dados(
            termo_evento_singular='Festa', termo_evento_plural='Festas', termo_evento_genero='f',
        ))
        self.assertRedirects(resposta, reverse('minha_organizacao'))
        self.org.refresh_from_db()
        self.assertEqual(self.org.cidade, 'Ouro Preto')
        self.assertEqual(self.org.termos, {'evento': ['festa', 'festas', 'f']})
        self.assertNotIn('reunioes', self.org.modulos_ativos)
        self.assertEqual(self.org.slug, 'portao-dos-fundos')  # slug/segmento/tema não estão na tela
        self.assertContains(self.client.get(reverse('home')), 'Nenhuma festa marcada ainda')

    def test_termo_pela_metade_da_erro(self):
        resposta = self.client.post(reverse('minha_organizacao'), self._dados(termo_membro_singular='sócio'))
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'preencha singular, plural e gênero')

    def test_token_do_mercado_pago_fica_cifrado_e_escondido(self):
        self.client.post(reverse('minha_organizacao'), self._dados(novo_mercadopago_access_token='APP_USR-SEGREDO-123456'))
        self.org.refresh_from_db()
        self.assertEqual(self.org.mercadopago_access_token, 'APP_USR-SEGREDO-123456')
        self.assertNotIn('APP_USR-SEGREDO-123456', self.org.mercadopago_access_token_cifrado)
        self.assertEqual(credenciais_mercado_pago()[1], 'APP_USR-SEGREDO-123456')
        self.assertNotContains(self.client.get(reverse('minha_organizacao')), 'APP_USR-SEGREDO-123456')


class AutopreenchimentoDoNavegadorTests(TestCase):
    """O navegador não pode trocar o token do Mercado Pago pela senha de quem está logado."""

    def setUp(self):
        self.org = Organizacao.objects.get()
        self.org.mercadopago_access_token = 'APP_USR-TOKEN-ATUAL-123456'
        self.org.save()
        gestor = User.objects.create_user('gestora', password='x')
        Vinculo.objects.filter(usuario=gestor).update(papel='gestor')
        self.client.force_login(gestor)

    def _dados(self, **extra):
        dados = {'nome': self.org.nome, 'nome_curto': self.org.nome_curto, 'modulos': ['moradores', 'financeiro']}
        dados.update(extra)
        return dados

    def test_campos_pedem_para_o_navegador_nao_preencher(self):
        pagina = self.client.get(reverse('minha_organizacao'))
        self.assertContains(pagina, 'name="novo_mercadopago_access_token" autocomplete="new-password"', html=False)
        self.assertContains(pagina, 'name="novo_mercadopago_webhook_secret" autocomplete="new-password"', html=False)
        self.assertContains(pagina, 'name="email_contato" maxlength="254" autocomplete="off"', html=False)

    def test_senha_no_lugar_do_token_e_recusada(self):
        resposta = self.client.post(reverse('minha_organizacao'), self._dados(
            email_contato='Moedas', novo_mercadopago_access_token='minhasenha123', novo_mercadopago_webhook_secret='abc',
        ))
        self.assertContains(resposta, 'não parece um token do Mercado Pago')
        self.assertContains(resposta, 'não parece a assinatura secreta')
        self.org.refresh_from_db()
        self.assertEqual(self.org.mercadopago_access_token, 'APP_USR-TOKEN-ATUAL-123456')
