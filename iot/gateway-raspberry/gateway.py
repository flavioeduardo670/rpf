"""Gateway Modbus → sistema, para Raspberry Pi (ou qualquer Linux industrial).

Lê analisadores e transmissores por Modbus RTU (RS-485) ou Modbus TCP,
guarda cada leitura num SQLite local e manda em lotes para
POST /utilidades/api/leituras/. Se a internet cair, as leituras ficam no
SQLite e seguem quando ela voltar (nada se perde no caminho).

    pip install -r requirements.txt
    cp gateway.example.toml gateway.toml   # e preencha
    CHAVE_APARELHO=... python3 gateway.py gateway.toml

Para rodar como serviço, veja gateway.service.
"""
import json
import logging
import os
import sqlite3
import struct
import sys
import time
import tomllib
import urllib.error
import urllib.request
from datetime import datetime, timezone

from pymodbus.client import ModbusSerialClient, ModbusTcpClient

log = logging.getLogger('gateway')


# ---------- Modbus ----------

def abrir(dispositivo):
    if dispositivo['tipo'] == 'tcp':
        return ModbusTcpClient(dispositivo['host'], port=dispositivo.get('porta', 502), timeout=3)
    return ModbusSerialClient(port=dispositivo['porta_serial'], baudrate=dispositivo.get('baud', 9600),
                              parity=dispositivo.get('paridade', 'N'), stopbits=dispositivo.get('stop', 1), timeout=1)


def ler_registros(cliente, endereco, quantidade, unidade, funcao):
    ler = cliente.read_input_registers if funcao == 4 else cliente.read_holding_registers
    try:  # pymodbus ≥ 3.10 chama o escravo de device_id; versões anteriores, de slave
        resposta = ler(endereco, count=quantidade, device_id=unidade)
    except TypeError:
        resposta = ler(endereco, count=quantidade, slave=unidade)
    if resposta.isError():
        raise IOError(str(resposta))
    return resposta.registers


def decodificar(registros, formato, ordem):
    if formato == 'float32':
        palavras = registros if ordem == 'ABCD' else list(reversed(registros))  # CDAB: palavras trocadas
        return struct.unpack('>f', struct.pack('>HH', *palavras))[0]
    if formato == 'int16':
        return struct.unpack('>h', struct.pack('>H', registros[0]))[0]
    return registros[0]  # uint16


TAMANHO = {'float32': 2, 'int16': 1, 'uint16': 1}


def ler_dispositivo(dispositivo):
    """Devolve [(codigo, valor)] do aparelho; registro com erro fica de fora."""
    cliente = abrir(dispositivo)
    valores = []
    try:
        if not cliente.connect():
            raise IOError('sem conexão')
        for ponto in dispositivo['pontos']:
            formato = ponto.get('formato', 'float32')
            try:
                regs = ler_registros(cliente, ponto['registro'], TAMANHO[formato], dispositivo.get('unidade', 1), ponto.get('funcao', 3))
                valor = decodificar(regs, formato, ponto.get('ordem', 'ABCD')) * ponto.get('escala', 1.0) + ponto.get('deslocamento', 0.0)
                valores.append((ponto['sensor'], round(valor, 3)))
            except (IOError, struct.error) as erro:
                log.warning('%s/%s: %s', dispositivo['nome'], ponto['sensor'], erro)
    except IOError as erro:
        log.warning('%s: %s', dispositivo['nome'], erro)
    finally:
        cliente.close()
    return valores


# ---------- fila local ----------

def abrir_fila(caminho):
    banco = sqlite3.connect(caminho)
    banco.execute('PRAGMA journal_mode=WAL')  # aguenta melhor desligamento brusco do cartão SD
    banco.execute('CREATE TABLE IF NOT EXISTS fila (id INTEGER PRIMARY KEY, sensor TEXT, valor REAL, em TEXT)')
    return banco


def guardar(banco, leituras):
    em = datetime.now(timezone.utc).astimezone().replace(microsecond=0).isoformat()
    banco.executemany('INSERT INTO fila (sensor, valor, em) VALUES (?, ?, ?)', [(s, v, em) for s, v in leituras])
    banco.commit()


def enviar_fila(banco, url, chave, maximo=500):
    while True:
        linhas = banco.execute('SELECT id, sensor, valor, em FROM fila ORDER BY id LIMIT ?', (maximo,)).fetchall()
        if not linhas:
            return
        corpo = json.dumps({'leituras': [{'sensor': s, 'valor': v, 'em': em} for _i, s, v, em in linhas]}).encode()
        pedido = urllib.request.Request(url, data=corpo, method='POST',
                                        headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {chave}'})
        try:
            with urllib.request.urlopen(pedido, timeout=20) as resposta:
                status, retorno = resposta.status, resposta.read()
        except urllib.error.HTTPError as erro:
            status, retorno = erro.code, erro.read()
        except (urllib.error.URLError, TimeoutError, OSError) as erro:
            log.warning('sem conexão com o sistema (%s); %d leituras aguardando', erro, banco.execute('SELECT COUNT(*) FROM fila').fetchone()[0])
            return
        log.info('POST %d leituras → %s %s', len(linhas), status, retorno[:200].decode(errors='replace'))
        if status not in (200, 422):  # 401 = chave errada, 5xx = servidor fora: guarda e tenta depois
            return
        banco.execute('DELETE FROM fila WHERE id <= ?', (linhas[-1][0],))
        banco.commit()


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    with open(sys.argv[1] if len(sys.argv) > 1 else 'gateway.toml', 'rb') as arquivo:
        config = tomllib.load(arquivo)
    chave = os.environ.get('CHAVE_APARELHO') or config['sistema'].get('chave')
    if not chave:
        sys.exit('defina CHAVE_APARELHO (ou sistema.chave no arquivo de configuração)')
    url = config['sistema']['url'].rstrip('/') + '/utilidades/api/leituras/'
    banco = abrir_fila(config.get('fila', 'fila.sqlite3'))
    intervalo_leitura = config.get('intervalo_leitura_s', 60)
    intervalo_envio = config.get('intervalo_envio_s', 60)
    ultimo_envio = 0.0
    while True:
        inicio = time.monotonic()
        for dispositivo in config['dispositivos']:
            guardar(banco, ler_dispositivo(dispositivo))
        if time.monotonic() - ultimo_envio >= intervalo_envio:
            enviar_fila(banco, url, chave)
            ultimo_envio = time.monotonic()
        time.sleep(max(1.0, intervalo_leitura - (time.monotonic() - inicio)))


if __name__ == '__main__':
    main()
