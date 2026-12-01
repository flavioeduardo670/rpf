"""Planilha (Excel) e agenda (.ics) de um rock.

- ``planilha_do_rock(evento)``: abas Resumo, Lista, Lotes e Gastos. Com
  ``modelo=True`` sai só a estrutura (cabeçalhos), para preencher à mão.
- ``agenda_do_rock(evento)``: arquivo .ics que abre no Google Agenda, iPhone e Outlook.
"""
import io
from datetime import datetime, timedelta
from datetime import timezone as fuso
from decimal import Decimal

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from core.models import IngressoRock, LoteIngressoRock, NotaFiscal, Organizacao

CABECALHOS = {
    'Lista': ['Nome', 'Telefone', 'Qtd', 'Lote', 'Valor unit. (R$)', 'Total (R$)', 'Pagamento', 'Entrou'],
    'Lotes': ['Lote', 'Quantidade', 'Vendidos', 'Disponíveis', 'Preço (R$)', 'Receita vendida (R$)'],
    'Gastos': ['Item', 'Quantidade', 'Valor unit. (R$)', 'Total (R$)', 'Origem'],
}
_NEGRITO = Font(bold=True)
_FUNDO_CABECALHO = PatternFill('solid', fgColor='DEAB2C')


def _aba(livro, titulo, linhas, primeira=False):
    aba = livro.active if primeira else livro.create_sheet()
    aba.title = titulo
    aba.append(CABECALHOS[titulo])
    for celula in aba[1]:
        celula.font = _NEGRITO
        celula.fill = _FUNDO_CABECALHO
    for linha in linhas:
        aba.append(linha)
    aba.freeze_panes = 'A2'
    for indice, cabecalho in enumerate(CABECALHOS[titulo], start=1):
        maior = max([len(str(cabecalho))] + [len(str(l[indice - 1] or '')) for l in linhas]) if linhas else len(cabecalho)
        aba.column_dimensions[get_column_letter(indice)].width = min(max(maior + 2, 10), 48)
    return aba


def _dinheiro(valor):
    return float(Decimal(valor or 0).quantize(Decimal('0.01')))


def planilha_do_rock(evento, modelo=False) -> bytes:
    livro = Workbook()
    resumo = livro.active
    resumo.title = 'Resumo'
    ingressos = [] if modelo else list(IngressoRock.objects.filter(rock_evento=evento).order_by('nome'))
    lotes = [] if modelo else list(LoteIngressoRock.objects.filter(rock_evento=evento).order_by('id'))
    itens = [] if modelo else list(evento.itens.select_related('produto').all())
    notas = [] if modelo else list(NotaFiscal.objects.filter(rock_evento=evento, setor='compras', categoria_compra='rock'))

    linhas_lista = [
        [i.nome, i.telefone or '', i.quantidade_ingressos, (i.observacao or '').replace('Lote: ', ''),
         _dinheiro(i.valor_unitario), _dinheiro(i.valor_total), i.get_status_pagamento_display(),
         timezone.localtime(i.presente_em).strftime('%d/%m %H:%M') if i.presente_em else '']
        for i in ingressos
    ]
    linhas_lotes = [
        [l.nome, l.quantidade_total, l.quantidade_vendida, l.quantidade_disponivel, _dinheiro(l.preco),
         _dinheiro(l.preco * l.quantidade_vendida)]
        for l in lotes
    ]
    linhas_gastos = [
        [item.produto.nome if item.produto else (item.observacao or 'Item'), item.quantidade,
         _dinheiro(item.valor_unitario), _dinheiro((item.valor_unitario or 0) * (item.quantidade or 0)), 'Item do rock']
        for item in itens
    ] + [
        [nota.descricao, nota.quantidade or 1, _dinheiro(nota.valor),
         _dinheiro(nota.valor * (nota.quantidade if nota.quantidade and nota.quantidade > 0 else 1)), 'Compra (nota)']
        for nota in notas
    ]

    pagos = [i for i in ingressos if i.status_pagamento == 'pago']
    resumo_linhas = [
        ('Rock', '' if modelo else evento.nome),
        ('Data', '' if modelo else evento.data.strftime('%d/%m/%Y')),
        ('Horário', '' if modelo or not evento.horario_inicio else evento.horario_inicio.strftime('%H:%M')),
        ('Tipo', '' if modelo else evento.get_tipo_display()),
        ('Ingressos pagos', '' if modelo else sum(i.quantidade_ingressos for i in pagos)),
        ('Entraram na portaria', '' if modelo else sum(i.quantidade_ingressos for i in pagos if i.presente_em)),
        ('Arrecadado com ingressos (R$)', '' if modelo else _dinheiro(sum((i.valor_total for i in pagos), Decimal('0')))),
        ('Gastos (R$)', '' if modelo else _dinheiro(sum(Decimal(str(l[3])) for l in linhas_gastos))),
    ]
    for rotulo, valor in resumo_linhas:
        resumo.append([rotulo, valor])
        resumo.cell(row=resumo.max_row, column=1).font = _NEGRITO
    resumo.column_dimensions['A'].width = 30
    resumo.column_dimensions['B'].width = 40
    for linha in resumo.iter_rows():
        linha[1].alignment = Alignment(horizontal='left')

    _aba(livro, 'Lista', linhas_lista)
    _aba(livro, 'Lotes', linhas_lotes)
    _aba(livro, 'Gastos', linhas_gastos)

    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def _escapar_ics(texto: str) -> str:
    return (texto or '').replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def agenda_do_rock(evento) -> str:
    """Um VEVENT do rock. Sem horário vira evento de dia inteiro."""
    org = Organizacao.atual()
    agora = timezone.now().strftime('%Y%m%dT%H%M%SZ')
    if evento.horario_inicio:
        inicio = timezone.make_aware(datetime.combine(evento.data, evento.horario_inicio))
        if evento.horario_fim:
            fim = timezone.make_aware(datetime.combine(evento.data, evento.horario_fim))
            if fim <= inicio:  # termina depois da meia-noite
                fim += timedelta(days=1)
        else:
            fim = inicio + timedelta(hours=6)
        datas = [
            f'DTSTART:{inicio.astimezone(fuso.utc):%Y%m%dT%H%M%SZ}',
            f'DTEND:{fim.astimezone(fuso.utc):%Y%m%dT%H%M%SZ}',
        ]
    else:
        datas = [
            f'DTSTART;VALUE=DATE:{evento.data:%Y%m%d}',
            f'DTEND;VALUE=DATE:{evento.data + timedelta(days=1):%Y%m%d}',
        ]
    linhas = [
        'BEGIN:VCALENDAR', 'VERSION:2.0', f'PRODID:-//{_escapar_ics(org.nome)}//Rocks//PT-BR', 'CALSCALE:GREGORIAN',
        'BEGIN:VEVENT',
        f'UID:rock-{evento.pk}-org-{org.pk or 0}@rpf',
        f'DTSTAMP:{agora}',
        *datas,
        f'SUMMARY:{_escapar_ics(evento.nome)}',
        f'LOCATION:{_escapar_ics(org.nome)}',
        f'DESCRIPTION:{_escapar_ics(evento.observacoes or "")}',
        'END:VEVENT', 'END:VCALENDAR',
    ]
    return '\r\n'.join(linhas) + '\r\n'

