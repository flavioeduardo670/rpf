"""Faturamento de cada operação (rock, festa de terceiros, aluguel de equipamento).

- Nosso Rock: faturamento integral = ingressos + valor arrecadado (bar etc.).
- Aluguel da Casa: valor do aluguel + comissão (%) sobre cada ingresso vendido.
- Só a plataforma: só a comissão (%) sobre cada ingresso vendido.
- Aluguel de equipamento: o valor do aluguel.
- Festa contratada (nós produzimos): o valor do contrato (entra como "outras receitas").

Nas festas de terceiros o dinheiro dos ingressos entra pelo nosso PIX; o que não é
comissão é "repasse ao organizador" (dinheiro de quem contratou, não faturamento).
"""
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

ZERO = Decimal('0.00')
CENTAVO = Decimal('0.01')


def _centavos(valor):
    return Decimal(valor).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def regra(evento):
    pct = evento.comissao_percentual or ZERO
    pct_txt = f'{pct.normalize():f}'.replace('.', ',') + '%'
    return {
        'nosso': 'Integral',
        'aluguel': f'Aluguel + {pct_txt} por ingresso',
        'plataforma': f'{pct_txt} por ingresso',
        'equipamento': 'Aluguel',
        'contratada': 'Contrato',
    }.get(evento.tipo, '')


def faturamento_da_operacao(evento, receita_ingressos):
    """Dict com as partes do faturamento. receita_ingressos = valor dos ingressos pagos."""
    receita_ingressos = receita_ingressos or ZERO
    valor = evento.valor_arrecadado or ZERO
    partes = {'ingressos': ZERO, 'comissao': ZERO, 'aluguel': ZERO, 'outras': ZERO, 'repasse': ZERO}
    if evento.tipo == 'nosso':
        partes['ingressos'] = receita_ingressos
        partes['outras'] = valor
    elif evento.tipo in ('aluguel', 'plataforma'):
        partes['comissao'] = _centavos(receita_ingressos * (evento.comissao_percentual or ZERO) / 100)
        partes['repasse'] = receita_ingressos - partes['comissao']
        if evento.tipo == 'aluguel':
            partes['aluguel'] = valor
    elif evento.tipo == 'equipamento':
        partes['aluguel'] = valor
    elif evento.tipo == 'contratada':
        partes['outras'] = valor
    partes['faturamento'] = partes['ingressos'] + partes['comissao'] + partes['aluguel'] + partes['outras']
    partes['regra'] = regra(evento)
    return partes


MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']


def montar_faturamento(ano=None, mes=None, tipo=''):
    """Operações do período com o faturamento de cada uma, totais por tipo e por mês."""
    from core.models import RockEvento
    from core.services.painel_rock import resumo_por_evento

    eventos = RockEvento.objects.all()
    if ano:
        eventos = eventos.filter(data__year=ano)
        if mes:
            eventos = eventos.filter(data__month=mes)
    if tipo:
        eventos = eventos.filter(tipo=tipo)
    linhas = resumo_por_evento(eventos.order_by('data', 'id'))
    hoje = timezone.localdate()
    for linha in linhas:
        linha['tipo_codigo'] = linha['evento'].tipo
        linha['organizador'] = linha['evento'].organizador
        # Já aconteceu e não tem nenhum valor: falta lançar (aluguel, receitas, ingressos).
        linha['a_realizar'] = linha['data'] > hoje
        linha['sem_valor'] = not linha['a_realizar'] and not linha['faturamento'] and not linha['receita_ingressos']

    def soma(chave, itens=linhas):
        return sum((l[chave] for l in itens), ZERO)

    total = soma('faturamento')
    por_tipo = []
    for codigo, rotulo in RockEvento.TIPO_CHOICES:
        itens = [l for l in linhas if l['tipo_codigo'] == codigo]
        valor = soma('faturamento', itens)
        por_tipo.append({
            'codigo': codigo, 'rotulo': rotulo, 'operacoes': len(itens), 'faturamento': valor,
            'fatia': round(valor * 100 / total, 1) if total else None,
        })
    terceiros = [l for l in linhas if l['tipo_codigo'] in RockEvento.TIPOS_DE_TERCEIROS]
    totais = {
        'operacoes': len(linhas),
        'faturamento': total,
        'ingressos_proprios': soma('ingressos_proprios'),
        'comissao': soma('comissao'),
        'aluguel': soma('aluguel'),
        'outras': soma('faturamento') - soma('ingressos_proprios') - soma('comissao') - soma('aluguel'),
        'vendas_ingressos': soma('receita_ingressos'),
        'vendas_terceiros': soma('receita_ingressos', terceiros),
        'repasse': soma('repasse'),
        'vendidos': sum(l['vendidos'] for l in linhas),
        'media_por_operacao': (total / len(linhas)).quantize(CENTAVO) if linhas else ZERO,
        'sem_valor': [l for l in linhas if l['sem_valor']],
        'a_realizar': sum(1 for l in linhas if l['a_realizar']),
    }

    # Por mês: os 12 meses do ano escolhido, ou os meses que têm operação (todos os anos).
    if ano and not mes:
        chaves = [(ano, m) for m in range(1, 13)]
    else:
        chaves = sorted({(l['data'].year, l['data'].month) for l in linhas})
    por_mes = []
    for a, m in chaves:
        itens = [l for l in linhas if (l['data'].year, l['data'].month) == (a, m)]
        por_mes.append({
            'ano': a, 'mes': m, 'rotulo': f'{MESES[m - 1]}/{str(a)[2:]}',
            'por_tipo': {codigo: soma('faturamento', [l for l in itens if l['tipo_codigo'] == codigo]) for codigo, _ in RockEvento.TIPO_CHOICES},
            'total': soma('faturamento', itens), 'operacoes': len(itens),
        })
    return {'linhas': linhas, 'totais': totais, 'por_tipo': por_tipo, 'por_mes': por_mes}
