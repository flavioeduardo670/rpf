import logging
import uuid

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from core.models import IngressoRock, LoteIngressoRock, PedidoIngressoRock


def recalcular_quantidade_vendida_por_lote(evento):
    lotes = LoteIngressoRock.objects.filter(rock_evento=evento)
    for lote in lotes:
        total_vendido = (
            IngressoRock.objects.filter(rock_evento=evento, observacao=f'Lote: {lote.nome}')
            .exclude(status_pagamento='estornado')
            .aggregate(total=Sum('quantidade_ingressos'))['total']
            or 0
        )
        if lote.quantidade_vendida != total_vendido:
            lote.quantidade_vendida = total_vendido
            lote.save(update_fields=['quantidade_vendida'])


def recalcular_quantidade_pessoas_evento(evento):
    total_pessoas = (
        IngressoRock.objects.filter(rock_evento=evento).exclude(status_pagamento='estornado')
        .aggregate(total=Sum('quantidade_ingressos'))['total']
        or 0
    )
    if evento.quantidade_pessoas != total_pessoas:
        evento.quantidade_pessoas = total_pessoas
        evento.save(update_fields=['quantidade_pessoas'])
    return total_pessoas


def criar_ingresso_rock(*, evento, lote, nome, telefone, quantidade_ingressos, status_pagamento, observacao=None):
    with transaction.atomic():
        lote = LoteIngressoRock.objects.select_for_update().get(pk=lote.pk)
        disponivel = lote.quantidade_total - lote.quantidade_vendida
        if quantidade_ingressos > disponivel:
            raise PermissionDenied('Quantidade indisponivel para este lote.')

        ingresso = IngressoRock.objects.create(
            rock_evento=evento,
            nome=nome,
            telefone=telefone,
            quantidade_ingressos=quantidade_ingressos,
            valor_unitario=lote.preco,
            status_pagamento=status_pagamento,
            observacao=observacao or f'Lote: {lote.nome}',
        )
        lote.quantidade_vendida = lote.quantidade_vendida + quantidade_ingressos
        lote.save(update_fields=['quantidade_vendida'])
        recalcular_quantidade_pessoas_evento(evento)
        return ingresso


def remover_ingresso_rock(ingresso):
    with transaction.atomic():
        evento = ingresso.rock_evento
        quantidade = ingresso.quantidade_ingressos
        lote = None
        if ingresso.observacao and ingresso.observacao.startswith('Lote: '):
            nome_lote = ingresso.observacao.replace('Lote: ', '', 1)
            lote = LoteIngressoRock.objects.select_for_update().filter(rock_evento=evento, nome=nome_lote).first()

        ingresso.delete()

        if lote:
            lote.quantidade_vendida = max(lote.quantidade_vendida - quantidade, 0)
            lote.save(update_fields=['quantidade_vendida'])
        else:
            recalcular_quantidade_vendida_por_lote(evento)

        recalcular_quantidade_pessoas_evento(evento)


def confirmar_pagamento_pedido(pedido_pagamento):
    with transaction.atomic():
        pedido_pagamento = PedidoIngressoRock.objects.select_for_update().select_related('lote', 'rock_evento').get(
            pk=pedido_pagamento.pk
        )
        if pedido_pagamento.status == 'pago':
            return pedido_pagamento

        lote = LoteIngressoRock.objects.select_for_update().get(pk=pedido_pagamento.lote_id)
        disponivel = lote.quantidade_total - lote.quantidade_vendida
        if pedido_pagamento.quantidade > disponivel:
            raise PermissionDenied('Quantidade indisponivel para este lote.')

        pedido_pagamento.status = 'pago'
        pedido_pagamento.pago_em = timezone.now()
        pedido_pagamento.save(update_fields=['status', 'pago_em'])

        if pedido_pagamento.nomes_ingressos:
            # Loja: um ingresso (com QR Code) por pessoa, e o email sai depois de gravar.
            criar_ingressos_do_pedido(pedido_pagamento, lote)
            pedido_id = pedido_pagamento.pk
            transaction.on_commit(lambda: _enviar_ingressos_sem_travar(pedido_id))
            return pedido_pagamento

        criar_ingresso_rock(
            evento=pedido_pagamento.rock_evento,
            lote=lote,
            nome=pedido_pagamento.nome_comprador,
            telefone=pedido_pagamento.telefone,
            quantidade_ingressos=pedido_pagamento.quantidade,
            status_pagamento='pago',
            observacao=f'Lote: {pedido_pagamento.lote.nome}',
        )

        return pedido_pagamento


