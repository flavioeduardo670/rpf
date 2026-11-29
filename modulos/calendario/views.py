"""Calendário do mês: eventos anotados à mão + itens dos outros módulos ligados."""
import calendar
from collections import defaultdict
from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils import timezone

from core.models import EventoCalendario, OrdemServico, Organizacao, Reuniao, RockEvento
from core.views.common import can_edit, eh_gestor, get_user_morador

from .forms import EventoCalendarioForm


def _pode_editar_calendario(request):
    """Com Reuniões ligado, edita quem edita reuniões; sem ele, qualquer membro."""
    if 'reunioes' in Organizacao.atual().modulos_ativos:
        return can_edit(request, 'acesso_reunioes_editar')
    return eh_gestor(request.user) or get_user_morador(request.user) is not None


@login_required
def calendario(request):
    from core.context_processors import pode_ver_modulo

    if not pode_ver_modulo(request.user, 'calendario'):
        raise PermissionDenied('Voce nao tem permissao para acessar este modulo.')
    can_edit_reunioes = _pode_editar_calendario(request)
    if request.method == 'POST' and not can_edit_reunioes:
        raise PermissionDenied('Voce nao tem permissao para editar o calendario.')

    today = timezone.localdate()
    mes_param = request.GET.get('mes')
    try:
        current = date(*[int(x) for x in mes_param.split('-')], 1) if mes_param else today.replace(day=1)
    except ValueError:
        current = today.replace(day=1)

    editar_evento_id = request.GET.get('editar_evento')
    evento_em_edicao = None
    if editar_evento_id:
        evento_em_edicao = EventoCalendario.objects.filter(pk=editar_evento_id).first()

    if request.method == 'POST':
        acao = request.POST.get('acao', 'criar_manual')
        evento_id = request.POST.get('evento_id')
        if acao == 'excluir_manual':
            EventoCalendario.objects.filter(pk=evento_id).delete()
            return redirect(f"{redirect('calendario').url}?mes={current.strftime('%Y-%m')}")

        if acao == 'editar_manual':
            evento_em_edicao = EventoCalendario.objects.filter(pk=evento_id).first()
            form = EventoCalendarioForm(request.POST, instance=evento_em_edicao)
        else:
            form = EventoCalendarioForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect(f"{redirect('calendario').url}?mes={current.strftime('%Y-%m')}")
    else:
        if evento_em_edicao:
            form = EventoCalendarioForm(instance=evento_em_edicao)
        else:
            form = EventoCalendarioForm(initial={'data': today})

    start = current
    end = (current + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    eventos_por_dia = defaultdict(list)
    # O calendário só mostra itens dos módulos que o cliente ligou.
    ativos = Organizacao.atual().modulos_ativos
    rocks = RockEvento.objects.filter(data__range=(start, end)) if 'rock' in ativos else []
    ordens = OrdemServico.objects.filter(data_inicio__date__range=(start, end)) if 'manutencao' in ativos else []
    reunioes_mes = Reuniao.objects.filter(data__range=(start, end)) if 'reunioes' in ativos else []

    for rock in rocks:
        eventos_por_dia[rock.data].append({'origem': 'rock', 'texto': rock.nome})
    for os in ordens:
        eventos_por_dia[os.data_inicio.date()].append({'origem': 'os', 'texto': f"OS {os.numero}"})
    for reuniao in reunioes_mes:
        titulo = f"Reunião {reuniao.get_tipo_display()}"
        if reuniao.tipo == 'setorial' and reuniao.setor:
            titulo = f"{titulo} - {reuniao.get_setor_display()}"
        eventos_por_dia[reuniao.data].append({'origem': 'reuniao', 'texto': titulo})
    eventos_manuais_mes = list(EventoCalendario.objects.filter(data__range=(start, end), recorrente=False))
    eventos_recorrentes = list(EventoCalendario.objects.filter(recorrente=True, data__lte=end))

    for manual in eventos_manuais_mes:
        texto = manual.titulo if manual.dia_todo or not manual.horario else f"{manual.horario.strftime('%H:%M')} - {manual.titulo}"
        eventos_por_dia[manual.data].append({'origem': 'manual', 'texto': texto, 'cor': manual.cor})

    for manual in eventos_recorrentes:
        ultimo_dia_mes = calendar.monthrange(current.year, current.month)[1]
        dia_referencia = min(manual.data.day, ultimo_dia_mes)
        data_ocorrencia = current.replace(day=dia_referencia)
        if data_ocorrencia < manual.data:
            continue
        texto_base = f"{manual.titulo} (recorrente)"
        texto = texto_base if manual.dia_todo or not manual.horario else f"{manual.horario.strftime('%H:%M')} - {texto_base}"
        eventos_por_dia[data_ocorrencia].append({'origem': 'manual', 'texto': texto, 'cor': manual.cor})

    weeks = [
        [{'date': day, 'events': eventos_por_dia.get(day, [])} for day in week]
        for week in calendar.Calendar(firstweekday=0).monthdatescalendar(current.year, current.month)
    ]
    eventos_manuais = EventoCalendario.objects.filter(
        data__range=(start, end)
    ).order_by('data', 'titulo')

    return render(
        request,
        'calendario/calendario.html',
        {
            'form': form,
            'current': current,
            'today': today,
            'weeks': weeks,
            'dias_semana': ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sab', 'Dom'],
            'eventos_por_dia': eventos_por_dia,
            'mes_anterior': (current - timedelta(days=1)).replace(day=1),
            'mes_proximo': (current + timedelta(days=32)).replace(day=1),
            'can_edit_reunioes': can_edit_reunioes,
            'eventos_manuais': eventos_manuais,
            'evento_em_edicao': evento_em_edicao,
        },
    )
