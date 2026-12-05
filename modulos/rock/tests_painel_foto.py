"""Foto do perfil do cliente da loja e painel de resultados do rock (tela e planilha)."""
import io
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from PIL import Image

from core.models import (
    IngressoRock, LoteIngressoRock, Morador, NotaFiscal, Organizacao, PedidoIngressoRock, PerfilCliente, RockEvento,
)
from core.services.painel_rock import faixa_antecedencia, montar_painel


def imagem(formato='PNG', tamanho=(1200, 800), modo='RGBA'):
    saida = io.BytesIO()
    Image.new(modo, tamanho, (200, 30, 60, 255) if modo == 'RGBA' else (200, 30, 60)).save(saida, formato)
    return saida.getvalue()


class FotoDoPerfilTests(TestCase):
    def setUp(self):
        cache.clear()
        self.org = Organizacao.objects.get()
        self.client.post(reverse('loja_cadastro', kwargs={'org': self.org.slug}), {
            'nome': 'Carla Dias', 'email': 'carla@example.com', 'telefone': '31 99999-0000', 'cpf': '529.982.247-25', 'aceite': 'on',
        })
        self.perfil = PerfilCliente.objects.get(usuario__username='carla@example.com')
        self.conta = reverse('loja_conta', kwargs={'org': self.org.slug})
        self.foto = reverse('loja_conta_foto', kwargs={'org': self.org.slug})

    def enviar(self, conteudo, nome='foto.png', tipo='image/png'):
        return self.client.post(self.conta, {'acao': 'foto', 'foto': SimpleUploadedFile(nome, conteudo, content_type=tipo)})

    def test_foto_e_cortada_reduzida_e_aparece(self):
        self.assertEqual(self.client.get(self.foto).status_code, 404)
        self.assertRedirects(self.enviar(imagem()), self.conta)
        self.perfil.refresh_from_db()
        self.assertTrue(self.perfil.tem_foto)
        guardada = Image.open(io.BytesIO(bytes(self.perfil.foto)))
        self.assertEqual((guardada.format, guardada.size), ('JPEG', (400, 400)))
        resposta = self.client.get(self.foto)
        self.assertEqual((resposta.status_code, resposta['Content-Type']), (200, 'image/jpeg'))
        pagina = self.client.get(self.conta)
        self.assertContains(pagina, 'Remover foto')
        self.assertContains(pagina, 'class="loja-avatar"')  # no topo, ao lado de "Minha conta"

    def test_arquivo_que_nao_e_foto(self):
        resposta = self.enviar(b'%PDF-1.4 nada de imagem', nome='doc.png')
        self.assertContains(resposta, 'não é uma foto')
        self.perfil.refresh_from_db()
        self.assertFalse(self.perfil.tem_foto)

    def test_remover_foto(self):
        self.enviar(imagem('JPEG', (300, 900), 'RGB'), nome='f.jpg', tipo='image/jpeg')
        self.client.post(self.conta, {'acao': 'remover_foto'})
        self.perfil.refresh_from_db()
        self.assertFalse(self.perfil.tem_foto)
        self.assertEqual(self.client.get(self.foto).status_code, 404)

    def test_so_o_dono_e_a_equipe_veem(self):
        self.enviar(imagem())
        self.client.logout()
        self.assertEqual(self.client.get(self.foto).status_code, 404)
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        url_equipe = reverse('clientes_loja_foto', kwargs={'perfil_id': self.perfil.pk})
        self.assertEqual(self.client.get(url_equipe)['Content-Type'], 'image/jpeg')
        self.assertContains(self.client.get(reverse('clientes_loja')), url_equipe)


