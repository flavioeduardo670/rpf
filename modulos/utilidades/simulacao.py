"""Sensores de uma fábrica de sucos simulados, para demonstração e testes.

Os valores seguem o ritmo da fábrica (produção das 6h às 22h, cloro caindo de
madrugada quando o consumo de água baixa) com um pouco de ruído. Um
"incidente" força a medida para fora da faixa.
"""
import math
import random
from datetime import timedelta

# código, nome, sistema, grandeza, local, mínimo, máximo, base, ruído, minutos sem sinal
PERFIS = [
    ('cloro-reservatorio', 'Cloro livre', 'agua', 'cloro_livre', 'Saída do reservatório', 0.5, 2.0, 1.1, 0.06, 15),
    ('ph-reservatorio', 'pH da água de processo', 'agua', 'ph', 'Saída do reservatório', 6.5, 8.0, 7.2, 0.05, 15),
    ('turbidez-reservatorio', 'Turbidez', 'agua', 'turbidez', 'Saída do reservatório', None, 1.0, 0.35, 0.05, 15),
    ('condutividade-osmose', 'Condutividade da osmose', 'agua', 'condutividade', 'Saída da osmose reversa', None, 50, 22, 1.5, 15),
    ('vazao-cip', 'Vazão de água do CIP', 'agua', 'vazao', 'Central CIP', None, 25, 14, 1.2, 15),
    ('pressao-ar-rede', 'Ar comprimido', 'ar', 'pressao_ar', 'Rede principal', 6.0, 7.5, 6.8, 0.06, 15),
    ('pressao-vapor-caldeira', 'Vapor da caldeira', 'vapor', 'pressao_vapor', 'Saída da caldeira', 7.0, 10.0, 8.5, 0.12, 15),
    ('potencia-quadro-geral', 'Potência elétrica', 'energia', 'energia', 'Quadro geral', None, 900, 620, 18, 15),
]

INCIDENTES = {
    # nome: (código do sensor, valor que puxa a medida)
    'cloro': ('cloro-reservatorio', 0.32),
    'ar': ('pressao-ar-rede', 5.6),
    'vapor': ('pressao-vapor-caldeira', 10.6),
}


def _producao(hora):
    """1 durante a produção (6h–22h), 0 de madrugada, com rampas de 1 hora."""
    if 6 <= hora < 22:
        return min(1.0, hora - 5) if hora < 7 else (min(1.0, 22 - hora) if hora >= 21 else 1.0)
    return 0.0


def valor(codigo, momento, gerador=random, incidente=0.0):
    """Valor simulado de um sensor num momento (hora local). ``incidente`` de 0 a 1."""
    perfil = next(p for p in PERFIS if p[0] == codigo)
    base, ruido = perfil[7], perfil[8]
    hora = momento.hour + momento.minute / 60
    prod = _producao(hora)
    if codigo == 'cloro-reservatorio':
        # Consumo baixo de madrugada: o cloro decai até a próxima reposição.
        madrugada = math.exp(-((hora - 3.5) ** 2) / 3) if hora < 8 else 0
        v = base - 0.38 * madrugada
    elif codigo == 'vazao-cip':
        v = 2 + (base - 2) * prod
    elif codigo == 'potencia-quadro-geral':
        v = 180 + (base - 180) * prod
    elif codigo == 'pressao-ar-rede':
        v = base - 0.15 * prod
    else:
        v = base
    v += gerador.gauss(0, ruido)
    if incidente:
        alvo = next((a for c, a in INCIDENTES.values() if c == codigo), None)
        if alvo is not None:
            v = v + (alvo - v) * incidente
    return round(max(v, 0), 3)


def historico(inicio, fim, passo=timedelta(minutes=15), semente=42):
    """Leituras [(código, momento, valor)] entre ``inicio`` e ``fim`` com alguns incidentes."""
    gerador = random.Random(semente)
    momento = inicio
    leituras = []
    dias = (fim - inicio).days or 1
    # Madrugadas com cloro baixo e um vazamento de ar no meio da semana.
    noites_ruins = {fim.date() - timedelta(days=d) for d in (5, 2)} if dias >= 5 else set()
    queda_de_ar = fim.replace(hour=14, minute=0, second=0, microsecond=0) - timedelta(days=3)
    while momento <= fim:
        for codigo, *_ in PERFIS:
            intensidade = 0.0
            if codigo == 'cloro-reservatorio' and momento.date() in noites_ruins and 2 <= momento.hour < 5:
                intensidade = 0.9
            if codigo == 'pressao-ar-rede' and queda_de_ar <= momento < queda_de_ar + timedelta(minutes=45):
                intensidade = 1.0
            leituras.append((codigo, momento, valor(codigo, momento, gerador, intensidade)))
        momento += passo
    return leituras
