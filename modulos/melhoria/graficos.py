"""Gráficos da melhoria contínua desenhados no servidor, em SVG puro.

Funcionam sem JavaScript, saem iguais na tela e na impressão do A3 e
podem ser testados como texto.
"""
from django.utils.html import escape
from django.utils.safestring import mark_safe

COR_BARRA = '#257de0'
COR_LINHA = '#f47230'
COR_TEXTO = '#545454'
COR_GRADE = '#e1e1e1'
COR_RAIZ = '#c0261f'


def tabela_pareto(itens):
    """[(categoria, ocorrências, %, % acumulado, é dos poucos vitais)] em ordem decrescente."""
    itens = sorted(itens, key=lambda item: (-item[1], item[0]))
    total = sum(qtd for _cat, qtd in itens)
    linhas, acumulado = [], 0
    for categoria, qtd in itens:
        anterior = acumulado
        acumulado += qtd
        pct = qtd / total * 100 if total else 0
        pct_acum = acumulado / total * 100 if total else 0
        # "Poucos vitais": as categorias que juntas chegam a 80% (a que cruza a linha entra).
        vital = total > 0 and anterior / total * 100 < 80
        linhas.append((categoria, qtd, pct, pct_acum, vital))
    return linhas


def _cortar(texto, limite):
    return texto if len(texto) <= limite else texto[: limite - 1] + '…'


def _quebrar(texto, limite, max_linhas):
    """Quebra o texto em linhas de até ``limite`` letras (a última leva reticências se sobrar)."""
    linhas, atual = [], ''
    for palavra in texto.split():
        if atual and len(atual) + 1 + len(palavra) > limite:
            linhas.append(atual)
            atual = palavra
        else:
            atual = f'{atual} {palavra}'.strip()
    linhas.append(atual)
    if len(linhas) > max_linhas:
        linhas = linhas[:max_linhas]
        linhas[-1] = _cortar(linhas[-1] + ' …', limite)
    return [_cortar(linha, limite) for linha in linhas]


def svg_pareto(itens, largura=680, altura=320):
    linhas = tabela_pareto(itens)
    if not linhas:
        return ''
    esq, dir_, topo, base = 44, 44, 16, 70
    area_l, area_a = largura - esq - dir_, altura - topo - base
    maximo = max(qtd for _c, qtd, *_ in linhas) or 1
    passo = area_l / len(linhas)
    barra = min(56, passo * 0.64)
    partes = [
        f'<svg class="mc-pareto" viewBox="0 0 {largura} {altura}" role="img" '
        f'aria-label="Gráfico de Pareto" xmlns="http://www.w3.org/2000/svg" font-family="inherit" font-size="11">'
    ]
    for frac in (0, .25, .5, .75, 1):
        y = topo + area_a * (1 - frac)
        partes.append(f'<line x1="{esq}" x2="{largura - dir_}" y1="{y:.1f}" y2="{y:.1f}" stroke="{COR_GRADE}"/>')
        partes.append(f'<text x="{esq - 6}" y="{y + 4:.1f}" text-anchor="end" fill="{COR_TEXTO}">{round(maximo * frac)}</text>')
        partes.append(f'<text x="{largura - dir_ + 6}" y="{y + 4:.1f}" fill="{COR_TEXTO}">{round(frac * 100)}%</text>')
    y80 = topo + area_a * .2
    partes.append(f'<line x1="{esq}" x2="{largura - dir_}" y1="{y80:.1f}" y2="{y80:.1f}" stroke="{COR_LINHA}" stroke-dasharray="4 4"/>')
    pontos = []
    for i, (categoria, qtd, pct, pct_acum, vital) in enumerate(linhas):
        cx = esq + passo * i + passo / 2
        h = area_a * qtd / maximo
        cor = COR_BARRA if vital else '#9cc3ee'
        partes.append(
            f'<rect x="{cx - barra / 2:.1f}" y="{topo + area_a - h:.1f}" width="{barra:.1f}" height="{h:.1f}" rx="3" fill="{cor}">'
            f'<title>{escape(categoria)}: {qtd} ({pct:.0f}%)</title></rect>'
        )
        for n, linha_rotulo in enumerate(_quebrar(categoria, max(6, int(passo / 6.4)), 3)):
            partes.append(
                f'<text x="{cx:.1f}" y="{topo + area_a + 16 + n * 13}" text-anchor="middle" fill="{COR_TEXTO}">'
                f'{escape(linha_rotulo)}</text>'
            )
        pontos.append((cx, topo + area_a * (1 - pct_acum / 100)))
    caminho = ' '.join(f'{x:.1f},{y:.1f}' for x, y in pontos)
    partes.append(f'<polyline points="{caminho}" fill="none" stroke="{COR_LINHA}" stroke-width="2"/>')
    for (x, y), linha in zip(pontos, linhas):
        partes.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{COR_LINHA}"><title>{linha[3]:.0f}% acumulado</title></circle>')
    partes.append('</svg>')
    return mark_safe(''.join(partes))


