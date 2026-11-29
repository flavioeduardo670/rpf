"""Parcelas das notas de compra (usadas na tela de compras e na leitura da NFC-e)."""
from datetime import timedelta
from decimal import Decimal

from core.models import NotaParcela


def _primeiro_vencimento(data_emissao):
    mes = (data_emissao.replace(day=1) + timedelta(days=32)).replace(day=1) if data_emissao.day >= 5 else data_emissao.replace(day=1)
    return mes.replace(day=5), mes


def criar_parcelas_nota(nota):
    if nota.parcelas.exists():
        return
    quantidade = nota.quantidade_parcelas or 1
    quantidade_itens = nota.quantidade or 0
    total = (nota.valor or Decimal('0.00')) * quantidade_itens if quantidade_itens > 0 else (nota.valor or Decimal('0.00'))
    vencimento, mes_ref = _primeiro_vencimento(nota.data_emissao)
    valor_parcela = (total / quantidade).quantize(Decimal('0.01')) if quantidade else total
    restante = total
    for idx in range(1, quantidade + 1):
        valor = valor_parcela if idx < quantidade else restante.quantize(Decimal('0.01'))
        NotaParcela.objects.create(nota=nota, numero=idx, valor=valor, vencimento=vencimento, mes_referencia=mes_ref, status='pendente')
        restante -= valor
        mes_ref = (mes_ref + timedelta(days=32)).replace(day=1)
        vencimento = mes_ref.replace(day=5)
