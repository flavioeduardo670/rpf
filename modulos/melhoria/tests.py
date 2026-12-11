"""Módulo de melhoria contínua: segmento indústria, permissões, A3 e aprovações."""
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from core.models import Morador, Organizacao, Vinculo
from core.modulos import modulos_do_segmento
from core.organizacao_atual import definir_organizacao, desfazer

from .graficos import svg_ishikawa, svg_pareto, tabela_pareto
from .models import Acao, Aprovacao, Causa, Ideia, ItemPareto, Projeto


class GraficosTests(SimpleTestCase):
    def test_pareto_ordena_e_marca_os_poucos_vitais(self):
        linhas = tabela_pareto([('B', 10), ('A', 60), ('C', 20), ('D', 10)])
        self.assertEqual([l[0] for l in linhas], ['A', 'C', 'B', 'D'])
        self.assertEqual(round(linhas[1][3]), 80)
        # A (60%) e C (cruza os 80%) são vitais; o resto não.
        self.assertEqual([l[4] for l in linhas], [True, True, False, False])

    def test_pareto_vazio_e_escape(self):
        self.assertEqual(svg_pareto([]), '')
        svg = svg_pareto([('<script>', 3)])
        self.assertIn('&lt;script&gt;', svg)
        self.assertNotIn('<script>', svg)

    def test_ishikawa_tem_as_seis_espinhas_e_destaca_raiz(self):
        espinhas = [(c, n, [('causa ' + c, c == 'medida')]) for c, n in Causa.CATEGORIAS]
        svg = svg_ishikawa('Perda <alta>', espinhas)
        for _c, nome in Causa.CATEGORIAS:
            self.assertIn(nome, svg)
        self.assertIn('● causa medida', svg)
        self.assertIn('&lt;alta&gt;', svg)


class SegmentoIndustriaTests(SimpleTestCase):
    def test_pacote_da_industria_e_da_republica(self):
        self.assertIn('melhoria', modulos_do_segmento('industria'))
        self.assertNotIn('financeiro', modulos_do_segmento('industria'))
        # A Portão (moradia) continua sem o módulo novo.
        self.assertNotIn('melhoria', modulos_do_segmento('moradia'))


class MelhoriaBase(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='industria', modulos=[])
        self.gestor = self._pessoa('gestora', papel='gestor')
        self.editor = self._pessoa('editor', editar=True)
        self.leitor = self._pessoa('leitor')
        self.sem_acesso = self._pessoa('sem', ver=False)

    def _pessoa(self, nome, papel='membro', ver=True, editar=False):
        user = User.objects.create_user(nome, password='x')
        Vinculo.objects.filter(usuario=user).delete()
        Vinculo.objects.create(usuario=user, organizacao=self.org, papel=papel)
        Morador.objects.create(nome=nome.title(), user=user, acesso_melhoria_visualizar=ver, acesso_melhoria_editar=editar)
        return user

    def _projeto(self, **extra):
        token = definir_organizacao(self.org)
        try:
            return Projeto.objects.create(titulo='Perda na troca de sabor', **extra)
        finally:
            desfazer(token)


