"""Telas de compras: notas fiscais, edição e exportação."""
import csv
from datetime import timedelta

from django.contrib import messages
from django.db.models import Case, DecimalField, ExpressionWrapper, F, OuterRef, Subquery, When
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.models import Comodo, LocalArmazenamento, NotaFiscal, NotaParcela, Organizacao, Produto
from core.services.estoque import garantir_setores_e_locais_base
from core.services.financeiro import resolver_mes_referencia
from core.views.common import can_edit, setor_required

from .forms import NotaFiscalForm
from .parcelas import criar_parcelas_nota


def _colunas_ocultas():
    """Colunas da lista de compras que dependem de módulos desligados (índices da tabela)."""
    ativos = Organizacao.atual().modulos_ativos
    ocultas = []
    if 'almoxarifado' not in ativos:
        ocultas += [3, 4, 8]  # setor, local, "estoque?"
    if 'financeiro' not in ativos:
        ocultas.append(9)  # "cobrar no aluguel?"
    return ocultas


@setor_required(group_name='Compras', morador_view_attr='acesso_compras_visualizar', morador_edit_attr='acesso_compras_editar')
def compras(request):
    can_edit_compras = can_edit(request, 'acesso_compras_editar')
    garantir_setores_e_locais_base()
    form = NotaFiscalForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        nota = form.save(commit=False)
        nota.setor = 'compras'
        if not nota.parcelado:
            nota.quantidade_parcelas = 1
        nota.save()
        if 'almoxarifado' in Organizacao.atual().modulos_ativos and nota.adicionar_estoque and nota.quantidade > 0 and nota.setor_estoque and nota.local_estoque:
            produto, criado = Produto.objects.get_or_create(nome=nota.descricao, setor=nota.setor_estoque, local=nota.local_estoque, defaults={'descricao': nota.tipo_item or '', 'quantidade': nota.quantidade, 'estoque_minimo': 0})
            if not criado:
                produto.quantidade += nota.quantidade
                if nota.tipo_item and produto.descricao != nota.tipo_item:
                    produto.descricao = nota.tipo_item
                produto.save(update_fields=['quantidade', 'descricao'])
        criar_parcelas_nota(nota)
        return redirect('compras')
    mes_cobranca_sub = NotaParcela.objects.filter(nota_id=OuterRef('pk')).order_by('mes_referencia').values('mes_referencia')[:1]
    total_valor_expr = Case(
        When(quantidade__gt=0, then=F('quantidade') * F('valor')),
        default=F('valor'),
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )
    notas_base = NotaFiscal.objects.filter(setor='compras').annotate(
        total_valor=ExpressionWrapper(total_valor_expr, output_field=DecimalField(max_digits=12, decimal_places=2)),
        mes_cobranca=Subquery(mes_cobranca_sub),
    )
    mes_referencia = resolver_mes_referencia(request.GET.get('mes'))
    notas = notas_base.filter(mes_cobranca=mes_referencia).order_by('-data_emissao', '-id')

    meses_disponiveis = list(
        notas_base.exclude(mes_cobranca__isnull=True)
        .values_list('mes_cobranca', flat=True)
        .distinct()
        .order_by('-mes_cobranca')
    )

    return render(request, 'compras/compras.html', {
        'form': form,
        'notas': notas,
        'can_edit_compras': can_edit_compras,
        'mes_referencia': mes_referencia,
        'mes_anterior': (mes_referencia - timedelta(days=1)).replace(day=1),
        'mes_proximo': (mes_referencia + timedelta(days=32)).replace(day=1),
        'meses_disponiveis': meses_disponiveis,
        'comodos': Comodo.objects.select_related('andar').order_by('andar__nome', 'nome'),
        'locais': LocalArmazenamento.objects.select_related('comodo').order_by('nome'),
        'colunas_ocultas': _colunas_ocultas(),
    })


@setor_required(group_name='Compras', morador_view_attr='acesso_compras_visualizar')
def exportar_compras_csv(request):
    total_valor_expr = Case(
        When(quantidade__gt=0, then=F('quantidade') * F('valor')),
        default=F('valor'),
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )
    notas = NotaFiscal.objects.filter(setor='compras').annotate(
        total_valor=ExpressionWrapper(total_valor_expr, output_field=DecimalField(max_digits=12, decimal_places=2))
    ).order_by('-data_emissao', '-id')
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="compras_{timezone.localtime().strftime("%Y%m%d_%H%M%S")}.csv"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['Notas de Compras'])
    for nota in notas:
        writer.writerow([nota.descricao, nota.fornecedor, nota.valor, nota.total_valor])
    return response


@setor_required(group_name='Compras', morador_edit_attr='acesso_compras_editar')
def editar_nota_compra(request, nota_id):
    nota = get_object_or_404(NotaFiscal, id=nota_id, setor='compras')
    if request.method == 'POST' and 'excluir_submit' in request.POST:
        nota.delete()
        return redirect('compras')
    form = NotaFiscalForm(request.POST or None, instance=nota)
    if request.method == 'POST' and form.is_valid():
        nota = form.save(commit=False)
        nota.setor = 'compras'
        nota.save()
        messages.success(request, 'Nota atualizada com sucesso.')
        return redirect('compras')
    return render(request, 'compras/editar_nota.html', {'form': form, 'nota': nota, 'comodos': Comodo.objects.select_related('andar').order_by('andar__nome', 'nome'), 'locais': LocalArmazenamento.objects.select_related('comodo').order_by('nome')})
