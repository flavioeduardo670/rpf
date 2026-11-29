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
            f'  Lote: {pedido.lote.nome}\n'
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
