from __future__ import annotations

import hashlib
import hmac
import json
import base64
import logging
import re
import uuid
from datetime import datetime
from io import BytesIO
from decimal import Decimal
from typing import Any
from urllib import error, parse, request

import segno
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger('core.services.pix_gateway')
MERCADO_PAGO_API_BASE_URL = 'https://api.mercadopago.com'
STATUS_PAGO_MERCADO_PAGO = {'approved', 'accredited'}


def _pix_tlv(pid: str, value: Any) -> str:
    value = str(value)
    return f"{pid}{len(value):02d}{value}"


_DDDS_BRASIL = {
    '11', '12', '13', '14', '15', '16', '17', '18', '19',
    '21', '22', '24', '27', '28',
    '31', '32', '33', '34', '35', '37', '38',
    '41', '42', '43', '44', '45', '46', '47', '48', '49',
    '51', '53', '54', '55',
    '61', '62', '63', '64', '65', '66', '67', '68', '69',
    '71', '73', '74', '75', '77', '79',
    '81', '82', '83', '84', '85', '86', '87', '88', '89',
    '91', '92', '93', '94', '95', '96', '97', '98', '99',
}


def normalizar_chave_pix(chave_pix: str) -> str:
    chave = (chave_pix or '').strip()
    if not chave:
        return ''

    chave_sem_separadores = re.sub(r'[\s().-]+', '', chave)
    if chave.startswith('+'):
        return f"+{re.sub(r'\D', '', chave)}"

    if chave_sem_separadores.isdigit():
        if len(chave_sem_separadores) == 13 and chave_sem_separadores.startswith('55'):
            return f'+{chave_sem_separadores}'
        if (
            len(chave_sem_separadores) == 11
            and chave_sem_separadores[:2] in _DDDS_BRASIL
            and chave_sem_separadores[2] == '9'
        ):
            return f'+55{chave_sem_separadores}'

    return chave


def _pix_crc16(payload: str) -> str:
    data = (payload + '6304').encode('utf-8')
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def gerar_payload_pix(chave_pix: str, valor: Decimal, txid: str, *, nome_recebedor: str = 'RECEBEDOR', cidade: str = 'SAO PAULO') -> str:
    chave_pix = normalizar_chave_pix(chave_pix)
    merchant_account = _pix_tlv('00', 'br.gov.bcb.pix') + _pix_tlv('01', chave_pix)
    payload = (
        _pix_tlv('00', '01')
        + _pix_tlv('26', merchant_account)
        + _pix_tlv('52', '0000')
        + _pix_tlv('53', '986')
        + _pix_tlv('54', f"{Decimal(valor):.2f}")
        + _pix_tlv('58', 'BR')
        + _pix_tlv('59', nome_recebedor[:25].upper())
        + _pix_tlv('60', cidade[:15].upper())
        + _pix_tlv('62', _pix_tlv('05', txid))
    )
    return payload + '6304' + _pix_crc16(payload)


def gerar_qr_code_data_uri(payload_pix: str) -> str:
    if not payload_pix:
        return ''
    qr = segno.make(payload_pix, error='m')
    stream = BytesIO()
    qr.save(stream, kind='png', scale=8, border=2, dark='#000000', light='#FFFFFF')
    encoded = base64.b64encode(stream.getvalue()).decode('ascii')
    return f'data:image/png;base64,{encoded}'


def _normalizar_token(token: str) -> str:
    token = (token or '').strip().strip('\"\'')
    if token.lower().startswith('bearer '):
        token = token[7:].strip()
    return token


def _um_cliente_so() -> bool:
    from core.models import Organizacao

    return Organizacao.objects.filter(ativa=True).count() <= 1


