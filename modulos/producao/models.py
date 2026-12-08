"""Produção: consumo de matéria-prima previsto pela receita × medido na linha.

- **Receita** (ficha técnica): quanto de cada matéria-prima vai em um lote de
  referência (ex.: 1.000 L de néctar) e a tolerância aceita.
- **Lote**: uma ordem de produção numa linha. O consumo previsto é a receita
  proporcional ao volume produzido (ou planejado, enquanto o lote está aberto).
- **Consumo**: cada apontamento, vindo de balança/medidor (API), do coletor
  com leitor de código de barras ou digitado. A origem mostra quanto do
  registro já é automático.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.models import ModeloDaOrganizacao

UNIDADES = [('kg', 'kg'), ('L', 'L'), ('un', 'unidade'), ('m', 'metro')]


class MateriaPrima(ModeloDaOrganizacao):
    codigo = models.SlugField('Código', max_length=40, help_text='O mesmo do código de barras ou da balança. Ex.: acucar-cristal.')
    nome = models.CharField(max_length=80)
    unidade = models.CharField(max_length=4, choices=UNIDADES, default='kg')
    custo_unitario = models.DecimalField('Custo por unidade (R$)', max_digits=12, decimal_places=4, default=0)

    class Meta:
        ordering = ['nome']
        constraints = [models.UniqueConstraint(fields=['organizacao', 'codigo'], name='materia_prima_codigo_unico')]

    def __str__(self):
        return self.nome


class Linha(ModeloDaOrganizacao):
    codigo = models.SlugField(max_length=40, help_text='Usado pelas balanças da linha. Ex.: linha-200.')
    nome = models.CharField(max_length=80)
    centro_custo = models.ForeignKey('financas.CentroCusto', on_delete=models.SET_NULL, null=True, blank=True, related_name='linhas_producao',
                                     verbose_name='Centro de custo', help_text='Para onde vai o custo do desvio de matéria-prima.')

    class Meta:
        ordering = ['nome']
        constraints = [models.UniqueConstraint(fields=['organizacao', 'codigo'], name='linha_codigo_unico')]

    def __str__(self):
        return self.nome

    @property
    def lote_aberto(self):
        return self.lotes.filter(status='aberto').order_by('-inicio').first()


class Receita(ModeloDaOrganizacao):
    nome = models.CharField('Produto', max_length=120)
    volume_base = models.DecimalField('Lote de referência (L)', max_digits=12, decimal_places=2, default=Decimal('1000'))
    ativa = models.BooleanField(default=True)

    class Meta:
        ordering = ['nome']

    def __str__(self):
        return self.nome


class ItemReceita(ModeloDaOrganizacao):
    receita = models.ForeignKey(Receita, on_delete=models.CASCADE, related_name='itens')
    materia_prima = models.ForeignKey(MateriaPrima, on_delete=models.PROTECT, related_name='+')
    quantidade = models.DecimalField('Quantidade no lote de referência', max_digits=12, decimal_places=3)
    tolerancia = models.DecimalField('Tolerância (%)', max_digits=5, decimal_places=2, default=Decimal('2'))

    class Meta:
        ordering = ['receita', 'materia_prima__nome']
        constraints = [models.UniqueConstraint(fields=['organizacao', 'receita', 'materia_prima'], name='item_receita_unico')]

    @property
    def custo(self):
        return self.quantidade * self.materia_prima.custo_unitario


class Lote(ModeloDaOrganizacao):
    STATUS = [('aberto', 'Em produção'), ('encerrado', 'Encerrado')]

    codigo = models.CharField(max_length=30, blank=True, default='')
    receita = models.ForeignKey(Receita, on_delete=models.PROTECT, related_name='lotes')
    linha = models.ForeignKey(Linha, on_delete=models.PROTECT, related_name='lotes')
    volume_planejado = models.DecimalField('Volume planejado (L)', max_digits=12, decimal_places=2)
    volume_produzido = models.DecimalField('Volume produzido (L)', max_digits=12, decimal_places=2, null=True, blank=True)
    inicio = models.DateTimeField(default=timezone.now)
    fim = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default='aberto')
    ideia = models.ForeignKey('melhoria.Ideia', on_delete=models.SET_NULL, null=True, blank=True, related_name='lotes_producao')

    class Meta:
        ordering = ['-inicio']

    def __str__(self):
        return f'{self.codigo} {self.receita}'.strip()

    def get_absolute_url(self):
        return reverse('producao_lote', args=[self.pk])

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.codigo:
            self.codigo = f'L{timezone.localtime(self.inicio):%y%m%d}-{self.pk:04d}'
            super().save(update_fields=['codigo'])

    @property
    def volume_de_referencia(self):
        return self.volume_produzido if self.volume_produzido is not None else self.volume_planejado


class Consumo(ModeloDaOrganizacao):
    ORIGENS = [
        ('balanca', 'Balança / medidor'),
        ('coletor', 'Coletor (código de barras)'),
        ('manual', 'Digitado'),
    ]

    lote = models.ForeignKey(Lote, on_delete=models.CASCADE, related_name='consumos')
    materia_prima = models.ForeignKey(MateriaPrima, on_delete=models.PROTECT, related_name='consumos')
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    origem = models.CharField(max_length=10, choices=ORIGENS, default='manual')
    em = models.DateTimeField(default=timezone.now)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['-em']
