"""Telas de compras da indústria."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import Organizacao
from core.views.common import can_edit, setor_required

from . import servicos
from .forms import CotacaoForm, ItemFormSet, RecebimentoForm, RequisicaoForm
from .models import ItemRequisicao, Pedido, Requisicao

EDITAR = dict(group_name='Suprimentos', morador_edit_attr='acesso_suprimentos_editar')
ZERO = Decimal('0')


def _pode_ver(request):
    return can_edit(request, 'acesso_suprimentos_visualizar') or can_edit(request, 'acesso_suprimentos_editar')


def _pode_editar(request):
    return can_edit(request, 'acesso_suprimentos_editar')


def participar(view_func):
    """Qualquer pessoa com acesso de leitura pede compra e decide as da sua alçada."""
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not _pode_ver(request):
            raise PermissionDenied('Voce nao tem permissao para acessar este modulo.')
        return view_func(request, *args, **kwargs)
    return _wrapped


def _ativos():
    return Organizacao.atual().modulos_ativos


@participar
def painel(request):
    hoje = timezone.localdate()
    desde = timezone.now() - timedelta(days=90)
    requisicoes = Requisicao.objects.select_related('centro', 'solicitante').prefetch_related('itens')
    abertas = list(requisicoes.exclude(status__in=('recebida', 'cancelada', 'reprovada')))
    para_mim = [r for r in abertas if r.status == 'aguardando' and servicos.pode_aprovar(request.user, r)]
    pedidos_90 = list(Pedido.objects.filter(emitido_em__gte=desde).exclude(status='cancelado').select_related('requisicao__centro').prefetch_related('requisicao__itens'))
    estimado = sum((p.requisicao.valor_estimado for p in pedidos_90), ZERO)
    comprado = sum((p.total for p in pedidos_90), ZERO)
    recebidos = [p for p in pedidos_90 if p.status == 'recebido' and p.recebido_em]
    lead = [(p.recebido_em - timezone.localdate(p.requisicao.criada_em)).days for p in recebidos]
    por_centro = defaultdict(lambda: ZERO)
    for p in pedidos_90:
        por_centro[p.requisicao.centro] += p.total
    ranking = sorted(por_centro.items(), key=lambda i: -i[1])[:8]
    maior = ranking[0][1] if ranking else 1
    filtro = request.GET.get('status', 'abertas')
    lista = abertas if filtro == 'abertas' else list(requisicoes.filter(status=filtro)[:100]) if filtro in dict(Requisicao.STATUS) else list(requisicoes[:100])
    return render(request, 'suprimentos/painel.html', {
        'kpis': {
            'aguardando': sum(1 for r in abertas if r.status == 'aguardando'),
            'cotar': sum(1 for r in abertas if r.status == 'aprovada'),
            'em_entrega': sum(1 for r in abertas if r.status == 'pedido'),
            'atrasados': Pedido.objects.filter(status='emitido', previsao_entrega__lt=hoje).count(),
            'saving': estimado - comprado, 'saving_pct': ((estimado - comprado) / estimado * 100) if estimado else None,
            'comprado': comprado,
            'lead': round(sum(lead) / len(lead), 1) if lead else None,
        },
        'para_mim': para_mim,
        'lista': lista, 'filtro': filtro, 'status': Requisicao.STATUS,
        'ranking': [(c, v, round(v / maior * 100)) for c, v in ranking],
        'pode_editar': _pode_editar(request),
    })


@participar
def nova(request):
    com_producao = 'producao' in _ativos()
    materias = None
    if com_producao:
        from modulos.producao.models import MateriaPrima
        materias = MateriaPrima.objects.all()
    inicial = {}
    if request.GET.get('materia') and materias is not None:
        m = materias.filter(codigo=request.GET['materia']).first()
        if m:
            inicial = [{'materia_prima': m, 'unidade': m.unidade, 'preco_estimado': m.custo_unitario}]
    form = RequisicaoForm(request.POST or None, com_melhoria='melhoria' in _ativos())
    itens = ItemFormSet(request.POST or None, prefix='i', initial=inicial or None, form_kwargs={'materias': materias})
    if request.method == 'POST' and form.is_valid() and itens.is_valid():
        linhas = [d for d in itens.cleaned_data if d.get('descricao')]
        if not linhas:
            messages.error(request, 'Inclua pelo menos um item.')
        else:
            req = form.save(commit=False)
            req.solicitante = request.user
            req.save()
            for d in linhas:
                ItemRequisicao.objects.create(requisicao=req, materia_prima=d.get('materia_prima'), descricao=d['descricao'],
                                              quantidade=d['quantidade'], unidade=d.get('unidade') or 'un', preco_estimado=d.get('preco_estimado') or 0)
            messages.success(request, f'Requisição {req.numero} enviada. Quem aprova: {servicos.quem_aprova(req)}.')
            return redirect(req)
    return render(request, 'suprimentos/nova.html', {'form': form, 'itens': itens, 'pode_editar': _pode_editar(request)})


@participar
def requisicao(request, requisicao_id):
    req = get_object_or_404(Requisicao.objects.select_related('centro__responsavel', 'conta', 'solicitante', 'decidida_por', 'projeto'), pk=requisicao_id)
    contexto = {
        'req': req, 'itens': req.itens.select_related('materia_prima'),
        'pode_editar': _pode_editar(request),
        'pode_aprovar': req.status == 'aguardando' and servicos.pode_aprovar(request.user, req),
        'quem_aprova': servicos.quem_aprova(req),
        'pode_cancelar': req.status in ('aguardando', 'aprovada') and (req.solicitante_id == request.user.pk or _pode_editar(request)),
    }
    if req.status in ('aprovada', 'pedido', 'recebida'):
        contexto['mapa'] = servicos.mapa(req)
        contexto['form_cotacao'] = CotacaoForm()
    pedido = getattr(req, 'pedido', None) if req.status in ('pedido', 'recebida') else None
    if pedido:
        contexto['pedido'] = pedido
        contexto['form_recebimento'] = RecebimentoForm(initial={'data': timezone.localdate()})
        contexto['titulos'] = pedido.titulos.all() if 'financas' in _ativos() else None
    return render(request, 'suprimentos/requisicao.html', contexto)


@require_POST
@participar
def decidir(request, requisicao_id):
    req = get_object_or_404(Requisicao, pk=requisicao_id)
    try:
        servicos.decidir(req, request.user, request.POST.get('decisao') == 'aprovar', request.POST.get('motivo', ''))
        messages.success(request, 'Requisição aprovada: segue para cotação.' if req.status == 'aprovada' else 'Requisição reprovada.')
    except servicos.CompraInvalida as e:
        messages.error(request, str(e).capitalize())
    return redirect(req)


@require_POST
@participar
def cancelar(request, requisicao_id):
    req = get_object_or_404(Requisicao, pk=requisicao_id, status__in=('aguardando', 'aprovada'))
    if req.solicitante_id != request.user.pk and not _pode_editar(request):
        raise PermissionDenied
    req.status = 'cancelada'
    req.save(update_fields=['status'])
    messages.success(request, 'Requisição cancelada.')
    return redirect(req)


@require_POST
@setor_required(**EDITAR)
def cotar(request, requisicao_id):
    req = get_object_or_404(Requisicao, pk=requisicao_id)
    form = CotacaoForm(request.POST)
    if form.is_valid():
        precos = {i.pk: request.POST.get(f'preco_{i.pk}', '').strip() for i in req.itens.all()}
        try:
            d = form.cleaned_data
            servicos.registrar_cotacao(req, d['fornecedor'], precos, d['prazo_entrega_dias'], d['condicao_pagamento'], d['frete'], d['observacao'])
            messages.success(request, 'Cotação registrada.')
        except (servicos.CompraInvalida, ArithmeticError) as e:
            messages.error(request, str(e).capitalize() or 'Preço inválido.')
    else:
        messages.error(request, 'Confira fornecedor, prazo e condição.')
    return redirect(req)


@require_POST
@setor_required(**EDITAR)
def emitir(request, requisicao_id, cotacao_id):
    req = get_object_or_404(Requisicao, pk=requisicao_id)
    cotacao = get_object_or_404(req.cotacoes, pk=cotacao_id)
    try:
        pedido = servicos.emitir_pedido(req, cotacao, request.user)
        messages.success(request, f'Pedido {pedido.numero} emitido para {pedido.fornecedor}.')
    except servicos.CompraInvalida as e:
        messages.error(request, str(e).capitalize())
    return redirect(req)


@require_POST
@setor_required(**EDITAR)
def receber(request, requisicao_id):
    req = get_object_or_404(Requisicao, pk=requisicao_id)
    pedido = get_object_or_404(Pedido, requisicao=req)
    form = RecebimentoForm(request.POST)
    if form.is_valid():
        try:
            titulos = servicos.receber(pedido, form.cleaned_data['nota_fiscal'], request.user, form.cleaned_data['data'])
            extra = f' {len(titulos)} título(s) a pagar lançados no financeiro.' if titulos else ''
            messages.success(request, f'Entrada registrada.{extra}')
        except servicos.CompraInvalida as e:
            messages.error(request, str(e).capitalize())
    return redirect(req)


@participar
def pedidos(request):
    lista = Pedido.objects.select_related('fornecedor', 'requisicao__centro').order_by('status', 'previsao_entrega')
    q = request.GET.get('q', '').strip()
    if q:
        lista = lista.filter(Q(numero__icontains=q) | Q(fornecedor__nome__icontains=q) | Q(nota_fiscal__icontains=q))
    return render(request, 'suprimentos/pedidos.html', {'pedidos': lista[:200], 'q': q, 'hoje': timezone.localdate(), 'pode_editar': _pode_editar(request)})
