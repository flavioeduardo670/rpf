"""Gráfico de linha das leituras em SVG, com a faixa aceitável sombreada."""
from django.utils import timezone
from django.utils.html import escape
from django.utils.safestring import mark_safe

COR_LINHA = '#257de0'
COR_FAIXA = '#e3f4ec'
COR_FORA = '#c0261f'
COR_TEXTO = '#545454'
COR_GRADE = '#e1e1e1'


def _fmt(valor):
    texto = f'{valor:.2f}'.rstrip('0').rstrip('.')
    return texto.replace('.', ',')


def svg_serie(pontos, limite_min=None, limite_max=None, inicio=None, fim=None, largura=720, altura=240, compacto=False):
    """``pontos``: [(datetime, float, fora_da_faixa)] em ordem de tempo."""
    if not pontos:
        return ''
    esq, dir_, topo, base = (4, 4, 4, 4) if compacto else (46, 12, 12, 26)
    area_l, area_a = largura - esq - dir_, altura - topo - base
    inicio = inicio or pontos[0][0]
    fim = fim or pontos[-1][0]
    duracao = max((fim - inicio).total_seconds(), 1)
    valores = [v for _t, v, _f in pontos]
    referencias = [float(l) for l in (limite_min, limite_max) if l is not None]
    baixo, alto = min(valores + referencias), max(valores + referencias)
    folga = (alto - baixo) * 0.1 or abs(alto) * 0.1 or 1
    baixo, alto = baixo - folga, alto + folga

    def x(t):
        return esq + area_l * (t - inicio).total_seconds() / duracao

    def y(v):
        return topo + area_a * (1 - (v - baixo) / (alto - baixo))

    partes = [
        f'<svg class="ut-serie{" ut-serie--compacta" if compacto else ""}" viewBox="0 0 {largura} {altura}" '
        f'preserveAspectRatio="none" role="img" aria-label="Leituras no período" xmlns="http://www.w3.org/2000/svg" '
        f'font-family="inherit" font-size="11">'
    ]
    if referencias:
        y_max = y(float(limite_max)) if limite_max is not None else topo
        y_min = y(float(limite_min)) if limite_min is not None else topo + area_a
        partes.append(f'<rect x="{esq}" y="{y_max:.1f}" width="{area_l}" height="{max(0, y_min - y_max):.1f}" fill="{COR_FAIXA}"/>')
        for limite in (limite_min, limite_max):
            if limite is not None:
                partes.append(f'<line x1="{esq}" x2="{esq + area_l}" y1="{y(float(limite)):.1f}" y2="{y(float(limite)):.1f}" '
                              f'stroke="#0e7a4c" stroke-dasharray="4 3" stroke-width="1"/>')
    if not compacto:
        for frac in (0, .25, .5, .75, 1):
            valor = baixo + (alto - baixo) * frac
            partes.append(f'<text x="{esq - 6}" y="{y(valor) + 4:.1f}" text-anchor="end" fill="{COR_TEXTO}">{_fmt(valor)}</text>')
        for frac in (0, .25, .5, .75, 1):
            momento = timezone.localtime(inicio + (fim - inicio) * frac)
            rotulo = momento.strftime('%H:%M') if duracao <= 36 * 3600 else momento.strftime('%d/%m')
            ancora = 'start' if frac == 0 else 'end' if frac == 1 else 'middle'
            partes.append(f'<text x="{esq + area_l * frac:.1f}" y="{altura - 6}" text-anchor="{ancora}" fill="{COR_TEXTO}">{rotulo}</text>')
        partes.append(f'<line x1="{esq}" x2="{esq + area_l}" y1="{topo + area_a}" y2="{topo + area_a}" stroke="{COR_GRADE}"/>')
    caminho = ' '.join(f'{x(t):.1f},{y(v):.1f}' for t, v, _f in pontos)
    partes.append(f'<polyline points="{caminho}" fill="none" stroke="{COR_LINHA}" stroke-width="{1.5 if compacto else 1.8}" '
                  f'vector-effect="non-scaling-stroke" stroke-linejoin="round"/>')
    if not compacto:
        for t, v, fora in pontos:
            if fora:
                partes.append(f'<circle cx="{x(t):.1f}" cy="{y(v):.1f}" r="2.6" fill="{COR_FORA}">'
                              f'<title>{escape(timezone.localtime(t).strftime("%d/%m %H:%M"))}: {_fmt(v)}</title></circle>')
    else:
        t, v, fora = pontos[-1]
        partes.append(f'<circle cx="{x(t):.1f}" cy="{y(v):.1f}" r="3" fill="{COR_FORA if fora else COR_LINHA}"/>')
    partes.append('</svg>')
    return mark_safe(''.join(partes))


def reduzir(pontos, maximo=400):
    """Menos pontos para o desenho, guardando os fora da faixa de cada trecho."""
    if len(pontos) <= maximo:
        return pontos
    passo = len(pontos) / maximo
    saida = []
    for i in range(maximo):
        trecho = pontos[int(i * passo):int((i + 1) * passo)] or [pontos[-1]]
        foras = [p for p in trecho if p[2]]
        saida.append(foras[0] if foras else trecho[len(trecho) // 2])
    return saida