def svg_ishikawa(problema, causas, largura=900, altura=420):
    """Espinha de peixe: 6M (3 em cima, 3 embaixo) e o problema na cabeça.

    ``causas``: [(categoria, rótulo da categoria, [(descrição, é raiz)])].
    """
    cabeca_l = 170
    meio = altura / 2
    fim_espinha = largura - cabeca_l - 10
    partes = [
        f'<svg class="mc-ishikawa" viewBox="0 0 {largura} {altura}" role="img" '
        f'aria-label="Diagrama de Ishikawa" xmlns="http://www.w3.org/2000/svg" font-family="inherit" font-size="11">',
        f'<line x1="20" y1="{meio}" x2="{fim_espinha}" y2="{meio}" stroke="#000" stroke-width="3"/>',
        f'<polygon points="{fim_espinha},{meio - 8} {fim_espinha + 12},{meio} {fim_espinha},{meio + 8}" fill="#000"/>',
        f'<rect x="{fim_espinha + 14}" y="{meio - 50}" width="{cabeca_l - 4}" height="100" rx="6" fill="#fff" stroke="#000" stroke-width="2"/>',
    ]
    # Problema na cabeça, quebrado em até 5 linhas.
    palavras, linhas_cabeca, atual = (problema or 'Problema').split(), [], ''
    for palavra in palavras:
        if len(atual) + len(palavra) + 1 > 20 and atual:
            linhas_cabeca.append(atual)
            atual = palavra
        else:
            atual = f'{atual} {palavra}'.strip()
    linhas_cabeca.append(atual)
    linhas_cabeca = linhas_cabeca[:5]
    y0 = meio - (len(linhas_cabeca) - 1) * 7
    for i, linha in enumerate(linhas_cabeca):
        partes.append(
            f'<text x="{fim_espinha + 14 + (cabeca_l - 4) / 2}" y="{y0 + i * 14 + 4}" text-anchor="middle" '
            f'font-weight="700" font-size="12">{escape(linha)}</text>'
        )
    largura_espinha = (fim_espinha - 40) / 3
    for indice, (_chave, rotulo, lista) in enumerate(causas[:6]):
        coluna, em_cima = indice % 3, indice < 3
        x_base = 40 + largura_espinha * coluna + largura_espinha * .85
        x_ponta = x_base - 70
        y_ponta = 34 if em_cima else altura - 34
        partes.append(f'<line x1="{x_ponta}" y1="{y_ponta}" x2="{x_base}" y2="{meio}" stroke="#000" stroke-width="2"/>')
        y_rotulo = y_ponta - 10 if em_cima else y_ponta + 20
        partes.append(
            f'<text x="{x_ponta}" y="{y_rotulo}" text-anchor="middle" font-weight="800" font-size="12">{escape(rotulo)}</text>'
        )
        for n, (descricao, raiz) in enumerate(lista[:5]):
            t = (n + 1) / 6
            x = x_ponta + (x_base - x_ponta) * t
            y = y_ponta + (meio - y_ponta) * t
            cor = COR_RAIZ if raiz else COR_TEXTO
            peso = '700' if raiz else '400'
            marca = '● ' if raiz else ''
            partes.append(f'<line x1="{x - 120:.1f}" y1="{y:.1f}" x2="{x:.1f}" y2="{y:.1f}" stroke="{COR_GRADE}"/>')
            partes.append(
                f'<text x="{x - 4:.1f}" y="{y - 3:.1f}" text-anchor="end" fill="{cor}" font-weight="{peso}">'
                f'{marca}{escape(_cortar(descricao, 26))}<title>{escape(descricao)}</title></text>'
            )
        if len(lista) > 5:
            partes.append(f'<text x="{x_base - 10}" y="{meio + (-8 if em_cima else 16)}" text-anchor="end" fill="{COR_TEXTO}">+{len(lista) - 5}</text>')
    partes.append('</svg>')
    return mark_safe(''.join(partes))
