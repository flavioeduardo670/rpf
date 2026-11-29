"""Tema visual por organização: Portão com o boneco, demais clientes com o tema padrão."""
import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import Organizacao


class TemaPortaoTests(TestCase):
    def setUp(self):
        Organizacao.objects.update(tema='portao')
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))

    def test_portao_continua_com_boneco_logo_e_porta(self):
        inicio = self.client.get(reverse('home'))
        self.assertContains(inicio, 'core/boneco/marca-preto.svg')
        self.assertContains(inicio, 'class="rpf-quadriculado"')
        self.assertContains(inicio, 'rpf-transicao')
        self.assertContains(inicio, 'core/brand/favicon.svg')
        self.assertNotContains(inicio, 'core/tema/padrao/tema.css')


class TemaPadraoTests(TestCase):
    def setUp(self):
        Organizacao.objects.update(tema='padrao', nome='Casa Verde', nome_curto='CV')
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))

    def test_sem_nada_da_portao(self):
        for nome in ('home', 'financeiro', 'compras'):
            resposta = self.client.get(reverse(nome))
            self.assertEqual(resposta.status_code, 200, nome)
            self.assertNotContains(resposta, 'core/boneco/', msg_prefix=nome)
            self.assertNotContains(resposta, 'core/brand/', msg_prefix=nome)
            self.assertNotContains(resposta, 'rpf-quadriculado', msg_prefix=nome)
            self.assertNotContains(resposta, 'rpf-transicao', msg_prefix=nome)
            self.assertContains(resposta, 'core/tema/padrao/tema.css', msg_prefix=nome)
            self.assertContains(resposta, '<span class="rpf-marca__sigla" aria-hidden="true">CV</span>', html=False)

    def test_login_e_app_instalado(self):
        self.client.logout()
        entrada = self.client.get(reverse('login'))
        self.assertNotContains(entrada, 'core/boneco/')
        self.assertNotContains(entrada, 'Pela porta da frente')
        self.assertContains(entrada, 'rpf-entrada__sigla')
        manifest = json.loads(self.client.get(reverse('pwa_manifest')).content)
        self.assertTrue(all('core/tema/padrao/' in icone['src'] for icone in manifest['icons']))
