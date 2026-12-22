"""Endereço que os aparelhos chamam. O contrato está em docs/iot.md."""
import json

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.organizacao_atual import na_organizacao

from .models import Aparelho
from .servicos import DadosInvalidos, entregar_comandos, registrar_contato, registrar_evento, registrar_resultado

TAMANHO_MAXIMO = 16 * 1024
ITENS_POR_CHAMADA = 50
SEGUNDOS_ATE_A_PROXIMA = 3


def _ler_corpo(request):
    """O objeto JSON enviado, ou DadosInvalidos."""
    if not request.body.strip():
        return {}
    try:
        dados = json.loads(request.body.decode('utf-8'))
        # Infinito, NaN, meio emoji e caractere nulo passam no json do Python, mas o Postgres recusa ao gravar.
        texto = json.dumps(dados, allow_nan=False, ensure_ascii=False)
        texto.encode('utf-8')
    except (ValueError, RecursionError):
        raise DadosInvalidos('JSON inválido')
    if '\\u0000' in texto:
        raise DadosInvalidos('JSON inválido')
    if not isinstance(dados, dict):
        raise DadosInvalidos('mande um objeto JSON')
    for campo in ('eventos', 'resultados'):
        lista = dados.get(campo, [])
        if not isinstance(lista, list) or len(lista) > ITENS_POR_CHAMADA:
            raise DadosInvalidos(f'{campo} precisa ser uma lista de até {ITENS_POR_CHAMADA} itens')
    return dados


@csrf_exempt
@require_POST
def sincronizar(request):
    """Recebe eventos e resultados, e devolve os comandos que esperam o aparelho."""
    esquema, _, chave = request.headers.get('Authorization', '').partition(' ')
    aparelho = Aparelho.da_chave(chave.strip()) if esquema.lower() == 'bearer' else None
    if aparelho is None:
        return JsonResponse({'erro': 'chave ausente, inválida ou desativada'}, status=401)
    org = aparelho.organizacao
    if not org.ativa or 'iot' not in org.modulos_ativos:
        return JsonResponse({'erro': 'módulo de IoT desligado nesta organização'}, status=403)
    if int(request.META.get('CONTENT_LENGTH') or 0) > TAMANHO_MAXIMO:
        return JsonResponse({'erro': 'mensagem grande demais'}, status=413)
    try:
        dados = _ler_corpo(request)
    except DadosInvalidos as erro:
        return JsonResponse({'erro': str(erro)}, status=400)

    erros = []
    with na_organizacao(org), transaction.atomic():
        registrar_contato(aparelho)
        for campo, registrar in (('eventos', registrar_evento), ('resultados', registrar_resultado)):
            for posicao, item in enumerate(dados.get(campo, [])):
                try:
                    registrar(aparelho, item)
                except DadosInvalidos as erro:
                    erros.append({'campo': campo, 'posicao': posicao, 'erro': str(erro)})
        comandos = [{'id': c.pk, 'acao': c.acao} for c in entregar_comandos(aparelho)]
        abertos = aparelho.alertas.filter(atendido_em__isnull=True).count()
    return JsonResponse({
        'comandos': comandos, 'alertas_abertos': abertos, 'erros': erros, 'proxima_em': SEGUNDOS_ATE_A_PROXIMA,
    })