logger = logging.getLogger(__name__)


def novo_codigo_ingresso():
    return uuid.uuid4().hex


def criar_ingressos_do_pedido(pedido, lote):
    """Um IngressoRock por nome do pedido (dentro da transação de confirmar_pagamento_pedido)."""
    ingressos = [
        IngressoRock.objects.create(
            rock_evento=pedido.rock_evento,
            pedido=pedido,
            nome=nome,
            telefone=pedido.telefone,
            quantidade_ingressos=1,
            valor_unitario=lote.preco,
            status_pagamento='pago',
            observacao=f'Lote: {lote.nome}',
            codigo=novo_codigo_ingresso(),
        )
        for nome in pedido.nomes_ingressos
    ]
    lote.quantidade_vendida = lote.quantidade_vendida + len(ingressos)
    lote.save(update_fields=['quantidade_vendida'])
    recalcular_quantidade_pessoas_evento(pedido.rock_evento)
    return ingressos


# =========================
# ESTORNO (devolver o dinheiro e cancelar os ingressos)
# =========================

class EstornoRecusado(Exception):
    """O estorno não pode ser feito; a mensagem é para a equipe."""


def _ingressos_do_pedido(pedido):
    """Ingressos que o pedido gerou. Loja: ligados ao pedido. Compra antiga (morador): a linha com o nome do comprador."""
    ligados = IngressoRock.objects.select_for_update().filter(pedido=pedido)
    if ligados.exists() or pedido.nomes_ingressos:
        return list(ligados)
    antiga = (
        IngressoRock.objects.select_for_update()
        .filter(
            rock_evento=pedido.rock_evento, pedido__isnull=True, nome=pedido.nome_comprador,
            quantidade_ingressos=pedido.quantidade, observacao=f'Lote: {pedido.lote.nome}', status_pagamento='pago',
        )
        .order_by('id')
        .first()
    )
    return [antiga] if antiga else []


def verificar_estorno_possivel(pedido):
    if pedido.status == 'estornado':
        raise EstornoRecusado(f'O pedido {pedido.pk} já foi estornado.')
    if pedido.status != 'pago':
        raise EstornoRecusado(f'O pedido {pedido.pk} não foi pago; não há dinheiro para devolver.')
    entrou = IngressoRock.objects.filter(pedido=pedido, presente_em__isnull=False).values_list('nome', flat=True).first()
    if entrou:
        raise EstornoRecusado(f'{entrou} já entrou no evento com um ingresso do pedido {pedido.pk}. Estorno bloqueado.')


def registrar_estorno(pedido, *, origem, usuario=None, motivo='', estorno_id=''):
    """Parte do sistema: pedido estornado, QR Codes sem valor, vagas de volta no lote, aviso por email.

    Não mexe em dinheiro (isso é do Mercado Pago ou de quem fez o PIX manual). Idempotente.
    """
    with transaction.atomic():
        pedido = PedidoIngressoRock.objects.select_for_update().select_related('lote', 'rock_evento').get(pk=pedido.pk)
        if pedido.status == 'estornado':
            return pedido
        if pedido.status != 'pago':
            raise EstornoRecusado(f'O pedido {pedido.pk} não foi pago; não há dinheiro para devolver.')
        ingressos = _ingressos_do_pedido(pedido)
        devolvidos = sum(i.quantidade_ingressos for i in ingressos if i.status_pagamento == 'pago')
        for ingresso in ingressos:
            ingresso.status_pagamento = 'estornado'
            ingresso.save(update_fields=['status_pagamento'])
        lote = LoteIngressoRock.objects.select_for_update().get(pk=pedido.lote_id)
        lote.quantidade_vendida = max(lote.quantidade_vendida - devolvidos, 0)
        lote.save(update_fields=['quantidade_vendida'])
        recalcular_quantidade_pessoas_evento(pedido.rock_evento)

        pedido.status = 'estornado'
        pedido.estornado_em = timezone.now()
        pedido.estornado_por = usuario if getattr(usuario, 'pk', None) else None
        pedido.estorno_motivo = (motivo or '')[:200]
        pedido.estorno_origem = origem
        pedido.estorno_id = estorno_id or pedido.estorno_id
        pedido.save(update_fields=['status', 'estornado_em', 'estornado_por', 'estorno_motivo', 'estorno_origem', 'estorno_id'])
        pedido_id = pedido.pk
        transaction.on_commit(lambda: _avisar_estorno_sem_travar(pedido_id))
    logger.info('Pedido de ingresso estornado.', extra={'event': 'ingressos.estorno', 'pedido_id': pedido.pk, 'origem': origem})
    return pedido


