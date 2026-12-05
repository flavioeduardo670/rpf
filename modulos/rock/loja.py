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
from core.services.clientes_loja import (
    cliente_da_loja,
    enviar_link_entrar,
    ler_token_entrar,
    manter_conectado,
    pessoas_frequentes,
)
from core.services.foto_cliente import remover_foto, resposta_foto
from core.services.ingressos import qr_code_png
from core.services.pix_gateway import criar_cobranca_pix, gerar_qr_code_data_uri

from .forms import (
    MAX_INGRESSOS_POR_COMPRA,
    CadastroClienteForm,
    CompraLojaForm,
    ContaClienteForm,
    EntrarLojaForm,
    FotoPerfilForm,
    LinkEntrarForm,
)

logger = logging.getLogger(__name__)


def _organizacao_da_loja():
    """A organização do endereço (o middleware já a colocou em uso); 404 se não vende ingressos."""
    org = Organizacao.atual()
    if not org.pk or 'rock' not in org.modulos_ativos:
        raise Http404('Loja não encontrada.')
    return org


def _eventos_a_venda():
    """Próximos eventos com ingresso: os nossos sempre; os de terceiros quando já têm lote."""
    from django.db.models import Q

    ids = (
        RockEvento.objects.filter(data__gte=timezone.localdate())
        .filter(Q(tipo='nosso') | Q(tipo__in=RockEvento.TIPOS_DE_TERCEIROS, lotes__isnull=False))
        .values('pk')
    )
    return RockEvento.objects.filter(pk__in=ids)


def _exige_login(request, org):
    if request.user.is_authenticated:
        return None
    from urllib.parse import urlencode

    destino = reverse('loja_entrar', kwargs={'org': org.slug})
    return redirect(f'{destino}?{urlencode({"next": request.get_full_path()})}')


def _proximo_seguro(request, org, proximo=None):
    from django.utils.http import url_has_allowed_host_and_scheme

    if proximo is None:
        proximo = request.POST.get('next') or request.GET.get('next') or ''
    if proximo and url_has_allowed_host_and_scheme(proximo, allowed_hosts={request.get_host()}) and proximo.startswith('/ingressos/'):
        return proximo
    return reverse('loja_vitrine', kwargs={'org': org.slug})


def _entrar_cliente(request, usuario):
    login(request, usuario, backend='core.limite_login.LimiteDeTentativasBackend')
    manter_conectado(request)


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
        _eventos_a_venda()
        .annotate(tem_ingresso=Exists(com_lote)).filter(tem_ingresso=True)
        .prefetch_related('lotes').order_by('data', 'horario_inicio')
    )
    from core.models import ArteRock

    eventos = list(eventos)
    com_capa = set(ArteRock.objects.filter(rock_evento__in=eventos, capa=True, largura__gt=0).values_list('rock_evento_id', flat=True))
    for item in eventos:
        item.tem_capa = item.pk in com_capa
    return render(request, 'rock/loja/vitrine.html', {'loja': organizacao, 'eventos': eventos})


def cadastro(request, org):
    organizacao = _organizacao_da_loja()
    if request.user.is_authenticated:
        return redirect(_proximo_seguro(request, organizacao))
    form = CadastroClienteForm(request.POST or None, organizacao=organizacao)
    if request.method == 'POST' and form.is_valid():
        usuario = form.save(organizacao=organizacao)
        _entrar_cliente(request, usuario)
        messages.success(request, 'Cadastro feito! Seus dados ficam salvos para as próximas compras.')
        return redirect(_proximo_seguro(request, organizacao))
    return render(request, 'rock/loja/cadastro.html', {'loja': organizacao, 'form': form, 'next': request.POST.get('next') or request.GET.get('next', '')})


