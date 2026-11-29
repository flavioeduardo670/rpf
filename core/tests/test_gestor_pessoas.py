"""Gestor cadastra pessoas, muda papéis e tira acessos; qualquer pessoa troca a própria senha."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import AcessoUsuario, Morador, Organizacao, Vinculo

SENHA = 'Portao#2026-forte'


class PessoasDaOrganizacaoTests(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        self.gestor = User.objects.create_user('gestora', password='x')
        Vinculo.objects.filter(usuario=self.gestor).update(papel='gestor')
        self.client.force_login(self.gestor)

    def _criar(self, **extra):
        dados = {'acao': 'criar', 'nome': 'Bia Souza', 'username': 'bia', 'email': 'bia@example.com',
                 'senha': SENHA, 'papel': 'membro', 'e_membro': 'on'}
        dados.update(extra)
        return self.client.post(reverse('pessoas_da_organizacao'), dados)

    def test_cadastra_login_vinculo_e_membro(self):
        self.assertRedirects(self._criar(), reverse('pessoas_da_organizacao'))
        bia = User.objects.get(username='bia')
        self.assertTrue(bia.check_password(SENHA))
        self.assertEqual(Vinculo.objects.get(usuario=bia).organizacao, self.org)
        self.assertEqual(Morador.objects.get(user=bia).nome, 'Bia Souza')
        # A pessoa nova entra e não é gestora.
        self.client.logout()
        self.assertTrue(self.client.login(username='bia', password=SENHA))
        self.assertEqual(self.client.get(reverse('pessoas_da_organizacao')).status_code, 403)

    def test_visitante_e_gestor(self):
        self._criar(username='visita', e_membro='', papel='gestor')
        visita = User.objects.get(username='visita')
        self.assertFalse(Morador.objects.filter(user=visita).exists())
        self.assertTrue(AcessoUsuario.objects.filter(user=visita).exists())
        self.assertEqual(Vinculo.objects.get(usuario=visita).papel, 'gestor')

    def test_login_repetido_e_senha_fraca(self):
        User.objects.create_user('ocupado', password='x')
        resposta = self._criar(username='Ocupado')
        self.assertContains(resposta, 'Esse login já existe')
        resposta = self._criar(username='novo', senha='123')
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(User.objects.filter(username='novo').exists())

    def test_muda_papel_e_tira_acesso(self):
        self._criar()
        bia = User.objects.get(username='bia')
        vinculo = Vinculo.objects.get(usuario=bia)
        self.client.post(reverse('pessoas_da_organizacao'), {'acao': 'papel', 'vinculo': vinculo.pk, 'papel': 'gestor'})
        vinculo.refresh_from_db()
        self.assertEqual(vinculo.papel, 'gestor')
        self.client.post(reverse('pessoas_da_organizacao'), {'acao': 'remover', 'vinculo': vinculo.pk})
        self.assertFalse(Vinculo.objects.filter(usuario=bia).exists())
        self.assertTrue(Morador.objects.filter(nome='Bia Souza', user__isnull=True).exists())  # histórico fica

    def test_nao_mexe_no_proprio_papel(self):
        meu = Vinculo.objects.get(usuario=self.gestor)
        self.client.post(reverse('pessoas_da_organizacao'), {'acao': 'remover', 'vinculo': meu.pk})
        self.client.post(reverse('pessoas_da_organizacao'), {'acao': 'papel', 'vinculo': meu.pk, 'papel': 'membro'})
        meu.refresh_from_db()
        self.assertEqual(meu.papel, 'gestor')

    def test_nao_alcanca_outra_organizacao(self):
        verde = Organizacao.objects.create(nome='Casa Verde', nome_curto='CV', slug='casa-verde')
        outra = User.objects.create_user('outra', password='x')
        Vinculo.objects.filter(usuario=outra).delete()
        vinculo_verde = Vinculo.objects.create(usuario=outra, organizacao=verde)
        self.client.post(reverse('pessoas_da_organizacao'), {'acao': 'remover', 'vinculo': vinculo_verde.pk})
        self.assertTrue(Vinculo.objects.filter(pk=vinculo_verde.pk).exists())
        self.assertNotContains(self.client.get(reverse('pessoas_da_organizacao')), 'outra')


class TrocarSenhaTests(TestCase):
    def test_qualquer_pessoa_troca_a_propria_senha(self):
        User.objects.create_user('ana', password='senha-antiga-123')
        self.client.login(username='ana', password='senha-antiga-123')
        self.assertContains(self.client.get(reverse('perfil')), reverse('trocar_senha'))
        resposta = self.client.post(reverse('trocar_senha'), {
            'old_password': 'senha-antiga-123', 'new_password1': SENHA, 'new_password2': SENHA,
        })
        self.assertRedirects(resposta, reverse('senha_trocada'))
        self.assertTrue(User.objects.get(username='ana').check_password(SENHA))
