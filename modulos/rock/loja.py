"""Loja de ingressos: a página dos clientes (quem compra), separada do sistema interno.

Endereço: /ingressos/<organização>/... (ou um subdomínio, ver LojaPorDominioMiddleware).
O cliente se cadastra (nome, email, telefone, CPF), escolhe o lote, informa o nome
de cada pessoa e paga por PIX (Mercado Pago). O webhook confirma o pagamento, cria
um ingresso com QR Code por pessoa (lista de presença) e manda tudo por email.
"""
import logging

from django.contrib import messages
from django.contrib.auth import login, logout
from django.db.models import Exists, F, OuterRef
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import ConfiguracaoFinanceira, IngressoRock, LoteIngressoRock, Organizacao, PedidoIngressoRock, RockEvento
from core.services.ingressos import qr_code_png
from core.services.pix_gateway import criar_cobranca_pix, gerar_qr_code_data_uri

from .forms import MAX_INGRESSOS_POR_COMPRA, CadastroClienteForm, CompraLojaForm, EntrarLojaForm

logger = logging.getLogger(__name__)


def _organizacao_da_loja():
    """A organização do endereço (o middleware já a colocou em uso); 404 se não vende ingressos."""
    org = Organizacao.atual()
    if not org.pk or 'rock' not in org.modulos_ativos:
        raise Http404('Loja não encontrada.')
    return org


def _exige_login(request, org):
    if request.user.is_authenticated:
        return None
    destino = reverse('loja_entrar', kwargs={'org': org.slug})
    return redirect(f'{destino}?next={request.get_full_path()}')


def _proximo_seguro(request, org):
    from django.utils.http import url_has_allowed_host_and_scheme

    proximo = request.POST.get('next') or request.GET.get('next') or ''
    if proximo and url_has_allowed_host_and_scheme(proximo, allowed_hosts={request.get_host()}) and proximo.startswith('/ingressos/'):
        return proximo
    return reverse('loja_vitrine', kwargs={'org': org.slug})


def loja_inicio(request):
    """/ingressos/: com um cliente só, vai direto para a loja dele; senão lista as lojas."""
    lojas = [org for org in Organizacao.objects.filter(ativa=True).order_by('nome') if 'rock' in org.modulos_ativos]
    if len(lojas) == 1:
        return redirect('loja_vitrine', org=lojas[0].slug)
    return render(request, 'rock/loja/inicio.html', {'lojas': lojas})


def vitrine(request, org):
    organizacao = _organizacao_da_loja()
    com_lote = LoteIngressoRock.objects.filter(rock_evento=OuterRef('pk'), quantidade_total__gt=F('quantidade_vendida'))
    eventos = (
        RockEvento.objects.filter(tipo='nosso', data__gte=timezone.localdate())
        .annotate(tem_ingresso=Exists(com_lote)).filter(tem_ingresso=True)
        .prefetch_related('lotes').order_by('data', 'horario_inicio')
    )
    return render(request, 'rock/loja/vitrine.html', {'loja': organizacao, 'eventos': eventos})


def cadastro(request, org):
    organizacao = _organizacao_da_loja()
    if request.user.is_authenticated:
        return redirect(_proximo_seguro(request, organizacao))
    form = CadastroClienteForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        usuario = form.save()
        login(request, usuario, backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, 'Cadastro feito! Agora é só escolher seus ingressos.')
        return redirect(_proximo_seguro(request, organizacao))
    return render(request, 'rock/loja/cadastro.html', {'loja': organizacao, 'form': form, 'next': request.GET.get('next', '')})


def entrar(request, org):
    organizacao = _organizacao_da_loja()
    if request.user.is_authenticated:
        return redirect(_proximo_seguro(request, organizacao))
    form = EntrarLojaForm(request.POST or None, request=request)
    if request.method == 'POST' and form.is_valid():
        login(request, form.usuario)
        return redirect(_proximo_seguro(request, organizacao))
    return render(request, 'rock/loja/entrar.html', {'loja': organizacao, 'form': form, 'next': request.GET.get('next', '')})


