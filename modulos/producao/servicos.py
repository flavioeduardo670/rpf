"""Consumo previsto × real, apontamentos e encerramento de lote."""
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from core.models import Organizacao

from .models import Consumo, Lote, MateriaPrima

ZERO = Decimal('0')


class ApontamentoInvalido(ValueError):
    pass


def balanco(lote, itens=None, consumos=None):
    """Linhas do previsto × real do lote, uma por matéria-prima.

    Cada linha: materia, previsto, real, desvio (quantidade), desvio_pct,
    tolerancia, custo_desvio (R$, positivo = gastou a mais) e situacao
    ('ok', 'acima', 'abaixo', 'parcial', 'sem_registro', 'fora_da_receita').
    ``itens`` e ``consumos`` podem vir prontos (painel com muitos lotes).
    """
    if itens is None:
        itens = list(lote.receita.itens.select_related('materia_prima'))
    if consumos is None:
        consumos = {
            linha['materia_prima']: linha['total']
            for linha in lote.consumos.values('materia_prima').annotate(total=Sum('quantidade'))
        }
    fator = lote.volume_de_referencia / lote.receita.volume_base if lote.receita.volume_base else ZERO
    linhas, vistos = [], set()
    for item in itens:
        materia = item.materia_prima
        vistos.add(materia.pk)
        previsto = (item.quantidade * fator).quantize(Decimal('0.001'))
        real = consumos.get(materia.pk)
        if real is None:
            linhas.append({'materia': materia, 'previsto': previsto, 'real': None, 'desvio': None, 'desvio_pct': None,
                           'tolerancia': item.tolerancia, 'custo_desvio': ZERO, 'situacao': 'sem_registro'})
            continue
        desvio = real - previsto
        pct = desvio / previsto * 100 if previsto else None
        if pct is None or abs(pct) <= item.tolerancia:
            situacao = 'ok'
        elif desvio < 0 and lote.status == 'aberto':
            situacao = 'parcial'  # lote em produção: o resto ainda vai ser apontado
        else:
            situacao = 'acima' if desvio > 0 else 'abaixo'
        linhas.append({'materia': materia, 'previsto': previsto, 'real': real, 'desvio': desvio, 'desvio_pct': pct,
                       'tolerancia': item.tolerancia, 'custo_desvio': desvio * materia.custo_unitario, 'situacao': situacao})
    extras = [pk for pk in consumos if pk not in vistos]
    for materia in MateriaPrima.objects.filter(pk__in=extras):
        real = consumos[materia.pk]
        linhas.append({'materia': materia, 'previsto': ZERO, 'real': real, 'desvio': real, 'desvio_pct': None,
                       'tolerancia': None, 'custo_desvio': real * materia.custo_unitario, 'situacao': 'fora_da_receita'})
    return linhas


def resumo(linhas):
    fora = [l for l in linhas if l['situacao'] in ('acima', 'abaixo', 'fora_da_receita')]
    return {
        'fora': fora,
        'dentro': not fora and all(l['situacao'] == 'ok' for l in linhas),
        'custo_desvio': sum((l['custo_desvio'] for l in linhas if l['situacao'] != 'parcial'), ZERO),
    }


def registrar_consumo(lote, materia, quantidade, origem='manual', usuario=None, em=None):
    if lote.status != 'aberto':
        raise ApontamentoInvalido(f'o lote {lote.codigo} já foi encerrado')
    try:
        quantidade = Decimal(str(quantidade).replace(',', '.'))
    except ArithmeticError:
        raise ApontamentoInvalido(f'quantidade inválida: {quantidade!r}')
    if not quantidade.is_finite() or quantidade <= 0:
        raise ApontamentoInvalido(f'quantidade inválida: {quantidade!r}')
    return Consumo.objects.create(lote=lote, materia_prima=materia, quantidade=quantidade.quantize(Decimal('0.001')),
                                  origem=origem, registrado_por=usuario, em=em or timezone.now())


@transaction.atomic
def encerrar_lote(lote, volume_produzido, quando=None):
    """Fecha o lote com o volume real e, se algum insumo passou da tolerância, leva para a melhoria."""
    lote.volume_produzido = Decimal(str(volume_produzido))
    lote.fim = quando or timezone.now()
    lote.status = 'encerrado'
    lote.save(update_fields=['volume_produzido', 'fim', 'status'])
    situacao = resumo(balanco(lote))
    if situacao['fora']:
        _ligar_a_melhoria(lote, situacao)
    return situacao


def _ligar_a_melhoria(lote, situacao):
    org = Organizacao.objects.get(pk=lote.organizacao_id)
    if 'melhoria' not in org.modulos_ativos:
        return
    from modulos.melhoria.models import Ideia

    ideia = (Ideia.objects.filter(lotes_producao__receita=lote.receita, status__in=('recebida', 'avaliacao'))
             .order_by('-criada_em').first())
    def _texto(linha):
        if linha['desvio_pct'] is None:
            return f"{linha['materia'].nome}: fora da receita"
        return f"{linha['materia'].nome}: {linha['desvio_pct']:+.1f}%".replace('.', ',')

    detalhes = '; '.join(_texto(linha) for linha in situacao['fora'])
    if ideia is None:
        ideia = Ideia.objects.create(
            titulo=f'Consumo fora da receita: {lote.receita.nome}'[:150], area='producao',
            descricao=(f'Aberta automaticamente pelo módulo de produção.\n'
                       f'Lote {lote.codigo} na {lote.linha}: {detalhes}. '
                       f'Custo do desvio: R$ {situacao["custo_desvio"]:.2f}.\nInvestigar a causa e propor ação.'),
            gravidade=4, urgencia=3, tendencia=4, ganho_estimado=max(ZERO, situacao['custo_desvio'] * 12),
        )
    lote.ideia = ideia
    lote.save(update_fields=['ideia'])


def consumos_por_lote(lotes):
    """{lote_id: {materia_id: total}} em uma consulta só."""
    saida = defaultdict(dict)
    for linha in (Consumo.objects.filter(lote__in=lotes)
                  .values('lote_id', 'materia_prima_id').annotate(total=Sum('quantidade'))):
        saida[linha['lote_id']][linha['materia_prima_id']] = linha['total']
    return saida


def lote_da_linha(codigo_linha):
    lote = (Lote.objects.filter(linha__codigo=codigo_linha, status='aberto')
            .select_related('receita', 'linha').order_by('-inicio').first())
    if lote is None:
        raise ApontamentoInvalido(f'nenhum lote em produção na linha {codigo_linha!r}')
    return lote
