"""Telas do módulo de eventos (rock): eventos, lotes, ingressos e compra por PIX."""
import logging
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Case, DecimalField, ExpressionWrapper, F, Sum, When
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.contrib.auth.decorators import login_required

from django.forms import inlineformset_factory
from core.models import ConfiguracaoFinanceira, ConsumoEstoque, IngressoRock, LoteIngressoRock, NotaFiscal, PedidoIngressoRock, RockEvento, RockItem
from core.services.estoque import obter_morador_casa, remover_consumo_e_devolver_estoque, sincronizar_consumo_item
from core.services.pix_gateway import criar_cobranca_pix
from core.services.pdf import gerar_pdf_texto
from core.services.rock import criar_ingresso_rock, remover_ingresso_rock

from core.views.common import can_edit, get_user_morador, setor_required

from .forms import CompraIngressoRockForm, IngressoRockForm, LoteIngressoRockForm, RockEventoForm, RockItemForm

logger = logging.getLogger('core.views.rock')
RockItemFormSet = inlineformset_factory(RockEvento, RockItem, form=RockItemForm, extra=1, can_delete=True)


def _sync_consumo_rock(item, data_consumo):
    if not item.produto_id:
        return
    consumo, created = sincronizar_consumo_item(
        consumo_atual=getattr(item, 'consumo', None),
        produto_id=item.produto_id,
        quantidade=item.quantidade,
        morador=obter_morador_casa(),
        data=data_consumo,
        setor='rock',
        rock_evento=item.rock_evento,
    )
    if created:
        item.consumo = consumo
        item.save(update_fields=['consumo'])


def _totais_gastos_por_rock():
    total_expr = ExpressionWrapper(Case(When(quantidade__gt=0, then=F('quantidade') * F('valor')), default=F('valor'), output_field=DecimalField(max_digits=12, decimal_places=2)), output_field=DecimalField(max_digits=12, decimal_places=2))
    return {i['rock_evento_id']: i['total'] for i in NotaFiscal.objects.filter(setor='compras', categoria_compra='rock', rock_evento__isnull=False, tipo_item='Bem de Troca').annotate(total_valor=total_expr).values('rock_evento_id').annotate(total=Sum('total_valor'))}


def _painel_do_rock(evento, total_gasto):
    """Números e listas do rock selecionado (abas Lista e Lotes)."""
    ingressos = list(IngressoRock.objects.filter(rock_evento=evento).order_by('nome'))
    pagos = [i for i in ingressos if i.status_pagamento == 'pago']
    return {
        'evento': evento,
        'ingressos': ingressos,
        'lotes': list(LoteIngressoRock.objects.filter(rock_evento=evento).order_by('id')),
        'pessoas_pagas': sum(i.quantidade_ingressos for i in pagos),
        'pessoas_pendentes': sum(i.quantidade_ingressos for i in ingressos if i.status_pagamento != 'pago'),
        'entraram': sum(i.quantidade_ingressos for i in pagos if i.presente_em),
        'arrecadado': sum((i.valor_total for i in pagos), Decimal('0.00')),
        'total_gasto': total_gasto,
        'mes_calendario': evento.data.strftime('%Y-%m'),
    }


@setor_required(group_name='Rock', morador_view_attr='acesso_rock_visualizar', morador_edit_attr='acesso_rock_editar')
def rock(request):
    """Página do rock: rock novo + próximos rocks, e o painel do rock escolhido (lista, lotes, planilha, agenda)."""
    can_edit_rock = can_edit(request, 'acesso_rock_editar')
    evento_form = RockEventoForm(request.POST or None)
    itens_formset = RockItemFormSet(request.POST or None)
    if request.method == 'POST':
        if not can_edit_rock:
            raise PermissionDenied('Voce nao tem permissao para cadastrar rocks.')
        if evento_form.is_valid() and itens_formset.is_valid():
            evento = evento_form.save()
            itens_formset.instance = evento
            for item in itens_formset.deleted_objects:
                remover_consumo_e_devolver_estoque(getattr(item, 'consumo', None)); item.delete()
            for item in itens_formset.save(commit=False):
                item.rock_evento = evento
                item.save()
                _sync_consumo_rock(item, evento.data)
            messages.success(request, f'{evento.nome} cadastrado.')
            return redirect(f"{reverse('rock')}?rock={evento.pk}#painel")

    hoje = timezone.localdate()
    proximos = list(RockEvento.objects.filter(data__gte=hoje).order_by('data', 'horario_inicio'))
    anteriores = list(RockEvento.objects.filter(data__lt=hoje).order_by('-data')[:30])
    gastos = _totais_gastos_por_rock()
    escolhido_id = request.GET.get('rock')
    selecionado = None
    if escolhido_id and str(escolhido_id).isdigit():
        selecionado = RockEvento.objects.filter(pk=escolhido_id).first()
    if selecionado is None:
        selecionado = proximos[0] if proximos else (anteriores[0] if anteriores else None)

    consumos_rock = ConsumoEstoque.objects.filter(setor='rock', rock_evento__isnull=False).select_related('rock_evento', 'produto').order_by('-data', '-id')
    return render(request, 'rock/rock.html', {
        'evento_form': evento_form,
        'itens_formset': itens_formset,
        'proximos': proximos,
        'anteriores': anteriores,
        'painel': _painel_do_rock(selecionado, gastos.get(selecionado.pk) or Decimal('0.00')) if selecionado else None,
        'consumos_rock': consumos_rock,
        'can_edit_rock': can_edit_rock,
        'total_gasto': sum(gastos.values(), Decimal('0.00')),
        'abrir_rock_novo': request.method == 'POST' or not (proximos or anteriores),
    })


