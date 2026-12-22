#!/usr/bin/env python3
"""Finge ser um aparelho, para testar o módulo de IoT sem montar nada.

Uso:
  python scripts/iot/aparelho_simulado.py --url http://localhost:8000 --chave iot_...

Fica ligado, mostra os comandos que chegam e responde que deu certo. Cada vez que
você aperta Enter, avisa o evento (padrão: "atendido", o botão da campainha). Ctrl+C encerra.
Só usa a biblioteca padrão do Python.
"""
import argparse
import json
import queue
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid


def sincronizar(url, chave, eventos, resultados):
    pedido = urllib.request.Request(
        url.rstrip('/') + '/iot/api/sincronizar/',
        data=json.dumps({'eventos': eventos, 'resultados': resultados}).encode(),
        headers={'Authorization': f'Bearer {chave}', 'Content-Type': 'application/json'},
    )
    with urllib.request.urlopen(pedido, timeout=10) as resposta:
        return json.load(resposta)


def main():
    opcoes = argparse.ArgumentParser(description='Aparelho simulado do módulo de IoT.')
    opcoes.add_argument('--url', required=True)
    opcoes.add_argument('--chave', required=True)
    opcoes.add_argument('--evento', default='atendido')
    args = opcoes.parse_args()

    toques = queue.Queue()

    def ouvir_teclado():
        for _linha in sys.stdin:
            toques.put({'tipo': args.evento, 'id': uuid.uuid4().hex})

    threading.Thread(target=ouvir_teclado, daemon=True).start()
    print(f'Conectando. Enter avisa "{args.evento}".', flush=True)

    # O que ainda não foi confirmado pelo sistema fica guardado e vai de novo.
    eventos, resultados = [], []
    tela = ''
    while True:
        while not toques.empty():
            eventos.append(toques.get())
        espera = 3
        try:
            resposta = sincronizar(args.url, args.chave, eventos[:50], resultados[:50])
        except urllib.error.HTTPError as erro:
            print(f'O sistema recusou ({erro.code}): {erro.read().decode(errors="replace")[:200]}', flush=True)
        except OSError as erro:
            print(f'Sem contato: {erro}', flush=True)
        else:
            for evento in eventos[:50]:
                print(f'Enviado: {evento["tipo"]}', flush=True)
            for problema in resposta['erros']:
                print(f'Recusado: {problema}', flush=True)
            eventos, resultados = eventos[50:], resultados[50:]
            if resposta['mensagem'] != tela:
                tela = resposta['mensagem']
                print(f'Tela: {tela or "(normal)"}', flush=True)
            for comando in resposta['comandos']:
                print(f'Comando recebido: {comando["acao"]}', flush=True)
                resultados.append({'comando': comando['id'], 'ok': True})
            espera = 0 if resultados else resposta['proxima_em']
        time.sleep(espera)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
