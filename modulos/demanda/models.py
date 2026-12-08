"""Demanda (S&OP): produtos, vendas realizadas e versões do plano por mês.

Tudo é mensal (o mês é guardado como o dia 1). O plano tem versões: 0 é o
plano S&OP original e 1, 2, 3… são as revisões semanais (S&OE) do mesmo mês.
"""
from django.db import models

from core.models import ModeloDaOrganizacao


class Produto(ModeloDaOrganizacao):
    marca = models.CharField(max_length=60)
    categoria = models.CharField(max_length=60)
    volume_ml = models.PositiveIntegerField('Volume (ml)')
    codigo = models.CharField('Código (SKU)', max_length=40, blank=True, default='')
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ['marca', 'categoria', '-volume_ml']
        constraints = [
            models.UniqueConstraint(fields=['organizacao', 'marca', 'categoria', 'volume_ml'], name='produto_demanda_unico'),
        ]

    def __str__(self):
        return f'{self.marca} - {self.categoria} - {self.volume_ml} ml'


class Venda(ModeloDaOrganizacao):
    """Quantidade faturada (realizada) no mês."""

    produto = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name='vendas')
    mes = models.DateField()
    quantidade = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ['mes']
        constraints = [models.UniqueConstraint(fields=['organizacao', 'produto', 'mes'], name='venda_mes_unica')]


class ItemPlano(ModeloDaOrganizacao):
    """Quanto o plano previa vender no mês, em cada versão (0 = S&OP, 1… = revisões)."""

    produto = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name='planos')
    mes = models.DateField()
    versao = models.PositiveSmallIntegerField(default=0)
    quantidade = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ['mes', 'versao']
        constraints = [models.UniqueConstraint(fields=['organizacao', 'produto', 'mes', 'versao'], name='plano_versao_unica')]

    @property
    def nome_versao(self):
        return 'S&OP' if self.versao == 0 else f'Rev{self.versao}'