def credenciais_mercado_pago():
    """(organização, token, segredo do webhook) do cliente em uso.

    Cada organização usa a própria conta do Mercado Pago (cadastrada no Admin).
    As variáveis do servidor só valem enquanto houver um cliente só: com vários,
    um cliente sem token próprio fica sem PIX automático em vez de receber na
    conta de outro.
    """
    from core.models import Organizacao

    org = Organizacao.atual()
    token = org.mercadopago_access_token if org.pk else ''
    segredo = org.mercadopago_webhook_secret if org.pk else ''
    # Quem apagou as credenciais no Admin não volta a usar as do servidor.
    servidor_liberado = not (org.pk and org.ignorar_credenciais_do_servidor)
    if (not token or not segredo) and servidor_liberado and _um_cliente_so():
        token = token or getattr(settings, 'MERCADOPAGO_ACCESS_TOKEN', '')
        segredo = segredo or getattr(settings, 'MERCADOPAGO_WEBHOOK_SECRET', '')
    return org, _normalizar_token(token), (segredo or '').strip()


def url_notificacao_mercado_pago(org=None) -> str:
    """Endereço do webhook com o cliente no final: .../financeiro/pix/webhook/<slug>/."""
    base = (getattr(settings, 'MERCADOPAGO_NOTIFICATION_URL', '') or '').strip()
    if not base:
        return ''
    if org is None:
        from core.models import Organizacao

        org = Organizacao.atual()
    if not org.slug:
        return base
    return f"{base.rstrip('/')}/{org.slug}/"


def _mercado_pago_access_token() -> str:
    return credenciais_mercado_pago()[1]


def _mercado_pago_request(method: str, path: str, *, payload: dict[str, Any] | None = None, idempotency_key: str = '') -> dict[str, Any]:
    token = _mercado_pago_access_token()
    if not token:
        raise RuntimeError('Token do Mercado Pago da organizacao nao configurado.')

    headers = {
        'Authorization': f'Bearer {token}',
        'Accept': 'application/json',
        'Content-Type': 'application/json',
    }
    if idempotency_key:
        headers['X-Idempotency-Key'] = idempotency_key

    req = request.Request(
        url=f"{MERCADO_PAGO_API_BASE_URL}{path}",
        headers=headers,
        data=json.dumps(payload).encode('utf-8') if payload is not None else None,
        method=method,
    )
    with request.urlopen(req, timeout=getattr(settings, 'MERCADOPAGO_TIMEOUT', 10)) as response:
        return json.loads(response.read().decode('utf-8'))


def _mensagem_erro_mercado_pago(exc: error.HTTPError) -> str:
    """Texto do erro devolvido pelo Mercado Pago (ex.: 'Unauthorized use of live credentials')."""
    try:
        corpo = json.loads(exc.read().decode('utf-8') or '{}')
    except Exception:
        return ''
    if not isinstance(corpo, dict):
        return ''
    causas = corpo.get('cause') or []
    if isinstance(causas, list) and causas and isinstance(causas[0], dict) and causas[0].get('description'):
        return str(causas[0]['description'])[:200]
    return str(corpo.get('message') or corpo.get('error') or '')[:200]


def _extrair_dados_pix_mercado_pago(data: dict[str, Any]) -> dict[str, str]:
    transaction_data = (data.get('point_of_interaction') or {}).get('transaction_data') or {}
    qr_code = transaction_data.get('qr_code') or ''
    qr_code_base64 = transaction_data.get('qr_code_base64') or ''
    return {
        'payload_pix': qr_code,
        'qr_code': qr_code,
        'qr_code_base64': qr_code_base64,
        'qr_code_data_uri': f'data:image/png;base64,{qr_code_base64}' if qr_code_base64 else gerar_qr_code_data_uri(qr_code),
        'ticket_url': transaction_data.get('ticket_url') or '',
    }


def _mapear_status_mercado_pago(status: str) -> str:
    status = (status or '').strip().lower()
    if status in STATUS_PAGO_MERCADO_PAGO:
        return 'pago'
    if status in {'cancelled', 'refunded', 'charged_back'}:
        return 'cancelado'
    if status in {'rejected'}:
        return 'rejeitado'
    return status or 'desconhecido'


