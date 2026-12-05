"""Orçamentos de festa contratada: itens livres, PDF para o cliente e aprovação.

Aprovado, o orçamento vira uma operação "Festa contratada" (RockEvento) com o valor
do contrato, que aparece no calendário, na página do rock e no Faturamento.
"""
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.forms import inlineformset_factory
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify

from core.models import Orcamento, OrcamentoItem, Organizacao, RockEvento
from core.services.pdf import gerar_pdf_texto
from core.views.common import can_edit, setor_required

from .forms import OrcamentoForm, OrcamentoItemForm

ItensFormSet = inlineformset_factory(Orcamento, OrcamentoItem, form=OrcamentoItemForm, extra=1, can_delete=True)

_PERMISSAO_VER = dict(group_name='Rock', morador_view_attr='acesso_rock_visualizar', morador_edit_attr='acesso_rock_editar')
_PERMISSAO_EDITAR = dict(group_name='Rock', morador_edit_attr='acesso_rock_editar')


def _moeda(valor):
    return f'R$ {Decimal(valor or 0):,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def _numero(valor):
    texto = f'{Decimal(valor or 0):.2f}'.rstrip('0').rstrip('.')
    return texto.replace('.', ',')


@setor_required(**_PERMISSAO_VER)
def orcamentos(request):
    filtro = request.GET.get('status', '')
    lista = Orcamento.objects.prefetch_related('itens').select_related('rock_evento')
    contagem = {codigo: lista.filter(status=codigo).count() for codigo, _ in Orcamento.STATUS_CHOICES}
    if filtro in contagem:
        lista = lista.filter(status=filtro)
    return render(request, 'rock/orcamentos.html', {
        'orcamentos': list(lista[:200]), 'filtro': filtro,
        'filtros': [(codigo, rotulo, contagem[codigo]) for codigo, rotulo in Orcamento.STATUS_CHOICES],
        'pode_editar': can_edit(request, 'acesso_rock_editar'),
    })


@setor_required(**_PERMISSAO_VER)
def orcamento(request, orcamento_id=None):
    """Criar (sem id) ou ver/editar um orçamento, com os itens na mesma tela."""
    pode_editar = can_edit(request, 'acesso_rock_editar')
    atual = get_object_or_404(Orcamento, pk=orcamento_id) if orcamento_id else None
    if atual is None and not pode_editar:
        raise PermissionDenied('Voce nao tem permissao para criar orcamentos.')
    editavel = pode_editar and (atual is None or atual.editavel)
    form = OrcamentoForm(request.POST or None, instance=atual)
    itens = ItensFormSet(request.POST or None, instance=atual or Orcamento(), prefix='itens')
    if request.method == 'POST':
        if not editavel:
            raise PermissionDenied('Este orçamento não pode mais ser alterado.')
        if form.is_valid() and itens.is_valid():
            with transaction.atomic():
                novo = form.save(commit=False)
                if novo.pk is None:
                    novo.criado_por = request.user
                novo.save()
                itens.instance = novo
                salvos = itens.save(commit=False)
                for item in itens.deleted_objects:
                    item.delete()
                for ordem, item in enumerate(salvos):
                    item.orcamento = novo
                    item.ordem = ordem
                    item.save()
            messages.success(request, f'Orçamento {novo.numero} salvo.')
            return redirect('orcamento', orcamento_id=novo.pk)
    return render(request, 'rock/orcamento.html', {
        'orcamento': atual, 'form': form, 'itens': itens, 'editavel': editavel, 'pode_editar': pode_editar,
    })


@setor_required(**_PERMISSAO_EDITAR)
def orcamento_status(request, orcamento_id):
    """Ações: enviado, aprovar (cria/atualiza a Festa contratada), recusar, reabrir."""
    alvo = get_object_or_404(Orcamento, pk=orcamento_id)
    if request.method != 'POST':
        return redirect('orcamento', orcamento_id=alvo.pk)
    acao = request.POST.get('acao')
    if acao == 'enviado' and alvo.status == 'rascunho':
        alvo.status = 'enviado'
        alvo.save(update_fields=['status', 'atualizado_em'])
        messages.success(request, 'Marcado como enviado ao cliente.')
    elif acao == 'aprovar' and alvo.status in ('rascunho', 'enviado'):
        if not alvo.itens.exists():
            messages.error(request, 'Inclua pelo menos um item antes de aprovar.')
            return redirect('orcamento', orcamento_id=alvo.pk)
        evento = aprovar_orcamento(alvo)
        messages.success(request, f'Orçamento aprovado: "{evento.nome}" entrou nos {Organizacao.atual().vocabulario["eventos"]} como festa contratada ({_moeda(alvo.total)}).')
    elif acao == 'recusar' and alvo.status in ('rascunho', 'enviado'):
        alvo.status = 'recusado'
        alvo.save(update_fields=['status', 'atualizado_em'])
        messages.info(request, 'Orçamento marcado como recusado.')
    elif acao == 'reabrir' and alvo.status in ('aprovado', 'recusado'):
        alvo.status = 'rascunho'
        alvo.save(update_fields=['status', 'atualizado_em'])
        messages.info(request, 'Orçamento reaberto para edição. Ao aprovar de novo, a festa contratada é atualizada.')
    else:
        messages.error(request, 'Ação não permitida para este orçamento agora.')
    return redirect('orcamento', orcamento_id=alvo.pk)


