"""Telas da melhoria contínua: painel, ideias, projetos A3 e aprovações.

Permissões:
- ver (acesso_melhoria_visualizar): painel, listas, A3 e enviar ideia;
- editar (acesso_melhoria_editar): avaliar ideias, criar e tocar projetos;
- aprovar passagem de etapa: só o gestor da organização.
"""
from collections import Counter, defaultdict
from decimal import Decimal

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.views.common import can_edit, eh_gestor, get_user_morador, setor_required

from .forms import AcaoForm, AvaliarIdeiaForm, CausaForm, DecisaoForm, IdeiaForm, ItemParetoForm, ProjetoForm
from .graficos import svg_ishikawa, svg_pareto, tabela_pareto
from .models import AREAS, Acao, Aprovacao, Causa, Ideia, ItemPareto, Projeto

VER = dict(group_name='Melhoria', morador_view_attr='acesso_melhoria_visualizar', morador_edit_attr='acesso_melhoria_editar')
EDITAR = dict(group_name='Melhoria', morador_edit_attr='acesso_melhoria_editar')


def participar(view_func):
    """Quem só visualiza também pode enviar ideia (GET e POST com acesso de ver)."""
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not (can_edit(request, 'acesso_melhoria_visualizar') or can_edit(request, 'acesso_melhoria_editar')):
            raise PermissionDenied('Voce nao tem permissao para acessar este modulo.')
        return view_func(request, *args, **kwargs)
    return _wrapped


def _pode_editar(request):
    return can_edit(request, 'acesso_melhoria_editar')


def _exigir_edicao(request):
    if not _pode_editar(request):
        raise PermissionDenied('Você tem acesso só para visualizar a melhoria contínua.')


@setor_required(**VER)
def painel(request):
    hoje = timezone.localdate()
    ideias = list(Ideia.objects.all())
    projetos = list(Projeto.objects.select_related('lider'))
    ativos = [p for p in projetos if p.etapa != 'concluido']
    concluidos = [p for p in projetos if p.etapa == 'concluido']
    acoes_atrasadas = [a for a in Acao.objects.select_related('projeto').exclude(status='concluida') if a.atrasada]

    por_etapa = Counter(p.etapa for p in ativos)
    etapas = [
        {'chave': chave, 'nome': nome, 'total': por_etapa.get(chave, 0)}
        for chave, nome in Projeto.ETAPAS if chave != 'concluido'
    ]
    ganho_area = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for p in projetos:
        ganho_area[p.area][0] += p.ganho_estimado
        ganho_area[p.area][1] += p.ganho_real
    nomes_area = dict(AREAS)
    areas = sorted(
        ({'nome': nomes_area.get(a, a), 'estimado': v[0], 'real': v[1]} for a, v in ganho_area.items()),
        key=lambda linha: -linha['estimado'],
    )
    maior_area = max((linha['estimado'] for linha in areas), default=0) or 1
    for linha in areas:
        linha['pct_estimado'] = round(linha['estimado'] / maior_area * 100)
        linha['pct_real'] = round(linha['real'] / maior_area * 100)

    na_fila = sorted((i for i in ideias if i.status in ('recebida', 'avaliacao')), key=lambda i: -i.prioridade)
    status_ideias = Counter(i.status for i in ideias)
    contexto = {
        'kpis': {
            'ideias_mes': sum(1 for i in ideias if i.criada_em.date().replace(day=1) == hoje.replace(day=1)),
            'ideias_total': len(ideias),
            'na_fila': len(na_fila),
            'ativos': len(ativos),
            'atrasados': sum(1 for p in ativos if p.atrasado),
            'ganho_estimado': sum((p.ganho_estimado for p in ativos), Decimal(0)),
            'ganho_real': sum((p.ganho_real for p in projetos), Decimal(0)),
            'concluidos': len(concluidos),
            'acoes_atrasadas': len(acoes_atrasadas),
        },
        'etapas': etapas,
        'funil': [
            {'nome': nome, 'total': status_ideias.get(chave, 0)} for chave, nome in Ideia.STATUS
        ],
        'areas': areas,
        'fila': na_fila[:5],
        'acoes_atrasadas': acoes_atrasadas[:6],
        'pode_editar': _pode_editar(request),
    }
    return render(request, 'melhoria/painel.html', contexto)


