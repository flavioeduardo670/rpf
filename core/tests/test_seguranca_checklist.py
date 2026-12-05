"""Check-list de segurança: limite de senhas erradas e valores negativos."""
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from core.limite_login import MAX_TENTATIVAS, esta_bloqueado
from modulos.compras.forms import NotaFiscalForm
from modulos.financeiro.forms import AjusteMoradorForm
from modulos.rock.forms import LoteIngressoRockForm


class LimiteDeSenhasErradasTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        User.objects.create_user('ana', 'ana@example.com', 'senha-certa-123')

    def _login(self, senha, usuario='ana'):
        return self.client.post(reverse('login'), {'username': usuario, 'password': senha})

    def test_bloqueia_depois_de_muitas_senhas_erradas_mesmo_com_a_senha_certa(self):
        for _ in range(MAX_TENTATIVAS):
            self.assertEqual(self._login('errada').status_code, 200)
        self.assertTrue(esta_bloqueado('ana'))
        self.assertTrue(esta_bloqueado(' ANA '))  # maiúsculas/espaços não escapam
        resposta = self._login('senha-certa-123')
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'Muitas tentativas')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_acertar_antes_do_limite_zera_a_contagem(self):
        for _ in range(MAX_TENTATIVAS - 1):
            self._login('errada')
        self.assertEqual(self._login('senha-certa-123').status_code, 302)
        self.client.logout()
        self._login('errada')
        self.assertFalse(esta_bloqueado('ana'))

    def test_admin_tambem_respeita_o_limite(self):
        User.objects.create_superuser('dono', 'dono@example.com', 'senha-do-dono-123')
        for _ in range(MAX_TENTATIVAS):
            self.client.post(reverse('admin:login'), {'username': 'dono', 'password': 'x'})
        resposta = self.client.post(reverse('admin:login'), {'username': 'dono', 'password': 'senha-do-dono-123'})
        self.assertContains(resposta, 'Muitas tentativas')
        self.assertNotIn('_auth_user_id', self.client.session)


class SemValoresNegativosTests(TestCase):
    def test_lote_com_preco_negativo_e_recusado(self):
        form = LoteIngressoRockForm(data={'nome': 'Pista', 'quantidade_total': '10', 'preco': '-50'})
        self.assertFalse(form.is_valid())
        self.assertIn('preco', form.errors)
        self.assertEqual(form.fields['preco'].widget.attrs.get('min'), '0')

    def test_nota_e_ajuste_negativos_sao_recusados(self):
        self.assertIn('valor', NotaFiscalForm(data={'valor': '-10'}).errors)
        self.assertIn('valor', AjusteMoradorForm(data={'valor': '-1', 'tipo': 'extra'}).errors)

    def test_zero_continua_valendo(self):
        form = LoteIngressoRockForm(data={'nome': 'Cortesia', 'quantidade_total': '5', 'preco': '0'})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['preco'], Decimal('0'))
