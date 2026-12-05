"""Orçamento de festa contratada: itens livres, PDF e aprovação que vira operação no faturamento."""
from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import Morador, Orcamento, RockEvento
from core.services.faturamento import faturamento_da_operacao

DATA = date.today() + timedelta(days=30)


def dados(**extra):
    base = {
        'titulo': 'Aniversário de 15 anos da Ana', 'cliente_nome': 'Maria Souza', 'cliente_contato': '(31) 98888-0000',
        'cliente_documento': '', 'data_evento': DATA.isoformat(), 'horario_inicio': '20:00', 'horario_fim': '02:00',
        'convidados': '120', 'local': 'Casa da cliente', 'desconto': '100.00', 'validade': '', 'observacoes': '50% na assinatura.',
        'itens-TOTAL_FORMS': '3', 'itens-INITIAL_FORMS': '0', 'itens-MIN_NUM_FORMS': '0', 'itens-MAX_NUM_FORMS': '1000',
        'itens-0-descricao': 'Bar aberto (por pessoa)', 'itens-0-quantidade': '120', 'itens-0-valor_unitario': '25.00',
        'itens-1-descricao': 'Som e DJ', 'itens-1-quantidade': '1', 'itens-1-valor_unitario': '800.00',
        'itens-2-descricao': '', 'itens-2-quantidade': '1', 'itens-2-valor_unitario': '0',
    }
    base.update(extra)
    return base


class OrcamentoTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))

    def criar(self, **extra):
        resposta = self.client.post(reverse('orcamento_novo'), dados(**extra))
        return resposta, Orcamento.objects.order_by('-id').first()

    def test_criar_com_itens_e_totais(self):
        resposta, orc = self.criar()
        self.assertRedirects(resposta, reverse('orcamento', args=[orc.pk]))
        self.assertEqual(orc.numero, 1)
        self.assertEqual(orc.itens.count(), 2)  # a linha vazia é ignorada
        self.assertEqual(orc.subtotal, Decimal('3800.00'))
        self.assertEqual(orc.total, Decimal('3700.00'))
        self.assertEqual(self.criar(titulo='Outra festa')[1].numero, 2)
        self.assertContains(self.client.get(reverse('orcamentos')), 'Aniversário de 15 anos da Ana')

    def test_pdf(self):
        _, orc = self.criar()
        pdf = self.client.get(reverse('orcamento_pdf', args=[orc.pk]))
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        self.assertIn('orcamento-1-maria-souza.pdf', pdf['Content-Disposition'])

    def test_aprovar_vira_festa_contratada_no_faturamento(self):
        _, orc = self.criar()
        self.client.post(reverse('orcamento_status', args=[orc.pk]), {'acao': 'enviado'})
        self.client.post(reverse('orcamento_status', args=[orc.pk]), {'acao': 'aprovar'})
        orc.refresh_from_db()
        festa = orc.rock_evento
        self.assertEqual(orc.status, 'aprovado')
        self.assertEqual((festa.tipo, festa.nome, festa.data, festa.horario_inicio), ('contratada', orc.titulo, DATA, time(20, 0)))
        self.assertEqual((festa.organizador, festa.valor_arrecadado, festa.quantidade_pessoas), ('Maria Souza', Decimal('3700.00'), 120))
        self.assertFalse(festa.vende_ingresso)
        partes = faturamento_da_operacao(festa, Decimal('0'))
        self.assertEqual((partes['faturamento'], partes['regra']), (Decimal('3700.00'), 'Contrato'))
        # Aprovado não aceita edição; reabrir e aprovar de novo atualiza a mesma festa.
        self.assertEqual(self.client.post(reverse('orcamento', args=[orc.pk]), dados()).status_code, 403)
        self.client.post(reverse('orcamento_status', args=[orc.pk]), {'acao': 'reabrir'})
        self.client.post(reverse('orcamento', args=[orc.pk]), dados(desconto='0', **{
            'itens-TOTAL_FORMS': '2', 'itens-INITIAL_FORMS': '2',
            'itens-0-id': orc.itens.all()[0].pk, 'itens-0-orcamento': orc.pk,
            'itens-1-id': orc.itens.all()[1].pk, 'itens-1-orcamento': orc.pk,
        }))
        self.client.post(reverse('orcamento_status', args=[orc.pk]), {'acao': 'aprovar'})
        self.assertEqual(RockEvento.objects.filter(tipo='contratada').count(), 1)
        festa.refresh_from_db()
        self.assertEqual(festa.valor_arrecadado, Decimal('3800.00'))

    def test_sem_itens_nao_aprova(self):
        vazio = {f'itens-{i}-{campo}': valor for i in range(3) for campo, valor in (('descricao', ''), ('quantidade', '1'), ('valor_unitario', '0'))}
        _, orc = self.criar(**vazio)
        self.assertEqual(orc.itens.count(), 0)
        self.client.post(reverse('orcamento_status', args=[orc.pk]), {'acao': 'aprovar'})
        orc.refresh_from_db()
        self.assertEqual(orc.status, 'rascunho')
        self.assertIsNone(orc.rock_evento)

    def test_quem_so_ve_nao_cria_nem_aprova(self):
        _, orc = self.criar()
        so_ve = User.objects.create_user('ve', password='x')
        Morador.objects.create(nome='Vê', user=so_ve, acesso_rock_visualizar=True)
        self.client.force_login(so_ve)
        self.assertEqual(self.client.get(reverse('orcamento', args=[orc.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('orcamento_novo')).status_code, 403)
        self.assertEqual(self.client.post(reverse('orcamento_status', args=[orc.pk]), {'acao': 'aprovar'}).status_code, 403)
