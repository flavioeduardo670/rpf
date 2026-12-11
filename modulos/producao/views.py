"""Telas de produção e o endereço que recebe os apontamentos das balanças."""
import json
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.organizacao_atual import na_organizacao
from core.views.common import can_edit, setor_required
from modulos.utilidades.models import ChaveDispositivo

from .models import Consumo, ItemReceita, Linha, Lote, MateriaPrima, Receita
from .servicos import (
    ApontamentoInvalido, balanco, consumos_por_lote, encerrar_lote, lote_da_linha, registrar_consumo, resumo,
)

VER = dict(group_name='Producao', morador_view_attr='acesso_producao_visualizar', morador_edit_attr='acesso_producao_editar')
EDITAR = dict(group_name='Producao', morador_edit_attr='acesso_producao_editar')
LIMITE_DO_LOTE = 200


def _pode_editar(request):
    return can_edit(request, 'acesso_producao_editar')


# --- API das balanças e medidores -------------------------------------------------

@csrf_exempt
@require_POST
def api_consumos(request):
    """Apontamentos de balança/medidor. Corpo JSON: objeto, lista ou {"consumos": [...]}.

    Cada item: {"linha": "linha-200", "materia": "acucar-cristal", "quantidade": 125.4}
    (ou "lote": "L261208-0012" no lugar de "linha"). Usa as mesmas chaves de
    aparelho do módulo de utilidades: ``Authorization: Bearer <chave>``.
    """
    autorizacao = request.headers.get('Authorization', '')
    chave = ChaveDispositivo.validar(autorizacao[7:].strip() if autorizacao.lower().startswith('bearer ') else request.headers.get('X-Chave', ''))
    if chave is None:
        return JsonResponse({'erro': 'chave ausente ou inválida'}, status=401)
    org = chave.organizacao
    if not org.ativa or 'producao' not in org.modulos_ativos:
        return JsonResponse({'erro': 'módulo de produção desligado para esta organização'}, status=404)
    try:
        corpo = json.loads(request.body.decode('utf-8') or 'null')
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({'erro': 'JSON inválido'}, status=400)
    itens = corpo.get('consumos') if isinstance(corpo, dict) and isinstance(corpo.get('consumos'), list) else (
        [corpo] if isinstance(corpo, dict) else corpo)
    if not isinstance(itens, list):
        return JsonResponse({'erro': 'mande um objeto ou uma lista'}, status=400)
    if len(itens) > LIMITE_DO_LOTE:
        return JsonResponse({'erro': f'no máximo {LIMITE_DO_LOTE} apontamentos por envio'}, status=413)
    aceitos, erros = 0, []
    with na_organizacao(org):
        materias = {m.codigo: m for m in MateriaPrima.objects.all()}
        for indice, item in enumerate(itens):
            try:
                if not isinstance(item, dict):
                    raise ApontamentoInvalido('cada apontamento deve ser um objeto')
                if item.get('lote'):
                    lote = Lote.objects.filter(codigo=str(item['lote'])).first()
                    if lote is None:
                        raise ApontamentoInvalido(f'lote desconhecido: {item["lote"]!r}')
                else:
                    lote = lote_da_linha(str(item.get('linha', '')))
                materia = materias.get(str(item.get('materia', '')))
                if materia is None:
                    raise ApontamentoInvalido(f'matéria-prima desconhecida: {item.get("materia")!r}')
                registrar_consumo(lote, materia, item.get('quantidade'), origem='balanca')
                aceitos += 1
            except ApontamentoInvalido as erro:
                erros.append({'indice': indice, 'erro': str(erro)})
        ChaveDispositivo.objects.filter(pk=chave.pk).update(ultimo_uso=timezone.now())
    return JsonResponse({'aceitos': aceitos, 'erros': erros}, status=200 if aceitos or not erros else 422)


# --- painel ------------------------------------------------------------------------

@setor_required(**VER)
def painel(request):
    agora = timezone.now()
    desde = agora - timedelta(days=30)
    lotes = list(Lote.objects.filter(inicio__gte=desde).select_related('receita', 'linha', 'ideia'))
    abertos = list(Lote.objects.filter(status='aberto').select_related('receita', 'linha'))
    itens_por_receita = defaultdict(list)
    for item in ItemReceita.objects.select_related('materia_prima'):
        itens_por_receita[item.receita_id].append(item)
    consumos = consumos_por_lote([l.pk for l in lotes + abertos])

    encerrados, por_materia = [], defaultdict(lambda: {'custo': Decimal(0), 'lotes': 0})
    dentro = 0
    for lote in lotes:
        if lote.status != 'encerrado':
            continue
        linhas = balanco(lote, itens_por_receita[lote.receita_id], consumos.get(lote.pk, {}))
        situacao = resumo(linhas)
        dentro += situacao['dentro']
        encerrados.append({'lote': lote, **situacao})
        for linha in situacao['fora']:
            alvo = por_materia[linha['materia'].nome]
            alvo['custo'] += linha['custo_desvio']
            alvo['lotes'] += 1
    ranking = sorted(({'nome': n, **v} for n, v in por_materia.items()), key=lambda r: -abs(r['custo']))[:6]
    maior = max((abs(r['custo']) for r in ranking), default=0) or 1
    for linha in ranking:
        linha['pct'] = round(abs(linha['custo']) / maior * 100)
    origens = Counter(Consumo.objects.filter(em__gte=desde).values_list('origem', flat=True))
    total_apont = sum(origens.values())
    em_producao = []
    for lote in abertos:
        linhas = balanco(lote, itens_por_receita[lote.receita_id], consumos.get(lote.pk, {}))
        em_producao.append({'lote': lote, 'linhas': linhas, **resumo(linhas)})
    return render(request, 'producao/painel.html', {
        'em_producao': em_producao,
        'encerrados': encerrados[:12],
        'kpis': {
            'lotes': len(encerrados),
            'pct_dentro': round(dentro / len(encerrados) * 100) if encerrados else None,
            'custo_desvio': sum((e['custo_desvio'] for e in encerrados), Decimal(0)),
            'pct_automatico': round((origens['balanca'] + origens['coletor']) / total_apont * 100) if total_apont else None,
            'apontamentos': total_apont,
        },
        'origens': [(nome, origens.get(chave, 0), round(origens.get(chave, 0) / total_apont * 100) if total_apont else 0)
                    for chave, nome in Consumo.ORIGENS],
        'ranking': ranking,
        'pode_editar': _pode_editar(request),
    })