@require_POST
def sair(request, org):
    organizacao = _organizacao_da_loja()
    logout(request)
    return redirect('loja_vitrine', org=organizacao.slug)


def vitrine_json(request, org):
    """Próximos rocks e seus lotes em JSON, para o site da festa (página estática em outro domínio).

    Só leitura e só dados públicos (nome, data, preço, disponibilidade), por isso aceita
    qualquer origem (CORS *), sem cookies. Os botões do site levam para a página do evento
    na loja (url_compra), onde a compra e o PIX acontecem como sempre.
    ?evento=<id> limita a um rock.
    """
    organizacao = _organizacao_da_loja()
    eventos = RockEvento.objects.filter(tipo='nosso', data__gte=timezone.localdate()).prefetch_related('lotes').order_by('data', 'horario_inicio')
    evento_id = request.GET.get('evento', '')
    if evento_id.isdigit():
        eventos = eventos.filter(pk=int(evento_id))

    def _hora(valor):
        return valor.strftime('%H:%M') if valor else None

    dados = {
        'loja': {'nome': organizacao.nome, 'url': request.build_absolute_uri(reverse('loja_vitrine', kwargs={'org': organizacao.slug}))},
        'eventos': [
            {
                'id': rock.pk,
                'nome': rock.nome,
                'data': rock.data.isoformat(),
                'horario_inicio': _hora(rock.horario_inicio),
                'horario_fim': _hora(rock.horario_fim),
                'url_compra': request.build_absolute_uri(
                    reverse('loja_evento', kwargs={'org': organizacao.slug, 'evento_id': rock.pk})
                ),
                'lotes': [
                    {
                        'id': lote.pk,
                        'nome': lote.nome,
                        'preco': f'{lote.preco:.2f}',
                        'disponivel': lote.quantidade_disponivel,
                        'esgotado': lote.quantidade_disponivel == 0,
                    }
                    for lote in sorted(rock.lotes.all(), key=lambda lote: (lote.preco, lote.pk))
                ],
            }
            for rock in eventos
        ],
    }
    resposta = JsonResponse(dados, json_dumps_params={'ensure_ascii': False})
    resposta['Access-Control-Allow-Origin'] = '*'
    resposta['Cache-Control'] = 'public, max-age=60'
    return resposta


def evento(request, org, evento_id):
    organizacao = _organizacao_da_loja()
    rock = get_object_or_404(RockEvento, pk=evento_id, tipo='nosso', data__gte=timezone.localdate())
    # ?lote=<id> (link do site da festa) já deixa o lote escolhido.
    lote_inicial = request.GET.get('lote', '')
    form = CompraLojaForm(request.POST or None, evento=rock, initial={'lote': lote_inicial} if lote_inicial.isdigit() else None)
    if request.method == 'POST':
        precisa_login = _exige_login(request, organizacao)
        if precisa_login:
            return precisa_login
        if form.is_valid():
            pedido = _criar_pedido(request, rock, form.cleaned_data['lote'], form.cleaned_data['nomes'])
            if pedido:
                return redirect('loja_pedido', org=organizacao.slug, pedido_id=pedido.pk)
    nomes_enviados = [
        (request.POST.get(f'nome_{i}') or '').strip()[:150] for i in range(1, MAX_INGRESSOS_POR_COMPRA + 1)
    ] if request.method == 'POST' else []
    return render(request, 'rock/loja/evento.html', {
        'loja': organizacao, 'evento': rock, 'form': form,
        'nomes_enviados': [nome for nome in nomes_enviados if nome],
        'max_ingressos': MAX_INGRESSOS_POR_COMPRA, 'faixa_ingressos': range(1, MAX_INGRESSOS_POR_COMPRA + 1),
    })


