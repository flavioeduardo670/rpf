"""Planilha (.xlsx) do painel do rock: as mesmas contas da tela, uma aba por assunto."""
import io

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from core.models import LoteIngressoRock, PedidoIngressoRock

from .painel_rock import FAIXAS_ANTECEDENCIA, detalhe_evento

DINHEIRO = '"R$" #,##0.00;[Red]-"R$" #,##0.00'
INTEIRO = '#,##0'
PORCENTO = '0.0"%"'
DATA = 'DD/MM/YYYY'
DATA_HORA = 'DD/MM/YYYY HH:MM'

_CABECALHO = PatternFill('solid', fgColor='000000')
_TOTAL = PatternFill('solid', fgColor='F8EDD0')
_LINHA = Side(style='thin', color='E1E1E1')


def _tabela(aba, titulo, colunas, linhas, linha_inicial=1, totais=None):
    """Escreve título, cabeçalho e linhas. colunas = [(rótulo, formato, largura)]. Devolve a última linha usada."""
    aba.cell(row=linha_inicial, column=1, value=titulo).font = Font(bold=True, size=13)
    cab = linha_inicial + 1
    for c, (rotulo, _, largura) in enumerate(colunas, start=1):
        celula = aba.cell(row=cab, column=c, value=rotulo)
        celula.font = Font(bold=True, color='FFFFFF')
        celula.fill = _CABECALHO
        celula.alignment = Alignment(vertical='center', wrap_text=True)
        atual = aba.column_dimensions[get_column_letter(c)].width or 0
        aba.column_dimensions[get_column_letter(c)].width = max(atual, largura)
    aba.row_dimensions[cab].height = 30
    r = cab
    for linha in linhas:
        r += 1
        for c, valor in enumerate(linha, start=1):
            celula = aba.cell(row=r, column=c, value=valor)
            if colunas[c - 1][1]:
                celula.number_format = colunas[c - 1][1]
            celula.border = Border(bottom=_LINHA)
    if totais is not None:
        r += 1
        for c, valor in enumerate(totais, start=1):
            celula = aba.cell(row=r, column=c, value=valor)
            celula.font = Font(bold=True)
            celula.fill = _TOTAL
            if colunas[c - 1][1]:
                celula.number_format = colunas[c - 1][1]
    return r


def _pct(valor):
    return float(valor) if valor is not None else None


def _sem_fuso(momento):
    return timezone.localtime(momento).replace(tzinfo=None) if momento else None


