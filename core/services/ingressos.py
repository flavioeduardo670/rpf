"""Ingresso digital da loja: QR Code de cada ingresso e o email com comprovante e ingressos."""
import io

import segno
from django.conf import settings
from django.core.mail import EmailMessage
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from core.organizacao_atual import na_organizacao


def qr_code_png(codigo: str, escala: int = 8) -> bytes:
    """PNG do QR Code de um ingresso (o conteúdo é só o código; a portaria confere no sistema)."""
    buffer = io.BytesIO()
    segno.make(codigo, error='m').save(buffer, kind='png', scale=escala, border=2)
    return buffer.getvalue()


def link_do_ingresso(organizacao, codigo: str) -> str:
    base = getattr(settings, 'SITE_URL', '')
    if not base:
        return ''
    return base + reverse('loja_ingresso', kwargs={'org': organizacao.slug, 'codigo': codigo})


def _moeda(valor) -> str:
    return f'R$ {valor:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def enviar_ingressos_por_email(pedido) -> bool:
    """Comprovante de pagamento + um QR Code por ingresso, para o email do comprador.

    Devolve False se o pedido não tem email. Marca pedido.email_enviado_em.
    """
    if not pedido.email:
        return False
    organizacao = pedido.organizacao
    with na_organizacao(organizacao):
        evento = pedido.rock_evento
        ingressos = list(pedido.ingressos.order_by('id'))
        quando = evento.data.strftime('%d/%m/%Y')
        if evento.horario_inicio:
            quando += f' às {evento.horario_inicio:%H:%M}'
        linhas = []
        for numero, ingresso in enumerate(ingressos, start=1):
            link = link_do_ingresso(organizacao, ingresso.codigo)
            linhas.append(f'  {numero}. {ingresso.nome} — código {ingresso.codigo[:8].upper()}' + (f'\n     {link}' if link else ''))
        corpo = (
            f'Olá, {pedido.nome_comprador}!\n\n'
            f'Pagamento confirmado. Seus ingressos para {evento.nome} ({quando}) estão anexados: '
            'um QR Code por pessoa. Mostre o QR Code na entrada; cada um vale uma entrada.\n\n'
            'Ingressos:\n' + '\n'.join(linhas) + '\n\n'
            'Comprovante de pagamento\n'
            f'  Pedido: {pedido.pk}\n'
            f'  Lote: {pedido.lote.nome}' + (' (meia-entrada: leve o documento do benefício)' if pedido.lote.meia_entrada else '') + '\n'
            f'  Quantidade: {len(ingressos)}\n'
            f'  Valor pago: {_moeda(pedido.valor_total)}\n'
            f'  Pago em: {timezone.localtime(pedido.pago_em):%d/%m/%Y %H:%M}\n'
            f'  Identificador PIX: {pedido.txid}\n\n'
            f'{organizacao.nome}'
        )
        mensagem = EmailMessage(
            f'Seus ingressos: {evento.nome}', corpo,
            from_email=organizacao.remetente_email, to=[pedido.email],
            reply_to=[organizacao.email_contato] if organizacao.email_contato else None,
        )
        for numero, ingresso in enumerate(ingressos, start=1):
            nome_arquivo = f'ingresso-{numero}-{slugify(ingresso.nome) or "pessoa"}.png'
            mensagem.attach(nome_arquivo, qr_code_png(ingresso.codigo), 'image/png')
        mensagem.send(fail_silently=False)
    pedido.email_enviado_em = timezone.now()
    pedido.save(update_fields=['email_enviado_em'])
    return True


