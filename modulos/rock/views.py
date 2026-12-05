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
from core.services.rock import EstornoRecusado, criar_ingresso_rock, estornar_pedido, estornar_pedidos_do_evento, remover_ingresso_rock

from core.context_processors import pode_ver_modulo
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


def _usa_estoque():
    """Bebidas e itens do rock vêm do almoxarifado: sem ele, a seção some."""
    from core.models import Organizacao

    return 'almoxarifado' in Organizacao.atual().modulos_ativos


def _salvar_itens(itens_formset, evento):
    itens_formset.instance = evento
    for item in itens_formset.deleted_objects:
        remover_consumo_e_devolver_estoque(getattr(item, 'consumo', None)); item.delete()
    for item in itens_formset.save(commit=False):
        item.rock_evento = evento
        item.save()
        _sync_consumo_rock(item, evento.data)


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
        'pessoas_pendentes': sum(i.quantidade_ingressos for i in ingressos if i.status_pagamento == 'pendente'),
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
    itens_formset = RockItemFormSet(request.POST or None) if _usa_estoque() else None
    if request.method == 'POST':
        if not can_edit_rock:
            raise PermissionDenied('Voce nao tem permissao para cadastrar rocks.')
        if evento_form.is_valid() and (itens_formset is None or itens_formset.is_valid()):
            evento = evento_form.save()
            if itens_formset is not None:
                _salvar_itens(itens_formset, evento)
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
        've_financeiro': pode_ver_modulo(request.user, 'financeiro'),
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
    itens_formset = RockItemFormSet(request.POST or None, instance=evento) if _usa_estoque() else None
    if request.method == 'POST' and evento_form.is_valid() and (itens_formset is None or itens_formset.is_valid()):
        evento = evento_form.save()
        if itens_formset is not None:
            _salvar_itens(itens_formset, evento)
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
    return render(request, 'rock/ingressos_rock.html', {'evento': evento, 'form': form, 'ingressos': ingressos, 'can_edit_rock': can_edit_rock, 'total_recebido': sum((i.valor_total for i in ingressos if i.status_pagamento != 'estornado'), Decimal('0.00'))})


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
# VENDAS E ESTORNOS
# =========================

@setor_required(group_name='Rock', morador_view_attr='acesso_rock_visualizar', morador_edit_attr='acesso_rock_editar')
def vendas_rock(request, evento_id):
    """Pedidos pagos pela loja/PIX, com estorno de um pedido ou de todos (evento cancelado)."""
    evento = get_object_or_404(RockEvento, id=evento_id)
    pode_estornar = can_edit(request, 'acesso_rock_editar')
    if request.method == 'POST':
        if not pode_estornar:
            raise PermissionDenied('Voce nao tem permissao para estornar.')
        motivo = (request.POST.get('motivo') or '').strip()
        if 'estornar_todos' in request.POST:
            if (request.POST.get('confirmacao') or '').strip().upper() != 'ESTORNAR TODOS':
                messages.error(request, 'Para estornar todos, digite ESTORNAR TODOS na caixa de confirmação.')
                return redirect('vendas_rock', evento_id=evento.id)
            estornados, falhas = estornar_pedidos_do_evento(evento, usuario=request.user, motivo=motivo or 'Evento cancelado')
            if estornados:
                total = sum((p.valor_total for p in estornados), Decimal('0.00'))
                messages.success(request, f'{len(estornados)} pedido(s) estornado(s), R$ {total:.2f} devolvidos.')
            for pedido, erro in falhas:
                messages.error(request, f'Pedido {pedido.pk} ({pedido.nome_comprador}): {erro}')
            if not estornados and not falhas:
                messages.info(request, 'Não há pedidos pagos para estornar.')
            return redirect('vendas_rock', evento_id=evento.id)
        pedido = get_object_or_404(PedidoIngressoRock, id=request.POST.get('estornar'), rock_evento=evento)
        try:
            estornar_pedido(pedido, usuario=request.user, motivo=motivo, manual=request.POST.get('modo') == 'manual')
        except EstornoRecusado as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f'Pedido {pedido.pk} estornado: R$ {pedido.valor_total:.2f} devolvidos para {pedido.nome_comprador} e ingressos cancelados.')
        return redirect('vendas_rock', evento_id=evento.id)

    filtro = request.GET.get('status') or 'pago'
    pedidos = PedidoIngressoRock.objects.filter(rock_evento=evento).select_related('lote', 'estornado_por').order_by('-pago_em', '-criado_em')
    contagem = {s: pedidos.filter(status=s).count() for s in ('pago', 'estornado', 'aguardando_pagamento')}
    if filtro in contagem:
        pedidos = pedidos.filter(status=filtro)
    busca = (request.GET.get('q') or '').strip()
    if busca:
        from django.db.models import Q
        filtro_busca = Q(nome_comprador__icontains=busca) | Q(email__icontains=busca) | Q(txid__icontains=busca)
        if busca.isdigit():
            filtro_busca |= Q(pk=int(busca))
        pedidos = pedidos.filter(filtro_busca)
    pedidos = list(pedidos[:300])
    entraram = set(IngressoRock.objects.filter(pedido__in=pedidos, presente_em__isnull=False).values_list('pedido_id', flat=True))
    for pedido in pedidos:
        pedido.alguem_entrou = pedido.pk in entraram
    somas = {
        s: PedidoIngressoRock.objects.filter(rock_evento=evento, status=s).aggregate(t=Sum('valor_total'))['t'] or Decimal('0.00')
        for s in ('pago', 'estornado')
    }
    return render(request, 'rock/vendas_rock.html', {
        'evento': evento, 'pedidos': pedidos, 'filtro': filtro, 'busca': busca, 'contagem': contagem,
        'total_pago': somas['pago'], 'total_estornado': somas['estornado'], 'pode_estornar': pode_estornar,
    })


