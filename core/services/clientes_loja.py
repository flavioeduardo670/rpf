"""Conta do cliente da loja de ingressos: entrar sem senha (link no email), ficar
conectado por muito tempo e reaproveitar os dados de compras anteriores."""
import hashlib
import logging
from collections import Counter

from django.contrib.auth.models import User
from django.core import signing
from django.core.cache import cache
from django.core.mail import EmailMessage
from django.urls import reverse
from django.utils.http import urlencode

logger = logging.getLogger(__name__)

# O cliente fica conectado por 1 ano no aparelho (a cada compra a contagem recomeça).
DURACAO_SESSAO_CLIENTE = 60 * 60 * 24 * 365
VALIDADE_LINK = 60 * 30  # 30 minutos
_SAL_LINK = 'loja.link-entrar'
_INTERVALO_ENTRE_LINKS = 60  # um email por endereço por minuto


def manter_conectado(request):
    request.session.set_expiry(DURACAO_SESSAO_CLIENTE)


def cliente_da_loja(usuario):
    """O PerfilCliente do usuário (None para equipe ou visitante)."""
    if not getattr(usuario, 'is_authenticated', False):
        return None
    return getattr(usuario, 'perfil_cliente', None)


def _carimbo(usuario):
    # Muda quando a pessoa entra: o link vale uma vez só. Vai resumido (não expõe o horário).
    bruto = usuario.last_login.isoformat() if usuario.last_login else 'nunca'
    return hashlib.sha256(f'{usuario.pk}:{bruto}'.encode()).hexdigest()[:16]


def gerar_token_entrar(usuario, proximo=''):
    return signing.dumps({'u': usuario.pk, 'l': _carimbo(usuario), 'n': proximo or ''}, salt=_SAL_LINK, compress=True)


def ler_token_entrar(token):
    """(usuário, próximo endereço) do link, ou (None, '') se vencido, usado ou falso."""
    try:
        dados = signing.loads(token, salt=_SAL_LINK, max_age=VALIDADE_LINK)
    except (signing.BadSignature, signing.SignatureExpired):
        return None, ''
    usuario = User.objects.filter(pk=dados.get('u'), is_active=True).select_related('perfil_cliente').first()
    if usuario is None or not hasattr(usuario, 'perfil_cliente') or _carimbo(usuario) != dados.get('l'):
        return None, ''
    return usuario, dados.get('n') or ''


def enviar_link_entrar(request, organizacao, email, proximo=''):
    """Manda o link de entrada. Para email sem conta, manda o convite para o cadastro.

    A tela responde igual nos dois casos (não revela quem tem conta).
    Devolve False se já mandou um email para esse endereço há menos de um minuto.
    """
    email = (email or '').strip().lower()
    chave = f'loja-link:{email}'
    if not cache.add(chave, 1, _INTERVALO_ENTRE_LINKS):
        return False
    usuario = (
        User.objects.filter(username__iexact=email, is_active=True, perfil_cliente__isnull=False).first()
        or User.objects.filter(email__iexact=email, is_active=True, perfil_cliente__isnull=False).first()
    )
    if usuario:
        token = gerar_token_entrar(usuario, proximo)
        link = request.build_absolute_uri(reverse('loja_link_entrar', kwargs={'org': organizacao.slug, 'token': token}))
        assunto = f'Seu link para entrar: {organizacao.nome}'
        corpo = (
            f'Olá, {usuario.first_name or "tudo bem"}!\n\n'
            f'Toque no link abaixo para entrar na sua conta de ingressos ({organizacao.nome}). '
            'Ele vale por 30 minutos e funciona uma vez só.\n\n'
            f'{link}\n\n'
            'Se não foi você que pediu, é só ignorar este email.'
        )
    else:
        cadastro = reverse('loja_cadastro', kwargs={'org': organizacao.slug})
        if proximo:
            cadastro += '?' + urlencode({'next': proximo})
        assunto = f'Crie sua conta de ingressos: {organizacao.nome}'
        corpo = (
            'Olá!\n\n'
            f'Pediram um link para entrar na loja de ingressos de {organizacao.nome} com este email, '
            'mas ele ainda não tem cadastro. Leva menos de um minuto:\n\n'
            f'{request.build_absolute_uri(cadastro)}\n\n'
            'Se não foi você, é só ignorar este email.'
        )
    EmailMessage(
        assunto, corpo, from_email=organizacao.remetente_email, to=[email],
        reply_to=[organizacao.email_contato] if organizacao.email_contato else None,
    ).send(fail_silently=False)
    logger.info('Link de entrada da loja enviado.', extra={'event': 'loja.link_entrar', 'tem_conta': bool(usuario)})
    return True


