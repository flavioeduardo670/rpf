"""Finge ser um aparelho: manda leituras para a API do sistema, sem hardware.

Serve para testar a chave, o cadastro dos sensores e a rede antes de ligar o ESP32.
Só usa a biblioteca padrão do Python.

    python enviar_teste.py --url http://localhost:8003 --chave SUA_CHAVE
    python enviar_teste.py --url https://seu-sistema.onrender.com --chave SUA_CHAVE --minutos 30 --cloro-baixo

A chave também pode vir da variável de ambiente CHAVE_APARELHO (assim ela não
fica no histórico do terminal).
"""
import argparse
import json
import os
import random
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

# código do sensor no sistema → (valor típico, ruído)
SENSORES = {
    'cloro-reservatorio': (1.10, 0.05),
    'ph-reservatorio': (7.20, 0.04),
    'turbidez-reservatorio': (0.35, 0.04),
    'condutividade-osmose': (22.0, 1.2),
    'vazao-cip': (14.0, 1.0),
}


def leituras(minutos, cloro_baixo):
    agora = datetime.now(timezone.utc).astimezone()
    lote = []
    for m in range(minutos, 0, -1):
        em = (agora - timedelta(minutes=m)).replace(microsecond=0)
        for codigo, (base, ruido) in SENSORES.items():
            valor = base + random.gauss(0, ruido)
            if cloro_baixo and codigo == 'cloro-reservatorio' and m <= 10:
                valor = 0.30 + random.gauss(0, 0.02)  # últimos 10 minutos abaixo do mínimo
            lote.append({'sensor': codigo, 'valor': round(max(valor, 0), 3), 'em': em.isoformat()})
    return lote


def enviar(url, chave, lote):
    pedido = urllib.request.Request(
        url.rstrip('/') + '/utilidades/api/leituras/', data=json.dumps({'leituras': lote}).encode(),
        headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {chave}'}, method='POST',
    )
    try:
        with urllib.request.urlopen(pedido, timeout=20) as resposta:
            return resposta.status, json.loads(resposta.read() or b'{}')
    except urllib.error.HTTPError as erro:
        return erro.code, json.loads(erro.read() or b'{}')


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--url', required=True, help='endereço do sistema, ex.: http://localhost:8003')
    p.add_argument('--chave', default=os.environ.get('CHAVE_APARELHO'), help='chave do aparelho (ou CHAVE_APARELHO)')
    p.add_argument('--minutos', type=int, default=15, help='quantos minutos de histórico mandar (1 leitura/min por sensor)')
    p.add_argument('--cloro-baixo', action='store_true', help='simula cloro abaixo do mínimo nos últimos 10 min (abre alerta)')
    a = p.parse_args()
    if not a.chave:
        sys.exit('informe --chave ou a variável CHAVE_APARELHO')
    lote = leituras(a.minutos, a.cloro_baixo)
    for inicio in range(0, len(lote), 500):  # a API aceita até 500 por envio
        status, corpo = enviar(a.url, a.chave, lote[inicio:inicio + 500])
        print(status, corpo)
        if status >= 400 and status != 422:
            sys.exit(1)


if __name__ == '__main__':
    main()
