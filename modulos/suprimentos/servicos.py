"""Regras de compras: alçada de aprovação, mapa de cotação, pedido e recebimento."""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from core.models import Organizacao
from core.views.common import eh_gestor

from .models import Cotacao, ItemCotacao, Pedido

ZERO = Decimal('0')
COTACOES_MINIMAS = 3


class CompraInvalida(ValueError):
    pass


def pode_aprovar(user, requisicao):
    return eh_gestor(user) or requisicao.centro.pode_aprovar(user, requisicao.valor_estimado)


def quem_aprova(requisicao):
    centro = requisicao.centro
    if centro.responsavel and requisicao.valor_estimado <= centro.limite_aprovacao:
        nome = centro.responsavel.get_full_name() or centro.responsavel.username
        return f'{nome} (responsável pelo centro, alçada até R$ {centro.limite_aprovacao:,.2f})'.replace(',', 'X').replace('.', ',').replace('X', '.')
    return 'a gestão (acima da alçada do centro)'


def decidir(requisicao, user, aprovar, motivo=''):
    if requisicao.status != 'aguardando':
        raise CompraInvalida('esta requisição já foi decidida')
    if not pode_aprovar(user, requisicao):
        raise CompraInvalida('o valor passa da sua alçada neste centro de custo')
    if not aprovar and not motivo.strip():
        raise CompraInvalida('diga o motivo da reprovação')
    requisicao.status = 'aprovada' if aprovar else 'reprovada'
    requisicao.decidida_por, requisicao.decidida_em, requisicao.motivo = user, timezone.now(), motivo.strip()[:200]
    requisicao.save(update_fields=['status', 'decidida_por', 'decidida_em', 'motivo'])


@transaction.atomic
def registrar_cotacao(requisicao, fornecedor, precos, prazo_entrega_dias=7, condicao_pagamento='28', frete=ZERO, observacao=''):
    """``precos`` = {item_id: preço unitário}; todo item da requisição precisa de preço."""
    if requisicao.status != 'aprovada':
        raise CompraInvalida('só dá para cotar requisição aprovada')
    itens = list(requisicao.itens.all())
    faltando = [i.descricao for i in itens if precos.get(i.pk) in (None, '')]
    if faltando:
        raise CompraInvalida(f'falta o preço de: {", ".join(faltando)}')
    cotacao = Cotacao.objects.create(requisicao=requisicao, fornecedor=fornecedor, prazo_entrega_dias=prazo_entrega_dias,
                                     condicao_pagamento=condicao_pagamento or 'à vista', frete=frete or ZERO, observacao=observacao)
    for item in itens:
        preco = Decimal(str(precos[item.pk]).replace(',', '.'))
        if preco < 0:
            raise CompraInvalida('preço negativo')
        ItemCotacao.objects.create(cotacao=cotacao, item=item, preco_unitario=preco)
    return cotacao


def mapa(requisicao):
    """Mapa de cotação: uma linha por item, uma coluna por fornecedor; destaca o menor preço."""
    cotacoes = list(requisicao.cotacoes.select_related('fornecedor').prefetch_related('itens'))
    precos = {(ic.cotacao_id, ic.item_id): ic.preco_unitario for c in cotacoes for ic in c.itens.all()}
    linhas = []
    for item in requisicao.itens.all():
        valores = [precos.get((c.pk, item.pk)) for c in cotacoes]
        menor = min((v for v in valores if v is not None), default=None)
        linhas.append({'item': item, 'celulas': [{'preco': v, 'total': v * item.quantidade if v is not None else None,
                                                  'menor': v is not None and v == menor and len(cotacoes) > 1} for v in valores]})
    totais = [c.total for c in cotacoes]
    melhor = min(totais) if totais else None
    colunas = [{'cotacao': c, 'total': t, 'melhor': t == melhor and len(cotacoes) > 1,
                'saving': requisicao.valor_estimado - t, 'acima': t - requisicao.valor_estimado} for c, t in zip(cotacoes, totais)]
    return {'colunas': colunas, 'linhas': linhas, 'faltam': max(0, COTACOES_MINIMAS - len(cotacoes))}


@transaction.atomic
def emitir_pedido(requisicao, cotacao, user, justificativa=''):
    if requisicao.status != 'aprovada':
        raise CompraInvalida('a requisição precisa estar aprovada e sem pedido')
    if cotacao.requisicao_id != requisicao.pk:
        raise CompraInvalida('cotação de outra requisição')
    pedido = Pedido.objects.create(
        requisicao=requisicao, cotacao=cotacao, fornecedor=cotacao.fornecedor, total=cotacao.total.quantize(Decimal('0.01')),
        condicao_pagamento=cotacao.condicao_pagamento, emitido_por=user,
        previsao_entrega=timezone.localdate() + timedelta(days=cotacao.prazo_entrega_dias),
    )
    requisicao.status = 'pedido'
    requisicao.save(update_fields=['status'])
    return pedido


@transaction.atomic
def receber(pedido, nota_fiscal, user=None, data=None):
    """Dá entrada no pedido: gera os títulos a pagar e atualiza o custo da matéria-prima."""
    if pedido.status != 'emitido':
        raise CompraInvalida('este pedido não está aguardando entrega')
    if not (nota_fiscal or '').strip():
        raise CompraInvalida('informe o número da nota fiscal')
    data = data or timezone.localdate()
    pedido.status, pedido.nota_fiscal, pedido.recebido_em, pedido.recebido_por = 'recebido', nota_fiscal.strip()[:40], data, user
    pedido.save(update_fields=['status', 'nota_fiscal', 'recebido_em', 'recebido_por'])
    requisicao = pedido.requisicao
    requisicao.status = 'recebida'
    requisicao.save(update_fields=['status'])
    titulos = []
    org = Organizacao.objects.get(pk=pedido.organizacao_id)
    if 'financas' in org.modulos_ativos:
        from modulos.financas.servicos import lancar_parcelado

        titulos = lancar_parcelado(
            'pagar', f'{pedido.numero} — {pedido.fornecedor}', pedido.total, pedido.condicao_pagamento, data,
            [(requisicao.centro, requisicao.conta, 1)], parceiro=pedido.fornecedor, documento=pedido.nota_fiscal,
            competencia=data, origem='compras', pedido=pedido, usuario=user,
        )
    for ic in pedido.cotacao.itens.select_related('item__materia_prima'):
        materia = ic.item.materia_prima
        if materia is not None and ic.preco_unitario > 0:
            materia.custo_unitario = ic.preco_unitario
            materia.save(update_fields=['custo_unitario'])
    return titulos
