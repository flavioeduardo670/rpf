"""Painel de resultados dos rocks: números por evento, totais do período e detalhes de um evento.

Definições (as mesmas na tela e na planilha):
- Ingressos vendidos: ingressos pagos (loja e lançados pela equipe), sem os estornados.
- Vendas de ingressos (receita_ingressos): soma de quantidade x valor dos ingressos pagos.
- Faturamento: o que é da casa, pela regra de cada tipo (core/services/faturamento.py):
  nosso rock = ingressos + valor arrecadado; festa de terceiros = comissão (+ aluguel);
  aluguel de equipamento = valor do aluguel.
- Gastos: notas fiscais de compras ligadas ao evento (o mesmo "Total gasto" da tela de eventos).
- Resultado: faturamento - gastos.
- Comparecimento: ingressos com QR Code que passaram na portaria / ingressos com QR Code.
"""
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Case, Count, DecimalField, ExpressionWrapper, F, Q, Sum, When
from django.utils import timezone

from core.services.faturamento import faturamento_da_operacao
from core.models import IngressoRock, LoteIngressoRock, NotaFiscal, PedidoIngressoRock, RockEvento

ZERO = Decimal('0.00')
_DINHEIRO = DecimalField(max_digits=14, decimal_places=2)
FAIXAS_ANTECEDENCIA = [
    ('No dia', 0, 0),
    ('1 a 3 dias', 1, 3),
    ('4 a 7 dias', 4, 7),
    ('8 a 14 dias', 8, 14),
    ('15 a 30 dias', 15, 30),
    ('Mais de 30 dias', 31, None),
]


def faixa_antecedencia(dias):
    """Rótulo da faixa para uma compra feita `dias` antes do evento (no dia ou depois: 'No dia')."""
    if dias <= 0:
        return FAIXAS_ANTECEDENCIA[0][0]
    for rotulo, inicio, fim in FAIXAS_ANTECEDENCIA[1:]:
        if dias >= inicio and (fim is None or dias <= fim):
            return rotulo
    return FAIXAS_ANTECEDENCIA[-1][0]


def _pct(parte, todo):
    return round(parte * 100 / todo, 1) if todo else None


def gastos_por_evento(ids):
    total = ExpressionWrapper(
        Case(When(quantidade__gt=0, then=F('quantidade') * F('valor')), default=F('valor'), output_field=_DINHEIRO),
        output_field=_DINHEIRO,
    )
    return {
        linha['rock_evento_id']: linha['total'] or ZERO
        for linha in NotaFiscal.objects.filter(
            setor='compras', categoria_compra='rock', rock_evento_id__in=ids, tipo_item='Bem de Troca',
        ).annotate(total_valor=total).values('rock_evento_id').annotate(total=Sum('total_valor'))
    }


def filtrar_eventos(ano=None, tipo=''):
    eventos = RockEvento.objects.all()
    if ano:
        eventos = eventos.filter(data__year=ano)
    if tipo:
        eventos = eventos.filter(tipo=tipo)
    return eventos.order_by('data', 'id')


def anos_com_eventos():
    return sorted({d.year for d in RockEvento.objects.values_list('data', flat=True)}, reverse=True)


