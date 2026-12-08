"""Importação da planilha de S&OP (CSV ou Excel) em formato de linhas.

Uma linha por produto, mês e tipo de número:

    marca;categoria;ml;mes;tipo;quantidade
    Vale Verde;Néctar;1000;2026-10;real;15230
    Vale Verde;Néctar;1000;2026-10;sop;14800
    Vale Verde;Néctar;1000;2026-10;rev1;15100

``tipo``: real (faturado), sop (plano original) ou rev1, rev2… (revisões).
``mes``: 2026-10, 10/2026 ou uma data. Linhas repetidas substituem as anteriores.
"""
import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction

from .models import ItemPlano, Produto, Venda

COLUNAS = ['marca', 'categoria', 'ml', 'mes', 'tipo', 'quantidade']
APELIDOS = {
    'marca': 'marca', 'categoria': 'categoria', 'cat': 'categoria',
    'ml': 'ml', 'volume': 'ml', 'volume_ml': 'ml',
    'mes': 'mes', 'mês': 'mes', 'competencia': 'mes', 'competência': 'mes',
    'tipo': 'tipo', 'versao': 'tipo', 'versão': 'tipo',
    'quantidade': 'quantidade', 'qtd': 'quantidade', 'volume_vendido': 'quantidade',
}
MESES_PT = {'jan': 1, 'fev': 2, 'mar': 3, 'abr': 4, 'mai': 5, 'jun': 6, 'jul': 7, 'ago': 8, 'set': 9, 'out': 10, 'nov': 11, 'dez': 12}


class ErroDeImportacao(ValueError):
    pass


def modelo_csv():
    linhas = [
        COLUNAS,
        ['Vale Verde', 'Néctar', '1000', '2026-10', 'real', '15230'],
        ['Vale Verde', 'Néctar', '1000', '2026-10', 'sop', '14800'],
        ['Vale Verde', 'Néctar', '1000', '2026-10', 'rev1', '15100'],
    ]
    saida = io.StringIO()
    csv.writer(saida, delimiter=';').writerows(linhas)
    return '﻿' + saida.getvalue()  # BOM: o Excel abre com acentos certos


def _linhas(arquivo):
    nome = (getattr(arquivo, 'name', '') or '').lower()
    conteudo = arquivo.read()
    if nome.endswith(('.xlsx', '.xlsm')):
        from openpyxl import load_workbook

        planilha = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True).active
        return [list(linha) for linha in planilha.iter_rows(values_only=True)]
    texto = conteudo.decode('utf-8-sig', errors='replace') if isinstance(conteudo, bytes) else conteudo
    dialeto = ';' if texto.split('\n', 1)[0].count(';') >= texto.split('\n', 1)[0].count(',') else ','
    return list(csv.reader(io.StringIO(texto), delimiter=dialeto))


def _mes(valor):
    if isinstance(valor, (datetime, date)):
        return date(valor.year, valor.month, 1)
    texto = str(valor or '').strip().lower()
    if m := re.fullmatch(r'(\d{4})[-/](\d{1,2})(?:[-/]\d{1,2})?', texto):
        ano, mes = int(m[1]), int(m[2])
    elif m := re.fullmatch(r'(?:\d{1,2}/)?(\d{1,2})/(\d{4})', texto):
        ano, mes = int(m[2]), int(m[1])
    elif m := re.fullmatch(r'([a-zç]{3})[a-zç]*[/\- ]?(\d{2,4})', texto):
        if m[1] not in MESES_PT:
            raise ErroDeImportacao(f'mês inválido: {valor!r}')
        ano, mes = int(m[2]) + (2000 if len(m[2]) == 2 else 0), MESES_PT[m[1]]
    else:
        raise ErroDeImportacao(f'mês inválido: {valor!r}')
    if not 1 <= mes <= 12:
        raise ErroDeImportacao(f'mês inválido: {valor!r}')
    return date(ano, mes, 1)


def _versao(valor):
    texto = str(valor or '').strip().lower().replace(' ', '').replace('&', '')
    if texto in ('real', 'realizado', 'faturado', 'venda', 'vendas'):
        return None
    if texto in ('sop', 'plano', 's&op', 'original'):
        return 0
    if m := re.fullmatch(r'rev(?:isao|isão)?(\d{1,2})', texto):
        return int(m[1])
    raise ErroDeImportacao(f'tipo inválido: {valor!r} (use real, sop, rev1, rev2…)')


def _numero(valor):
    if isinstance(valor, (int, float, Decimal)):
        return Decimal(str(valor))
    texto = str(valor or '').strip().replace(' ', '')
    if ',' in texto:  # 15.230,5 → 15230.5
        texto = texto.replace('.', '').replace(',', '.')
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        raise ErroDeImportacao(f'quantidade inválida: {valor!r}')
    if numero < 0 or not numero.is_finite():
        raise ErroDeImportacao(f'quantidade inválida: {valor!r}')
    return numero


@transaction.atomic
def importar(arquivo):
    """Grava a planilha. Devolve {'vendas', 'planos', 'produtos_novos', 'erros': [(linha, msg)]}."""
    # Guarda o número da linha no arquivo, para a mensagem de erro bater com a planilha.
    linhas = [(n, l) for n, l in enumerate(_linhas(arquivo), start=1) if any(c not in (None, '') for c in l)]
    if not linhas:
        raise ErroDeImportacao('a planilha está vazia')
    cabecalho = [APELIDOS.get(str(c or '').strip().lower()) for c in linhas[0][1]]
    faltando = [c for c in COLUNAS if c not in cabecalho]
    if faltando:
        raise ErroDeImportacao(f'faltam as colunas: {", ".join(faltando)}')
    posicao = {coluna: cabecalho.index(coluna) for coluna in COLUNAS}
    produtos = {(p.marca.lower(), p.categoria.lower(), p.volume_ml): p for p in Produto.objects.all()}
    resultado = {'vendas': 0, 'planos': 0, 'produtos_novos': 0, 'erros': []}
    for numero, linha in linhas[1:]:
        try:
            valor = {coluna: (linha[i] if i < len(linha) else None) for coluna, i in posicao.items()}
            marca, categoria = str(valor['marca'] or '').strip(), str(valor['categoria'] or '').strip()
            if not marca or not categoria:
                raise ErroDeImportacao('marca e categoria são obrigatórias')
            try:
                ml = int(Decimal(str(valor['ml']).lower().replace('ml', '').strip()))
            except (InvalidOperation, ValueError):
                raise ErroDeImportacao(f'volume inválido: {valor["ml"]!r}')
            mes, versao, quantidade = _mes(valor['mes']), _versao(valor['tipo']), _numero(valor['quantidade'])
        except ErroDeImportacao as erro:
            resultado['erros'].append((numero, str(erro)))
            continue
        chave = (marca.lower(), categoria.lower(), ml)
        produto = produtos.get(chave)
        if produto is None:
            produto = produtos[chave] = Produto.objects.create(marca=marca, categoria=categoria, volume_ml=ml)
            resultado['produtos_novos'] += 1
        if versao is None:
            Venda.objects.update_or_create(produto=produto, mes=mes, defaults={'quantidade': quantidade})
            resultado['vendas'] += 1
        else:
            ItemPlano.objects.update_or_create(produto=produto, mes=mes, versao=versao, defaults={'quantidade': quantidade})
            resultado['planos'] += 1
    return resultado
