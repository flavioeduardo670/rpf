"""Faz de conta que é o gateway da fábrica: manda leituras pela API, como um aparelho real.

    python manage.py simular_sensores --url http://localhost:8003/utilidades/api/leituras/
    python manage.py simular_sensores --incidente cloro      # cloro cai até sair da faixa

A chave vem de ``--chave``, da variável SENSORES_CHAVE ou da linha
``demo-industria-chave=`` em .dev-credentials.txt (criada por criar_demo_industria).
Ctrl+C para parar.
"""
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from modulos.utilidades.simulacao import INCIDENTES, PERFIS, valor


class Command(BaseCommand):
    help = 'Envia leituras simuladas dos sensores para a API de utilidades.'

    def add_arguments(self, parser):
        parser.add_argument('--url', default='http://localhost:8003/utilidades/api/leituras/')
        parser.add_argument('--chave', default='')
        parser.add_argument('--intervalo', type=float, default=5, help='Segundos entre envios (padrão 5).')
        parser.add_argument('--incidente', choices=sorted(INCIDENTES), help='Leva uma medida para fora da faixa aos poucos.')
        parser.add_argument('--envios', type=int, default=0, help='Para depois de N envios (0 = sem fim).')

    def handle(self, *args, **opts):
        chave = opts['chave'] or os.environ.get('SENSORES_CHAVE') or self._chave_local()
        if not chave:
            raise CommandError('Sem chave: rode criar_demo_industria ou passe --chave.')
        enviados, intensidade = 0, 0.0
        self.stdout.write(f'Enviando para {opts["url"]} a cada {opts["intervalo"]:g} s. Ctrl+C para parar.')
        try:
            while not opts['envios'] or enviados < opts['envios']:
                agora = timezone.localtime()
                if opts['incidente']:
                    intensidade = min(1.0, intensidade + 0.25)
                alvo = INCIDENTES[opts['incidente']][0] if opts['incidente'] else None
                lote = [
                    {'sensor': codigo, 'valor': valor(codigo, agora, incidente=intensidade if codigo == alvo else 0), 'em': agora.isoformat()}
                    for codigo, *_ in PERFIS
                ]
                self._enviar(opts['url'], chave, lote)
                enviados += 1
                if not opts['envios'] or enviados < opts['envios']:
                    time.sleep(opts['intervalo'])
        except KeyboardInterrupt:
            self.stdout.write('\nParado.')

    def _enviar(self, url, chave, lote):
        pedido = urllib.request.Request(
            url, data=json.dumps(lote).encode(), method='POST',
            headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {chave}'},
        )
        try:
            with urllib.request.urlopen(pedido, timeout=10) as resposta:
                corpo = json.loads(resposta.read())
            resumo = ', '.join(f'{item["sensor"].split("-")[0]} {item["valor"]}' for item in lote[:3])
            self.stdout.write(f'{timezone.localtime():%H:%M:%S} {corpo.get("aceitas")} leituras ({resumo}…)')
        except urllib.error.HTTPError as erro:
            self.stderr.write(f'Erro {erro.code}: {erro.read().decode(errors="replace")[:200]}')
        except urllib.error.URLError as erro:
            self.stderr.write(f'Sem conexão: {erro.reason}')

    def _chave_local(self):
        arquivo = Path(settings.BASE_DIR) / '.dev-credentials.txt'
        if arquivo.exists():
            for linha in arquivo.read_text(encoding='utf-8').splitlines():
                if linha.startswith('demo-industria-chave='):
                    return linha.split('=', 1)[1].strip()
        return ''
