"""Faturamento (Financeiro → Faturamento): quanto cada rock, festa de terceiros e aluguel rendeu.

As contas ficam em core/services/faturamento.py; os valores de cada operação são
lançados aqui mesmo (janela "Lançar valores").
"""
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from core.context_processors import pode_ver_modulo
from core.models import Organizacao, RockEvento
from core.services.faturamento import MESES, montar_faturamento
from core.services.painel_rock import anos_com_eventos
from core.views.common import can_edit, setor_required

from .forms import LancamentoFaturamentoForm

PERMISSAO = dict(group_name='Financeiro', morador_view_attr='acesso_financeiro_visualizar', morador_edit_attr='acesso_financeiro_editar')


@setor_required(**PERMISSAO)
def faturamento(request):
    """Faturamento por operação: nossos rocks (integral), festas de terceiros (comissão) e aluguéis."""
    anos = anos_com_eventos()
    ano_txt = request.GET.get('ano')
    if ano_txt is None:
        ano = timezone.localdate().year if timezone.localdate().year in anos else (anos[0] if anos else None)
    else:
        ano = int(ano_txt) if ano_txt.isdigit() else None
    mes_txt = request.GET.get('mes', '')
    mes = int(mes_txt) if mes_txt.isdigit() and 1 <= int(mes_txt) <= 12 and ano else None
    tipo = request.GET.get('tipo', '')
    if tipo not in dict(RockEvento.TIPO_CHOICES):
        tipo = ''
    dados = montar_faturamento(ano=ano, mes=mes, tipo=tipo)
    filtros_texto = ' · '.join(filter(None, [
        (f'{MESES[mes - 1]}/{ano}' if mes else f'Ano {ano}') if ano else 'Todos os anos',
        dict(RockEvento.TIPO_CHOICES).get(tipo, 'Todas as operações'),
    ]))

    if request.GET.get('formato') == 'xlsx':
        from core.services.planilha_faturamento import gerar_planilha_faturamento

        conteudo = gerar_planilha_faturamento(dados, filtros_texto, Organizacao.atual().nome)
        resposta = HttpResponse(conteudo, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        nome = f"faturamento-{ano or 'todos'}{f'-{mes:02d}' if mes else ''}{'-' + tipo if tipo else ''}.xlsx"
        resposta['Content-Disposition'] = f'attachment; filename="{nome}"'
        return resposta

    graficos = {
        'tipos': [{'codigo': t['codigo'], 'rotulo': t['rotulo'], 'faturamento': float(t['faturamento'])} for t in dados['por_tipo']],
        'meses': [{'rotulo': m['rotulo'], 'titulo': f"{MESES[m['mes'] - 1]}/{m['ano']}",
                   'por_tipo': {k: float(v) for k, v in m['por_tipo'].items()}} for m in dados['por_mes']],
    }
    return render(request, 'financeiro/faturamento.html', {
        'dados': dados, 't': dados['totais'], 'linhas': dados['linhas'], 'por_tipo': dados['por_tipo'],
        'graficos': graficos, 'anos': anos, 'ano': ano, 'mes': mes, 'tipo': tipo, 'tipos': RockEvento.TIPO_CHOICES,
        'meses': list(enumerate(MESES, start=1)), 'filtros_texto': filtros_texto,
        'pode_editar': can_edit(request, 'acesso_financeiro_editar'),
        # Links para o Rock (vendas, painel, editar evento) só para quem também vê o Rock.
        've_rock': pode_ver_modulo(request.user, 'rock'),
        'edita_rock': can_edit(request, 'acesso_rock_editar'),
    })


@setor_required(group_name='Financeiro', morador_edit_attr='acesso_financeiro_editar')
@require_POST
def lancar_faturamento(request, evento_id):
    """Salva tipo, quem contratou, comissão e valor de uma operação (janela "Lançar valores")."""
    evento = get_object_or_404(RockEvento, id=evento_id)
    form = LancamentoFaturamentoForm(request.POST, instance=evento)
    voltar = request.POST.get('voltar', '')
    if not (voltar.startswith('/') and url_has_allowed_host_and_scheme(voltar, allowed_hosts={request.get_host()})):
        voltar = reverse('financeiro_faturamento')
    if form.is_valid():
        form.save()
        messages.success(request, f'Valores de "{evento.nome}" salvos.')
    else:
        erros = '; '.join(f'{form.fields[c].label if c in form.fields else c}: {" ".join(e)}' for c, e in form.errors.items())
        messages.error(request, f'Não deu para salvar "{evento.nome}". {erros}')
    return redirect(f'{voltar.split("#")[0]}#op-{evento.id}')