class PermissoesTests(MelhoriaBase):
    def test_menu_mostra_o_modulo_na_industria(self):
        self.client.force_login(self.leitor)
        self.assertContains(self.client.get(reverse('home')), reverse('melhoria'))

    def test_modulo_desligado_na_republica(self):
        Organizacao.objects.filter(pk=self.org.pk).update(segmento='moradia', modulos=[])
        self.client.force_login(self.gestor)
        self.assertEqual(self.client.get(reverse('melhoria')).status_code, 404)

    def test_sem_acesso_nao_entra(self):
        self.client.force_login(self.sem_acesso)
        self.assertEqual(self.client.get(reverse('melhoria')).status_code, 403)

    def test_leitor_ve_e_envia_ideia_mas_nao_avalia(self):
        self.client.force_login(self.leitor)
        for rota in ('melhoria', 'melhoria_ideias', 'melhoria_projetos'):
            self.assertEqual(self.client.get(reverse(rota)).status_code, 200, rota)
        resposta = self.client.post(reverse('melhoria_ideias'), {
            'titulo': 'Sensor de nível', 'area': 'manutencao', 'descricao': 'Transbordou', 'ganho_estimado': '1000',
        })
        self.assertRedirects(resposta, reverse('melhoria_ideias'))
        ideia = Ideia.objects.get()
        self.assertEqual(ideia.autor.user, self.leitor)
        self.assertEqual(self.client.get(reverse('melhoria_avaliar_ideia', args=[ideia.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('melhoria_novo_projeto')).status_code, 403)


class FluxoTests(MelhoriaBase):
    def test_avaliar_e_transformar_ideia_em_projeto(self):
        self.client.force_login(self.editor)
        self.client.post(reverse('melhoria_ideias'), {'titulo': 'Reúso do CIP', 'area': 'utilidades', 'descricao': 'Água limpa no esgoto', 'ganho_estimado': '38000'})
        ideia = Ideia.objects.get()
        self.client.post(reverse('melhoria_avaliar_ideia', args=[ideia.pk]), {'gravidade': 4, 'urgencia': 4, 'tendencia': 5, 'status': 'aprovada', 'parecer': 'ok'})
        ideia.refresh_from_db()
        self.assertEqual(ideia.prioridade, 80)
        self.assertEqual(ideia.faixa_prioridade, 'alta')
        resposta = self.client.post(reverse('melhoria_ideia_para_projeto', args=[ideia.pk]))
        projeto = Projeto.objects.get()
        self.assertRedirects(resposta, reverse('melhoria_editar_projeto', args=[projeto.pk]))
        self.assertTrue(projeto.codigo.startswith('MC-'))
        self.assertEqual(projeto.ganho_estimado, Decimal('38000'))
        ideia.refresh_from_db()
        self.assertEqual(ideia.status, 'projeto')

    def test_a3_com_pareto_ishikawa_e_5w2h(self):
        projeto = self._projeto(indicador='Perda', valor_inicial=4, valor_meta=2, valor_atual=3)
        self.assertEqual(projeto.progresso_meta, 50)
        self.client.force_login(self.editor)
        self.client.post(reverse('melhoria_adicionar_pareto', args=[projeto.pk]), {'categoria': 'Drenagem', 'ocorrencias': 42})
        self.client.post(reverse('melhoria_adicionar_causa', args=[projeto.pk]), {'categoria': 'metodo', 'descricao': 'Sem POP', 'causa_raiz': 'on', 'porques': 'a\nb'})
        causa = Causa.objects.get()
        self.client.post(reverse('melhoria_adicionar_acao', args=[projeto.pk]), {'o_que': 'Escrever POP', 'causa': causa.pk, 'quem': 'Ana', 'quanto': '0'})
        acao = Acao.objects.get()
        self.assertEqual(acao.causa, causa)
        self.client.post(reverse('melhoria_status_acao', args=[projeto.pk, acao.pk]), {'status': 'concluida'})
        acao.refresh_from_db()
        self.assertEqual(acao.status, 'concluida')
        pagina = self.client.get(projeto.get_absolute_url())
        self.assertContains(pagina, 'class="mc-pareto"')
        self.assertContains(pagina, 'class="mc-ishikawa"')
        self.assertContains(pagina, 'Escrever POP')
        item = ItemPareto.objects.get()
        self.client.post(reverse('melhoria_remover_item', args=[projeto.pk, 'pareto', item.pk]))
        self.assertFalse(ItemPareto.objects.exists())

    def test_leitor_nao_altera_o_a3(self):
        projeto = self._projeto()
        self.client.force_login(self.leitor)
        resposta = self.client.post(reverse('melhoria_adicionar_pareto', args=[projeto.pk]), {'categoria': 'X', 'ocorrencias': 1})
        self.assertEqual(resposta.status_code, 403)
        self.assertNotContains(self.client.get(projeto.get_absolute_url()), 'Adicionar causa')

    def test_aprovacao_so_pelo_gestor_e_avanca_etapa(self):
        projeto = self._projeto()
        self.client.force_login(self.editor)
        self.client.post(reverse('melhoria_pedir_aprovacao', args=[projeto.pk]), {'comentario': 'A3 pronto'})
        projeto.refresh_from_db()
        self.assertEqual(projeto.aprovacao, 'aguardando')
        self.assertEqual(self.client.post(reverse('melhoria_decidir', args=[projeto.pk]), {'decisao': 'aprovado'}).status_code, 403)

        self.client.force_login(self.gestor)
        self.client.post(reverse('melhoria_decidir', args=[projeto.pk]), {'decisao': 'ajustes', 'comentario': 'Falta meta'})
        projeto.refresh_from_db()
        self.assertEqual((projeto.etapa, projeto.aprovacao), ('planejar', 'livre'))

        self.client.post(reverse('melhoria_pedir_aprovacao', args=[projeto.pk]))
        self.client.post(reverse('melhoria_decidir', args=[projeto.pk]), {'decisao': 'aprovado'})
        projeto.refresh_from_db()
        self.assertEqual((projeto.etapa, projeto.aprovacao), ('executar', 'livre'))
        self.assertEqual(
            list(Aprovacao.objects.order_by('em', 'pk').values_list('decisao', flat=True)),
            ['pedido', 'ajustes', 'pedido', 'aprovado'],
        )

    def test_concluir_marca_a_ideia_como_implementada(self):
        token = definir_organizacao(self.org)
        try:
            ideia = Ideia.objects.create(titulo='X', descricao='Y', status='projeto')
        finally:
            desfazer(token)
        projeto = self._projeto(ideia=ideia, etapa='agir', aprovacao='aguardando')
        self.client.force_login(self.gestor)
        self.client.post(reverse('melhoria_decidir', args=[projeto.pk]), {'decisao': 'aprovado'})
        projeto.refresh_from_db()
        ideia.refresh_from_db()
        self.assertEqual(projeto.etapa, 'concluido')
        self.assertIsNotNone(projeto.concluido_em)
        self.assertEqual(ideia.status, 'implementada')


class DemoTests(TestCase):
    def test_comando_cria_demo_isolada_e_pode_rodar_de_novo(self):
        call_command('criar_demo_industria', senha='senha-de-teste', stdout=open('NUL' if __import__('os').name == 'nt' else '/dev/null', 'w'))
        call_command('criar_demo_industria', senha='senha-de-teste', stdout=open('NUL' if __import__('os').name == 'nt' else '/dev/null', 'w'))
        demo = Organizacao.objects.get(slug='demo-industria')
        self.assertEqual(demo.segmento, 'industria')
        self.assertEqual(Projeto.todas_as_organizacoes.filter(organizacao=demo).count(), 5)
        self.assertEqual(Projeto.todas_as_organizacoes.exclude(organizacao=demo).count(), 0)
        gestora = User.objects.get(username='demo.gestora')
        self.assertTrue(gestora.check_password('senha-de-teste'))
        self.assertTrue(Vinculo.objects.filter(usuario=gestora, organizacao=demo, papel='gestor').exists())

        self.client.force_login(gestora)
        self.client.post(reverse('trocar_organizacao'), {'organizacao': demo.pk})
        for rota in ('melhoria', 'melhoria_ideias', 'melhoria_projetos'):
            self.assertEqual(self.client.get(reverse(rota)).status_code, 200, rota)
        projeto = Projeto.todas_as_organizacoes.get(organizacao=demo, etapa='executar')
        self.assertContains(self.client.get(projeto.get_absolute_url()), 'Drenagem do tanque de mistura')