@participar
def ideias(request):
    form = IdeiaForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        ideia = form.save(commit=False)
        ideia.autor = get_user_morador(request.user)
        ideia.save()
        messages.success(request, 'Ideia enviada. O comitê vai avaliar e dar retorno.')
        return redirect('melhoria_ideias')
    filtro = request.GET.get('status', '')
    lista = list(Ideia.objects.select_related('autor'))
    if filtro:
        lista = [i for i in lista if i.status == filtro]
    if request.GET.get('ordem') != 'data':
        lista.sort(key=lambda i: (-i.prioridade, -i.criada_em.timestamp()))
    return render(request, 'melhoria/ideias.html', {
        'form': form, 'ideias': lista, 'filtro': filtro, 'status': Ideia.STATUS,
        'ordem': request.GET.get('ordem', 'prioridade'), 'pode_editar': _pode_editar(request),
    })


@setor_required(**EDITAR)
def avaliar_ideia(request, ideia_id):
    ideia = get_object_or_404(Ideia, pk=ideia_id)
    form = AvaliarIdeiaForm(request.POST or None, instance=ideia)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Ideia avaliada: prioridade {ideia.prioridade}.')
        return redirect('melhoria_ideias')
    return render(request, 'melhoria/avaliar_ideia.html', {'ideia': ideia, 'form': form})


@require_POST
@setor_required(**EDITAR)
def ideia_para_projeto(request, ideia_id):
    ideia = get_object_or_404(Ideia, pk=ideia_id)
    projeto = Projeto.objects.create(
        titulo=ideia.titulo, ideia=ideia, area=ideia.area, contexto=ideia.descricao,
        ganho_estimado=ideia.ganho_estimado, lider=get_user_morador(request.user),
    )
    ideia.status = 'projeto'
    ideia.save(update_fields=['status'])
    messages.success(request, f'Projeto {projeto.codigo} criado a partir da ideia. Complete o A3.')
    return redirect('melhoria_editar_projeto', projeto.pk)


@setor_required(**VER)
def projetos(request):
    todos = list(Projeto.objects.select_related('lider'))
    colunas = [
        {'chave': chave, 'nome': nome, 'projetos': [p for p in todos if p.etapa == chave]}
        for chave, nome in Projeto.ETAPAS
    ]
    return render(request, 'melhoria/projetos.html', {'colunas': colunas, 'pode_editar': _pode_editar(request)})


@setor_required(**EDITAR)
def novo_projeto(request):
    form = ProjetoForm(request.POST or None, initial={'lider': get_user_morador(request.user)})
    if request.method == 'POST' and form.is_valid():
        projeto = form.save()
        messages.success(request, f'Projeto {projeto.codigo} criado.')
        return redirect(projeto)
    return render(request, 'melhoria/projeto_form.html', {'form': form})


@setor_required(**EDITAR)
def editar_projeto(request, projeto_id):
    projeto = get_object_or_404(Projeto, pk=projeto_id)
    form = ProjetoForm(request.POST or None, instance=projeto)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'A3 atualizado.')
        return redirect(projeto)
    return render(request, 'melhoria/projeto_form.html', {'form': form, 'projeto': projeto})


def _diagramas(projeto):
    itens = [(i.categoria, i.ocorrencias) for i in projeto.itens_pareto.all()]
    por_categoria = defaultdict(list)
    for causa in projeto.causas.all():
        por_categoria[causa.categoria].append((causa.descricao, causa.causa_raiz))
    espinhas = [(chave, nome, por_categoria.get(chave, [])) for chave, nome in Causa.CATEGORIAS]
    problema = projeto.indicador or projeto.titulo
    return {
        'pareto_svg': svg_pareto(itens),
        'pareto_tabela': tabela_pareto(itens),
        'ishikawa_svg': svg_ishikawa(problema, espinhas) if projeto.causas.exists() else '',
    }


@setor_required(**VER)
def projeto(request, projeto_id):
    projeto = get_object_or_404(Projeto.objects.select_related('lider', 'ideia'), pk=projeto_id)
    acoes = list(projeto.acoes.select_related('causa'))
    contexto = {
        'projeto': projeto,
        'etapa_indice': [chave for chave, _ in Projeto.ETAPAS].index(projeto.etapa),
        'acoes': acoes,
        'acoes_feitas': sum(1 for a in acoes if a.status == 'concluida'),
        'custo_acoes': sum((a.quanto for a in acoes), Decimal(0)),
        'causas': projeto.causas.all(),
        'aprovacoes': projeto.aprovacoes.select_related('por'),
        'form_pareto': ItemParetoForm(),
        'form_causa': CausaForm(),
        'form_acao': AcaoForm(projeto=projeto),
        'form_decisao': DecisaoForm(),
        'pode_editar': _pode_editar(request),
        'pode_aprovar': eh_gestor(request.user),
        'status_acao': Acao.STATUS,
        **_diagramas(projeto),
    }
    return render(request, 'melhoria/projeto.html', contexto)