def _fallback_pix_local(*, txid: str, valor: Decimal, chave_pix: str, categoria: str = '') -> dict[str, Any]:
    from core.models import Organizacao

    nome_recebedor, cidade = Organizacao.atual().dados_pix
    payload_pix = gerar_payload_pix(
        chave_pix=chave_pix,
        valor=valor,
        txid=txid,
        nome_recebedor=nome_recebedor,
        cidade=cidade,
    )
    return {
        'txid': txid,
        'payment_id': '',
        'payload_pix': payload_pix,
        'qr_code': payload_pix,
        'qr_code_base64': '',
        'ticket_url': '',
        'status_gateway': 'aguardando',
        'qr_code_url': '',
        'qr_code_data_uri': gerar_qr_code_data_uri(payload_pix),
        'provider_payload': {
            'modo': 'local',
            'payload_pix': payload_pix,
            'categoria': categoria,
        },
    }


def mercado_pago_configurado() -> bool:
    return bool(_mercado_pago_access_token())


def formatar_expiracao_mercado_pago(momento: datetime) -> str:
    """Formato aceito pelo Mercado Pago: 2026-12-10T23:59:59.000-03:00."""
    if timezone.is_naive(momento):
        momento = timezone.make_aware(momento)
    momento = timezone.localtime(momento)
    texto = momento.strftime('%Y-%m-%dT%H:%M:%S.000%z')
    return f'{texto[:-2]}:{texto[-2:]}'


def expiracao_do_pagamento(provider_payload: dict[str, Any] | None) -> datetime | None:
    bruto = (provider_payload or {}).get('date_of_expiration') or ''
    if not bruto:
        return None
    try:
        momento = datetime.fromisoformat(str(bruto).replace('Z', '+00:00'))
    except ValueError:
        return None
    return timezone.make_aware(momento) if timezone.is_naive(momento) else momento


