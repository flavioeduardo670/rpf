"""Dados inventados de produção para a demonstração: insumos, receitas e 30 dias de lotes.

Nada aqui vem de empresa real. A linha 200 ml gasta açúcar e polpa acima da
receita na maior parte dos lotes (o problema que a demonstração quer mostrar);
as outras linhas ficam perto da receita, com um ou outro desvio.
"""
import random
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from .models import ItemReceita, Linha, Lote, MateriaPrima, Receita
from .servicos import encerrar_lote, registrar_consumo

MATERIAS = [
    # código, nome, unidade, custo por unidade (R$)
    ('acucar-cristal', 'Açúcar cristal', 'kg', '3.80'),
    ('polpa-laranja', 'Polpa de laranja', 'kg', '6.50'),
    ('polpa-uva', 'Polpa de uva', 'kg', '8.90'),
    ('polpa-manga', 'Polpa de manga', 'kg', '7.20'),
    ('extrato-cha-verde', 'Extrato de chá verde', 'kg', '42.00'),
    ('acido-citrico', 'Ácido cítrico', 'kg', '9.50'),
    ('aroma-laranja', 'Aroma natural de laranja', 'kg', '85.00'),
    ('aroma-limao', 'Aroma natural de limão', 'kg', '78.00'),
    ('garrafa-200', 'Garrafa PET 200 ml', 'un', '0.18'),
    ('garrafa-250', 'Garrafa PET 250 ml', 'un', '0.20'),
    ('garrafa-1000', 'Garrafa PET 1 L', 'un', '0.42'),
]
LINHAS = [('linha-200', 'Linha 200 ml'), ('linha-250', 'Linha 250 ml'), ('linha-1000', 'Linha 1 L')]
# produto: [(matéria, quantidade em 1.000 L, tolerância %)]
RECEITAS = {
    'Néctar de laranja 200 ml (Vale Verde)': [
        ('polpa-laranja', 420, 2), ('acucar-cristal', 75, 2), ('acido-citrico', '1.2', 5), ('aroma-laranja', '0.35', 5), ('garrafa-200', 5000, 2)],
    'Chá verde com limão 250 ml (Chá Leve)': [
        ('extrato-cha-verde', '2.5', 3), ('acucar-cristal', 60, 2), ('acido-citrico', '1.5', 5), ('aroma-limao', '0.3', 5), ('garrafa-250', 4000, 2)],
    'Néctar de uva 1 L (Vale Verde)': [
        ('polpa-uva', 450, 2), ('acucar-cristal', 70, 2), ('acido-citrico', '1.0', 5), ('garrafa-1000', 1000, 2)],
    'Néctar de manga 1 L (Bem Natural)': [
        ('polpa-manga', 400, 2), ('acucar-cristal', 80, 2), ('acido-citrico', '0.9', 5), ('garrafa-1000', 1000, 2)],
}
# linha: (produtos que roda, volume planejado por lote, lotes por dia)
PROGRAMA = {
    'linha-200': (['Néctar de laranja 200 ml (Vale Verde)'], 8000, 1),
    'linha-250': (['Chá verde com limão 250 ml (Chá Leve)'], 6000, 0.5),
    'linha-1000': (['Néctar de uva 1 L (Vale Verde)', 'Néctar de manga 1 L (Bem Natural)'], 12000, 1),
}


def _origem(rng, materia):
    if materia.unidade == 'un':
        return 'coletor'
    return rng.choices(['balanca', 'coletor', 'manual'], weights=[78, 10, 12])[0]


def _desvio(rng, linha, materia):
    """Fração a mais (ou a menos) que o lote gasta da matéria-prima."""
    if linha == 'linha-200' and materia in ('acucar-cristal', 'polpa-laranja') and rng.random() < 0.7:
        return rng.uniform(0.03, 0.065)  # troca de sabor sem padrão: purga e reprocesso
    if rng.random() < 0.015:
        return rng.choice([-1, 1]) * rng.uniform(0.03, 0.05)
    return rng.gauss(0, 0.006)


def _apontar(rng, lote, itens, linha, fracao, operador, inicio, duracao):
    for item in itens:
        materia = item.materia_prima
        total = item.quantidade * lote.volume_de_referencia / lote.receita.volume_base
        total *= Decimal(str((1 + _desvio(rng, linha, materia.codigo)) * fracao))
        partes = 1 if materia.unidade == 'un' else rng.randint(1, 3)
        origem = _origem(rng, materia)
        for n in range(partes):
            quantidade = (total / partes).quantize(Decimal('1') if materia.unidade == 'un' else Decimal('0.001'))
            if quantidade > 0:
                em = inicio + duracao * ((n + 1) / (partes + 1))
                registrar_consumo(lote, materia, quantidade, origem, None if origem == 'balanca' else operador, em)


def carregar(agora, operador=None, dias=30, semente=7):
    """Cria insumos, linhas, receitas e lotes na organização atual. Devolve o lote aberto."""
    rng = random.Random(semente)
    materias = {c: MateriaPrima.objects.create(codigo=c, nome=n, unidade=u, custo_unitario=Decimal(p)) for c, n, u, p in MATERIAS}
    linhas = {c: Linha.objects.create(codigo=c, nome=n) for c, n in LINHAS}
    receitas = {}
    for nome, itens in RECEITAS.items():
        receita = receitas[nome] = Receita.objects.create(nome=nome)
        for codigo, quantidade, tolerancia in itens:
            ItemReceita.objects.create(receita=receita, materia_prima=materias[codigo],
                                       quantidade=Decimal(str(quantidade)), tolerancia=Decimal(str(tolerancia)))
    itens_por_receita = {r.pk: list(r.itens.select_related('materia_prima')) for r in receitas.values()}
    hoje = timezone.localtime(agora).replace(hour=6, minute=0, second=0, microsecond=0)
    for dia in range(dias, 0, -1):
        inicio_do_dia = hoje - timedelta(days=dia)
        if inicio_do_dia.weekday() == 6:  # domingo parado
            continue
        for codigo, (produtos, volume, por_dia) in PROGRAMA.items():
            if por_dia < 1 and dia % 2:
                continue
            receita = receitas[produtos[dia % len(produtos)]]
            inicio = inicio_do_dia + timedelta(minutes=rng.randint(0, 90))
            duracao = timedelta(hours=rng.uniform(6, 9))
            lote = Lote.objects.create(receita=receita, linha=linhas[codigo], inicio=inicio,
                                       volume_planejado=Decimal(volume))
            produzido = (Decimal(volume) * Decimal(str(rng.uniform(0.95, 1.0)))).quantize(Decimal('1'))
            lote.volume_produzido = produzido  # consumo proporcional ao que saiu de fato
            _apontar(rng, lote, itens_por_receita[receita.pk], codigo, 1, operador, inicio, duracao)
            lote.volume_produzido = None
            encerrar_lote(lote, produzido, quando=inicio + duracao)
    # Lote em produção agora na linha 200 ml, com uns 40% apontados.
    inicio = agora - timedelta(hours=3)
    receita = receitas['Néctar de laranja 200 ml (Vale Verde)']
    aberto = Lote.objects.create(receita=receita, linha=linhas['linha-200'], inicio=inicio, volume_planejado=Decimal(8000))
    _apontar(rng, aberto, itens_por_receita[receita.pk], 'linha-200', 0.4, operador, inicio, timedelta(hours=3))
    return aberto