def estornar_pedido(pedido, *, usuario=None, motivo='', manual=False):
    """Devolve o dinheiro do pedido e cancela os ingressos.

    manual=False: o Mercado Pago devolve o PIX para a conta de quem pagou.
    manual=True: a equipe já devolveu por fora (PIX manual); só registra.
    Levanta EstornoRecusado com a explicação quando não dá.
    """
    from core.services.pix_gateway import consultar_status_por_txid, estornar_pagamento_mercado_pago

    pedido = PedidoIngressoRock.objects.select_related('lote', 'rock_evento').get(pk=pedido.pk)
    verificar_estorno_possivel(pedido)
    if manual:
        return registrar_estorno(pedido, origem='manual', usuario=usuario, motivo=motivo)

    payment_id = pedido.payment_id
    if not payment_id and pedido.txid:
        consulta = consultar_status_por_txid(pedido.txid)
        if consulta.get('status') in {'pago', 'cancelado'}:
            payment_id = str(consulta.get('payment_id') or '')
    if not payment_id:
        raise EstornoRecusado(
            f'Não achei o pagamento do pedido {pedido.pk} no Mercado Pago (pode ter sido um PIX direto na chave). '
            'Devolva o PIX por fora e use "Já devolvi por fora".'
        )
    if payment_id != pedido.payment_id:
        PedidoIngressoRock.objects.filter(pk=pedido.pk).update(payment_id=payment_id)

    # A chave fixa por pedido impede devolver duas vezes (clique duplo, nova tentativa).
    resultado = estornar_pagamento_mercado_pago(payment_id, chave=f'rpf-estorno-{pedido.pk}-{payment_id}')
    if not resultado['ok']:
        raise EstornoRecusado(resultado['erro'])
    return registrar_estorno(pedido, origem='mercado_pago', usuario=usuario, motivo=motivo, estorno_id=resultado['estorno_id'])


def estornar_pedidos_do_evento(evento, *, usuario=None, motivo=''):
    """Evento cancelado: estorna todos os pedidos pagos. Devolve (estornados, [(pedido, erro)])."""
    estornados, falhas = [], []
    for pedido in PedidoIngressoRock.objects.filter(rock_evento=evento, status='pago').order_by('id'):
        try:
            estornados.append(estornar_pedido(pedido, usuario=usuario, motivo=motivo))
        except EstornoRecusado as exc:
            falhas.append((pedido, str(exc)))
    return estornados, falhas


def _avisar_estorno_sem_travar(pedido_id):
    from core.services.ingressos import enviar_aviso_estorno

    try:
        enviar_aviso_estorno(PedidoIngressoRock.todas_as_organizacoes.get(pk=pedido_id))
    except Exception:  # noqa: BLE001 - o estorno já está feito; o email é só aviso
        logger.exception('Falha ao avisar o estorno por email.', extra={'event': 'ingressos.estorno.email_falhou', 'pedido_id': pedido_id})


def _enviar_ingressos_sem_travar(pedido_id):
    """O pagamento já está gravado; se o email falhar, fica registrado no log e na tela do pedido."""
    from core.services.ingressos import enviar_ingressos_por_email

    try:
        enviar_ingressos_por_email(PedidoIngressoRock.todas_as_organizacoes.get(pk=pedido_id))
    except Exception:  # noqa: BLE001 - email não pode desfazer a venda
        logger.exception('Falha ao enviar os ingressos por email.', extra={'event': 'ingressos.email.falhou', 'pedido_id': pedido_id})