def criar_cobranca_pix_avulsa(
    *,
    txid: str,
    valor: Decimal,
    chave_pix: str,
    nome_pagador: str = '',
    categoria: str = '',
    payer_email: str = '',
    data_expiracao: datetime | None = None,
) -> dict[str, Any]:
    if not _mercado_pago_access_token():
        logger.error('Mercado Pago nao configurado para criar cobranca PIX', extra={'event': 'pix.mercadopago.configuration_error', 'txid': txid})
        return _fallback_pix_local(txid=txid, valor=valor, chave_pix=chave_pix, categoria=categoria) if chave_pix else {
            'txid': txid,
            'payment_id': '',
            'payload_pix': '',
            'qr_code': '',
            'qr_code_base64': '',
            'ticket_url': '',
            'status_gateway': 'erro_configuracao',
            'qr_code_url': '',
            'qr_code_data_uri': '',
            'provider_payload': {'erro': 'mercadopago_access_token_nao_configurado'},
        }

    payer_email = (payer_email or '').strip() or getattr(settings, 'MERCADOPAGO_PAYER_EMAIL_FALLBACK', 'pagador@example.com')
    payload = {
        'transaction_amount': float(Decimal(valor).quantize(Decimal('0.01'))),
        'description': f'{categoria or "Cobranca"} - {nome_pagador or txid}',
        'payment_method_id': 'pix',
        'external_reference': txid,
        'payer': {'email': payer_email},
    }
    if data_expiracao is not None:
        # Sem isso o Mercado Pago expira o PIX em 24h e o morador que paga
        # depois encontra um QR Code vencido.
        payload['date_of_expiration'] = formatar_expiracao_mercado_pago(data_expiracao)
    notification_url = url_notificacao_mercado_pago()
    if notification_url:
        payload['notification_url'] = notification_url

    try:
        data = _mercado_pago_request('POST', '/v1/payments', payload=payload, idempotency_key=f'rpf-{txid}-{uuid.uuid4()}')
        pix = _extrair_dados_pix_mercado_pago(data)
        logger.info('Cobranca PIX criada no Mercado Pago', extra={'event': 'pix.mercadopago.payment_created', 'txid': txid, 'payment_id': data.get('id'), 'status_gateway': data.get('status')})
        return {
            'txid': txid,
            'payment_id': str(data.get('id') or ''),
            'payload_pix': pix['payload_pix'],
            'qr_code': pix['qr_code'],
            'qr_code_base64': pix['qr_code_base64'],
            'ticket_url': pix['ticket_url'],
            'status_gateway': _mapear_status_mercado_pago(data.get('status') or ''),
            'qr_code_url': pix['ticket_url'],
            'qr_code_data_uri': pix['qr_code_data_uri'],
            'provider_payload': data,
        }
    except error.HTTPError as exc:
        detalhe = _mensagem_erro_mercado_pago(exc)
        if exc.code in {401, 403}:
            logger.error('Mercado Pago recusou a credencial configurada para criar cobranca PIX', extra={'event': 'pix.mercadopago.authorization_error', 'txid': txid, 'http_status': exc.code, 'detalhe': detalhe})
            if chave_pix:
                fallback = _fallback_pix_local(txid=txid, valor=valor, chave_pix=chave_pix, categoria=categoria)
                fallback['status_gateway'] = 'erro_autorizacao_fallback_local'
                fallback['provider_payload'].update({
                    'erro': 'mercadopago_authorization_error',
                    'http_status': exc.code,
                    'detalhe': detalhe,
                    'observacao': 'PIX local gerado porque o Mercado Pago recusou a credencial configurada.',
                })
                return fallback
            return {
                'txid': txid,
                'payment_id': '',
                'payload_pix': '',
                'qr_code': '',
                'qr_code_base64': '',
                'ticket_url': '',
                'status_gateway': 'erro_autorizacao',
                'qr_code_url': '',
                'qr_code_data_uri': '',
                'provider_payload': {'erro': 'mercadopago_authorization_error', 'http_status': exc.code, 'detalhe': detalhe},
            }
        logger.exception('Falha HTTP ao criar cobranca PIX no Mercado Pago', extra={'event': 'pix.mercadopago.payment_create_http_error', 'txid': txid, 'http_status': exc.code, 'detalhe': detalhe})
        if chave_pix:
            fallback = _fallback_pix_local(txid=txid, valor=valor, chave_pix=chave_pix, categoria=categoria)
            # Marca o erro: assim a tela avisa que este PIX não confirma sozinho.
            fallback['status_gateway'] = 'erro_gateway_fallback_local'
            fallback['provider_payload'].update({'erro': 'mercadopago_payment_create_error', 'http_status': exc.code, 'detalhe': detalhe})
            return fallback
        return {
            'txid': txid,
            'payment_id': '',
            'payload_pix': '',
            'qr_code': '',
            'qr_code_base64': '',
            'ticket_url': '',
            'status_gateway': 'erro_gateway',
            'qr_code_url': '',
            'qr_code_data_uri': '',
            'provider_payload': {'erro': 'mercadopago_payment_create_error', 'http_status': exc.code},
        }
    except (RuntimeError, error.URLError, TimeoutError, ValueError, json.JSONDecodeError):
        logger.exception('Falha ao criar cobranca PIX no Mercado Pago', extra={'event': 'pix.mercadopago.payment_create_error', 'txid': txid})
        return _fallback_pix_local(txid=txid, valor=valor, chave_pix=chave_pix, categoria=categoria) if chave_pix else {
            'txid': txid,
            'payment_id': '',
            'payload_pix': '',
            'qr_code': '',
            'qr_code_base64': '',
            'ticket_url': '',
            'status_gateway': 'erro_gateway',
            'qr_code_url': '',
            'qr_code_data_uri': '',
            'provider_payload': {'erro': 'mercadopago_payment_create_error'},
        }