# =========================
# PAINEL DE RESULTADOS
# =========================

@setor_required(group_name='Rock', morador_view_attr='acesso_rock_visualizar', morador_edit_attr='acesso_rock_editar')
def painel_rock(request):
    """Resultados e indicadores dos rocks, com gráficos e a planilha para baixar."""
    from core.models import Organizacao
    from core.services.painel_rock import anos_com_eventos, montar_painel

    anos = anos_com_eventos()
    ano_txt = request.GET.get('ano')
    if ano_txt is None:
        ano = timezone.localdate().year if timezone.localdate().year in anos else (anos[0] if anos else None)
    else:
        ano = int(ano_txt) if ano_txt.isdigit() else None  # "" = todos os anos
    tipo = request.GET.get('tipo', '')
    if tipo not in dict(RockEvento.TIPO_CHOICES):
        tipo = ''
    evento_txt = request.GET.get('evento', '')
    painel = montar_painel(ano=ano, tipo=tipo, evento_id=int(evento_txt) if evento_txt.isdigit() else None)
    filtros_texto = ' · '.join([
        f'Ano {ano}' if ano else 'Todos os anos',
        dict(RockEvento.TIPO_CHOICES).get(tipo, 'Todos os tipos'),
    ])

    if request.GET.get('formato') == 'xlsx':
        from core.services.planilha_painel_rock import gerar_planilha

        conteudo = gerar_planilha(painel, filtros_texto, Organizacao.atual().nome)
        resposta = HttpResponse(conteudo, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        nome = f"resultados-rock-{ano or 'todos'}{'-' + tipo if tipo else ''}.xlsx"
        resposta['Content-Disposition'] = f'attachment; filename="{nome}"'
        return resposta

    linhas = painel['linhas']
    graficos = {
        'por_evento': [{
            'id': l['id'], 'nome': l['nome'], 'data': l['data'].strftime('%d/%m/%y'),
            'receita': float(l['receita_total']), 'gastos': float(l['gastos']), 'resultado': float(l['resultado']),
            'vendidos': l['vendidos'], 'presentes': l['presentes'], 'realizado': l['realizado'],
        } for l in linhas],
        'canal': {'online': painel['totais']['vendidos_online'], 'equipe': painel['totais']['vendidos_equipe']},
    }
    foco = painel['foco']
    if foco:
        graficos['vendas_dia'] = [{'dia': d['dia'].strftime('%d/%m'), 'vendidos': d['vendidos'], 'acumulado': d['acumulado']} for d in foco['vendas_dia']]
        graficos['lotes'] = [{'nome': l['nome'], 'vendidos': l['vendidos'], 'capacidade': l['capacidade']} for l in foco['lotes']]
        graficos['antecedencia'] = foco['antecedencia']
        graficos['capacidade_foco'] = sum(l['capacidade'] for l in foco['lotes'])
    return render(request, 'rock/painel_rock.html', {
        'painel': painel, 't': painel['totais'], 'clientes': painel['clientes'], 'foco': foco, 'linhas': linhas,
        'foco_linha': next((l for l in linhas if foco and l['id'] == foco['evento'].pk), None),
        'graficos': graficos, 'anos': anos, 'ano': ano, 'tipo': tipo, 'tipos': RockEvento.TIPO_CHOICES,
        'filtros_texto': filtros_texto,
    })


# =========================
# CLIENTES DA LOJA
# =========================

@setor_required(group_name='Rock', morador_view_attr='acesso_rock_visualizar', morador_edit_attr='acesso_rock_editar')
def clientes_loja(request):
    """Quem se cadastrou na loja desta organização ou comprou nela, com o histórico de compras."""
    import csv

    from django.db.models import Count, Max, Q

    from core.models import Organizacao, PerfilCliente
    from core.services.clientes_loja import mascarar_cpf

    org = Organizacao.atual()
    pode_exportar = can_edit(request, 'acesso_rock_editar')
    compras = {
        linha['usuario']: linha
        for linha in PedidoIngressoRock.objects.filter(usuario__perfil_cliente__isnull=False)
        .exclude(status='aguardando_pagamento').values('usuario')
        .annotate(pedidos=Count('id', filter=Q(status='pago')), total=Sum('valor_total', filter=Q(status='pago')),
                  estornos=Count('id', filter=Q(status='estornado')), ultima=Max('criado_em'))
    }
    perfis = (
        PerfilCliente.objects.filter(Q(organizacao_origem=org) | Q(usuario_id__in=list(compras)))
        .select_related('usuario').defer('foto').order_by('usuario__first_name', 'usuario__last_name')
    )
    busca = (request.GET.get('q') or '').strip()
    if busca:
        digitos = ''.join(c for c in busca if c.isdigit())
        filtro = Q(usuario__first_name__icontains=busca) | Q(usuario__last_name__icontains=busca) | Q(usuario__email__icontains=busca)
        if digitos:
            filtro |= Q(cpf__contains=digitos) | Q(telefone__contains=digitos)
        perfis = perfis.filter(filtro)
    clientes = []
    for perfil in perfis:
        dados = compras.get(perfil.usuario_id, {})
        clientes.append({
            'perfil': perfil, 'nome': perfil.usuario.get_full_name() or perfil.usuario.username,
            'email': perfil.usuario.email or perfil.usuario.username, 'cpf_mascarado': mascarar_cpf(perfil.cpf),
            'pedidos': dados.get('pedidos', 0), 'total': dados.get('total') or Decimal('0.00'),
            'estornos': dados.get('estornos', 0), 'ultima': dados.get('ultima'),
        })

    if request.GET.get('formato') == 'csv':
        if not pode_exportar:
            raise PermissionDenied('Voce nao tem permissao para exportar os clientes.')
        resposta = HttpResponse(content_type='text/csv; charset=utf-8')
        resposta['Content-Disposition'] = 'attachment; filename="clientes_loja.csv"'
        resposta.write('﻿')  # Excel abre com acentos
        escritor = csv.writer(resposta, delimiter=';')
        escritor.writerow(['Nome', 'Email', 'Telefone', 'CPF', 'Cadastro', 'Pedidos pagos', 'Total pago', 'Estornos', 'Última compra'])
        for c in clientes:
            escritor.writerow([
                c['nome'], c['email'], c['perfil'].telefone, c['perfil'].cpf,
                timezone.localtime(c['perfil'].criado_em).strftime('%d/%m/%Y'), c['pedidos'], f"{c['total']:.2f}".replace('.', ','),
                c['estornos'], timezone.localtime(c['ultima']).strftime('%d/%m/%Y') if c['ultima'] else '',
            ])
        return resposta

    return render(request, 'rock/clientes_loja.html', {
        'clientes': clientes, 'busca': busca, 'pode_exportar': pode_exportar,
        'total_clientes': len(clientes), 'com_compra': sum(1 for c in clientes if c['pedidos']),
    })


@setor_required(group_name='Rock', morador_view_attr='acesso_rock_visualizar', morador_edit_attr='acesso_rock_editar')
def clientes_loja_foto(request, perfil_id):
    """Foto de um cliente desta organização (cadastrado nela ou que comprou nela)."""
    from django.db.models import Q

    from core.models import Organizacao, PerfilCliente
    from core.services.foto_cliente import resposta_foto

    org = Organizacao.atual()
    compradores = PedidoIngressoRock.objects.filter(usuario__isnull=False).values('usuario_id')
    perfil = get_object_or_404(PerfilCliente, Q(organizacao_origem=org) | Q(usuario_id__in=compradores), pk=perfil_id)
    return resposta_foto(perfil)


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
