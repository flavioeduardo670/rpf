"""Estorno de ingressos: devolve o PIX pelo Mercado Pago, cancela os QR Codes, libera o lote e avisa o comprador."""
import io
import json
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
from urllib import error

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import IngressoRock, LoteIngressoRock, Morador, Organizacao, PedidoIngressoRock, RockEvento
from core.services.rock import EstornoRecusado, confirmar_pagamento_pedido, estornar_pedido, estornar_pedidos_do_evento

MP_REQUEST = 'core.services.pix_gateway._mercado_pago_request'
MP_TOKEN = 'core.services.pix_gateway._mercado_pago_access_token'


def http_error(codigo=400, corpo=None):
    return error.HTTPError('https://api.mercadopago.com', codigo, 'erro', {}, io.BytesIO(json.dumps(corpo or {}).encode()))


class EstornoTestCase(TestCase):
    def setUp(self):
        self.org = Organizacao.objects.get()
        self.rock = RockEvento.objects.create(nome='Pôr do Samba', tipo='nosso', data=date.today() + timedelta(days=30))
        self.lote = LoteIngressoRock.objects.create(rock_evento=self.rock, nome='Lote 1', quantidade_total=10, preco=Decimal('40.00'))
        self.comprador = User.objects.create_user('carla@example.com', email='carla@example.com', password='x')
        self.pedido = self.pedido_pago(['Carla', 'João'], payment_id='123')

    def pedido_pago(self, nomes, payment_id='', txid=''):
        pedido = PedidoIngressoRock.objects.create(
            rock_evento=self.rock, lote=self.lote, usuario=self.comprador, nome_comprador='Carla Dias',
            email='carla@example.com', nomes_ingressos=nomes, quantidade=len(nomes),
            valor_total=self.lote.preco * len(nomes), txid=txid or f'RPF{PedidoIngressoRock.objects.count() + 1:08d}',
        )
        with self.captureOnCommitCallbacks(execute=True):
            confirmar_pagamento_pedido(pedido)
        PedidoIngressoRock.objects.filter(pk=pedido.pk).update(payment_id=payment_id)
        pedido.refresh_from_db()
        mail.outbox.clear()
        return pedido