def criar_cobranca_pix(*, pedido, chave_pix: str) -> dict[str, Any]:
    txid = f"RPF{pedido.id:08d}"
    return criar_cobranca_pix_avulsa(
        txid=txid,
        valor=pedido.valor_total,
        chave_pix=chave_pix,
        nome_pagador=pedido.nome_comprador,
        categoria='Ingresso',
    )


def consultar_pagamento_mercado_pago(payment_id: str) -> dict[str, Any]:
    try:
        data = _mercado_pago_request('GET', f'/v1/payments/{payment_id}')
    except error.HTTPError as exc:
        if exc.code == 404:
            logger.warning('Pagamento Mercado Pago inexistente ignorado.', extra={'event': 'pix.mercadopago.payment_not_found', 'payment_id': payment_id})
            return {'txid': '', 'payment_id': str(payment_id or ''), 'status': 'nao_encontrado', 'status_gateway': 'nao_encontrado', 'provider_payload': {'erro': 'payment_not_found'}}
        raise
    pix = _extrair_dados_pix_mercado_pago(data)
    return {
        'txid': data.get('external_reference') or '',
        'payment_id': str(data.get('id') or payment_id),
        'status': _mapear_status_mercado_pago(data.get('status') or ''),
        'status_gateway': _mapear_status_mercado_pago(data.get('status') or ''),
        'payload_pix': pix['payload_pix'],
        'qr_code': pix['qr_code'],
        'qr_code_base64': pix['qr_code_base64'],
        'ticket_url': pix['ticket_url'],
        'provider_payload': data,
    }


def consultar_merchant_order_mercado_pago(order_id: str) -> dict[str, Any]:
    try:
        data = _mercado_pago_request('GET', f'/merchant_orders/{order_id}')
    except error.HTTPError as exc:
        if exc.code == 404:
            logger.warning('Merchant order Mercado Pago inexistente ignorada.', extra={'event': 'pix.mercadopago.merchant_order_not_found', 'order_id': order_id})
            return {'txid': '', 'payment_id': '', 'status': 'nao_encontrado', 'status_gateway': 'nao_encontrado', 'provider_payload': {'erro': 'merchant_order_not_found'}}
        raise

    payments = data.get('payments') or []
    approved_payment = next((payment for payment in payments if (payment.get('status') or '').lower() in STATUS_PAGO_MERCADO_PAGO), None)
    payment = approved_payment or (payments[0] if payments else {})
    payment_id = str(payment.get('id') or '')
    status = _mapear_status_mercado_pago(payment.get('status') or data.get('status') or '')
    return {
        'txid': data.get('external_reference') or payment.get('external_reference') or '',
        'payment_id': payment_id,
        'status': status,
        'status_gateway': status,
        'provider_payload': data,
    }


def _extrair_pagamento_order(data: dict[str, Any]) -> dict[str, Any]:
    payments = ((data.get('transactions') or {}).get('payments') or [])
    approved_payment = next((payment for payment in payments if (payment.get('status_detail') or payment.get('status') or '').lower() in STATUS_PAGO_MERCADO_PAGO), None)
    return approved_payment or (payments[0] if payments else {})


