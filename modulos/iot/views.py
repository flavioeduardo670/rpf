"""Telas do módulo de IoT. A API dos aparelhos fica em api.py."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from core.views.common import can_edit, setor_required

from .forms import AparelhoForm
from .models import Aparelho, Evento
from .servicos import DadosInvalidos, enviar_comando

VER = dict(group_name='IoT', morador_view_attr='acesso_iot_visualizar', morador_edit_attr='acesso_iot_editar')
EDITAR = dict(group_name='IoT', morador_edit_attr='acesso_iot_editar')


def _pode_editar(request):
    return can_edit(request, 'acesso_iot_editar')


def _guardar_chave_para_mostrar(request, aparelho):
    # Aparece uma única vez, na próxima página.
    request.session['iot_chave_nova'] = {'aparelho': aparelho.pk, 'chave': aparelho.gerar_chave()}


@setor_required(**VER)
def painel(request):
    """Aparelhos e últimos eventos. Com ?parcial=1, só o miolo (a página se atualiza sozinha)."""
    aparelhos = list(Aparelho.objects.all())
    for aparelho in aparelhos:
        aparelho.ultimo_evento = aparelho.eventos.select_related('aparelho').first()
        aparelho.ultimo_comando = aparelho.comandos.select_related('aparelho').first() if aparelho.acoes else None
    template = 'iot/_painel.html' if request.GET.get('parcial') else 'iot/painel.html'
    return render(request, template, {
        'aparelhos': aparelhos,
        'eventos': Evento.objects.select_related('aparelho')[:20],
        'pode_editar': _pode_editar(request),
    })


@setor_required(**EDITAR)
def novo_aparelho(request):
    form = AparelhoForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        aparelho = form.save()
        _guardar_chave_para_mostrar(request, aparelho)
        return redirect(aparelho)
    return render(request, 'iot/novo.html', {'form': form})


@setor_required(**VER)
def aparelho(request, aparelho_id):
    aparelho = get_object_or_404(Aparelho, pk=aparelho_id)
    pode_editar = _pode_editar(request)
    form = AparelhoForm(request.POST or None, instance=aparelho) if pode_editar else None
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Aparelho salvo.')
        return redirect(aparelho)
    chave_nova = None
    if pode_editar and request.session.get('iot_chave_nova', {}).get('aparelho') == aparelho.pk:
        chave_nova = request.session.pop('iot_chave_nova')['chave']
    resposta = render(request, 'iot/aparelho.html', {
        'aparelho': aparelho,
        'form': form,
        'chave_nova': chave_nova,
        'endereco_api': request.build_absolute_uri('/iot/api/sincronizar/'),
        'eventos': aparelho.eventos.select_related('aparelho')[:50],
        'comandos': aparelho.comandos.select_related('aparelho', 'criado_por')[:20],
        'pode_editar': pode_editar,
    })
    if chave_nova:
        resposta['Cache-Control'] = 'no-store'
    return resposta


@require_POST
@setor_required(**EDITAR)
def trocar_chave(request, aparelho_id):
    aparelho = get_object_or_404(Aparelho, pk=aparelho_id)
    _guardar_chave_para_mostrar(request, aparelho)
    return redirect(aparelho)


@require_POST
@setor_required(**EDITAR)
def comandar(request, aparelho_id):
    aparelho = get_object_or_404(Aparelho, pk=aparelho_id)
    try:
        comando = enviar_comando(aparelho, request.POST.get('acao', ''), request.user)
    except DadosInvalidos as erro:
        messages.error(request, str(erro))
    else:
        if aparelho.sem_sinal:
            messages.warning(request, f'{aparelho.nome} está sem sinal. Se não voltar em 1 minuto, o pedido é cancelado.')
        else:
            messages.success(request, f'Pedido enviado para {aparelho.nome}: {comando.nome_da_acao.lower()}.')
    voltar = request.POST.get('voltar', '')
    if url_has_allowed_host_and_scheme(voltar, allowed_hosts=None):
        return redirect(voltar)
    return redirect('iot')