def _criar_pedido(request, rock, lote, nomes):
    usuario = request.user
    perfil = getattr(usuario, 'perfil_cliente', None)
    pedido = PedidoIngressoRock.objects.create(
        rock_evento=rock, lote=lote, usuario=usuario,
        nome_comprador=usuario.get_full_name() or usuario.username,
        telefone=perfil.telefone if perfil else '',
        email=usuario.email or '',
        cpf=perfil.cpf if perfil else '',
        nomes_ingressos=nomes, quantidade=len(nomes), valor_total=lote.preco * len(nomes),
    )
    configuracao = ConfiguracaoFinanceira.objects.order_by('-id').first()
    chave = (configuracao.conta_recebimentos_pix if configuracao else '') or ''
    try:
        cobranca = criar_cobranca_pix(pedido=pedido, chave_pix=chave)
    except Exception:  # noqa: BLE001 - mostra erro amigável e não guarda pedido sem PIX
        logger.exception('Falha ao gerar o PIX do pedido da loja.', extra={'event': 'loja.pix.falhou', 'pedido_id': pedido.pk})
        cobranca = {}
    if not cobranca.get('payload_pix'):
        logger.warning('Pedido da loja sem PIX gerado.', extra={'event': 'loja.pix.vazio', 'pedido_id': pedido.pk})
        messages.error(request, 'Não foi possível gerar o PIX agora. Tente de novo em alguns minutos.')
        pedido.delete()
        return None
    pedido.txid = cobranca.get('txid', '')
    pedido.payload_pix = cobranca.get('payload_pix', '')
    pedido.status_gateway = cobranca.get('status_gateway', '')
    pedido.save(update_fields=['txid', 'payload_pix', 'status_gateway'])
    return pedido


def pedido(request, org, pedido_id):
    organizacao = _organizacao_da_loja()
    precisa_login = _exige_login(request, organizacao)
    if precisa_login:
        return precisa_login
    compra = get_object_or_404(PedidoIngressoRock.objects.select_related('rock_evento', 'lote'), pk=pedido_id, usuario=request.user)
    return render(request, 'rock/loja/pedido.html', {
        'loja': organizacao, 'pedido': compra,
        'qr_pix': gerar_qr_code_data_uri(compra.payload_pix) if compra.payload_pix and compra.status == 'aguardando_pagamento' else '',
        'ingressos': compra.ingressos.order_by('id') if compra.status == 'pago' else [],
    })


def meus_ingressos(request, org):
    organizacao = _organizacao_da_loja()
    precisa_login = _exige_login(request, organizacao)
    if precisa_login:
        return precisa_login
    ingressos = (
        IngressoRock.objects.filter(pedido__usuario=request.user, codigo__isnull=False, status_pagamento='pago')
        .select_related('rock_evento').order_by('-rock_evento__data', 'id')
    )
    pendentes = PedidoIngressoRock.objects.filter(usuario=request.user, status='aguardando_pagamento').select_related('rock_evento').order_by('-criado_em')[:5]
    return render(request, 'rock/loja/meus_ingressos.html', {'loja': organizacao, 'ingressos': ingressos, 'pendentes': pendentes})


def ingresso(request, org, codigo):
    """O ingresso em si (quem tem o link tem o ingresso, como o QR Code do email)."""
    organizacao = _organizacao_da_loja()
    bilhete = get_object_or_404(IngressoRock.objects.select_related('rock_evento'), codigo=codigo, status_pagamento='pago')
    return render(request, 'rock/loja/ingresso.html', {'loja': organizacao, 'ingresso': bilhete})


def ingresso_qr(request, org, codigo):
    _organizacao_da_loja()
    bilhete = get_object_or_404(IngressoRock, codigo=codigo, status_pagamento='pago')
    resposta = HttpResponse(qr_code_png(bilhete.codigo), content_type='image/png')
    resposta['Cache-Control'] = 'private, max-age=86400'
    return resposta
