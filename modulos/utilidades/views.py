"""Telas de utilidades e o endereço que recebe as leituras dos aparelhos."""
import json
from datetime import timedelta

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.organizacao_atual import na_organizacao
from core.views.common import can_edit, setor_required

from .graficos import reduzir, svg_serie
from .models import SISTEMAS, Alerta, ChaveDispositivo, Leitura, Sensor
from .servicos import LeituraInvalida, converter_valor, receber_lote, registrar_leitura

VER = dict(group_name='Utilidades', morador_view_attr='acesso_utilidades_visualizar', morador_edit_attr='acesso_utilidades_editar')
EDITAR = dict(group_name='Utilidades', morador_edit_attr='acesso_utilidades_editar')
LIMITE_DO_LOTE = 500
PERIODOS = {'6h': timedelta(hours=6), '24h': timedelta(hours=24), '7d': timedelta(days=7)}


def _pode_editar(request):
    return can_edit(request, 'acesso_utilidades_editar')


# --- API dos aparelhos -------------------------------------------------------------

def _chave_do_pedido(request):
    autorizacao = request.headers.get('Authorization', '')
    if autorizacao.lower().startswith('bearer '):
        return autorizacao[7:].strip()
    return request.headers.get('X-Chave', '').strip()


@csrf_exempt
@require_POST
def api_leituras(request):
    """Recebe leituras. Corpo JSON: um objeto, uma lista ou {"leituras": [...]}.

    Cada leitura: {"sensor": "cloro-reservatorio", "valor": 0.82, "em": "2026-12-08T14:30:00-03:00"}
    ("em" é opcional: sem ele vale a hora da chegada). Autenticação: cabeçalho
    ``Authorization: Bearer <chave>`` (ou ``X-Chave``).
    """
    chave = ChaveDispositivo.validar(_chave_do_pedido(request))
    if chave is None:
        return JsonResponse({'erro': 'chave ausente ou inválida'}, status=401)
    org = chave.organizacao
    if not org.ativa or 'utilidades' not in org.modulos_ativos:
        return JsonResponse({'erro': 'módulo de utilidades desligado para esta organização'}, status=404)
    try:
        corpo = json.loads(request.body.decode('utf-8') or 'null')
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({'erro': 'JSON inválido'}, status=400)
    if isinstance(corpo, dict):
        itens = corpo['leituras'] if isinstance(corpo.get('leituras'), list) else [corpo]
    elif isinstance(corpo, list):
        itens = corpo
    else:
        return JsonResponse({'erro': 'mande um objeto ou uma lista de leituras'}, status=400)
    if len(itens) > LIMITE_DO_LOTE:
        return JsonResponse({'erro': f'no máximo {LIMITE_DO_LOTE} leituras por envio'}, status=413)
    with na_organizacao(org):
        aceitas, erros = receber_lote(org, itens)
        ChaveDispositivo.objects.filter(pk=chave.pk).update(ultimo_uso=timezone.now())
    status = 200 if aceitas or not erros else 422
    return JsonResponse({'aceitas': aceitas, 'erros': erros}, status=status)


# --- painel ------------------------------------------------------------------------

def _pontos(sensor, desde, ate=None):
    consulta = Leitura.objects.filter(sensor=sensor, em__gte=desde)
    if ate:
        consulta = consulta.filter(em__lte=ate)
    return [(em, float(valor), fora) for em, valor, fora in consulta.order_by('em').values_list('em', 'valor', 'fora_da_faixa')]


@setor_required(**VER)
def painel(request):
    agora = timezone.now()
    sensores = list(Sensor.objects.filter(ativo=True))
    desde = agora - timedelta(hours=6)
    grupos = []
    nomes_sistema = dict(SISTEMAS)
    contagem = {'ok': 0, 'fora': 0, 'sem_sinal': 0}
    for sistema, _nome in SISTEMAS:
        cartoes = []
        for sensor in (s for s in sensores if s.sistema == sistema):
            situacao = sensor.situacao
            contagem['ok' if situacao == 'ok' else 'sem_sinal' if situacao == 'sem_sinal' else 'fora'] += 1
            pontos = reduzir(_pontos(sensor, desde), 120)
            cartoes.append({
                'sensor': sensor, 'situacao': situacao,
                'mini': svg_serie(pontos, sensor.limite_min, sensor.limite_max, inicio=desde, fim=agora,
                                  largura=240, altura=56, compacto=True),
            })
        if cartoes:
            grupos.append({'nome': nomes_sistema[sistema], 'cartoes': cartoes})

    ultimas_24h = Leitura.objects.filter(em__gte=agora - timedelta(hours=24)).aggregate(
        total=Count('id'), fora=Count('id', filter=Q(fora_da_faixa=True)))
    total = ultimas_24h['total'] or 0
    dentro = round((total - ultimas_24h['fora']) / total * 100, 1) if total else None
    alertas = Alerta.objects.select_related('sensor', 'ideia')
    contexto = {
        'grupos': grupos,
        'contagem': contagem,
        'dentro_da_faixa': dentro,
        'leituras_24h': total,
        'alertas_abertos': alertas.filter(fim__isnull=True),
        'alertas_recentes': alertas.filter(fim__isnull=False)[:5],
        'agora': agora,
        'pode_editar': _pode_editar(request),
        'sem_sensores': not sensores,
    }
    return render(request, 'utilidades/painel.html', contexto)