def resumo_por_evento(eventos):
    """Uma linha por evento, em ordem de data."""
    eventos = list(eventos)
    ids = [e.pk for e in eventos]
    valor = ExpressionWrapper(F('quantidade_ingressos') * F('valor_unitario'), output_field=_DINHEIRO)
    ingressos = {
        linha['rock_evento_id']: linha
        for linha in IngressoRock.objects.filter(rock_evento_id__in=ids, status_pagamento='pago')
        .values('rock_evento_id').annotate(
            vendidos=Sum('quantidade_ingressos'),
            receita=Sum(valor),
            vendidos_online=Sum('quantidade_ingressos', filter=Q(pedido__isnull=False)),
            receita_online=Sum(valor, filter=Q(pedido__isnull=False)),
            com_qr=Count('id', filter=Q(codigo__isnull=False)),
            presentes=Count('id', filter=Q(codigo__isnull=False, presente_em__isnull=False)),
        )
    }
    pedidos = {
        linha['rock_evento_id']: linha
        for linha in PedidoIngressoRock.objects.filter(rock_evento_id__in=ids).values('rock_evento_id').annotate(
            criados=Count('id'),
            pagos=Count('id', filter=Q(status='pago')),
            estornados=Count('id', filter=Q(status='estornado')),
            valor_estornado=Sum('valor_total', filter=Q(status='estornado')),
            compradores=Count('usuario', filter=Q(status='pago'), distinct=True),
        )
    }
    capacidade = {
        linha['rock_evento_id']: linha['total'] or 0
        for linha in LoteIngressoRock.objects.filter(rock_evento_id__in=ids).values('rock_evento_id').annotate(total=Sum('quantidade_total'))
    }
    gastos = gastos_por_evento(ids)
    hoje = timezone.localdate()
    linhas = []
    for evento in eventos:
        i = ingressos.get(evento.pk, {})
        p = pedidos.get(evento.pk, {})
        vendidos = i.get('vendidos') or 0
        receita = i.get('receita') or ZERO
        fat = faturamento_da_operacao(evento, receita)
        gasto = gastos.get(evento.pk, ZERO)
        cap = capacidade.get(evento.pk, 0)
        com_qr = i.get('com_qr') or 0
        presentes = i.get('presentes') or 0
        criados = p.get('criados') or 0
        pagos = p.get('pagos') or 0
        estornados = p.get('estornados') or 0
        linhas.append({
            'evento': evento,
            'id': evento.pk,
            'nome': evento.nome,
            'data': evento.data,
            'tipo': evento.get_tipo_display(),
            'realizado': evento.data <= hoje,
            'vendidos': vendidos,
            'vendidos_online': i.get('vendidos_online') or 0,
            'vendidos_equipe': vendidos - (i.get('vendidos_online') or 0),
            'receita_ingressos': receita,
            'receita_online': i.get('receita_online') or ZERO,
            'receita_equipe': receita - (i.get('receita_online') or ZERO),
            # Faturamento = ingressos próprios + (aluguel, comissão e outras receitas).
            'ingressos_proprios': fat['ingressos'],
            'outras_receitas': fat['faturamento'] - fat['ingressos'],
            'comissao': fat['comissao'],
            'aluguel': fat['aluguel'],
            'repasse': fat['repasse'],
            'regra': fat['regra'],
            'faturamento': fat['faturamento'],
            'receita_total': fat['faturamento'],
            'gastos': gasto,
            'resultado': fat['faturamento'] - gasto,
            'margem': _pct(fat['faturamento'] - gasto, fat['faturamento']),
            'capacidade': cap,
            'ocupacao': _pct(vendidos, cap),
            'preco_medio': (receita / vendidos).quantize(Decimal('0.01')) if vendidos else None,
            'com_qr': com_qr,
            'presentes': presentes,
            'comparecimento': _pct(presentes, com_qr) if evento.data <= hoje else None,
            'pedidos_criados': criados,
            'pedidos_pagos': pagos,
            'pedidos_estornados': estornados,
            'valor_estornado': p.get('valor_estornado') or ZERO,
            # Pedido que chegou a ser pago (mesmo se estornado depois) conta como convertido.
            'conversao': _pct(pagos + estornados, criados),
            'compradores': p.get('compradores') or 0,
        })
    return linhas


def totais(linhas):
    def soma(chave):
        return sum((l[chave] for l in linhas), ZERO if linhas and isinstance(linhas[0][chave], Decimal) else 0)

    t = {chave: soma(chave) for chave in (
        'vendidos', 'vendidos_online', 'vendidos_equipe', 'receita_ingressos', 'receita_online', 'receita_equipe',
        'outras_receitas', 'receita_total', 'gastos', 'resultado', 'capacidade', 'com_qr', 'presentes',
        'ingressos_proprios', 'comissao', 'aluguel', 'repasse', 'faturamento',
        'pedidos_criados', 'pedidos_pagos', 'pedidos_estornados', 'valor_estornado',
    )}
    realizados = [l for l in linhas if l['realizado']]
    t['eventos'] = len(linhas)
    t['eventos_realizados'] = len(realizados)
    t['ocupacao'] = _pct(t['vendidos'], t['capacidade'])
    t['margem'] = _pct(t['resultado'], t['receita_total'])
    t['preco_medio'] = (t['receita_ingressos'] / t['vendidos']).quantize(Decimal('0.01')) if t['vendidos'] else None
    t['comparecimento'] = _pct(sum(l['presentes'] for l in realizados), sum(l['com_qr'] for l in realizados))
    t['conversao'] = _pct(t['pedidos_pagos'] + t['pedidos_estornados'], t['pedidos_criados'])
    t['publico_medio'] = round(t['vendidos'] / len(linhas)) if linhas else 0
    t['resultado_medio'] = (t['resultado'] / len(linhas)).quantize(Decimal('0.01')) if linhas else ZERO
    t['fatia_online'] = _pct(t['vendidos_online'], t['vendidos'])
    if linhas:
        melhor = max(linhas, key=lambda l: l['resultado'])
        t['melhor_evento'] = melhor if melhor['resultado'] > 0 else None
    else:
        t['melhor_evento'] = None
    return t