@setor_required(group_name='Rock', morador_edit_attr='acesso_rock_editar')
def salvar_lote_rock(request, evento_id):
    """Aba Lotes: cria, edita (nome, quantidade, preço) ou exclui um lote, sem sair da página do rock."""
    evento = get_object_or_404(RockEvento, id=evento_id)
    destino = f"{reverse('rock')}?rock={evento.pk}#lotes"
    if request.method != 'POST':
        return redirect(destino)
    if request.POST.get('excluir'):
        lote = get_object_or_404(LoteIngressoRock, id=request.POST['excluir'], rock_evento=evento)
        if lote.quantidade_vendida or lote.pedidos.exists():
            messages.error(request, f'O lote {lote.nome} já tem ingressos vendidos ou pedidos e não pode ser excluído.')
        else:
            lote.delete()
            messages.success(request, 'Lote excluído.')
        return redirect(destino)
    lote = None
    if request.POST.get('lote'):
        lote = get_object_or_404(LoteIngressoRock, id=request.POST['lote'], rock_evento=evento)
    form = LoteIngressoRockForm(request.POST, instance=lote)
    if form.is_valid():
        novo = form.save(commit=False)
        if novo.quantidade_total < novo.quantidade_vendida:
            messages.error(request, f'{novo.nome}: já foram vendidos {novo.quantidade_vendida}; a quantidade não pode ser menor.')
            return redirect(destino)
        novo.rock_evento = evento
        novo.save()
        messages.success(request, f'Lote {novo.nome} salvo.')
    else:
        erros = '; '.join(f'{campo}: {", ".join(lista)}' for campo, lista in form.errors.items())
        messages.error(request, f'Lote não salvo ({erros}).')
    return redirect(destino)


