"""Vendas e planos inventados de uma fábrica de sucos, para a demonstração.

Marcas fictícias. Os padrões imitam problemas comuns de S&OP: itens grandes
bem planejados, embalagens pequenas com erro alto, planos com viés para cima
e revisões que não corrigem o número.
"""
import math
import random
from datetime import date

from .calculos import soma_meses

# marca, categoria, ml, volume médio/mês, viés do plano, ruído do plano, revisões corrigem?
PRODUTOS = [
    ('Vale Verde', 'Néctar', 1000, 52000, 0.02, 0.07, True),
    ('Vale Verde', 'Néctar', 200, 21000, 0.05, 0.14, True),
    ('Vale Verde', 'Néctar', 250, 9000, 0.28, 0.20, False),
    ('Vale Verde', 'Suco 100%', 1000, 30000, -0.04, 0.10, True),
    ('Vale Verde', 'Suco 100%', 200, 14000, 0.06, 0.12, True),
    ('Vale Verde', 'Suco 100%', 250, 4200, 0.45, 0.30, False),
    ('Vale Verde', 'Água de Coco', 1000, 18000, -0.18, 0.12, False),
    ('Vale Verde', 'Água de Coco', 200, 7000, -0.20, 0.15, False),
    ('Vale Verde', 'Baixa Caloria', 1000, 3500, 0.35, 0.25, True),
    ('Bem Natural', 'Suco 100%', 1000, 16000, 0.08, 0.15, True),
    ('Bem Natural', 'Suco 100%', 200, 6000, 0.15, 0.20, True),
    ('Bem Natural', 'Água de Coco', 1000, 5000, 0.90, 0.40, False),
    ('Bem Natural', 'Refresco', 1000, 2500, 1.20, 0.50, False),
    ('Chá Leve', 'Chá', 1000, 6500, 0.05, 0.12, True),
    ('Chá Leve', 'Chá', 250, 3000, -0.40, 0.30, False),
    ('Mistura', 'Bebida Mista', 250, 1800, 2.50, 0.60, False),
]


def gerar(ultimo_mes, meses=18, meses_de_plano=6, meses_com_revisao=2, revisoes=4, semente=7):
    """Devolve (vendas, planos): vendas [(produto, mes, qtd)], planos [(produto, mes, versao, qtd)].

    ``produto`` é a tupla (marca, categoria, ml). Há plano também para o mês
    seguinte a ``ultimo_mes`` (ainda sem venda), para comparar com a previsão.
    """
    gerador = random.Random(semente)
    primeiro = soma_meses(ultimo_mes, -(meses - 1))
    vendas, planos = [], []
    for marca, categoria, ml, media, vies, ruido, corrige in PRODUTOS:
        chave = (marca, categoria, ml)
        crescimento = gerador.uniform(-0.004, 0.012)
        for i in range(meses + 1):
            mes = soma_meses(primeiro, i)
            # Verão vende mais (pico em janeiro), inverno menos.
            sazonal = 1 + 0.22 * math.cos((mes.month - 1) / 12 * 2 * math.pi)
            esperado = media * sazonal * (1 + crescimento) ** i
            real = max(0.0, esperado * (1 + gerador.gauss(0, 0.06)))
            if i < meses:
                vendas.append((chave, mes, round(real)))
            if i >= meses - meses_de_plano:
                base = esperado if i == meses else real
                plano = max(1.0, base * (1 + vies + gerador.gauss(0, ruido)))
                planos.append((chave, mes, 0, round(plano)))
                if meses - meses_com_revisao <= i < meses:
                    for v in range(1, revisoes + 1):
                        if corrige:
                            # Cada revisão chega mais perto do que vai ser faturado.
                            alvo = plano + (real - plano) * v / (revisoes + 0.5)
                        else:
                            # Revisão só repete o plano (ou mexe pouco, às vezes para o lado errado).
                            alvo = plano * (1 + gerador.gauss(0, 0.04))
                        planos.append((chave, mes, v, round(max(1.0, alvo))))
    return vendas, planos


def ultimo_mes_fechado(hoje=None):
    hoje = hoje or date.today()
    return soma_meses(date(hoje.year, hoje.month, 1), -1)