class PainelTests(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        hoje = timezone.localdate()
        self.passado = RockEvento.objects.create(nome='Rock de Outono', tipo='nosso', data=hoje - timedelta(days=10), valor_arrecadado=Decimal('500'))
        self.futuro = RockEvento.objects.create(nome='Pôr do Samba', tipo='nosso', data=hoje + timedelta(days=20))
        self.lote = LoteIngressoRock.objects.create(rock_evento=self.passado, nome='1º lote', quantidade_total=10, quantidade_vendida=4, preco=Decimal('50'))
        LoteIngressoRock.objects.create(rock_evento=self.futuro, nome='Casal', quantidade_total=40, preco=Decimal('80'))
        cliente = User.objects.create_user('ana@example.com')
        pedido = PedidoIngressoRock.objects.create(rock_evento=self.passado, lote=self.lote, usuario=cliente, nome_comprador='Ana',
                                                   nomes_ingressos=['Ana', 'Bia'], quantidade=2, valor_total=Decimal('100'), status='pago')
        PedidoIngressoRock.objects.create(rock_evento=self.passado, lote=self.lote, usuario=cliente, nome_comprador='Ana',
                                          quantidade=1, valor_total=Decimal('50'), status='aguardando_pagamento')
        PedidoIngressoRock.objects.create(rock_evento=self.passado, lote=self.lote, usuario=cliente, nome_comprador='Ana',
                                          quantidade=1, valor_total=Decimal('50'), status='estornado')
        dez_dias_antes = timezone.make_aware(datetime.combine(self.passado.data - timedelta(days=10), time(12)))
        for i, presente in enumerate([True, False]):
            ing = IngressoRock.objects.create(rock_evento=self.passado, pedido=pedido, nome=f'P{i}', quantidade_ingressos=1,
                                              valor_unitario=Decimal('50'), status_pagamento='pago', codigo=f'c{i}',
                                              presente_em=timezone.now() if presente else None)
            IngressoRock.objects.filter(pk=ing.pk).update(criado_em=dez_dias_antes)
        # Lançado pela equipe (sem pedido), e um estornado que não conta.
        IngressoRock.objects.create(rock_evento=self.passado, nome='Na porta', quantidade_ingressos=2, valor_unitario=Decimal('50'), status_pagamento='pago')
        IngressoRock.objects.create(rock_evento=self.passado, nome='Devolvido', quantidade_ingressos=1, valor_unitario=Decimal('50'), status_pagamento='estornado')
        NotaFiscal.objects.create(setor='compras', descricao='Cerveja', fornecedor='X', tipo_item='Bem de Troca', quantidade=2, valor=Decimal('60'),
                                  categoria_compra='rock', rock_evento=self.passado, adicionar_estoque=False, cobrar_no_aluguel=False,
                                  data_emissao=self.passado.data, data_vencimento=self.passado.data)

    def test_contas_do_painel(self):
        painel = montar_painel()
        linha = next(l for l in painel['linhas'] if l['id'] == self.passado.pk)
        self.assertEqual((linha['vendidos'], linha['vendidos_online'], linha['vendidos_equipe']), (4, 2, 2))
        self.assertEqual(linha['receita_ingressos'], Decimal('200'))
        self.assertEqual(linha['gastos'], Decimal('120'))  # 2 x 60
        self.assertEqual(linha['resultado'], Decimal('580'))  # 200 + 500 - 120
        self.assertEqual(linha['ocupacao'], 40.0)
        self.assertEqual(linha['comparecimento'], 50.0)
        self.assertEqual(linha['conversao'], round(2 * 100 / 3, 1))  # pago + estornado de 3 pedidos
        self.assertEqual(painel['totais']['vendidos'], 4)
        # Sem escolha, o foco é o próximo evento.
        self.assertEqual(painel['foco']['evento'], self.futuro)
        foco = montar_painel(evento_id=self.passado.pk)['foco']
        self.assertEqual(foco['vendas_dia'][-1]['acumulado'], 4)
        self.assertEqual(dict((f['faixa'], f['vendidos']) for f in foco['antecedencia'])['8 a 14 dias'], 2)

    def test_faixas_de_antecedencia(self):
        self.assertEqual([faixa_antecedencia(d) for d in (-1, 0, 1, 3, 7, 8, 30, 31, 90)],
                         ['No dia', 'No dia', '1 a 3 dias', '1 a 3 dias', '4 a 7 dias', '8 a 14 dias', '15 a 30 dias', 'Mais de 30 dias', 'Mais de 30 dias'])

    def test_tela_e_planilha(self):
        so_ve = User.objects.create_user('ve', password='x')
        Morador.objects.create(nome='Vê', user=so_ve, acesso_rock_visualizar=True)
        self.client.force_login(so_ve)
        url = reverse('painel_rock')
        pagina = self.client.get(url, {'ano': '', 'evento': self.passado.pk})
        self.assertContains(pagina, 'Rock de Outono')
        self.assertContains(pagina, 'R$&nbsp;580,00')
        self.assertContains(pagina, 'id="grafico-vendas-dia"')
        planilha = self.client.get(url, {'ano': '', 'evento': self.passado.pk, 'formato': 'xlsx'})
        self.assertEqual(planilha['Content-Type'], 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        livro = load_workbook(io.BytesIO(planilha.content))
        self.assertEqual(livro.sheetnames[:5], ['Resumo', 'Por evento', 'Lotes', 'Vendas por dia', 'Evento em foco'])
        por_evento = livro['Por evento']
        cabecalho = [c.value for c in por_evento[2]]
        linha = next(r for r in por_evento.iter_rows(min_row=3, values_only=True) if r[0] == 'Rock de Outono')
        self.assertEqual(linha[cabecalho.index('Resultado')], 580)
        pedidos = [c.value for c in livro['Pedidos da loja'][2]]
        self.assertNotIn('CPF', pedidos)  # a planilha circula: sem dados pessoais
        self.assertNotIn('Email', pedidos)

    def test_filtro_por_ano_e_sem_eventos(self):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        resposta = self.client.get(reverse('painel_rock'), {'ano': '1999'})
        self.assertContains(resposta, 'Nenhum evento neste filtro')

    def test_sem_acesso_ao_rock(self):
        self.client.force_login(User.objects.create_user('outro', password='x'))
        self.assertNotEqual(self.client.get(reverse('painel_rock')).status_code, 200)


class AjustesDaLojaTests(TestCase):
    def setUp(self):
        cache.clear()
        self.org = Organizacao.objects.get()
        self.cliente = User.objects.create_user('bia@example.com', email='bia@example.com', first_name='Bia')
        PerfilCliente.objects.create(usuario=self.cliente, cpf='11144477735')
        self.client.force_login(self.cliente)

    def pedido(self, dias):
        rock = RockEvento.objects.create(nome=f'Rock {dias}', tipo='nosso', data=timezone.localdate() + timedelta(days=dias))
        lote = LoteIngressoRock.objects.create(rock_evento=rock, nome='Lote', quantidade_total=10, preco=Decimal('30'))
        return PedidoIngressoRock.objects.create(rock_evento=rock, lote=lote, usuario=self.cliente, nome_comprador='Bia',
                                                 nomes_ingressos=['Bia'], quantidade=1, valor_total=Decimal('30'),
                                                 payload_pix='00020126PIXTESTE')

    def test_pix_com_botao_de_copiar_e_sem_pix_para_evento_passado(self):
        futuro, passado = self.pedido(5), self.pedido(-5)
        url = lambda p: reverse('loja_pedido', kwargs={'org': self.org.slug, 'pedido_id': p.pk})
        self.assertContains(self.client.get(url(futuro)), 'Copiar código PIX')
        pagina = self.client.get(url(passado))
        self.assertNotContains(pagina, 'Copiar código PIX')
        self.assertContains(pagina, 'já aconteceu')
        meus = self.client.get(reverse('loja_meus_ingressos', kwargs={'org': self.org.slug}))
        self.assertContains(meus, 'Rock 5')
        self.assertNotContains(meus, 'Rock -5')
