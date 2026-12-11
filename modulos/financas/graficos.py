"""Gráfico do fluxo de caixa em SVG (sem JavaScript)."""
from django.utils.html import format_html, mark_safe


def _brl_curto(valor):
    valor = float(valor)
    if abs(valor) >= 1_000_000:
        return f'{valor / 1_000_000:.1f} mi'.replace('.', ',')
    if abs(valor) >= 1000:
        return f'{valor / 1000:.0f} mil'
    return f'{valor:.0f}'


def svg_fluxo(linhas, largura=760, altura=240):
    """Barras de entradas (verde-água) e saídas (laranja) por semana + linha do saldo projetado."""
    if not linhas:
        return ''
    esq, dir_, topo, base = 56, 12, 14, 34
    w, h = largura - esq - dir_, altura - topo - base
    valores = [float(l['saldo']) for l in linhas] + [float(l['entradas']) for l in linhas] + [-float(l['saidas']) for l in linhas] + [0]
    vmax, vmin = max(valores), min(valores)
    if vmax == vmin:
        vmax += 1
    def y(v):
        return topo + (vmax - float(v)) / (vmax - vmin) * h
    passo = w / len(linhas)
    partes = [f'<line x1="{esq}" x2="{esq + w}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="#cbbfb4" stroke-width="1"/>']
    for marca in (vmax, (vmax + vmin) / 2, vmin):
        partes.append(f'<text x="{esq - 6}" y="{y(marca) + 4:.1f}" text-anchor="end" font-size="11" fill="#6b625b">{_brl_curto(marca)}</text>')
    pontos = []
    for i, l in enumerate(linhas):
        x = esq + i * passo
        barra = passo * .32
        e, s = float(l['entradas']), float(l['saidas'])
        if e:
            partes.append(f'<rect x="{x + passo * .14:.1f}" y="{y(e):.1f}" width="{barra:.1f}" height="{y(0) - y(e):.1f}" rx="3" fill="#0f8f7e" opacity=".85"><title>Entradas: R$ {e:,.0f}</title></rect>')
        if s:
            partes.append(f'<rect x="{x + passo * .5:.1f}" y="{y(0):.1f}" width="{barra:.1f}" height="{y(-s) - y(0):.1f}" rx="3" fill="#e8702a" opacity=".85"><title>Saídas: R$ {s:,.0f}</title></rect>')
        pontos.append(f'{x + passo / 2:.1f},{y(l["saldo"]):.1f}')
        if i % 2 == 0:
            partes.append(f'<text x="{x + passo / 2:.1f}" y="{altura - 12}" text-anchor="middle" font-size="11" fill="#6b625b">{l["de"]:%d/%m}</text>')
    partes.append(f'<polyline points="{" ".join(pontos)}" fill="none" stroke="#2f2a26" stroke-width="2.2" stroke-linejoin="round"/>')
    for p in pontos:
        cx, cy = p.split(',')
        partes.append(f'<circle cx="{cx}" cy="{cy}" r="3" fill="#2f2a26"/>')
    return format_html(
        '<svg class="fn-grafico" viewBox="0 0 {} {}" role="img" aria-label="Fluxo de caixa projetado por semana">{}</svg>',
        largura, altura, mark_safe(''.join(partes)),
    )
