"""Regras do financeiro: lançar títulos com rateio, parcelar, baixar e montar os relatórios."""
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from .models import Baixa, CentroCusto, ContaBancaria, ContaContabil, Orcamento, Rateio, Titulo

ZERO = Decimal('0')
CENTAVO = Decimal('0.01')


class LancamentoInvalido(ValueError):
    pass


def primeiro_dia(dia):
    return dia.replace(day=1)


def soma_meses(mes, n):
    total = mes.year * 12 + mes.month - 1 + n
    return date(total // 12, total % 12 + 1, 1)


def fim_do_mes(mes):
    return soma_meses(primeiro_dia(mes), 1) - timedelta(days=1)


def dividir(valor, pesos):
    """Divide ``valor`` proporcionalmente aos pesos, em centavos, sem perder centavo no arredondamento."""
    valor = Decimal(valor)
    total = sum(pesos)
    if not pesos or total <= 0:
        raise LancamentoInvalido('nada para dividir')
    partes = [(valor * Decimal(p) / Decimal(total)).quantize(CENTAVO, ROUND_HALF_UP) for p in pesos]
    partes[-1] += valor - sum(partes)
    return partes


def condicao_em_dias(condicao):
    """'30/60/90' → [30, 60, 90]; 'à vista' ou vazio → [0]; '28 ddl' → [28]."""
    dias = [int(n) for n in re.findall(r'\d+', condicao or '')]
    return dias or [0]


def parcelas(valor, condicao, base):
    """Lista de (vencimento, valor, '1/3') a partir da condição de pagamento."""
    dias = condicao_em_dias(condicao)
    valores = dividir(valor, [1] * len(dias))
    return [(base + timedelta(days=d), v, f'{i}/{len(dias)}' if len(dias) > 1 else '')
            for i, (d, v) in enumerate(zip(dias, valores), start=1)]


@transaction.atomic
def lancar(tipo, descricao, vencimento, valor, rateios, parceiro=None, competencia=None, documento='',
           parcela='', origem='manual', pedido=None, usuario=None):
    """Cria o título e o rateio. ``rateios`` = [(centro, conta, valor)]; a soma tem de bater com o valor."""
    valor = Decimal(valor).quantize(CENTAVO)
    if valor <= 0:
        raise LancamentoInvalido('o valor precisa ser maior que zero')
    if not rateios:
        raise LancamentoInvalido('informe ao menos um centro de custo')
    soma = sum(Decimal(v) for _c, _k, v in rateios)
    if soma.quantize(CENTAVO) != valor:
        raise LancamentoInvalido(f'o rateio soma R$ {soma:.2f}, mas o título é de R$ {valor:.2f}')
    titulo = Titulo.objects.create(
        tipo=tipo, parceiro=parceiro, descricao=descricao[:150], documento=documento, parcela=parcela,
        competencia=primeiro_dia(competencia or vencimento), vencimento=vencimento, valor=valor,
        origem=origem, pedido=pedido, criado_por=usuario,
    )
    Rateio.objects.bulk_create(Rateio(titulo=titulo, centro=c, conta=k, valor=Decimal(v).quantize(CENTAVO)) for c, k, v in rateios)
    return titulo


@transaction.atomic
def lancar_parcelado(tipo, descricao, valor, condicao, base, rateios_pct, **kwargs):
    """Um título por parcela; ``rateios_pct`` = [(centro, conta, peso)], aplicado em cada parcela."""
    titulos = []
    for vencimento, valor_parcela, parcela in parcelas(valor, condicao, base):
        partes = dividir(valor_parcela, [p for _c, _k, p in rateios_pct])
        rateios = [(c, k, v) for (c, k, _p), v in zip(rateios_pct, partes)]
        titulos.append(lancar(tipo, descricao, vencimento, valor_parcela, rateios, parcela=parcela, **kwargs))
    return titulos


@transaction.atomic
def baixar(titulo, conta_bancaria, valor, data=None, usuario=None, observacao=''):
    if titulo.status != 'aberto':
        raise LancamentoInvalido('este título não está em aberto')
    try:
        valor = Decimal(str(valor).replace(',', '.')).quantize(CENTAVO)
    except ArithmeticError:
        raise LancamentoInvalido('valor inválido')
    if valor <= 0 or valor > titulo.saldo:
        raise LancamentoInvalido(f'o valor deve ficar entre R$ 0,01 e o saldo de R$ {titulo.saldo:.2f}')
    baixa = Baixa.objects.create(titulo=titulo, conta_bancaria=conta_bancaria, valor=valor,
                                 data=data or timezone.localdate(), registrado_por=usuario, observacao=observacao)
    if titulo.saldo <= 0:
        titulo.status = 'pago'
        titulo.save(update_fields=['status'])
    return baixa


def com_baixado(titulos):
    """Anota o total baixado (evita uma consulta por título nas listas)."""
    titulos = list(titulos)
    totais = dict(Baixa.objects.filter(titulo__in=titulos).values('titulo').annotate(s=Sum('valor')).values_list('titulo', 's'))
    for t in titulos:
        t._baixado = totais.get(t.pk) or ZERO
    return titulos


# --- relatórios ---------------------------------------------------------------------

def realizado(inicio, fim, centros=None):
    """{(centro_id, conta_id): valor} por competência, sem os cancelados."""
    rateios = Rateio.objects.filter(titulo__competencia__gte=inicio, titulo__competencia__lte=fim).exclude(titulo__status='cancelado')
    if centros is not None:
        rateios = rateios.filter(centro__in=centros)
    return {(r['centro'], r['conta']): r['s'] for r in rateios.values('centro', 'conta').annotate(s=Sum('valor'))}


def orcado(inicio, fim, centros=None):
    linhas = Orcamento.objects.filter(mes__gte=inicio, mes__lte=fim)
    if centros is not None:
        linhas = linhas.filter(centro__in=centros)
    return {(o['centro'], o['conta']): o['s'] for o in linhas.values('centro', 'conta').annotate(s=Sum('valor'))}


DRE_LINHAS = [
    # (chave, rótulo, grupos somados, sinal) — subtotais calculados em seguida
    ('receita', 'Receita bruta', ['receita'], 1),
    ('deducoes', '(−) Impostos e deduções', ['deducoes'], -1),
    ('receita_liquida', '= Receita líquida', None, None),
    ('materia_prima', '(−) Matéria-prima e embalagens', ['materia_prima'], -1),
    ('custo_producao', '(−) Outros custos de produção', ['custo_producao'], -1),
    ('lucro_bruto', '= Lucro bruto', None, None),
    ('despesa_comercial', '(−) Despesas comerciais e logística', ['despesa_comercial'], -1),
    ('despesa_administrativa', '(−) Despesas administrativas', ['despesa_administrativa'], -1),
    ('resultado_operacional', '= Resultado operacional', None, None),
    ('financeiro', '(−) Resultado financeiro', ['financeiro'], -1),
    ('resultado', '= Resultado do período', None, None),
]
SUBTOTAIS = {
    'receita_liquida': ['receita', 'deducoes'],
    'lucro_bruto': ['receita_liquida', 'materia_prima', 'custo_producao'],
    'resultado_operacional': ['lucro_bruto', 'despesa_comercial', 'despesa_administrativa'],
    'resultado': ['resultado_operacional', 'financeiro'],
}


def dre(meses, centros=None):
    """DRE gerencial por mês. Devolve {'meses', 'linhas': [{chave, rotulo, valores, total, subtotal, pct}]}."""
    grupo_da_conta = dict(ContaContabil.objects.values_list('pk', 'grupo'))
    por_mes = []
    for mes in meses:
        soma = defaultdict(lambda: ZERO)
        for (_centro, conta), valor in realizado(mes, fim_do_mes(mes), centros).items():
            soma[grupo_da_conta[conta]] += valor
        valores = {}
        for chave, _rotulo, grupos, sinal in DRE_LINHAS:
            if grupos:
                valores[chave] = sinal * sum(soma[g] for g in grupos)
            else:
                valores[chave] = sum(valores[c] for c in SUBTOTAIS[chave])
        valores['investimento'] = soma['investimento']
        por_mes.append(valores)
    linhas = []
    receita_total = sum(v['receita_liquida'] for v in por_mes)
    for chave, rotulo, grupos, _sinal in DRE_LINHAS:
        valores = [v[chave] for v in por_mes]
        total = sum(valores)
        linhas.append({'chave': chave, 'rotulo': rotulo, 'valores': valores, 'total': total, 'subtotal': grupos is None,
                       'pct': (total / receita_total * 100) if receita_total else None})
    return {'meses': meses, 'linhas': linhas, 'investimento': sum(v['investimento'] for v in por_mes)}


def orcado_realizado(mes_inicio, mes_fim):
    """Uma linha por centro de custo (com os filhos somados no pai)."""
    centros = list(CentroCusto.objects.filter(ativo=True))
    arvore = [(c.pk, c.pai_id) for c in centros]
    real = defaultdict(lambda: ZERO)
    previsto = defaultdict(lambda: ZERO)
    # Orçamento de centro é de gasto: receita e impostos sobre venda ficam de fora.
    receitas = set(ContaContabil.objects.filter(grupo__in=('receita', 'deducoes')).values_list('pk', flat=True))
    for (centro, conta), valor in realizado(mes_inicio, fim_do_mes(mes_fim)).items():
        if conta not in receitas:
            real[centro] += valor
    for (centro, conta), valor in orcado(mes_inicio, mes_fim).items():
        if conta not in receitas:
            previsto[centro] += valor
    linhas = []
    for c in centros:
        ids = c.ids_da_arvore(arvore)
        r, p = sum(real[i] for i in ids), sum(previsto[i] for i in ids)
        pct = (r / p * 100) if p else None
        linhas.append({'centro': c, 'real': r, 'orcado': p, 'pct': pct, 'diferenca': r - p,
                       'situacao': 'sem_orcamento' if not p else ('estourado' if pct > 105 else ('atencao' if pct > 100 else 'ok'))})
    return linhas


def saldo_em_caixa(ate=None):
    return sum((c.saldo(ate) for c in ContaBancaria.objects.filter(ativa=True)), ZERO)


def fluxo_de_caixa(hoje, semanas=13):
    """Saldo projetado por semana: saldo de hoje + a receber − a pagar em aberto (vencidos entram na 1ª semana)."""
    abertos = com_baixado(Titulo.objects.filter(status='aberto'))
    saldo = saldo_em_caixa(hoje)
    inicio = hoje - timedelta(days=hoje.weekday())
    linhas = []
    for n in range(semanas):
        de, ate = inicio + timedelta(weeks=n), inicio + timedelta(weeks=n, days=6)
        na_semana = [t for t in abertos if (t.vencimento <= ate if n == 0 else de <= t.vencimento <= ate)]
        entra = sum((t.saldo for t in na_semana if t.tipo == 'receber'), ZERO)
        sai = sum((t.saldo for t in na_semana if t.tipo == 'pagar'), ZERO)
        saldo += entra - sai
        linhas.append({'de': de, 'ate': ate, 'entradas': entra, 'saidas': sai, 'saldo': saldo})
    return linhas


def resumo_titulos(hoje, dias=30):
    abertos = com_baixado(Titulo.objects.filter(status='aberto'))
    limite = hoje + timedelta(days=dias)

    def soma(tipo, filtro):
        return sum((t.saldo for t in abertos if t.tipo == tipo and filtro(t)), ZERO)

    return {
        'pagar_vencido': soma('pagar', lambda t: t.vencimento < hoje),
        'receber_vencido': soma('receber', lambda t: t.vencimento < hoje),
        'pagar_proximos': soma('pagar', lambda t: hoje <= t.vencimento <= limite),
        'receber_proximos': soma('receber', lambda t: hoje <= t.vencimento <= limite),
    }


def buscar_titulos(tipo='', situacao='', centro=None, texto=''):
    titulos = Titulo.objects.select_related('parceiro').prefetch_related('rateios__centro')
    if tipo:
        titulos = titulos.filter(tipo=tipo)
    hoje = timezone.localdate()
    if situacao == 'vencido':
        titulos = titulos.filter(status='aberto', vencimento__lt=hoje)
    elif situacao in ('aberto', 'pago', 'cancelado'):
        titulos = titulos.filter(status=situacao)
    if centro is not None:
        titulos = titulos.filter(rateios__centro__in=centro.ids_da_arvore()).distinct()
    if texto:
        titulos = titulos.filter(Q(descricao__icontains=texto) | Q(parceiro__nome__icontains=texto) | Q(documento__icontains=texto))
    return titulos