def clientes(eventos):
    """Compradores da loja no período: únicos, os que voltaram (2+ eventos) e os novos."""
    ids = [e.pk for e in eventos]
    pares = set(
        PedidoIngressoRock.objects.filter(rock_evento_id__in=ids, status='pago', usuario__isnull=False)
        .values_list('usuario_id', 'rock_evento_id')
    )
    por_cliente = Counter(usuario for usuario, _ in pares)
    unicos = len(por_cliente)
    voltaram = sum(1 for n in por_cliente.values() if n >= 2)
    return {'unicos': unicos, 'voltaram': voltaram, 'taxa_retorno': _pct(voltaram, unicos)}


def detalhe_evento(evento):
    """Vendas por dia (acumulado), lotes e com quanta antecedência as pessoas compram."""
    hoje = timezone.localdate()
    ingressos = list(
        IngressoRock.objects.filter(rock_evento=evento, status_pagamento='pago')
        .values('criado_em', 'quantidade_ingressos', 'pedido_id')
    )
    por_dia = defaultdict(lambda: {'online': 0, 'equipe': 0})
    antecedencia = Counter()
    for ing in ingressos:
        dia = timezone.localdate(ing['criado_em'])
        canal = 'online' if ing['pedido_id'] else 'equipe'
        por_dia[dia][canal] += ing['quantidade_ingressos']
        antecedencia[faixa_antecedencia((evento.data - dia).days)] += ing['quantidade_ingressos']
    vendas_dia = []
    if por_dia:
        dia, fim = min(por_dia), max(max(por_dia), min(evento.data, hoje))
        acumulado = 0
        while dia <= fim:
            n = por_dia[dia]['online'] + por_dia[dia]['equipe'] if dia in por_dia else 0
            acumulado += n
            vendas_dia.append({'dia': dia, 'online': por_dia[dia]['online'] if dia in por_dia else 0,
                               'equipe': por_dia[dia]['equipe'] if dia in por_dia else 0, 'vendidos': n, 'acumulado': acumulado})
            dia += timedelta(days=1)
    lotes = []
    for lote in evento.lotes.order_by('id'):
        lotes.append({
            'nome': lote.nome, 'preco': lote.preco, 'capacidade': lote.quantidade_total,
            'vendidos': lote.quantidade_vendida, 'disponiveis': lote.quantidade_disponivel,
            'receita': lote.preco * lote.quantidade_vendida, 'ocupacao': _pct(lote.quantidade_vendida, lote.quantidade_total),
        })
    return {
        'evento': evento,
        'vendas_dia': vendas_dia,
        'lotes': lotes,
        'antecedencia': [{'faixa': rotulo, 'vendidos': antecedencia.get(rotulo, 0)} for rotulo, _, _ in FAIXAS_ANTECEDENCIA],
        'dia_de_pico': max(vendas_dia, key=lambda d: d['vendidos']) if vendas_dia else None,
    }


def montar_painel(ano=None, tipo='', evento_id=None):
    eventos = list(filtrar_eventos(ano, tipo))
    linhas = resumo_por_evento(eventos)
    foco = None
    if evento_id:
        foco = next((e for e in eventos if e.pk == evento_id), None)
    if foco is None and eventos:
        hoje = timezone.localdate()
        # Sem escolha: o próximo evento (vendas em andamento) ou, se não houver, o último que aconteceu.
        futuros = [e for e in eventos if e.data >= hoje]
        foco = futuros[0] if futuros else eventos[-1]
    return {
        'linhas': linhas,
        'totais': totais(linhas),
        'clientes': clientes(eventos),
        'foco': detalhe_evento(foco) if foco else None,
    }