def consultar_evento_mercado_pago(resource_id: str, event_type: str = '', event_payload: dict[str, Any] | None = None) -> dict[str, Any]:
    event_type = (event_type or '').strip().lower()
    if event_type == 'payment':
        return consultar_pagamento_mercado_pago(resource_id)
    if event_type == 'merchant_order':
        return consultar_merchant_order_mercado_pago(resource_id)
    if event_type == 'order':
        data = (event_payload or {}).get('data') if isinstance((event_payload or {}).get('data'), dict) else {}
        txid = str(data.get('external_reference') or '').strip()
        if not txid:
            logger.warning('Evento order do Mercado Pago sem referencia externa ignorado.', extra={'event': 'pix.mercadopago.order_ignored', 'order_id': resource_id})
            return {'txid': '', 'payment_id': '', 'status': 'ignorado', 'status_gateway': 'ignorado', 'provider_payload': {'tipo': 'order', 'id': resource_id}}

        payment = _extrair_pagamento_order(data)
        status = _mapear_status_mercado_pago(payment.get('status_detail') or data.get('status_detail') or payment.get('status') or data.get('status') or '')
        return {
            'txid': txid,
            'payment_id': str(payment.get('id') or resource_id or ''),
            'status': status,
            'status_gateway': status,
            'provider_payload': event_payload or data,
        }
    logger.warning('Tipo de evento Mercado Pago desconhecido; tentativa como payment.', extra={'event': 'pix.mercadopago.event_type_unknown', 'event_type': event_type, 'resource_id': resource_id})
    return consultar_pagamento_mercado_pago(resource_id)


def consultar_status_por_txid(txid: str) -> dict[str, Any]:
    if not _mercado_pago_access_token():
        logger.warning('Consulta de status PIX sem Mercado Pago configurado', extra={'event': 'pix.mercadopago.status.configuration_missing', 'txid': txid})
        return {'txid': txid, 'status': 'desconhecido'}

    try:
        query = parse.urlencode({'external_reference': txid})
        data = _mercado_pago_request('GET', f'/v1/payments/search?{query}')
        results = data.get('results') or []
        if not results:
            return {'txid': txid, 'status': 'desconhecido', 'provider_payload': data}
        # Um mesmo TXID pode ter vários pagamentos (o boleto é regerado quando o
        # valor muda ou o QR expira). Um aprovado vale mais que o mais recente.
        ordenados = sorted(results, key=lambda item: item.get('date_created') or '', reverse=True)
        payment = next(
            (item for item in ordenados if (item.get('status') or '').lower() in STATUS_PAGO_MERCADO_PAGO),
            ordenados[0],
        )
        payment_id = str(payment.get('id') or '')
        if payment_id:
            return consultar_pagamento_mercado_pago(payment_id)
        return {
            'txid': txid,
            'status': _mapear_status_mercado_pago(payment.get('status') or ''),
            'provider_payload': payment,
        }
    except (RuntimeError, error.HTTPError, error.URLError, TimeoutError, ValueError, json.JSONDecodeError):
        logger.exception('Falha ao consultar status PIX no Mercado Pago', extra={'event': 'pix.mercadopago.status_error', 'txid': txid})
        return {'txid': txid, 'status': 'desconhecido'}


def cancelar_pagamento_mercado_pago(payment_id: str) -> bool:
    """Cancela um PIX pendente para que o QR antigo não possa mais ser pago."""
    if not payment_id or not _mercado_pago_access_token():
        return False
    try:
        _mercado_pago_request('PUT', f'/v1/payments/{payment_id}', payload={'status': 'cancelled'})
        return True
    except (RuntimeError, error.HTTPError, error.URLError, TimeoutError, ValueError, json.JSONDecodeError):
        logger.warning('Nao foi possivel cancelar PIX antigo no Mercado Pago.', extra={'event': 'pix.mercadopago.cancel_error', 'payment_id': payment_id})
        return False


STATUS_ESTORNADO_MERCADO_PAGO = {'refunded', 'charged_back'}


