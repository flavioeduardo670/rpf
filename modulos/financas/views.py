"""Telas do financeiro da indústria."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import Organizacao
from core.views.common import can_edit, setor_required

from . import servicos
from .forms import (
    BaixaForm, CentroForm, ContaBancariaForm, ContaForm, OrcamentoForm, ParceiroForm, RateioFormSet, TituloForm,
)
from .graficos import svg_fluxo
from .models import CentroCusto, ContaBancaria, ContaContabil, Orcamento, Parceiro, Rateio, Titulo

VER = dict(group_name='Financas', morador_view_attr='acesso_financas_visualizar', morador_edit_attr='acesso_financas_editar')
EDITAR = dict(group_name='Financas', morador_edit_attr='acesso_financas_editar')
ZERO = Decimal('0')


def _pode_editar(request):
    return can_edit(request, 'acesso_financas_editar')


def _mes_escolhido(request):
    texto = request.GET.get('mes', '')
    try:
        ano, mes = (int(p) for p in texto.split('-')[:2])
        return date(ano, mes, 1)
    except (ValueError, TypeError):
        return servicos.primeiro_dia(timezone.localdate())


def _ativos():
    return Organizacao.atual().modulos_ativos


def desvio_por_centro(desde):
    """Custo do desvio de matéria-prima dos lotes encerrados, pelo centro de custo da linha."""
    if 'producao' not in _ativos():
        return {}
    from modulos.producao.models import ItemReceita, Lote
    from modulos.producao.servicos import balanco, consumos_por_lote, resumo

    lotes = list(Lote.objects.filter(status='encerrado', fim__gte=desde, linha__centro_custo__isnull=False).select_related('receita', 'linha'))
    itens = defaultdict(list)
    for item in ItemReceita.objects.select_related('materia_prima'):
        itens[item.receita_id].append(item)
    consumos = consumos_por_lote([l.pk for l in lotes])
    saida = defaultdict(lambda: ZERO)
    for lote in lotes:
        saida[lote.linha.centro_custo_id] += resumo(balanco(lote, itens[lote.receita_id], consumos.get(lote.pk, {})))['custo_desvio']
    return saida


def ganhos_por_centro():
    if 'melhoria' not in _ativos():
        return {}
    from modulos.melhoria.models import Projeto

    linhas = (Projeto.objects.filter(centro_custo__isnull=False)
              .values('centro_custo').annotate(estimado=Sum('ganho_estimado'), real=Sum('ganho_real')))
    return {l['centro_custo']: l for l in linhas}


# --- painel -----------------------------------------------------------------------

@setor_required(**VER)
def painel(request):
    hoje = timezone.localdate()
    mes = servicos.primeiro_dia(hoje)
    fechado = servicos.soma_meses(mes, -1)  # o mês corrente ainda está pela metade
    resultado = servicos.dre([fechado])
    linhas_dre = {l['chave']: l['total'] for l in resultado['linhas']}
    orc = [l for l in servicos.orcado_realizado(fechado, fechado) if l['centro'].nivel == 0 or l['situacao'] == 'estourado']
    orc.sort(key=lambda l: -(l['pct'] or 0))
    proximos = servicos.com_baixado(Titulo.objects.filter(status='aberto', vencimento__lte=hoje + timedelta(days=10)).select_related('parceiro')[:12])
    fluxo = servicos.fluxo_de_caixa(hoje)
    desvio = desvio_por_centro(timezone.now() - timedelta(days=30))
    ganhos = ganhos_por_centro()
    centros = {c.pk: c for c in CentroCusto.objects.all()}
    ligacoes = sorted(
        ({'centro': centros[pk], 'desvio': desvio.get(pk, ZERO), 'ganho': (ganhos.get(pk) or {}).get('estimado') or ZERO}
         for pk in set(desvio) | set(ganhos) if pk in centros),
        key=lambda l: -(l['desvio'] + l['ganho']),
    )
    return render(request, 'financas/painel.html', {
        'saldo': servicos.saldo_em_caixa(hoje),
        'resumo': servicos.resumo_titulos(hoje),
        'resultado': linhas_dre,
        'mes': mes, 'fechado': fechado,
        'orcamento': orc[:8],
        'proximos': proximos,
        'grafico': svg_fluxo(fluxo),
        'saldo_minimo': min(fluxo, key=lambda l: l['saldo']) if fluxo else None,
        'ligacoes': ligacoes[:8],
        'hoje': hoje,
        'pode_editar': _pode_editar(request),
    })


# --- títulos ------------------------------------------------------------------------

@setor_required(**VER)
def titulos(request):
    centro = CentroCusto.objects.filter(pk=request.GET.get('centro') or None).first()
    lista = servicos.buscar_titulos(request.GET.get('tipo', ''), request.GET.get('situacao', ''), centro, request.GET.get('q', '').strip())
    lista = servicos.com_baixado(lista.order_by('vencimento')[:300])
    total = sum((t.saldo if t.status == 'aberto' else ZERO for t in lista), ZERO)
    return render(request, 'financas/titulos.html', {
        'titulos': lista, 'total_aberto': total, 'centros': CentroCusto.objects.filter(ativo=True),
        'filtro': request.GET, 'pode_editar': _pode_editar(request),
    })


@setor_required(**EDITAR)
def titulo_novo(request):
    form = TituloForm(request.POST or None, initial={'tipo': request.GET.get('tipo', 'pagar'), 'vencimento': timezone.localdate()})
    rateios = RateioFormSet(request.POST or None, prefix='r', initial=[{'percentual': 100}])
    if request.method == 'POST' and form.is_valid() and rateios.is_valid():
        linhas = [(r['centro'], r['conta'], r['percentual']) for r in rateios.cleaned_data if r.get('centro') or r.get('conta')]
        erro = None
        if not linhas:
            erro = 'Informe pelo menos um centro de custo e uma conta.'
        elif any(c is None or k is None or not p for c, k, p in linhas):
            erro = 'Cada linha do rateio precisa de centro, conta e percentual.'
        elif sum(p for _c, _k, p in linhas) != 100:
            erro = f'O rateio soma {sum(p for _c, _k, p in linhas)}%; precisa somar 100%.'
        if erro:
            messages.error(request, erro)
        else:
            d = form.cleaned_data
            condicao = '/'.join(str(30 * i) for i in range(d['parcelas']))
            try:
                criados = servicos.lancar_parcelado(
                    d['tipo'], d['descricao'], d['valor'], condicao, d['vencimento'], linhas,
                    parceiro=d['parceiro'], documento=d['documento'] or '', usuario=request.user,
                    competencia=d['competencia'],
                )
            except servicos.LancamentoInvalido as e:
                messages.error(request, str(e).capitalize())
            else:
                messages.success(request, f'{len(criados)} título(s) lançado(s).')
                return redirect(criados[0])
    return render(request, 'financas/titulo_form.html', {'form': form, 'rateios': rateios, 'pode_editar': True})


@setor_required(**VER)
def titulo(request, titulo_id):
    t = get_object_or_404(Titulo.objects.select_related('parceiro', 'pedido__requisicao'), pk=titulo_id)
    return render(request, 'financas/titulo.html', {
        'titulo': t, 'rateios': t.rateios.select_related('centro', 'conta'),
        'baixas': t.baixas.select_related('conta_bancaria', 'registrado_por'),
        'form': BaixaForm(initial={'valor': t.saldo, 'data': timezone.localdate(), 'conta_bancaria': ContaBancaria.objects.filter(ativa=True).first()}),
        'pode_editar': _pode_editar(request),
    })


@require_POST
@setor_required(**EDITAR)
def baixar(request, titulo_id):
    t = get_object_or_404(Titulo, pk=titulo_id)
    form = BaixaForm(request.POST)
    if form.is_valid():
        try:
            servicos.baixar(t, form.cleaned_data['conta_bancaria'], form.cleaned_data['valor'], form.cleaned_data['data'],
                            request.user, form.cleaned_data['observacao'])
            messages.success(request, 'Pagamento registrado.' if t.tipo == 'pagar' else 'Recebimento registrado.')
        except servicos.LancamentoInvalido as e:
            messages.error(request, str(e).capitalize())
    else:
        messages.error(request, 'Confira a conta, a data e o valor.')
    return redirect(t)


@require_POST
@setor_required(**EDITAR)
def cancelar(request, titulo_id):
    t = get_object_or_404(Titulo, pk=titulo_id, status='aberto')
    if t.baixas.exists():
        messages.error(request, 'Título com pagamento registrado não pode ser cancelado.')
    else:
        t.status = 'cancelado'
        t.save(update_fields=['status'])
        messages.success(request, 'Título cancelado.')
    return redirect(t)


# --- centros de custo ---------------------------------------------------------------

@setor_required(**VER)
def centros(request):
    mes = _mes_escolhido(request)
    acumulado = request.GET.get('periodo') == 'ano'
    inicio = date(mes.year, 1, 1) if acumulado else mes
    linhas = servicos.orcado_realizado(inicio, mes)
    desvio = desvio_por_centro(timezone.now() - timedelta(days=30))
    ganhos = ganhos_por_centro()
    for l in linhas:
        l['desvio'] = desvio.get(l['centro'].pk)
        l['ganho'] = (ganhos.get(l['centro'].pk) or {}).get('estimado')
        l['barra'] = min(100, round(l['pct'])) if l['pct'] is not None else 0
    return render(request, 'financas/centros.html', {
        'linhas': linhas, 'mes': mes, 'acumulado': acumulado, 'pode_editar': _pode_editar(request),
        'total_real': sum((l['real'] for l in linhas if l['centro'].nivel == 0), ZERO),
        'total_orcado': sum((l['orcado'] for l in linhas if l['centro'].nivel == 0), ZERO),
    })


@setor_required(**VER)
def centro(request, centro_id):
    c = get_object_or_404(CentroCusto.objects.select_related('pai', 'responsavel'), pk=centro_id)
    ids = c.ids_da_arvore()
    hoje = timezone.localdate()
    mes = _mes_escolhido(request)
    inicio_ano = date(mes.year, 1, 1)
    form = OrcamentoForm(request.POST or None, initial={'mes': mes, 'repetir': 1})
    if request.method == 'POST':
        if not _pode_editar(request):
            messages.error(request, 'Você só pode ver este centro de custo.')
        elif form.is_valid():
            d = form.cleaned_data
            base = servicos.primeiro_dia(d['mes'])
            for n in range(d['repetir']):
                Orcamento.objects.update_or_create(centro=c, conta=d['conta'], mes=servicos.soma_meses(base, n), defaults={'valor': d['valor']})
            messages.success(request, 'Orçamento gravado.')
            return redirect(f'{c.get_absolute_url()}?mes={mes:%Y-%m}')
    contas = {k.pk: k for k in ContaContabil.objects.all()}
    real_mes = servicos.realizado(mes, servicos.fim_do_mes(mes), ids)
    real_ano = servicos.realizado(inicio_ano, servicos.fim_do_mes(mes), ids)
    orc_mes = servicos.orcado(mes, mes, ids)
    orc_ano = servicos.orcado(inicio_ano, mes, ids)
    por_conta = defaultdict(lambda: {'real_mes': ZERO, 'orc_mes': ZERO, 'real_ano': ZERO, 'orc_ano': ZERO})
    for nome, fonte in (('real_mes', real_mes), ('orc_mes', orc_mes), ('real_ano', real_ano), ('orc_ano', orc_ano)):
        for (_centro, conta), valor in fonte.items():
            por_conta[conta][nome] += valor
    linhas = sorted(({'conta': contas[k], **v} for k, v in por_conta.items()), key=lambda l: l['conta'].codigo)
    contexto = {
        'centro': c, 'mes': mes, 'linhas': linhas, 'form': form, 'pode_editar': _pode_editar(request),
        'filhos': c.filhos.filter(ativo=True),
        'titulos': servicos.com_baixado(Titulo.objects.filter(rateios__centro__in=ids).distinct().select_related('parceiro').order_by('-competencia', '-pk')[:15]),
        'desvio': desvio_por_centro(timezone.now() - timedelta(days=30)).get(c.pk),
    }
    ativos = _ativos()
    if 'suprimentos' in ativos:
        from modulos.suprimentos.models import Requisicao
        contexto['requisicoes'] = Requisicao.objects.filter(centro__in=ids).exclude(status__in=('recebida', 'cancelada', 'reprovada')).select_related('solicitante')[:10]
    if 'producao' in ativos:
        contexto['linhas_producao'] = c.linhas_producao.all()
    if 'melhoria' in ativos:
        contexto['projetos'] = c.projetos_melhoria.all()
    return render(request, 'financas/centro.html', contexto)


# --- relatórios ---------------------------------------------------------------------

@setor_required(**VER)
def dre(request):
    fim = _mes_escolhido(request)
    meses = [servicos.soma_meses(fim, -n) for n in range(5, -1, -1)]
    centro = CentroCusto.objects.filter(pk=request.GET.get('centro') or None).first()
    resultado = servicos.dre(meses, centro.ids_da_arvore() if centro else None)
    return render(request, 'financas/dre.html', {
        **resultado, 'centro': centro, 'centros': CentroCusto.objects.filter(ativo=True), 'mes': fim,
        'pode_editar': _pode_editar(request),
    })


@setor_required(**VER)
def fluxo(request):
    hoje = timezone.localdate()
    linhas = servicos.fluxo_de_caixa(hoje)
    return render(request, 'financas/fluxo.html', {
        'linhas': linhas, 'grafico': svg_fluxo(linhas), 'saldo': servicos.saldo_em_caixa(hoje),
        'contas': [(c, c.saldo(hoje)) for c in ContaBancaria.objects.filter(ativa=True)],
        'pode_editar': _pode_editar(request),
    })


# --- cadastros ----------------------------------------------------------------------

FORMS_CADASTRO = {'centro': CentroForm, 'conta': ContaForm, 'parceiro': ParceiroForm, 'banco': ContaBancariaForm}


def _usuarios_da_org():
    return get_user_model().objects.filter(vinculos__organizacao=Organizacao.atual()).order_by('first_name', 'username')


@setor_required(**VER)
def cadastros(request):
    forms_ = {}
    for chave, classe in FORMS_CADASTRO.items():
        dados = request.POST if request.method == 'POST' and request.POST.get('qual') == chave else None
        extra = {'usuarios': _usuarios_da_org()} if chave == 'centro' else {}
        forms_[chave] = classe(dados, prefix=chave, **extra)
    if request.method == 'POST':
        if not _pode_editar(request):
            messages.error(request, 'Você só pode ver os cadastros.')
        else:
            form = forms_.get(request.POST.get('qual'))
            if form is not None and form.is_valid():
                form.save()
                messages.success(request, 'Cadastro salvo.')
                return redirect('financas_cadastros')
            messages.error(request, 'Confira os campos destacados.')
    return render(request, 'financas/cadastros.html', {
        'forms': forms_, 'centros': CentroCusto.objects.select_related('responsavel').all(),
        'contas': ContaContabil.objects.all(), 'parceiros': Parceiro.objects.all(),
        'bancos': [(b, b.saldo()) for b in ContaBancaria.objects.all()],
        'pode_editar': _pode_editar(request),
    })