def enviar_aviso_estorno(pedido) -> bool:
    """Avisa o comprador que o dinheiro foi devolvido e que os ingressos não valem mais."""
    if not pedido.email:
        return False
    organizacao = pedido.organizacao
    with na_organizacao(organizacao):
        evento = pedido.rock_evento
        if pedido.estorno_origem == 'manual':
            como = 'A devolução foi feita por PIX pela nossa equipe.'
        else:
            como = ('O valor volta pelo próprio PIX, para a conta de onde saiu o pagamento. '
                    'Normalmente cai na hora; em alguns bancos pode levar até 1 dia útil.')
        corpo = (
            f'Olá, {pedido.nome_comprador}!\n\n'
            f'Devolvemos o valor do seu pedido para {evento.nome}.\n\n'
            f'  Pedido: {pedido.pk}\n'
            f'  Valor devolvido: {_moeda(pedido.valor_total)}\n'
            f'  Ingressos cancelados: {pedido.quantidade}\n'
            + (f'  Motivo: {pedido.estorno_motivo}\n' if pedido.estorno_motivo else '')
            + f'\n{como}\n'
            'Os QR Codes deste pedido não valem mais para entrada.\n\n'
            f'{organizacao.nome}'
        )
        EmailMessage(
            f'Estorno do seu pedido: {evento.nome}', corpo,
            from_email=organizacao.remetente_email, to=[pedido.email],
            reply_to=[organizacao.email_contato] if organizacao.email_contato else None,
        ).send(fail_silently=False)
    return True


# =========================
# PORTARIA (entrada no evento)
# =========================

import re  # noqa: E402

_CODIGO_COMPLETO = re.compile(r'([0-9a-f]{32})')


def _extrair_codigo(texto: str) -> str:
    """Aceita o conteúdo do QR Code, o link do ingresso ou os 8 caracteres impressos."""
    texto = (texto or '').strip().lower()
    achado = _CODIGO_COMPLETO.search(texto)
    if achado:
        return achado.group(1)
    return re.sub(r'[^0-9a-f]', '', texto)


def registrar_entrada(evento, texto: str = '', ingresso_id=None) -> dict:
    """Marca a entrada de um ingresso no evento. Nunca deixa o mesmo ingresso entrar duas vezes.

    Devolve {'resultado': ok | ja_entrou | outro_evento | nao_pago | nao_encontrado | ambiguo,
             'mensagem': str, 'ingresso': IngressoRock | None}.
    """
    from django.db import transaction

    from core.models import IngressoRock

    with transaction.atomic():
        base = IngressoRock.objects.select_for_update().select_related('rock_evento')
        ingresso = None
        if ingresso_id:
            ingresso = base.filter(pk=ingresso_id, rock_evento=evento).first()
        else:
            codigo = _extrair_codigo(texto)
            if len(codigo) == 32:
                ingresso = base.filter(codigo=codigo).first()
            elif len(codigo) >= 6:
                candidatos = list(base.filter(rock_evento=evento, codigo__startswith=codigo)[:2])
                if len(candidatos) > 1:
                    return {'resultado': 'ambiguo', 'mensagem': 'Código curto bate com mais de um ingresso. Leia o QR Code.', 'ingresso': None}
                ingresso = candidatos[0] if candidatos else None
        if ingresso is None:
            return {'resultado': 'nao_encontrado', 'mensagem': 'Ingresso não encontrado.', 'ingresso': None}
        if ingresso.rock_evento_id != evento.pk:
            return {'resultado': 'outro_evento', 'mensagem': f'Este ingresso é de outro evento: {ingresso.rock_evento.nome}.', 'ingresso': ingresso}
        if ingresso.status_pagamento == 'estornado':
            return {'resultado': 'estornado', 'mensagem': 'Ingresso estornado: o dinheiro foi devolvido e ele não vale para entrada.', 'ingresso': ingresso}
        if ingresso.status_pagamento != 'pago':
            return {'resultado': 'nao_pago', 'mensagem': 'Ingresso ainda não pago.', 'ingresso': ingresso}
        if ingresso.presente_em:
            hora = timezone.localtime(ingresso.presente_em).strftime('%H:%M')
            return {'resultado': 'ja_entrou', 'mensagem': f'Já entrou às {hora}.', 'ingresso': ingresso}
        ingresso.presente_em = timezone.now()
        ingresso.save(update_fields=['presente_em'])
        if ingresso.eh_meia_entrada:
            return {'resultado': 'ok', 'mensagem': 'Entrada liberada. MEIA-ENTRADA: confira o documento do benefício.', 'ingresso': ingresso}
        return {'resultado': 'ok', 'mensagem': 'Entrada liberada.', 'ingresso': ingresso}