def entrar(request, org):
    """Duas formas: link no email (sem senha) ou email e senha."""
    organizacao = _organizacao_da_loja()
    if request.user.is_authenticated:
        return redirect(_proximo_seguro(request, organizacao))
    proximo = request.POST.get('next') or request.GET.get('next', '')
    modo = ''
    if request.method == 'POST':
        modo = request.POST.get('modo') or ('senha' if request.POST.get('senha') else 'link')
    link_form = LinkEntrarForm(request.POST if modo == 'link' else None, auto_id='link_%s')
    form = EntrarLojaForm(request.POST if modo == 'senha' else None, request=request)
    link_enviado = ''
    if modo == 'senha' and form.is_valid():
        _entrar_cliente(request, form.usuario)
        return redirect(_proximo_seguro(request, organizacao))
    if modo == 'link' and link_form.is_valid():
        email = link_form.cleaned_data['email']
        try:
            if not enviar_link_entrar(request, organizacao, email, _proximo_seguro(request, organizacao, proximo)):
                messages.info(request, 'Acabamos de mandar um link para esse email. Confira a caixa de entrada (e o spam) antes de pedir outro.')
            link_enviado = email
        except Exception:  # noqa: BLE001 - falha de email vira aviso na tela
            logger.exception('Falha ao mandar o link de entrada.', extra={'event': 'loja.link_entrar.falhou'})
            messages.error(request, 'Não conseguimos mandar o email agora. Tente de novo em alguns minutos ou entre com senha.')
    return render(request, 'rock/loja/entrar.html', {
        'loja': organizacao, 'form': form, 'link_form': link_form, 'link_enviado': link_enviado, 'next': proximo,
    })


def link_entrar(request, org, token):
    """Link do email. Abrir só mostra um botão (leitores de email que abrem links não gastam o link)."""
    organizacao = _organizacao_da_loja()
    usuario, proximo = ler_token_entrar(token)
    if usuario is None:
        messages.error(request, 'Este link venceu ou já foi usado. Peça um novo abaixo.')
        return redirect('loja_entrar', org=organizacao.slug)
    if request.method == 'POST':
        _entrar_cliente(request, usuario)
        messages.success(request, f'Pronto, {usuario.first_name or "você entrou"}! Você fica conectado neste aparelho.')
        return redirect(_proximo_seguro(request, organizacao, proximo))
    return render(request, 'rock/loja/link_entrar.html', {'loja': organizacao, 'cliente': usuario})