@setor_required(group_name='Rock', morador_view_attr='acesso_rock_visualizar', morador_edit_attr='acesso_rock_editar')
def exportar_planilha_rock(request, evento_id):
    """Planilha Excel do rock (Resumo, Lista, Lotes, Gastos). ?modelo=1 = só a estrutura."""
    from django.utils.text import slugify

    from .planilha import planilha_do_rock

    evento = get_object_or_404(RockEvento, id=evento_id)
    modelo = request.GET.get('modelo') == '1'
    nome = f"{'modelo-' if modelo else ''}{slugify(evento.nome) or 'rock'}-{evento.data:%Y-%m-%d}.xlsx"
    resposta = HttpResponse(
        planilha_do_rock(evento, modelo=modelo),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    resposta['Content-Disposition'] = f'attachment; filename="{nome}"'
    return resposta


@setor_required(group_name='Rock', morador_view_attr='acesso_rock_visualizar', morador_edit_attr='acesso_rock_editar')
def agenda_rock(request, evento_id):
    """Arquivo .ics: "Adicionar à minha agenda" (Google Agenda, iPhone, Outlook)."""
    from django.utils.text import slugify

    from .planilha import agenda_do_rock

    evento = get_object_or_404(RockEvento, id=evento_id)
    resposta = HttpResponse(agenda_do_rock(evento), content_type='text/calendar; charset=utf-8')
    resposta['Content-Disposition'] = f'attachment; filename="{slugify(evento.nome) or "rock"}.ics"'
    return resposta


@setor_required(group_name='Rock', morador_edit_attr='acesso_rock_editar')
def editar_rock(request, evento_id):
    evento = get_object_or_404(RockEvento, id=evento_id)
    if request.method == 'POST' and 'excluir_submit' in request.POST:
        evento.delete()
        return redirect('rock')
    evento_form = RockEventoForm(request.POST or None, instance=evento)
    itens_formset = RockItemFormSet(request.POST or None, instance=evento)
    if request.method == 'POST' and evento_form.is_valid() and itens_formset.is_valid():
        evento = evento_form.save()
        for item in itens_formset.deleted_objects:
            remover_consumo_e_devolver_estoque(getattr(item, 'consumo', None)); item.delete()
        for item in itens_formset.save(commit=False):
            item.rock_evento = evento
            item.save()
            _sync_consumo_rock(item, evento.data)
        return redirect('rock')
    return render(request, 'rock/editar_rock.html', {'evento_form': evento_form, 'itens_formset': itens_formset, 'evento': evento})


@setor_required(group_name='Rock', morador_view_attr='acesso_rock_visualizar', morador_edit_attr='acesso_rock_editar')
def ingressos_rock(request, evento_id):
    evento = get_object_or_404(RockEvento, id=evento_id)
    can_edit_rock = can_edit(request, 'acesso_rock_editar')
    ingressos = IngressoRock.objects.filter(rock_evento=evento).order_by('nome')
    form = IngressoRockForm(request.POST or None, evento=evento)
    if request.method == 'POST':
        if not can_edit_rock:
            raise PermissionDenied('Voce nao tem permissao para editar ingressos.')
        if 'excluir_ingresso' in request.POST:
            remover_ingresso_rock(get_object_or_404(IngressoRock, id=request.POST.get('excluir_ingresso'), rock_evento=evento))
            return redirect('ingressos_rock', evento_id=evento.id)
        if form.is_valid():
            criar_ingresso_rock(evento=evento, lote=form.cleaned_data['lote'], nome=form.cleaned_data['nome'], telefone=form.cleaned_data['telefone'], quantidade_ingressos=form.cleaned_data['quantidade_ingressos'], status_pagamento=form.cleaned_data['status_pagamento'], observacao=form.cleaned_data.get('observacao'))
            return redirect('ingressos_rock', evento_id=evento.id)
    return render(request, 'rock/ingressos_rock.html', {'evento': evento, 'form': form, 'ingressos': ingressos, 'can_edit_rock': can_edit_rock, 'total_recebido': sum((i.valor_total for i in ingressos), Decimal('0.00'))})


@setor_required(group_name='Rock', morador_view_attr='acesso_rock_visualizar', morador_edit_attr='acesso_rock_editar')
def exportar_ingressos_rock_pdf(request, evento_id):
    evento = get_object_or_404(RockEvento, id=evento_id)
    ingressos = IngressoRock.objects.filter(rock_evento=evento).order_by('nome')
    linhas = [f"Evento: {evento.nome} | Data: {evento.data} | Pessoas: {ingressos.count()}"] + [f"{idx}. {i.nome} | Qtd: {i.quantidade_ingressos} | Total: R$ {i.valor_total} | {i.get_status_pagamento_display()}" for idx, i in enumerate(ingressos, start=1)]
    response = HttpResponse(gerar_pdf_texto(f'Lista de ingressos - {evento.nome}', linhas), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="ingressos_rock_{evento.id}.pdf"'
    return response


@setor_required(group_name='Rock', morador_edit_attr='acesso_rock_editar')
def lotes_rock(request, evento_id):
    evento = get_object_or_404(RockEvento, id=evento_id)
    lotes = LoteIngressoRock.objects.filter(rock_evento=evento).order_by('id')
    if request.method == 'POST' and 'excluir_lote' in request.POST:
        get_object_or_404(LoteIngressoRock, id=request.POST.get('excluir_lote'), rock_evento=evento).delete()
        messages.success(request, 'Lote excluido com sucesso.')
        return redirect('lotes_rock', evento_id=evento.id)
    form = LoteIngressoRockForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        lote = form.save(commit=False); lote.rock_evento = evento; lote.save()
        return redirect('lotes_rock', evento_id=evento.id)
    return render(request, 'rock/lotes_rock.html', {'evento': evento, 'form': form, 'lotes': lotes})


@login_required
def comprar_rocks(request):
    morador = get_user_morador(request.user)
    cfg = ConfiguracaoFinanceira.objects.order_by('-id').first()
    pix_recebimentos = (cfg.conta_recebimentos_pix if cfg else '') or ''
    eventos = RockEvento.objects.prefetch_related('lotes').order_by('-data')
    lotes_disponiveis = LoteIngressoRock.objects.filter(quantidade_total__gt=F('quantidade_vendida')).select_related('rock_evento').order_by('rock_evento__data', 'id')
    compra_form = CompraIngressoRockForm(request.POST or None, lotes_queryset=lotes_disponiveis)
    pedido_pagamento = None
    qr_code_data_uri = pix_payload = ''
    if request.method == 'POST' and 'iniciar_compra' in request.POST and compra_form.is_valid():
        lote = compra_form.cleaned_data['lote']
        pedido_pagamento = PedidoIngressoRock.objects.create(rock_evento=lote.rock_evento, lote=lote, usuario=request.user, nome_comprador=compra_form.cleaned_data['nome_comprador'], telefone=compra_form.cleaned_data['telefone'], quantidade=compra_form.cleaned_data['quantidade'], valor_total=lote.preco * compra_form.cleaned_data['quantidade'])
        cobranca = criar_cobranca_pix(pedido=pedido_pagamento, chave_pix=pix_recebimentos)
        pedido_pagamento.txid = cobranca.get('txid', '')
        pedido_pagamento.payload_pix = cobranca.get('payload_pix', '')
        pedido_pagamento.status_gateway = cobranca.get('status_gateway', '')
        pedido_pagamento.save(update_fields=['txid', 'payload_pix', 'status_gateway'])
        qr_code_data_uri = cobranca.get('qr_code_data_uri', '')
        pix_payload = pedido_pagamento.payload_pix
        logger.info('Pedido rock criado', extra={'pedido_id': pedido_pagamento.id})
    return render(request, 'rock/comprar_rocks.html', {'morador': morador, 'eventos': eventos, 'compra_form': compra_form, 'pedido_pagamento': pedido_pagamento, 'qr_code_data_uri': qr_code_data_uri, 'pix_recebimentos': pix_recebimentos, 'pix_payload': pix_payload, 'meus_pedidos': PedidoIngressoRock.objects.filter(usuario=request.user).order_by('-criado_em')[:10]})


# =========================
# PORTARIA
# =========================

@setor_required(group_name='Rock', morador_view_attr='acesso_rock_visualizar', morador_edit_attr='acesso_rock_editar')
def portaria(request, evento_id):
    """Entrada no evento: lê o QR Code do ingresso pela câmera ou busca pelo nome."""
    evento = get_object_or_404(RockEvento, id=evento_id)
    ingressos = IngressoRock.objects.filter(rock_evento=evento).order_by('nome')
    pagos = [i for i in ingressos if i.status_pagamento == 'pago']
    return render(request, 'rock/portaria.html', {
        'evento': evento,
        'ingressos': ingressos,
        'total_pagos': sum(i.quantidade_ingressos for i in pagos),
        'total_entraram': sum(i.quantidade_ingressos for i in pagos if i.presente_em),
        'pode_registrar': can_edit(request, 'acesso_rock_editar'),
    })


@setor_required(group_name='Rock', morador_edit_attr='acesso_rock_editar')
def portaria_registrar(request, evento_id):
    """POST (código do QR, código curto ou id do ingresso) -> JSON com o resultado da entrada."""
    from django.http import JsonResponse

    from core.services.ingressos import registrar_entrada

    if request.method != 'POST':
        return JsonResponse({'resultado': 'erro', 'mensagem': 'Use POST.'}, status=405)
    if not can_edit(request, 'acesso_rock_editar'):
        raise PermissionDenied('Voce nao tem permissao para registrar entradas.')
    evento = get_object_or_404(RockEvento, id=evento_id)
    retorno = registrar_entrada(evento, texto=request.POST.get('codigo', ''), ingresso_id=request.POST.get('ingresso') or None)
    ingresso = retorno.pop('ingresso')
    if ingresso is not None:
        retorno.update({
            'id': ingresso.pk, 'nome': ingresso.nome, 'quantidade': ingresso.quantidade_ingressos,
            'presente_em': timezone.localtime(ingresso.presente_em).strftime('%H:%M') if ingresso.presente_em else '',
        })
    pagos = IngressoRock.objects.filter(rock_evento=evento, status_pagamento='pago')
    retorno['total_entraram'] = sum(i.quantidade_ingressos for i in pagos if i.presente_em)
    retorno['total_pagos'] = sum(i.quantidade_ingressos for i in pagos)
    return JsonResponse(retorno)