# --- lote ---------------------------------------------------------------------------

class ConsumoForm(forms.Form):
    materia_prima = forms.ModelChoiceField(queryset=MateriaPrima.objects.all(), label='Matéria-prima')
    quantidade = forms.CharField(label='Quantidade', max_length=20)


class EncerrarForm(forms.Form):
    volume_produzido = forms.DecimalField(label='Volume produzido (L)', min_value=0, max_digits=12, decimal_places=2)


@setor_required(**VER)
def lote(request, lote_id):
    lote = get_object_or_404(Lote.objects.select_related('receita', 'linha', 'ideia'), pk=lote_id)
    linhas = balanco(lote)
    return render(request, 'producao/lote.html', {
        'lote': lote, 'linhas': linhas, **resumo(linhas),
        'consumos': lote.consumos.select_related('materia_prima', 'registrado_por')[:30],
        'form': ConsumoForm(), 'form_encerrar': EncerrarForm(initial={'volume_produzido': lote.volume_planejado}),
        'pode_editar': _pode_editar(request),
    })


@require_POST
@setor_required(**EDITAR)
def apontar_no_lote(request, lote_id):
    lote = get_object_or_404(Lote, pk=lote_id)
    form = ConsumoForm(request.POST)
    if form.is_valid():
        try:
            registrar_consumo(lote, form.cleaned_data['materia_prima'], form.cleaned_data['quantidade'], 'manual', request.user)
            messages.success(request, 'Consumo registrado.')
        except ApontamentoInvalido as erro:
            messages.error(request, str(erro))
    return redirect(lote)


@require_POST
@setor_required(**EDITAR)
def encerrar(request, lote_id):
    lote = get_object_or_404(Lote, pk=lote_id, status='aberto')
    form = EncerrarForm(request.POST)
    if form.is_valid():
        situacao = encerrar_lote(lote, form.cleaned_data['volume_produzido'])
        if situacao['fora']:
            messages.warning(request, f'Lote encerrado com {len(situacao["fora"])} insumo(s) fora da tolerância.')
        else:
            messages.success(request, 'Lote encerrado dentro da receita.')
    return redirect(lote)


class NovoLoteForm(forms.ModelForm):
    class Meta:
        model = Lote
        fields = ['receita', 'linha', 'volume_planejado']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['receita'].queryset = Receita.objects.filter(ativa=True)


@setor_required(**EDITAR)
def novo_lote(request):
    form = NovoLoteForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        aberto = form.cleaned_data['linha'].lote_aberto
        if aberto:
            messages.error(request, f'A {aberto.linha} ainda tem o lote {aberto.codigo} em produção: encerre antes.')
        else:
            novo = form.save()
            messages.success(request, f'Lote {novo.codigo} aberto.')
            return redirect(novo)
    return render(request, 'producao/novo_lote.html', {'form': form, 'pode_editar': True})


# --- apontamento pelo coletor -----------------------------------------------------

@setor_required(**EDITAR)
def apontamento(request):
    """Tela para celular ou coletor: o leitor de código de barras digita o código e dá Enter."""
    linhas = Linha.objects.all()
    if request.method == 'POST':
        codigo = request.POST.get('codigo', '').strip().lower()
        try:
            lote = get_object_or_404(Lote, pk=request.POST.get('lote'), status='aberto')
            materia = MateriaPrima.objects.filter(codigo=codigo).first()
            if materia is None:
                raise ApontamentoInvalido(f'código não encontrado: {codigo or "(vazio)"}')
            consumo = registrar_consumo(lote, materia, request.POST.get('quantidade', ''), 'coletor', request.user)
            messages.success(request, f'{format(consumo.quantidade.normalize(), "f").replace(".", ",")} {materia.unidade} de {materia.nome} no lote {lote.codigo}.')
        except ApontamentoInvalido as erro:
            messages.error(request, str(erro).capitalize())
        return redirect(f'{request.path}?lote={request.POST.get("lote", "")}')
    abertos = Lote.objects.filter(status='aberto').select_related('linha', 'receita')
    return render(request, 'producao/apontamento.html', {
        'abertos': abertos, 'linhas': linhas, 'selecionado': request.GET.get('lote', ''),
        'materias': MateriaPrima.objects.all(), 'pode_editar': True,
    })


# --- receitas ----------------------------------------------------------------------

@setor_required(**VER)
def receitas(request):
    lista = Receita.objects.prefetch_related('itens__materia_prima')
    return render(request, 'producao/receitas.html', {
        'receitas': lista, 'materias': MateriaPrima.objects.all(), 'linhas': Linha.objects.all(),
        'pode_editar': _pode_editar(request),
    })
