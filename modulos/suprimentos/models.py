"""Compras da indústria: requisição → aprovação → cotação → pedido → recebimento.

Toda requisição nasce com **centro de custo** e **conta**: é isso que leva o
gasto para o lugar certo no financeiro. A aprovação segue a alçada do centro
(o responsável aprova até o limite dele; acima, a gestão). O recebimento do
pedido gera os títulos a pagar pela condição de pagamento e atualiza o custo
da matéria-prima usada nas receitas de produção.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Max
from django.urls import reverse
from django.utils import timezone

from core.models import ModeloDaOrganizacao

ZERO = Decimal('0')


def _proximo_numero(modelo, prefixo):
    ano = timezone.localdate().year
    inicio = f'{prefixo}-{ano}-'
    ultimo = modelo.objects.filter(numero__startswith=inicio).aggregate(m=Max('numero'))['m']
    seguinte = int(ultimo.rsplit('-', 1)[1]) + 1 if ultimo else 1
    return f'{inicio}{seguinte:04d}'


class Requisicao(ModeloDaOrganizacao):
    STATUS = [
        ('aguardando', 'Aguardando aprovação'),
        ('aprovada', 'Aprovada — cotar'),
        ('reprovada', 'Reprovada'),
        ('pedido', 'Pedido emitido'),
        ('recebida', 'Recebida'),
        ('cancelada', 'Cancelada'),
    ]
    PRIORIDADES = [('normal', 'Normal'), ('urgente', 'Urgente'), ('parada', 'Linha parada')]

    numero = models.CharField(max_length=20, blank=True, default='')
    solicitante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    centro = models.ForeignKey('financas.CentroCusto', on_delete=models.PROTECT, related_name='requisicoes', verbose_name='Centro de custo')
    conta = models.ForeignKey('financas.ContaContabil', on_delete=models.PROTECT, related_name='requisicoes', verbose_name='Conta')
    justificativa = models.TextField(help_text='Para que serve a compra.')
    prioridade = models.CharField(max_length=10, choices=PRIORIDADES, default='normal')
    necessaria_em = models.DateField('Precisa chegar até', null=True, blank=True)
    projeto = models.ForeignKey('melhoria.Projeto', on_delete=models.SET_NULL, null=True, blank=True, related_name='requisicoes',
                                verbose_name='Projeto de melhoria', help_text='Se a compra faz parte de um projeto A3/Kaizen.')
    status = models.CharField(max_length=12, choices=STATUS, default='aguardando')
    criada_em = models.DateTimeField(default=timezone.now)
    decidida_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    decidida_em = models.DateTimeField(null=True, blank=True)
    motivo = models.CharField('Motivo da reprovação', max_length=200, blank=True, default='')

    class Meta:
        ordering = ['-criada_em']
        verbose_name = 'requisição'
        verbose_name_plural = 'requisições'

    def __str__(self):
        return self.numero

    def get_absolute_url(self):
        return reverse('suprimentos_requisicao', args=[self.pk])

    def save(self, *args, **kwargs):
        if not self.numero:
            self.numero = _proximo_numero(Requisicao, 'RC')
        super().save(*args, **kwargs)

    @property
    def valor_estimado(self):
        return sum((i.quantidade * i.preco_estimado for i in self.itens.all()), ZERO)


class ItemRequisicao(ModeloDaOrganizacao):
    requisicao = models.ForeignKey(Requisicao, on_delete=models.CASCADE, related_name='itens')
    materia_prima = models.ForeignKey('producao.MateriaPrima', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                      verbose_name='Matéria-prima', help_text='Ligue à matéria-prima para atualizar o custo da receita.')
    descricao = models.CharField('Item', max_length=120)
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    unidade = models.CharField(max_length=6, default='un')
    preco_estimado = models.DecimalField('Preço estimado (R$)', max_digits=12, decimal_places=4, default=ZERO)

    class Meta:
        ordering = ['pk']

    def __str__(self):
        return self.descricao

    @property
    def total_estimado(self):
        return self.quantidade * self.preco_estimado


class Cotacao(ModeloDaOrganizacao):
    requisicao = models.ForeignKey(Requisicao, on_delete=models.CASCADE, related_name='cotacoes')
    fornecedor = models.ForeignKey('financas.Parceiro', on_delete=models.PROTECT, related_name='cotacoes')
    prazo_entrega_dias = models.PositiveSmallIntegerField('Prazo de entrega (dias)', default=7)
    condicao_pagamento = models.CharField('Condição de pagamento', max_length=30, default='28', help_text='Dias após a nota: 28, 30/60/90 ou "à vista".')
    frete = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO)
    observacao = models.CharField(max_length=200, blank=True, default='')
    criada_em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['pk']
        verbose_name = 'cotação'
        verbose_name_plural = 'cotações'

    def __str__(self):
        return f'{self.fornecedor} ({self.requisicao})'

    @property
    def total(self):
        return sum((i.preco_unitario * i.item.quantidade for i in self.itens.all()), ZERO) + self.frete


class ItemCotacao(ModeloDaOrganizacao):
    cotacao = models.ForeignKey(Cotacao, on_delete=models.CASCADE, related_name='itens')
    item = models.ForeignKey(ItemRequisicao, on_delete=models.CASCADE, related_name='precos')
    preco_unitario = models.DecimalField(max_digits=12, decimal_places=4)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['organizacao', 'cotacao', 'item'], name='item_cotacao_unico')]


class Pedido(ModeloDaOrganizacao):
    STATUS = [('emitido', 'Aguardando entrega'), ('recebido', 'Recebido'), ('cancelado', 'Cancelado')]

    numero = models.CharField(max_length=20, blank=True, default='')
    requisicao = models.OneToOneField(Requisicao, on_delete=models.PROTECT, related_name='pedido')
    cotacao = models.ForeignKey(Cotacao, on_delete=models.PROTECT, related_name='+')
    fornecedor = models.ForeignKey('financas.Parceiro', on_delete=models.PROTECT, related_name='pedidos')
    total = models.DecimalField(max_digits=14, decimal_places=2)
    condicao_pagamento = models.CharField(max_length=30)
    previsao_entrega = models.DateField()
    status = models.CharField(max_length=10, choices=STATUS, default='emitido')
    emitido_em = models.DateTimeField(default=timezone.now)
    emitido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    nota_fiscal = models.CharField(max_length=40, blank=True, default='')
    recebido_em = models.DateField(null=True, blank=True)
    recebido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['-emitido_em']

    def __str__(self):
        return self.numero

    def get_absolute_url(self):
        return self.requisicao.get_absolute_url()

    def save(self, *args, **kwargs):
        if not self.numero:
            self.numero = _proximo_numero(Pedido, 'PC')
        super().save(*args, **kwargs)

    @property
    def atrasado(self):
        return self.status == 'emitido' and self.previsao_entrega < timezone.localdate()