def gerar_planilha(painel, filtros_texto, organizacao_nome):
    linhas, t, cli = painel['linhas'], painel['totais'], painel['clientes']
    eventos = [l['evento'] for l in linhas]
    livro = Workbook()

    # 1) Resumo
    aba = livro.active
    aba.title = 'Resumo'
    aba['A1'] = f'Resultados do rock: {organizacao_nome}'
    aba['A1'].font = Font(bold=True, size=15)
    aba['A2'] = f'Filtros: {filtros_texto}  ·  Gerada em {timezone.localtime():%d/%m/%Y %H:%M}'
    aba['A2'].font = Font(italic=True, color='545454')
    indicadores = [
        ('Eventos no período', t['eventos'], INTEIRO),
        ('Eventos que já aconteceram', t['eventos_realizados'], INTEIRO),
        ('Ingressos vendidos', t['vendidos'], INTEIRO),
        ('  pela loja online', t['vendidos_online'], INTEIRO),
        ('  lançados pela equipe', t['vendidos_equipe'], INTEIRO),
        ('Público médio por evento', t['publico_medio'], INTEIRO),
        ('Ocupação dos lotes', _pct(t['ocupacao']), PORCENTO),
        ('Vendas de ingressos (todas as operações)', t['receita_ingressos'], DINHEIRO),
        ('Faturamento (o que fica com a casa)', t['faturamento'], DINHEIRO),
        ('  ingressos dos nossos rocks', t['ingressos_proprios'], DINHEIRO),
        ('  aluguéis, comissões e outras receitas', t['outras_receitas'], DINHEIRO),
        ('Repasse a organizadores (festas de terceiros)', t['repasse'], DINHEIRO),
        ('Gastos (notas fiscais do rock)', t['gastos'], DINHEIRO),
        ('Resultado', t['resultado'], DINHEIRO),
        ('Margem', _pct(t['margem']), PORCENTO),
        ('Resultado médio por evento', t['resultado_medio'], DINHEIRO),
        ('Preço médio do ingresso', t['preco_medio'], DINHEIRO),
        ('Comparecimento (QR Code lido na portaria)', _pct(t['comparecimento']), PORCENTO),
        ('Pedidos na loja', t['pedidos_criados'], INTEIRO),
        ('Pedidos pagos', t['pedidos_pagos'], INTEIRO),
        ('Conversão (pedido que virou pagamento)', _pct(t['conversao']), PORCENTO),
        ('Pedidos estornados', t['pedidos_estornados'], INTEIRO),
        ('Valor estornado', t['valor_estornado'], DINHEIRO),
        ('Compradores únicos na loja', cli['unicos'], INTEIRO),
        ('Compradores que voltaram (2+ eventos)', cli['voltaram'], INTEIRO),
        ('Taxa de retorno', _pct(cli['taxa_retorno']), PORCENTO),
    ]
    _tabela(aba, 'Indicadores', [('Indicador', None, 44), ('Valor', None, 18)],
            [(rotulo, valor) for rotulo, valor, _ in indicadores], linha_inicial=4)
    for i, (_, _, formato) in enumerate(indicadores):
        aba.cell(row=6 + i, column=2).number_format = formato
    nota = 6 + len(indicadores) + 1
    aba.cell(row=nota, column=1, value='Como as contas são feitas').font = Font(bold=True)
    for i, texto in enumerate([
        'Ingressos vendidos e vendas: só ingressos pagos; estornados ficam de fora.',
        'Faturamento: nosso rock = ingressos + valor arrecadado; aluguel da casa = aluguel + comissão; só a plataforma = comissão; equipamento = aluguel.',
        'Gastos: notas fiscais de compras ligadas ao evento (mesmo "Total gasto" da tela de eventos).',
        'Resultado = faturamento - gastos.',
        'Comparecimento: só eventos que já aconteceram e ingressos com QR Code.',
    ], start=1):
        aba.cell(row=nota + i, column=1, value=texto).font = Font(color='545454')

    # 2) Por evento
    aba = livro.create_sheet('Por evento')
    colunas = [
        ('Evento', None, 30), ('Data', DATA, 12), ('Tipo', None, 16), ('Ingressos vendidos', INTEIRO, 11),
        ('Pela loja', INTEIRO, 10), ('Pela equipe', INTEIRO, 10), ('Capacidade dos lotes', INTEIRO, 11),
        ('Ocupação', PORCENTO, 10), ('Vendas de ingressos', DINHEIRO, 15), ('Faturamento', DINHEIRO, 14),
        ('Gastos', DINHEIRO, 14), ('Resultado', DINHEIRO, 15), ('Margem', PORCENTO, 10),
        ('Preço médio', DINHEIRO, 12), ('Presentes (QR)', INTEIRO, 11), ('Comparecimento', PORCENTO, 13),
        ('Pedidos', INTEIRO, 9), ('Pagos', INTEIRO, 9), ('Conversão', PORCENTO, 11),
        ('Estornos', INTEIRO, 9), ('Valor estornado', DINHEIRO, 14), ('Compradores', INTEIRO, 12),
    ]
    dados = [(
        l['nome'], l['data'], l['tipo'], l['vendidos'], l['vendidos_online'], l['vendidos_equipe'], l['capacidade'],
        _pct(l['ocupacao']), l['receita_ingressos'], l['faturamento'], l['gastos'], l['resultado'], _pct(l['margem']),
        l['preco_medio'], l['presentes'], _pct(l['comparecimento']), l['pedidos_criados'], l['pedidos_pagos'],
        _pct(l['conversao']), l['pedidos_estornados'], l['valor_estornado'], l['compradores'],
    ) for l in linhas]
    soma = (
        'Total', None, None, t['vendidos'], t['vendidos_online'], t['vendidos_equipe'], t['capacidade'], _pct(t['ocupacao']),
        t['receita_ingressos'], t['faturamento'], t['gastos'], t['resultado'], _pct(t['margem']), t['preco_medio'],
        t['presentes'], _pct(t['comparecimento']), t['pedidos_criados'], t['pedidos_pagos'], _pct(t['conversao']),
        t['pedidos_estornados'], t['valor_estornado'], cli['unicos'],
    )
    ultima = _tabela(aba, 'Resultado por evento', colunas, dados, totais=soma if linhas else None)
    aba.freeze_panes = 'B3'
    if linhas:
        grafico = BarChart()
        grafico.title = 'Faturamento x gastos por evento'
        grafico.y_axis.title = 'R$'
        grafico.height, grafico.width = 9, 22
        fim = 2 + len(linhas)
        grafico.add_data(Reference(aba, min_col=10, min_row=2, max_row=fim), titles_from_data=True)
        grafico.add_data(Reference(aba, min_col=11, min_row=2, max_row=fim), titles_from_data=True)
        grafico.set_categories(Reference(aba, min_col=1, min_row=3, max_row=fim))
        aba.add_chart(grafico, f'A{ultima + 3}')

    # 3) Lotes
    aba = livro.create_sheet('Lotes')
    lotes = LoteIngressoRock.objects.filter(rock_evento__in=eventos).select_related('rock_evento').order_by('rock_evento__data', 'id')
    _tabela(aba, 'Lotes de todos os eventos do período', [
        ('Evento', None, 30), ('Data', DATA, 12), ('Lote', None, 20), ('Preço', DINHEIRO, 12), ('Capacidade', INTEIRO, 11),
        ('Vendidos', INTEIRO, 10), ('Disponíveis', INTEIRO, 11), ('Ocupação', PORCENTO, 10), ('Receita do lote', DINHEIRO, 15),
    ], [(
        lote.rock_evento.nome, lote.rock_evento.data, lote.nome, lote.preco, lote.quantidade_total, lote.quantidade_vendida,
        lote.quantidade_disponivel, round(lote.quantidade_vendida * 100 / lote.quantidade_total, 1) if lote.quantidade_total else None,
        lote.preco * lote.quantidade_vendida,
    ) for lote in lotes])
    aba.freeze_panes = 'A3'

    # 4) Vendas por dia (todos os eventos) e antecedência
    aba = livro.create_sheet('Vendas por dia')
    linhas_dia = []
    antecedencia = []
    for evento in eventos:
        detalhe = detalhe_evento(evento)
        for d in detalhe['vendas_dia']:
            if d['vendidos']:
                linhas_dia.append((evento.nome, evento.data, d['dia'], (evento.data - d['dia']).days, d['online'], d['equipe'], d['vendidos'], d['acumulado']))
        antecedencia.append([evento.nome, evento.data] + [f['vendidos'] for f in detalhe['antecedencia']])
    ultima = _tabela(aba, 'Ingressos vendidos por dia', [
        ('Evento', None, 30), ('Data do evento', DATA, 13), ('Dia da venda', DATA, 13), ('Dias antes', INTEIRO, 10),
        ('Pela loja', INTEIRO, 10), ('Pela equipe', INTEIRO, 10), ('Vendidos no dia', INTEIRO, 11), ('Acumulado', INTEIRO, 11),
    ], linhas_dia)
    aba.freeze_panes = 'A3'
    inicio = ultima + 3
    _tabela(aba, 'Com quanta antecedência as pessoas compram (ingressos)',
            [('Evento', None, 30), ('Data do evento', DATA, 13)] + [(rotulo, INTEIRO, 12) for rotulo, _, _ in FAIXAS_ANTECEDENCIA],
            antecedencia, linha_inicial=inicio)

    foco = painel.get('foco')
    if foco and foco['vendas_dia']:
        aba = livro.create_sheet('Evento em foco')
        ultima = _tabela(aba, f"Vendas acumuladas: {foco['evento'].nome} ({foco['evento'].data:%d/%m/%Y})", [
            ('Dia', DATA, 13), ('Vendidos no dia', INTEIRO, 11), ('Acumulado', INTEIRO, 11),
        ], [(d['dia'], d['vendidos'], d['acumulado']) for d in foco['vendas_dia']])
        grafico = LineChart()
        grafico.title = 'Ingressos vendidos (acumulado)'
        grafico.height, grafico.width = 9, 20
        fim = 2 + len(foco['vendas_dia'])
        grafico.add_data(Reference(aba, min_col=3, min_row=2, max_row=fim), titles_from_data=True)
        grafico.set_categories(Reference(aba, min_col=1, min_row=3, max_row=fim))
        grafico.x_axis.number_format = 'DD/MM'
        aba.add_chart(grafico, 'E2')

    # 5) Pedidos da loja (sem CPF/email: a planilha circula; os contatos ficam na lista de clientes)
    aba = livro.create_sheet('Pedidos da loja')
    pedidos = PedidoIngressoRock.objects.filter(rock_evento__in=eventos).select_related('rock_evento', 'lote').order_by('rock_evento__data', 'criado_em')
    _tabela(aba, 'Pedidos feitos na loja', [
        ('Pedido', INTEIRO, 9), ('Evento', None, 30), ('Data do evento', DATA, 13), ('Lote', None, 18), ('Comprador', None, 28),
        ('Ingressos', INTEIRO, 10), ('Valor', DINHEIRO, 13), ('Situação', None, 20), ('Feito em', DATA_HORA, 17),
        ('Pago em', DATA_HORA, 17), ('Dias antes do evento', INTEIRO, 12), ('Estornado em', DATA_HORA, 17), ('Motivo do estorno', None, 30),
    ], [(
        p.pk, p.rock_evento.nome, p.rock_evento.data, p.lote.nome, p.nome_comprador, p.quantidade, p.valor_total,
        p.get_status_display(), _sem_fuso(p.criado_em), _sem_fuso(p.pago_em),
        (p.rock_evento.data - timezone.localdate(p.pago_em)).days if p.pago_em else None,
        _sem_fuso(p.estornado_em), p.estorno_motivo,
    ) for p in pedidos])
    aba.freeze_panes = 'C3'
    aba.auto_filter.ref = f'A2:M{max(2, aba.max_row)}'

    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()
