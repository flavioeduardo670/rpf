"""Correções apontadas na revisão automática (Codex) dos PRs #161 a #165."""
from datetime import date

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from core.admin import OrganizacaoAdminForm
from core.models import AcessoUsuario, Morador, Organizacao, RockEvento, Vinculo
from core.organizacao_atual import na_organizacao
from core.services.pix_gateway import credenciais_mercado_pago
from core.terminologia import Termos

FESTA = {'evento': ['festa', 'festas', 'f'], 'membro': ['moradora', 'moradoras', 'f']}


class ConcordanciaTests(SimpleTestCase):
    """#161: termo feminino personalizado não pode virar "Próximo festa"."""

    def test_formas_que_concordam_em_genero(self):
        t = Termos('moradia', FESTA)
        self.assertEqual(
            [t['Proximo_evento'], t['Nenhum_evento'], t['Novo_evento'], t['Nenhum_membro']],
            ['Próxima festa', 'Nenhuma festa', 'Nova festa', 'Nenhuma moradora'],
        )
        self.assertEqual([t.concordar('marcado', 'evento'), t.concordar('cadastrado', 'eventos')], ['marcada', 'cadastradas'])

    def test_masculino_continua_igual(self):
        t = Termos('moradia')
        self.assertEqual([t['Proximo_evento'], t['Nenhum_evento'], t.concordar('ativo', 'membros')], ['Próximo rock', 'Nenhum rock', 'ativos'])


class ConcordanciaNasTelasTests(TestCase):
    def setUp(self):
        Organizacao.objects.update(termos=FESTA)
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))

    def test_pagina_inicial_e_eventos(self):
        inicio = self.client.get(reverse('home'))
        self.assertContains(inicio, 'Nenhuma festa marcada ainda')
        self.assertNotContains(inicio, 'Nenhum festa')
        eventos = self.client.get(reverse('rock'))
        self.assertContains(eventos, 'Nova festa')
        self.assertContains(eventos, 'Nenhuma festa marcada.')
        self.assertContains(eventos, 'Próximas festas')
        self.assertNotContains(eventos, 'Próximos festas')
        self.assertNotContains(eventos, 'Nenhum festa')

    def test_proxima_festa_marcada(self):
        RockEvento.objects.create(nome='Junina', tipo='nosso', data=date(2099, 6, 20))
        self.assertContains(self.client.get(reverse('home')), 'Próxima festa: Junina')


class CalendarioSemReunioesTests(TestCase):
    """#162: com Reuniões desligado, o calendário não pode exigir permissão de reuniões."""

    def setUp(self):
        self.membro = User.objects.create_user('ana', password='x')
        Morador.objects.create(nome='Ana', user=self.membro)  # sem nenhuma permissão de reuniões
        self.visitante = User.objects.create_user('visita', password='x')

    def test_portao_com_reunioes_continua_exigindo_a_permissao(self):
        self.client.force_login(self.membro)
        self.assertEqual(self.client.get(reverse('calendario')).status_code, 403)
        self.assertNotContains(self.client.get(reverse('home')), '>Calendário</a>', html=False)

    def test_sem_reunioes_qualquer_membro_ve_e_anota(self):
        Organizacao.objects.update(segmento='mercado', modulos=[])
        self.client.force_login(self.membro)
        self.assertContains(self.client.get(reverse('home')), '>Calendário</a>', html=False)
        self.assertEqual(self.client.get(reverse('calendario')).status_code, 200)
        resposta = self.client.post(reverse('calendario'), {
            'acao': 'criar_manual', 'titulo': 'Inventário', 'data': '2026-12-01', 'dia_todo': 'on', 'cor': '#000000',
        })
        self.assertIn(resposta.status_code, (200, 302))

    def test_sem_reunioes_visitante_continua_de_fora(self):
        Organizacao.objects.update(segmento='mercado', modulos=[])
        self.client.force_login(self.visitante)
        self.assertEqual(self.client.get(reverse('calendario')).status_code, 403)


class SemOrganizacaoTests(TestCase):
    """#163: quem está logado sem vínculo precisa de um jeito de sair."""

    def test_pagina_tem_botao_sair(self):
        Organizacao.objects.create(nome='Outra', nome_curto='O', slug='outra')
        sem = User.objects.create_user('sem', password='x')  # duas organizações e nenhuma em uso: sem vínculo
        self.client.force_login(sem)
        resposta = self.client.get(reverse('home'))
        self.assertEqual(resposta.status_code, 403)
        self.assertContains(resposta, f'action="{reverse("logout")}"', status_code=403, html=False)
        self.assertContains(resposta, '>Sair</button>', status_code=403, html=False)


class PermissoesDeVisitantePorOrganizacaoTests(TestCase):
    """#164: permissão de visitante dada numa organização não vale nas outras."""

    def setUp(self):
        self.portao = Organizacao.objects.get()
        self.verde = Organizacao.objects.create(nome='Casa Verde', nome_curto='CV', slug='casa-verde')
        self.visita = User.objects.create_user('visita', password='x')
        Vinculo.objects.create(usuario=self.visita, organizacao=self.portao)
        Vinculo.objects.create(usuario=self.visita, organizacao=self.verde)
        with na_organizacao(self.portao):
            AcessoUsuario.objects.create(user=self.visita, acesso_compras_visualizar=True)
        with na_organizacao(self.verde):
            AcessoUsuario.objects.create(user=self.visita)

    def test_permissao_vale_so_onde_foi_dada(self):
        self.client.force_login(self.visita)
        self.assertEqual(self.client.get(reverse('compras')).status_code, 200)
        self.client.post(reverse('trocar_organizacao'), {'organizacao': self.verde.pk})
        self.assertEqual(self.client.get(reverse('compras')).status_code, 403)

    def test_um_registro_por_login_em_cada_organizacao(self):
        self.assertEqual(AcessoUsuario.todas_as_organizacoes.filter(user=self.visita).count(), 2)


@override_settings(MERCADOPAGO_ACCESS_TOKEN='TOKEN-SERVIDOR', MERCADOPAGO_WEBHOOK_SECRET='seg-servidor')
class ApagarCredenciaisTests(TestCase):
    """#165: "Apagar token" no Admin não pode cair de volta nas variáveis do servidor."""

    def _salvar(self, **extra):
        org = Organizacao.objects.get()
        dados = {'nome': org.nome, 'nome_curto': org.nome_curto, 'slug': org.slug, 'segmento': org.segmento,
                 'tema': org.tema, 'termos': '{}', 'ativa': 'on'}
        dados.update(extra)
        form = OrganizacaoAdminForm(dados, instance=org)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()

    def test_apagar_desliga_o_token_do_servidor(self):
        self.assertEqual(credenciais_mercado_pago()[1], 'TOKEN-SERVIDOR')
        self._salvar(apagar_credenciais_mercadopago='on')
        self.assertEqual(credenciais_mercado_pago()[1:], ('', ''))

    def test_cadastrar_token_novo_volta_a_funcionar(self):
        self._salvar(apagar_credenciais_mercadopago='on')
        self._salvar(novo_mercadopago_access_token='APP_USR-TOKEN-NOVO-123456')
        self.assertEqual(credenciais_mercado_pago()[1], 'APP_USR-TOKEN-NOVO-123456')
