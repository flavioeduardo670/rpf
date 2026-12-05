"""Planilha (.xlsx) do faturamento: resumo, operações e meses (as mesmas contas da tela)."""
import io

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Font

from core.models import RockEvento

from .planilha_painel_rock import DATA, DINHEIRO, INTEIRO, PORCENTO, _tabela


def gerar_planilha_faturamento(dados, filtros_texto, organizacao_nome):
    t, linhas = dados['totais'], dados['linhas']
    livro = Workbook()

    aba = livro.active
    aba.title = 'Resumo'
    aba['A1'] = f'Faturamento: {organizacao_nome}'
    aba['A1'].font = Font(bold=True, size=15)
    aba['A2'] = f'Filtros: {filtros_texto}  ·  Gerada em {timezone.localtime():%d/%m/%Y %H:%M}'
    aba['A2'].font = Font(italic=True, color='545454')
    ultima = _tabela(aba, 'Por tipo de operação', [
        ('Tipo', None, 40), ('Operações', INTEIRO, 11), ('Faturamento', DINHEIRO, 16), ('Fatia do total', PORCENTO, 12),
    ], [(p['rotulo'], p['operacoes'], p['faturamento'], float(p['fatia']) if p['fatia'] is not None else None) for p in dados['por_tipo']],
        linha_inicial=4, totais=('Total', t['operacoes'], t['faturamento'], 100.0 if t['faturamento'] else None))
    composicao = [
        ('Ingressos dos nossos rocks', t['ingressos_proprios']),
        ('Outras receitas dos nossos rocks (bar etc.)', t['outras']),
        ('Aluguéis (casa e equipamento)', t['aluguel']),
        ('Comissões de ingressos de terceiros', t['comissao']),
    ]
    ultima = _tabela(aba, 'Composição do faturamento', [('Origem', None, 40), ('Valor', DINHEIRO, 16)],
                     composicao, linha_inicial=ultima + 3, totais=('Faturamento', t['faturamento']))
    _tabela(aba, 'Ingressos de festas de terceiros', [('Item', None, 40), ('Valor', DINHEIRO, 16)], [
        ('Vendas de ingressos em festas de terceiros', t['vendas_terceiros']),
        ('Comissão da casa', t['comissao']),
        ('Repasse a organizadores', t['repasse']),
    ], linha_inicial=ultima + 3)

    aba = livro.create_sheet('Operações')
    colunas = [
        ('Data', DATA, 12), ('Operação', None, 30), ('Tipo', None, 26), ('Quem contratou', None, 24), ('Contato', None, 18),
        ('Regra', None, 22), ('Comissão (%)', '0.00', 11), ('Ingressos vendidos', INTEIRO, 11), ('Vendas de ingressos', DINHEIRO, 15),
        ('Comissão', DINHEIRO, 13), ('Aluguel', DINHEIRO, 13), ('Outras receitas', DINHEIRO, 14), ('Faturamento', DINHEIRO, 15),
        ('Repasse ao organizador', DINHEIRO, 15),
    ]
    _tabela(aba, 'Operações do período', colunas, [(
        l['data'], l['nome'], l['tipo'], l['evento'].organizador, l['evento'].organizador_contato, l['regra'],
        float(l['evento'].comissao_percentual) if l['tipo_codigo'] in RockEvento.TIPOS_DE_TERCEIROS else None,
        l['vendidos'] if l['evento'].vende_ingresso else None, l['receita_ingressos'] if l['evento'].vende_ingresso else None,
        l['comissao'], l['aluguel'], l['evento'].valor_arrecadado if l['tipo_codigo'] == 'nosso' else 0, l['faturamento'], l['repasse'],
    ) for l in linhas], totais=(
        'Total', None, None, None, None, None, None, t['vendidos'], t['vendas_ingressos'], t['comissao'], t['aluguel'], t['outras'],
        t['faturamento'], t['repasse'],
    ) if linhas else None)
    aba.freeze_panes = 'C3'
    aba.auto_filter.ref = f'A2:N{max(2, len(linhas) + 2)}'

    aba = livro.create_sheet('Por mês')
    tipos = RockEvento.TIPO_CHOICES
    meses = dados['por_mes']
    _tabela(aba, 'Faturamento por mês', [('Mês', None, 10), ('Operações', INTEIRO, 11)] + [(rotulo, DINHEIRO, 18) for _, rotulo in tipos] + [('Total', DINHEIRO, 16)], [
        [m['rotulo'], m['operacoes']] + [m['por_tipo'][codigo] for codigo, _ in tipos] + [m['total']] for m in meses
    ], totais=['Total', t['operacoes']] + [p['faturamento'] for p in dados['por_tipo']] + [t['faturamento']] if meses else None)
    if meses:
        grafico = BarChart()
        grafico.type = 'col'
        grafico.grouping = 'stacked'
        grafico.overlap = 100
        grafico.title = 'Faturamento por mês'
        grafico.height, grafico.width = 9, 22
        fim = 2 + len(meses)
        grafico.add_data(Reference(aba, min_col=3, max_col=2 + len(tipos), min_row=2, max_row=fim), titles_from_data=True)
        grafico.set_categories(Reference(aba, min_col=1, min_row=3, max_row=fim))
        aba.add_chart(grafico, f'A{fim + 4}')

    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()