def pessoas_frequentes(usuario, limite=12):
    """Nomes que a pessoa já colocou nos ingressos (menos o dela), dos mais usados para os menos."""
    from core.models import PedidoIngressoRock

    proprio = ' '.join(usuario.get_full_name().split()).casefold()
    contagem, grafia = Counter(), {}
    pedidos = PedidoIngressoRock.todas_as_organizacoes.filter(usuario=usuario).exclude(status='aguardando_pagamento').order_by('-criado_em')
    for nomes in pedidos.values_list('nomes_ingressos', flat=True)[:50]:
        for nome in nomes or []:
            chave = ' '.join(str(nome).split()).casefold()
            if chave and chave != proprio:
                contagem[chave] += 1
                grafia.setdefault(chave, ' '.join(str(nome).split()))
    return [grafia[chave] for chave, _ in contagem.most_common(limite)]


def mascarar_cpf(cpf):
    cpf = ''.join(c for c in (cpf or '') if c.isdigit())
    return f'***.{cpf[3:6]}.{cpf[6:9]}-**' if len(cpf) == 11 else cpf


# =========================
# LGPD: cópia dos dados e exclusão da conta (feitas pelo próprio cliente em "Minha conta")
# =========================

def dados_do_cliente(usuario):
    """Tudo o que a loja guarda sobre o cliente, em formato legível por máquina (portabilidade)."""
    from django.utils import timezone

    from core.models import PedidoIngressoRock

    def _data(valor):
        return timezone.localtime(valor).isoformat() if valor else None

    perfil = getattr(usuario, 'perfil_cliente', None)
    pedidos = (
        PedidoIngressoRock.todas_as_organizacoes.filter(usuario=usuario)
        .select_related('rock_evento', 'lote').prefetch_related('ingressos').order_by('criado_em')
    )
    return {
        'gerado_em': _data(timezone.now()),
        'conta': {
            'nome': usuario.get_full_name(), 'email': usuario.email or usuario.username,
            'criada_em': _data(usuario.date_joined), 'ultimo_acesso': _data(usuario.last_login),
        },
        'perfil': {
            'cpf': perfil.cpf if perfil else '', 'telefone': perfil.telefone if perfil else '',
            'tem_foto': bool(perfil and perfil.tem_foto),
            'termos_aceitos_em': _data(perfil.termos_aceitos_em) if perfil else None,
            'termos_versao': perfil.termos_versao if perfil else '',
        },
        'pedidos': [
            {
                'pedido': p.pk, 'evento': p.rock_evento.nome, 'data_evento': p.rock_evento.data.isoformat(),
                'lote': p.lote.nome, 'quantidade': p.quantidade, 'valor_total': f'{p.valor_total:.2f}',
                'status': p.get_status_display(), 'criado_em': _data(p.criado_em), 'pago_em': _data(p.pago_em),
                'nome_comprador': p.nome_comprador, 'email': p.email, 'telefone': p.telefone or '', 'cpf': p.cpf,
                'ingressos': [
                    {'nome': i.nome, 'situacao': i.get_status_pagamento_display(), 'entrou_em': _data(i.presente_em)}
                    for i in p.ingressos.all()
                ],
            }
            for p in pedidos
        ],
    }


def motivo_para_nao_excluir(usuario):
    """Conta com ingresso pago para evento que ainda vai acontecer não é excluída (perderia o ingresso)."""
    from django.utils import timezone

    from core.models import PedidoIngressoRock

    futuros = PedidoIngressoRock.todas_as_organizacoes.filter(
        usuario=usuario, status='pago', rock_evento__data__gte=timezone.localdate(),
    ).exists()
    if futuros:
        return ('Você tem ingresso pago para um evento que ainda vai acontecer. Depois do evento (ou de pedir '
                'o reembolso), a conta pode ser excluída.')
    return ''


def excluir_conta_do_cliente(usuario):
    """Apaga os dados da conta (LGPD, art. 18). Pedidos pagos ficam guardados pelo prazo legal.

    A conta vira anônima e inativa: nome, email, telefone, CPF, foto e senha somem. Os pedidos
    (com os dados da compra) ficam pelo prazo do CDC e das obrigações fiscais, como diz a política.
    Pedidos ainda não pagos são apagados.
    """
    from django.db import transaction

    from core.models import PedidoIngressoRock

    with transaction.atomic():
        PedidoIngressoRock.todas_as_organizacoes.filter(usuario=usuario, status='aguardando_pagamento').delete()
        perfil = getattr(usuario, 'perfil_cliente', None)
        if perfil is not None:
            perfil.cpf = f'X{perfil.pk}'[:11]
            perfil.telefone = ''
            perfil.foto = None
            perfil.foto_atualizada_em = None
            perfil.save(update_fields=['cpf', 'telefone', 'foto', 'foto_atualizada_em'])
        usuario.username = f'excluido-{usuario.pk}'
        usuario.email = ''
        usuario.first_name = ''
        usuario.last_name = ''
        usuario.is_active = False
        usuario.set_unusable_password()
        usuario._cliente_loja = True  # não mexe em organização nenhuma (sinais de User)
        usuario.save()
    logger.info('Conta de cliente da loja excluída a pedido do titular.', extra={'event': 'loja.conta.excluida', 'usuario_id': usuario.pk})