def _adicionar(request, projeto_id, form_class, mensagem, ancora):
    _exigir_edicao(request)
    projeto = get_object_or_404(Projeto, pk=projeto_id)
    kwargs = {'projeto': projeto} if form_class is AcaoForm else {}
    form = form_class(request.POST, **kwargs)
    if form.is_valid():
        item = form.save(commit=False)
        item.projeto = projeto
        item.save()
        messages.success(request, mensagem)
    else:
        erros = '; '.join(f'{form.fields[c].label if c in form.fields else c}: {" ".join(e)}' for c, e in form.errors.items())
        messages.error(request, f'Não foi possível salvar — {erros}')
    return redirect(f'{projeto.get_absolute_url()}#{ancora}')


@require_POST
@setor_required(**EDITAR)
def adicionar_pareto(request, projeto_id):
    return _adicionar(request, projeto_id, ItemParetoForm, 'Categoria adicionada ao Pareto.', 'pareto')


@require_POST
@setor_required(**EDITAR)
def adicionar_causa(request, projeto_id):
    return _adicionar(request, projeto_id, CausaForm, 'Causa adicionada ao Ishikawa.', 'ishikawa')


@require_POST
@setor_required(**EDITAR)
def adicionar_acao(request, projeto_id):
    return _adicionar(request, projeto_id, AcaoForm, 'Ação adicionada ao plano 5W2H.', 'acoes')


REMOVIVEIS = {'pareto': (ItemPareto, 'pareto'), 'causa': (Causa, 'ishikawa'), 'acao': (Acao, 'acoes')}


@require_POST
@setor_required(**EDITAR)
def remover_item(request, projeto_id, tipo, item_id):
    if tipo not in REMOVIVEIS:
        raise PermissionDenied
    modelo, ancora = REMOVIVEIS[tipo]
    item = get_object_or_404(modelo, pk=item_id, projeto_id=projeto_id)
    item.delete()
    messages.success(request, 'Item removido.')
    return redirect(f'{item.projeto.get_absolute_url()}#{ancora}')


@require_POST
@setor_required(**EDITAR)
def status_acao(request, projeto_id, acao_id):
    acao = get_object_or_404(Acao, pk=acao_id, projeto_id=projeto_id)
    novo = request.POST.get('status')
    if novo in dict(Acao.STATUS):
        acao.status = novo
        acao.save(update_fields=['status'])
    return redirect(f'{acao.projeto.get_absolute_url()}#acoes')


@require_POST
@setor_required(**EDITAR)
def pedir_aprovacao(request, projeto_id):
    projeto = get_object_or_404(Projeto, pk=projeto_id)
    if projeto.etapa == 'concluido' or projeto.aprovacao == 'aguardando':
        return redirect(projeto)
    form = DecisaoForm(request.POST)
    form.is_valid()
    projeto.aprovacao = 'aguardando'
    projeto.save(update_fields=['aprovacao'])
    Aprovacao.objects.create(
        projeto=projeto, etapa=projeto.etapa, decisao='pedido',
        comentario=form.cleaned_data.get('comentario', ''), por=request.user,
    )
    messages.success(request, f'Pedido enviado: passar de "{projeto.get_etapa_display()}" para "{projeto.nome_proxima_etapa}".')
    return redirect(f'{projeto.get_absolute_url()}#aprovacoes')


@require_POST
@setor_required(**VER)
def decidir(request, projeto_id):
    if not eh_gestor(request.user):
        raise PermissionDenied('Só o gestor aprova a passagem de etapa.')
    projeto = get_object_or_404(Projeto, pk=projeto_id)
    if projeto.aprovacao != 'aguardando':
        return redirect(projeto)
    decisao = request.POST.get('decisao')
    if decisao not in ('aprovado', 'ajustes'):
        raise PermissionDenied
    form = DecisaoForm(request.POST)
    form.is_valid()
    Aprovacao.objects.create(
        projeto=projeto, etapa=projeto.etapa, decisao=decisao,
        comentario=form.cleaned_data.get('comentario', ''), por=request.user,
    )
    campos = ['aprovacao']
    projeto.aprovacao = 'livre'
    if decisao == 'aprovado' and projeto.proxima_etapa:
        projeto.etapa = projeto.proxima_etapa
        campos.append('etapa')
        if projeto.etapa == 'concluido':
            projeto.concluido_em = timezone.localdate()
            campos.append('concluido_em')
            if projeto.ideia_id:
                Ideia.objects.filter(pk=projeto.ideia_id).update(status='implementada')
    projeto.save(update_fields=campos)
    messages.success(request, 'Etapa aprovada.' if decisao == 'aprovado' else 'Pedido devolvido com ajustes.')
    return redirect(f'{projeto.get_absolute_url()}#aprovacoes')