def conta(request, org):
    """Minha conta: dados salvos, senha e as pessoas que já foram com a pessoa."""
    from django.contrib.auth import update_session_auth_hash
    from django.contrib.auth.forms import SetPasswordForm

    organizacao = _organizacao_da_loja()
    precisa_login = _exige_login(request, organizacao)
    if precisa_login:
        return precisa_login
    if cliente_da_loja(request.user) is None:
        messages.info(request, 'Esta conta é da equipe; a área do cliente é para quem compra ingressos.')
        return redirect('loja_vitrine', org=organizacao.slug)
    acao = request.POST.get('acao') if request.method == 'POST' else ''
    form = ContaClienteForm(request.POST if acao == 'dados' else None, usuario=request.user)
    senha_form = SetPasswordForm(request.user, request.POST if acao == 'senha' else None)
    senha_form.fields['new_password1'].label = 'Nova senha'
    senha_form.fields['new_password2'].label = 'Repita a nova senha'
    if acao == 'dados' and form.is_valid():
        form.save()
        messages.success(request, 'Dados atualizados.')
        return redirect('loja_conta', org=organizacao.slug)
    foto_form = FotoPerfilForm(request.POST if acao == 'foto' else None, request.FILES if acao == 'foto' else None)
    perfil = request.user.perfil_cliente
    if acao == 'foto' and foto_form.is_valid():
        perfil.foto = foto_form.foto_pronta
        perfil.foto_atualizada_em = timezone.now()
        perfil.save(update_fields=['foto', 'foto_atualizada_em'])
        messages.success(request, 'Foto salva.')
        return redirect('loja_conta', org=organizacao.slug)
    if acao == 'remover_foto':
        remover_foto(perfil)
        messages.success(request, 'Foto removida.')
        return redirect('loja_conta', org=organizacao.slug)
    if acao == 'baixar_dados':
        import json

        from core.services.clientes_loja import dados_do_cliente

        resposta = HttpResponse(
            json.dumps(dados_do_cliente(request.user), ensure_ascii=False, indent=2),
            content_type='application/json; charset=utf-8',
        )
        resposta['Content-Disposition'] = 'attachment; filename="meus-dados.json"'
        return resposta
    if acao == 'excluir_conta':
        from django.contrib.auth import logout

        from core.services.clientes_loja import excluir_conta_do_cliente, motivo_para_nao_excluir

        if request.POST.get('confirmacao', '').strip().upper() != 'EXCLUIR':
            messages.error(request, 'Para excluir a conta, digite EXCLUIR no campo de confirmação.')
            return redirect('loja_conta', org=organizacao.slug)
        motivo = motivo_para_nao_excluir(request.user)
        if motivo:
            messages.error(request, motivo)
            return redirect('loja_conta', org=organizacao.slug)
        excluir_conta_do_cliente(request.user)
        logout(request)
        messages.success(request, 'Conta excluída. Seus dados pessoais foram apagados; as compras pagas ficam guardadas pelo prazo legal, como explica a Política de privacidade.')
        return redirect('loja_vitrine', org=organizacao.slug)
    if acao == 'senha' and senha_form.is_valid():
        senha_form.save()
        update_session_auth_hash(request, senha_form.user)
        messages.success(request, 'Senha salva. Você pode entrar com ela ou pelo link no email.')
        return redirect('loja_conta', org=organizacao.slug)
    return render(request, 'rock/loja/conta.html', {
        'loja': organizacao, 'form': form, 'senha_form': senha_form, 'foto_form': foto_form, 'perfil': perfil,
        'tem_senha': request.user.has_usable_password(),
        'pessoas': pessoas_frequentes(request.user),
        'compras': PedidoIngressoRock.objects.filter(usuario=request.user).exclude(status='aguardando_pagamento').select_related('rock_evento').order_by('-criado_em')[:10],
    })