def aprovar_orcamento(alvo):
    """Marca como aprovado e cria (ou atualiza) a operação Festa contratada com o valor do contrato."""
    with transaction.atomic():
        evento = alvo.rock_evento or RockEvento(tipo='contratada')
        evento.tipo = 'contratada'
        evento.nome = alvo.titulo
        evento.data = alvo.data_evento
        evento.horario_inicio = alvo.horario_inicio
        evento.horario_fim = alvo.horario_fim
        evento.organizador = alvo.cliente_nome[:150]
        evento.organizador_contato = alvo.cliente_contato[:120]
        evento.quantidade_pessoas = alvo.convidados
        evento.valor_arrecadado = alvo.total
        partes = [f'Orçamento nº {alvo.numero} aprovado.']
        if alvo.local:
            partes.append(f'Local: {alvo.local}.')
        if alvo.observacoes:
            partes.append(alvo.observacoes)
        evento.observacoes = '\n'.join(partes)
        evento.save()
        alvo.rock_evento = evento
        alvo.status = 'aprovado'
        alvo.save(update_fields=['rock_evento', 'status', 'atualizado_em'])
    return evento


@setor_required(**_PERMISSAO_VER)
def orcamento_pdf(request, orcamento_id):
    alvo = get_object_or_404(Orcamento.objects.prefetch_related('itens'), pk=orcamento_id)
    nome_arquivo = f'orcamento-{alvo.numero}-{slugify(alvo.cliente_nome) or "cliente"}.pdf'
    resposta = HttpResponse(pdf_do_orcamento(alvo), content_type='application/pdf')
    resposta['Content-Disposition'] = f'attachment; filename="{nome_arquivo}"'
    return resposta


def pdf_do_orcamento(alvo) -> bytes:
    org = Organizacao.atual()
    linhas = [
        org.razao_social or org.nome,
        ' · '.join(p for p in [f'CNPJ/CPF {org.documento}' if org.documento else '', org.cidade, org.email_contato] if p),
        '',
        f'Cliente: {alvo.cliente_nome}' + (f' ({alvo.cliente_documento})' if alvo.cliente_documento else ''),
    ]
    if alvo.cliente_contato:
        linhas.append(f'Contato: {alvo.cliente_contato}')
    quando = alvo.data_evento.strftime('%d/%m/%Y')
    if alvo.horario_inicio:
        quando += f', das {alvo.horario_inicio:%H:%M}' + (f' às {alvo.horario_fim:%H:%M}' if alvo.horario_fim else '')
    linhas += [f'Festa: {alvo.titulo}', f'Data: {quando}']
    if alvo.convidados:
        linhas.append(f'Convidados: {alvo.convidados}')
    if alvo.local:
        linhas.append(f'Local: {alvo.local}')
    linhas += ['', 'ITENS', '']
    for numero, item in enumerate(alvo.itens.all(), start=1):
        linhas.append(f'{numero}. {item.descricao}')
        linhas.append(f'     {_numero(item.quantidade)} x {_moeda(item.valor_unitario)} = {_moeda(item.total)}')
    linhas += ['', f'Subtotal: {_moeda(alvo.subtotal)}']
    if alvo.desconto:
        linhas.append(f'Desconto: - {_moeda(alvo.desconto)}')
    linhas.append(f'TOTAL: {_moeda(alvo.total)}')
    if alvo.validade:
        linhas += ['', f'Orçamento válido até {alvo.validade:%d/%m/%Y}.']
    if alvo.observacoes:
        linhas += ['', 'Observações:', *alvo.observacoes.splitlines()]
    linhas += ['', f'Emitido em {timezone.localdate():%d/%m/%Y}.']
    return gerar_pdf_texto(f'Orçamento nº {alvo.numero}', linhas)
