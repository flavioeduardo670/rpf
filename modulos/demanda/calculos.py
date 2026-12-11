"""Indicadores do S&OP e previsão estatística, em funções puras (sem banco).

Definições (as mesmas das apresentações de S&OP):
- MAPE do item no mês = |realizado − plano| ÷ realizado
- WMAPE de um grupo = Σ|realizado − plano| ÷ Σ realizado (pesa pelo volume)
- Aderência = realizado ÷ plano
- Curva ABC = itens que somam 80% do volume (A), os próximos até 95% (B), o resto (C)
"""
from datetime import date

META_WMAPE = 25.0  # %


def soma_meses(mes, n):
    total = mes.year * 12 + mes.month - 1 + n
    return date(total // 12, total % 12 + 1, 1)


def wmape(pares):
    """``pares``: [(realizado, plano)]. Em %, ou None sem realizado."""
    pares = [(float(r), float(p)) for r, p in pares if r is not None and p is not None]
    vendido = sum(r for r, _p in pares)
    if not vendido:
        return None
    return sum(abs(r - p) for r, p in pares) / vendido * 100


def aderencia(realizado, plano):
    if realizado is None or not plano:
        return None
    return float(realizado) / float(plano) * 100


def faixa_aderencia(valor):
    """Cor da célula: 'boa' (90–110%), 'atencao' (80–90 ou 110–120%) ou 'ruim'."""
    if valor is None:
        return ''
    if 90 <= valor <= 110:
        return 'boa'
    if 80 <= valor <= 120:
        return 'atencao'
    return 'ruim'


def curva_abc(volumes):
    """``volumes``: {chave: volume}. Devolve {chave: 'A'|'B'|'C'}."""
    total = sum(float(v) for v in volumes.values())
    curva, acumulado = {}, 0.0
    for chave, volume in sorted(volumes.items(), key=lambda item: -float(item[1])):
        antes = acumulado / total * 100 if total else 100
        acumulado += float(volume)
        curva[chave] = 'A' if antes < 80 else 'B' if antes < 95 else 'C'
    return curva


# --- previsão -------------------------------------------------------------------

def _media_movel(serie, n=3):
    janela = serie[-n:]
    return sum(janela) / len(janela) if janela else None


def _suavizacao(serie, alfa=0.3):
    if not serie:
        return None
    nivel = serie[0]
    for valor in serie[1:]:
        nivel = alfa * valor + (1 - alfa) * nivel
    return nivel


def _holt(serie, alfa=0.4, beta=0.2):
    if len(serie) < 3:
        return None
    nivel, tendencia = serie[0], serie[1] - serie[0]
    for valor in serie[1:]:
        anterior = nivel
        nivel = alfa * valor + (1 - alfa) * (nivel + tendencia)
        tendencia = beta * (nivel - anterior) + (1 - beta) * tendencia
    return max(0.0, nivel + tendencia)


def _sazonal(serie):
    """Mesmo mês do ano passado, corrigido pelo crescimento dos últimos 3 meses."""
    if len(serie) < 15:
        return None
    base = serie[-12]
    recente, ano_antes = sum(serie[-3:]), sum(serie[-15:-12])
    fator = recente / ano_antes if ano_antes else 1
    return base * max(0.5, min(fator, 2.0))


METODOS = {
    'media_movel': ('Média dos últimos 3 meses', _media_movel),
    'suavizacao': ('Suavização exponencial', _suavizacao),
    'holt': ('Tendência (Holt)', _holt),
    'sazonal': ('Sazonal (ano anterior ajustado)', _sazonal),
}


def prever(serie, meses_de_teste=3):
    """Escolhe o método que mais acertou nos últimos meses e prevê o próximo.

    ``serie``: vendas mensais em ordem, sem buracos. Devolve um dict com
    previsão, método, nome e WMAPE do teste (backtest), ou None se a série é
    curta demais.
    """
    serie = [float(v) for v in serie]
    if len(serie) < 4:
        return None
    melhor = None
    for chave, (nome, funcao) in METODOS.items():
        pares = []
        for k in range(meses_de_teste, 0, -1):
            treino = serie[:-k]
            estimativa = funcao(treino) if len(treino) >= 3 else None
            if estimativa is not None:
                pares.append((serie[-k], estimativa))
        if len(pares) < meses_de_teste:
            continue
        erro = wmape(pares)
        if erro is not None and (melhor is None or erro < melhor['erro_teste']):
            melhor = {'metodo': chave, 'nome': nome, 'erro_teste': erro, 'previsao': funcao(serie)}
    return melhor