def conta_foto(request, org):
    """A foto do próprio cliente (só ele vê por aqui; a equipe vê pela lista de clientes)."""
    _organizacao_da_loja()
    return resposta_foto(cliente_da_loja(request.user))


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
    eventos = _eventos_a_venda().prefetch_related('lotes').order_by('data', 'horario_inicio')
    evento_id = request.GET.get('evento', '')
    if evento_id.isdigit():
        eventos = eventos.filter(pk=int(evento_id))

    def _hora(valor):
        return valor.strftime('%H:%M') if valor else None

    dados = {
        'loja': {
            'nome': organizacao.nome,
            'url': request.build_absolute_uri(reverse('loja_vitrine', kwargs={'org': organizacao.slug})),
            # Área do cliente (cadastro, dados salvos, ingressos): o site leva para lá.
            'url_conta': request.build_absolute_uri(reverse('loja_conta', kwargs={'org': organizacao.slug})),
            'url_cadastro': request.build_absolute_uri(reverse('loja_cadastro', kwargs={'org': organizacao.slug})),
            'url_ingressos': request.build_absolute_uri(reverse('loja_meus_ingressos', kwargs={'org': organizacao.slug})),
            'url_termos': request.build_absolute_uri(reverse('loja_termos', kwargs={'org': organizacao.slug})),
            'url_privacidade': request.build_absolute_uri(reverse('loja_privacidade', kwargs={'org': organizacao.slug})),
            # Contato público (site oficial): vazio = o site esconde o botão.
            'contato': {
                'whatsapp': ''.join(c for c in organizacao.whatsapp if c.isdigit()),
                'instagram': organizacao.instagram.lstrip('@').strip(),
                'email': organizacao.email_contato,
                'endereco': organizacao.endereco_publico,
                'cidade': organizacao.cidade,
            },
        },
        'eventos': [
            {
                'id': rock.pk,
                'nome': rock.nome,
                'tipo': rock.tipo,
                # Rock da casa ou festa de terceiros na nossa plataforma (o site mostra o organizador).
                'da_casa': rock.tipo == 'nosso',
                'organizador': rock.organizador if rock.de_terceiros else '',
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
                        'meia_entrada': lote.meia_entrada,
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
    rock = get_object_or_404(_eventos_a_venda(), pk=evento_id)
    # ?lote=<id> (link do site da festa) já deixa o lote escolhido.
    lote_inicial = request.GET.get('lote', '')
    # Compra começada sem estar logado: volta preenchida depois do login/cadastro.
    pendente = request.session.get('loja_compra_pendente') or {}
    if request.method == 'GET' and pendente.get('evento') == rock.pk and request.user.is_authenticated:
        request.session.pop('loja_compra_pendente', None)
        lote_inicial = str(pendente.get('lote') or lote_inicial)
    else:
        pendente = {}
    form = CompraLojaForm(request.POST or None, evento=rock, initial={'lote': lote_inicial} if lote_inicial.isdigit() else None)
    nomes_enviados = [
        ' '.join((request.POST.get(f'nome_{i}') or '').split())[:150] for i in range(1, MAX_INGRESSOS_POR_COMPRA + 1)
    ] if request.method == 'POST' else list(pendente.get('nomes') or [])
    nomes_enviados = [nome for nome in nomes_enviados if nome]
    if request.method == 'POST':
        if not request.user.is_authenticated:
            request.session['loja_compra_pendente'] = {
                'evento': rock.pk, 'lote': request.POST.get('lote', ''), 'nomes': nomes_enviados,
            }
            messages.info(request, 'Falta só entrar na sua conta (ou criar uma). Sua escolha fica guardada.')
            return _exige_login(request, organizacao)
        if form.is_valid():
            pedido = _criar_pedido(request, rock, form.cleaned_data['lote'], form.cleaned_data['nomes'])
            if pedido:
                return redirect('loja_pedido', org=organizacao.slug, pedido_id=pedido.pk)
    eh_cliente = cliente_da_loja(request.user) is not None
    return render(request, 'rock/loja/evento.html', {
        'loja': organizacao, 'evento': rock, 'form': form,
        'tem_capa': rock.artes.filter(capa=True, largura__gt=0).exists(),
        'nomes_enviados': nomes_enviados,
        'pessoas': pessoas_frequentes(request.user) if eh_cliente else [],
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
        'qr_pix': gerar_qr_code_data_uri(compra.payload_pix)
        if compra.payload_pix and compra.status == 'aguardando_pagamento' and compra.rock_evento.data >= timezone.localdate() else '',
        'hoje': timezone.localdate(),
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
    pendentes = (
        PedidoIngressoRock.objects.filter(usuario=request.user, status='aguardando_pagamento', rock_evento__data__gte=timezone.localdate())
        .select_related('rock_evento').order_by('-criado_em')[:5]
    )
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


def capa_evento(request, org, evento_id):
    """Capa do evento (arte marcada como capa), pública só para eventos à venda na loja."""
    from core.models import ArteRock

    _organizacao_da_loja()
    rock = get_object_or_404(_eventos_a_venda(), pk=evento_id)
    arte = ArteRock.objects.filter(rock_evento=rock, capa=True, largura__gt=0).only('imagem', 'miniatura').first()
    if arte is None:
        raise Http404
    dados = arte.miniatura if request.GET.get('t') == 'm' else arte.imagem
    resposta = HttpResponse(bytes(dados), content_type='image/jpeg')
    resposta['Cache-Control'] = 'public, max-age=3600'
    resposta['X-Content-Type-Options'] = 'nosniff'
    return resposta