@patch(MP_TOKEN, return_value='TOKEN')
class EstornoPeloMercadoPagoTests(EstornoTestCase):
    def test_devolve_cancela_ingressos_libera_lote_e_avisa(self, _token):
        codigo = self.pedido.ingressos.first().codigo
        self.lote.refresh_from_db()
        self.assertEqual(self.lote.quantidade_vendida, 2)
        admin = User.objects.create_superuser('dono', 'dono@example.com', 'x')

        with patch(MP_REQUEST, return_value={'id': 777, 'status': 'approved'}) as mp, self.captureOnCommitCallbacks(execute=True):
            estornar_pedido(self.pedido, usuario=admin, motivo='Não poderá ir')

        metodo, caminho = mp.call_args.args
        self.assertEqual((metodo, caminho), ('POST', '/v1/payments/123/refunds'))
        self.assertEqual(mp.call_args.kwargs['idempotency_key'], f'rpf-estorno-{self.pedido.pk}-123')
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.status, 'estornado')
        self.assertEqual((self.pedido.estorno_origem, self.pedido.estorno_id, self.pedido.estornado_por), ('mercado_pago', '777', admin))
        self.assertEqual(set(self.pedido.ingressos.values_list('status_pagamento', flat=True)), {'estornado'})
        self.lote.refresh_from_db()
        self.rock.refresh_from_db()
        self.assertEqual((self.lote.quantidade_vendida, self.rock.quantidade_pessoas), (0, 0))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Devolvemos o valor', mail.outbox[0].body)
        self.assertIn('R$ 80,00', mail.outbox[0].body)
        self.assertIn('Não poderá ir', mail.outbox[0].body)
        # O QR Code e a página do ingresso deixam de valer.
        slug = self.org.slug
        self.assertEqual(self.client.get(reverse('loja_ingresso', kwargs={'org': slug, 'codigo': codigo})).status_code, 404)
        portaria = self.client
        portaria.force_login(admin)
        resposta = portaria.post(reverse('portaria_rock_registrar', args=[self.rock.pk]), {'codigo': codigo}).json()
        self.assertEqual(resposta['resultado'], 'estornado')

        # Repetir não devolve de novo.
        with patch(MP_REQUEST) as mp, self.assertRaisesMessage(EstornoRecusado, 'já foi estornado'):
            estornar_pedido(self.pedido)
        mp.assert_not_called()

    def test_acha_o_pagamento_pelo_txid(self, _token):
        pedido = self.pedido_pago(['Ana'], payment_id='')
        respostas = {
            'GET': {'results': [{'id': 555, 'status': 'approved', 'date_created': '2027-01-01'}]},
        }

        def mp(metodo, caminho, **kwargs):
            if caminho.startswith('/v1/payments/search'):
                return respostas['GET']
            if metodo == 'GET':
                return {'id': 555, 'status': 'approved', 'external_reference': pedido.txid}
            return {'id': 9, 'status': 'approved'}

        with patch(MP_REQUEST, side_effect=mp):
            estornar_pedido(pedido)
        pedido.refresh_from_db()
        self.assertEqual((pedido.status, pedido.payment_id), ('estornado', '555'))

    def test_mercado_pago_recusa_e_nada_muda(self, _token):
        def mp(metodo, caminho, **kwargs):
            if metodo == 'POST':
                raise http_error(400, {'message': 'insufficient_amount'})
            return {'id': 123, 'status': 'approved'}

        with patch(MP_REQUEST, side_effect=mp), self.assertRaisesMessage(EstornoRecusado, 'saldo insuficiente'):
            estornar_pedido(self.pedido)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.status, 'pago')
        self.assertEqual(set(self.pedido.ingressos.values_list('status_pagamento', flat=True)), {'pago'})

    def test_ja_devolvido_no_painel_conta_como_feito(self, _token):
        def mp(metodo, caminho, **kwargs):
            if metodo == 'POST':
                raise http_error(400, {'message': 'Payment already refunded'})
            return {'id': 123, 'status': 'refunded'}

        with patch(MP_REQUEST, side_effect=mp):
            estornar_pedido(self.pedido)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.status, 'estornado')

    def test_recusas(self, _token):
        ingresso = self.pedido.ingressos.first()
        ingresso.presente_em = timezone.now()
        ingresso.save()
        with patch(MP_REQUEST) as mp, self.assertRaisesMessage(EstornoRecusado, 'já entrou'):
            estornar_pedido(self.pedido)
        mp.assert_not_called()

        pendente = PedidoIngressoRock.objects.create(rock_evento=self.rock, lote=self.lote, nome_comprador='X', quantidade=1, valor_total=Decimal('40'))
        with self.assertRaisesMessage(EstornoRecusado, 'não foi pago'):
            estornar_pedido(pendente)

    def test_sem_pagamento_no_mercado_pago_pede_devolucao_manual(self, _token):
        pedido = self.pedido_pago(['Ana'], payment_id='')
        with patch(MP_REQUEST, return_value={'results': []}), self.assertRaisesMessage(EstornoRecusado, 'Já devolvi por fora'):
            estornar_pedido(pedido)
        with patch(MP_REQUEST) as mp:
            estornar_pedido(pedido, manual=True, motivo='PIX devolvido')
        mp.assert_not_called()
        pedido.refresh_from_db()
        self.assertEqual((pedido.status, pedido.estorno_origem), ('estornado', 'manual'))

    def test_estornar_todos_do_evento(self, _token):
        outro = self.pedido_pago(['Ana'], payment_id='456')
        bloqueado = self.pedido_pago(['Bia'], payment_id='789')
        IngressoRock.objects.filter(pedido=bloqueado).update(presente_em=timezone.now())

        with patch(MP_REQUEST, return_value={'id': 1, 'status': 'approved'}):
            estornados, falhas = estornar_pedidos_do_evento(self.rock, motivo='Chuva')
        self.assertEqual({p.pk for p in estornados}, {self.pedido.pk, outro.pk})
        self.assertEqual([p.pk for p, _ in falhas], [bloqueado.pk])
        self.lote.refresh_from_db()
        self.assertEqual(self.lote.quantidade_vendida, 1)