def estornar_pagamento_mercado_pago(payment_id: str, *, chave: str) -> dict[str, Any]:
    """Devolve o valor total de um pagamento aprovado (PIX volta para a conta de quem pagou).

    `chave` vira a X-Idempotency-Key: repetir o pedido (clique duplo, nova
    tentativa) não devolve duas vezes. Devolve {'ok': bool, 'estorno_id': str,
    'status': str, 'erro': str}.
    """
    if not payment_id:
        return {'ok': False, 'estorno_id': '', 'status': '', 'erro': 'Pagamento do Mercado Pago não encontrado para este pedido.'}
    if not _mercado_pago_access_token():
        return {'ok': False, 'estorno_id': '', 'status': '', 'erro': 'Mercado Pago não configurado.'}
    try:
        data = _mercado_pago_request('POST', f'/v1/payments/{payment_id}/refunds', payload={}, idempotency_key=chave)
    except error.HTTPError as exc:
        detalhe = _mensagem_erro_mercado_pago(exc)
        # Já devolvido antes (pelo painel ou por outra tentativa): vale como feito.
        try:
            atual = _mercado_pago_request('GET', f'/v1/payments/{payment_id}')
        except Exception:  # noqa: BLE001
            atual = {}
        if (atual.get('status') or '').lower() in STATUS_ESTORNADO_MERCADO_PAGO:
            return {'ok': True, 'estorno_id': '', 'status': atual.get('status'), 'erro': ''}
        logger.warning('Mercado Pago recusou o estorno.', extra={'event': 'pix.mercadopago.refund_error', 'payment_id': payment_id, 'http_status': exc.code, 'detalhe': detalhe})
        if 'amount' in detalhe.lower() or 'balance' in detalhe.lower() or 'saldo' in detalhe.lower():
            detalhe = 'saldo insuficiente na conta do Mercado Pago para devolver este valor'
        return {'ok': False, 'estorno_id': '', 'status': '', 'erro': f'O Mercado Pago recusou o estorno ({detalhe or exc.code}).'}
    except (RuntimeError, error.URLError, TimeoutError, ValueError, json.JSONDecodeError):
        logger.exception('Falha ao pedir estorno ao Mercado Pago.', extra={'event': 'pix.mercadopago.refund_failure', 'payment_id': payment_id})
        return {'ok': False, 'estorno_id': '', 'status': '', 'erro': 'Não foi possível falar com o Mercado Pago agora. Tente de novo em alguns minutos.'}
    status = (data.get('status') or '').lower()
    if status in {'rejected', 'cancelled'}:
        return {'ok': False, 'estorno_id': str(data.get('id') or ''), 'status': status, 'erro': f'O Mercado Pago não concluiu o estorno (status {status}).'}
    logger.info('Estorno feito no Mercado Pago.', extra={'event': 'pix.mercadopago.refunded', 'payment_id': payment_id, 'refund_id': data.get('id'), 'status': status})
    return {'ok': True, 'estorno_id': str(data.get('id') or ''), 'status': status, 'erro': ''}


def validar_assinatura_webhook(body: bytes, assinatura_informada: str, *, request_id: str = '', data_id: str = '') -> bool:
    secret = credenciais_mercado_pago()[2]
    if not secret:
        # Sem segredo não há como autenticar a notificação: qualquer pessoa
        # poderia marcar um aluguel ou ingresso como pago. Só aceitamos isso
        # em desenvolvimento local (DEBUG=True).
        if settings.DEBUG:
            return True
        logger.error(
            'Webhook PIX recusado: MERCADOPAGO_WEBHOOK_SECRET nao configurado.',
            extra={'event': 'pix.webhook.secret_missing'},
        )
        return False
    partes = {}
    for parte in (assinatura_informada or '').split(','):
        if '=' in parte:
            chave, valor = parte.split('=', 1)
            partes[chave.strip()] = valor.strip()
    ts = partes.get('ts') or ''
    v1 = partes.get('v1') or ''
    manifest = ''
    if data_id:
        manifest += f'id:{data_id};'
    if request_id:
        manifest += f'request-id:{request_id};'
    if ts:
        manifest += f'ts:{ts};'
    if not manifest or not v1:
        return False
    assinatura = hmac.new(secret.encode('utf-8'), manifest.encode('utf-8'), hashlib.sha256).hexdigest()
    return hmac.compare_digest(assinatura, v1)