class LeituraManualForm(forms.Form):
    valor = forms.CharField(label='Valor medido', max_length=20)


@setor_required(**VER)
def sensor(request, sensor_id):
    sensor = get_object_or_404(Sensor, pk=sensor_id)
    if request.method == 'POST':
        if not _pode_editar(request):
            raise PermissionDenied
        form = LeituraManualForm(request.POST)
        if form.is_valid():
            try:
                valor = converter_valor(form.cleaned_data['valor'])
            except LeituraInvalida as erro:
                messages.error(request, str(erro))
            else:
                registrar_leitura(sensor, valor)
                messages.success(request, 'Leitura manual registrada.')
        return redirect(sensor)
    chave_periodo = request.GET.get('periodo') if request.GET.get('periodo') in PERIODOS else '24h'
    agora = timezone.now()
    desde = agora - PERIODOS[chave_periodo]
    pontos = _pontos(sensor, desde)
    valores = [v for _t, v, _f in pontos]
    estatisticas = None
    if valores:
        fora = sum(1 for _t, _v, f in pontos if f)
        estatisticas = {
            'media': sum(valores) / len(valores), 'minimo': min(valores), 'maximo': max(valores),
            'leituras': len(valores), 'fora': fora, 'pct_dentro': round((len(valores) - fora) / len(valores) * 100, 1),
        }
    return render(request, 'utilidades/sensor.html', {
        'sensor': sensor,
        'grafico': svg_serie(reduzir(pontos), sensor.limite_min, sensor.limite_max, inicio=desde, fim=agora),
        'estatisticas': estatisticas,
        'periodo': chave_periodo,
        'periodos': list(PERIODOS),
        'alertas': sensor.alertas.select_related('ideia')[:10],
        'leituras': sensor.leituras.all()[:15],
        'form': LeituraManualForm(),
        'pode_editar': _pode_editar(request),
    })


# --- alertas -----------------------------------------------------------------------

@setor_required(**VER)
def alertas(request):
    lista = Alerta.objects.select_related('sensor', 'ideia', 'reconhecido_por')[:100]
    return render(request, 'utilidades/alertas.html', {'alertas': lista, 'pode_editar': _pode_editar(request)})


@require_POST
@setor_required(**EDITAR)
def reconhecer_alerta(request, alerta_id):
    alerta = get_object_or_404(Alerta, pk=alerta_id)
    alerta.status = 'reconhecido' if alerta.fim is None else 'encerrado'
    alerta.reconhecido_por = request.user
    alerta.observacao = request.POST.get('observacao', '').strip()[:1000]
    alerta.save(update_fields=['status', 'reconhecido_por', 'observacao'])
    messages.success(request, 'Alerta marcado como em tratamento.')
    return redirect(request.POST.get('voltar') if request.POST.get('voltar', '').startswith('/utilidades/') else 'utilidades_alertas')


# --- configuração ------------------------------------------------------------------

class SensorForm(forms.ModelForm):
    class Meta:
        model = Sensor
        fields = ['nome', 'codigo', 'sistema', 'grandeza', 'unidade', 'local', 'limite_min', 'limite_max', 'minutos_sem_sinal', 'ativo']
        help_texts = {'unidade': 'Vazio = unidade padrão da medida.'}


@setor_required(**EDITAR)
def configurar(request, sensor_id=None):
    instancia = get_object_or_404(Sensor, pk=sensor_id) if sensor_id else None
    form = SensorForm(request.POST or None, instance=instancia, prefix='sensor')
    if request.method == 'POST' and 'sensor-nome' in request.POST and form.is_valid():
        salvo = form.save()
        messages.success(request, f'Sensor "{salvo.nome}" salvo.')
        return redirect('utilidades_configurar')
    nova_chave = request.session.pop('utilidades_nova_chave', None)
    return render(request, 'utilidades/configurar.html', {
        'form': form, 'instancia': instancia,
        'sensores': Sensor.objects.all(),
        'chaves': ChaveDispositivo.objects.all(),
        'nova_chave': nova_chave,
        'endereco_api': request.build_absolute_uri('/utilidades/api/leituras/'),
    })


@require_POST
@setor_required(**EDITAR)
def gerar_chave(request):
    nome = request.POST.get('nome', '').strip()[:80] or 'Aparelho'
    _registro, chave = ChaveDispositivo.gerar(nome)
    # Mostrada uma única vez, na próxima página (depois só o começo fica visível).
    request.session['utilidades_nova_chave'] = chave
    return redirect('utilidades_configurar')


@require_POST
@setor_required(**EDITAR)
def desativar_chave(request, chave_id):
    chave = get_object_or_404(ChaveDispositivo, pk=chave_id)
    chave.ativa = False
    chave.save(update_fields=['ativa'])
    messages.success(request, f'Chave "{chave.nome}" desativada: os aparelhos com ela param de enviar.')
    return redirect('utilidades_configurar')