@override_settings(MERCADOPAGO_WEBHOOK_SECRET='')
@patch(MP_TOKEN, return_value='TOKEN')
class EstornoPeloWebhookTests(EstornoTestCase):
    def avisar(self, payment_id):
        return self.client.post(f"{reverse('webhook_pix')}?type=payment&data.id={payment_id}", data='{}', content_type='application/json')

    def test_estorno_feito_no_painel_cancela_os_ingressos(self, _token):
        resposta = {'id': 123, 'status': 'refunded', 'external_reference': self.pedido.txid}
        with patch(MP_REQUEST, return_value=resposta), self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.avisar('123').status_code, 200)
        self.pedido.refresh_from_db()
        self.assertEqual((self.pedido.status, self.pedido.estorno_origem), ('estornado', 'painel_mercado_pago'))
        self.assertEqual(len(mail.outbox), 1)

    def test_pagamento_antigo_cancelado_nao_estorna(self, _token):
        # Um PIX pendente antigo do mesmo pedido, cancelado, não é estorno do pago.
        resposta = {'id': 999, 'status': 'cancelled', 'external_reference': self.pedido.txid}
        with patch(MP_REQUEST, return_value=resposta):
            self.avisar('999')
        resposta = {'id': 998, 'status': 'refunded', 'external_reference': self.pedido.txid}
        with patch(MP_REQUEST, return_value=resposta):
            self.avisar('998')
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.status, 'pago')

    def test_pagamento_aprovado_guarda_o_id(self, _token):
        pedido = PedidoIngressoRock.objects.create(
            rock_evento=self.rock, lote=self.lote, nome_comprador='Ana', nomes_ingressos=['Ana'],
            quantidade=1, valor_total=Decimal('40'), txid='RPF00000099',
        )
        with patch(MP_REQUEST, return_value={'id': 4321, 'status': 'approved', 'external_reference': 'RPF00000099'}):
            self.avisar('4321')
        pedido.refresh_from_db()
        self.assertEqual((pedido.status, pedido.payment_id), ('pago', '4321'))


@patch(MP_TOKEN, return_value='TOKEN')
class TelaVendasTests(EstornoTestCase):
    def test_estornar_pela_tela(self, _token):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        url = reverse('vendas_rock', args=[self.rock.pk])
        pagina = self.client.get(url)
        self.assertContains(pagina, 'Carla Dias')
        self.assertContains(pagina, 'Devolver pelo Mercado Pago')

        with patch(MP_REQUEST, return_value={'id': 1, 'status': 'approved'}):
            resposta = self.client.post(url, {'estornar': self.pedido.pk, 'modo': 'mercado_pago', 'motivo': 'Desistiu'}, follow=True)
        self.assertContains(resposta, 'estornado: R$ 80.00 devolvidos')
        self.pedido.refresh_from_db()
        self.assertEqual((self.pedido.status, self.pedido.estorno_motivo), ('estornado', 'Desistiu'))
        self.assertContains(self.client.get(url + '?status=estornado'), 'Desistiu')

    def test_estornar_todos_exige_confirmacao(self, _token):
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        url = reverse('vendas_rock', args=[self.rock.pk])
        with patch(MP_REQUEST) as mp:
            resposta = self.client.post(url, {'estornar_todos': '1', 'confirmacao': 'sim'}, follow=True)
        mp.assert_not_called()
        self.assertContains(resposta, 'digite ESTORNAR TODOS')
        with patch(MP_REQUEST, return_value={'id': 1, 'status': 'approved'}):
            self.client.post(url, {'estornar_todos': '1', 'confirmacao': 'estornar todos'})
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.status, 'estornado')

    def test_quem_so_ve_nao_estorna(self, _token):
        so_ve = User.objects.create_user('ve', password='x')
        Morador.objects.create(nome='Vê', user=so_ve, acesso_rock_visualizar=True)
        self.client.force_login(so_ve)
        url = reverse('vendas_rock', args=[self.rock.pk])
        self.assertNotContains(self.client.get(url), 'Devolver pelo Mercado Pago')
        with patch(MP_REQUEST) as mp:
            self.assertEqual(self.client.post(url, {'estornar': self.pedido.pk}).status_code, 403)
        mp.assert_not_called()

    def test_comprador_ve_o_estorno_no_pedido(self, _token):
        with patch(MP_REQUEST, return_value={'id': 1, 'status': 'approved'}):
            estornar_pedido(self.pedido, motivo='Evento adiado')
        self.client.force_login(self.comprador)
        pagina = self.client.get(reverse('loja_pedido', kwargs={'org': self.org.slug, 'pedido_id': self.pedido.pk}))
        self.assertContains(pagina, 'Pedido estornado')
        self.assertContains(pagina, 'Evento adiado')
        self.assertNotContains(self.client.get(reverse('loja_meus_ingressos', kwargs={'org': self.org.slug})), 'Ver QR Code')
