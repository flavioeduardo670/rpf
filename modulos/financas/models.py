"""Financeiro da indústria: tudo que entra e sai de dinheiro cai num centro de custo.

- **CentroCusto**: árvore (ex.: 2 Produção › 2.1 Envase › 2.1.01 Linha 200 ml).
  Cada centro tem um responsável e uma alçada: compras até esse valor ele
  mesmo aprova; acima, só a gestão.
- **ContaContabil**: plano de contas gerencial; o grupo define a linha da DRE.
- **Titulo**: conta a pagar ou a receber. O valor é dividido em **Rateio**
  (centro + conta), então uma mesma nota pode pesar em vários centros.
- **Baixa**: pagamento ou recebimento numa conta bancária (o realizado do caixa).
- **Orcamento**: valor previsto por centro, conta e mês (orçado × realizado).

Os pedidos de compra (módulo de compras) geram os títulos a pagar; as linhas
de produção e os projetos de melhoria apontam para um centro de custo.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from core.models import ModeloDaOrganizacao

ZERO = Decimal('0')


class CentroCusto(ModeloDaOrganizacao):
    TIPOS = [
        ('produtivo', 'Produtivo'),
        ('apoio', 'Apoio à produção'),
        ('administrativo', 'Administrativo'),
        ('comercial', 'Comercial'),
    ]

    codigo = models.CharField('Código', max_length=20, help_text='Ex.: 2.1.01. Os pontos definem a hierarquia.')
    nome = models.CharField(max_length=80)
    tipo = models.CharField(max_length=15, choices=TIPOS, default='produtivo')
    pai = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='filhos', verbose_name='Centro pai')
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='Responsável')
    limite_aprovacao = models.DecimalField(
        'Alçada de aprovação (R$)', max_digits=12, decimal_places=2, default=ZERO,
        help_text='Compras até este valor o responsável aprova; acima, só a gestão.')
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ['codigo']
        verbose_name = 'centro de custo'
        verbose_name_plural = 'centros de custo'
        constraints = [models.UniqueConstraint(fields=['organizacao', 'codigo'], name='centro_custo_codigo_unico')]

    def __str__(self):
        return f'{self.codigo} {self.nome}'

    def get_absolute_url(self):
        return reverse('financas_centro', args=[self.pk])

    @property
    def nivel(self):
        return self.codigo.count('.')

    def ids_da_arvore(self, todos=None):
        """Este centro e todos abaixo dele."""
        todos = todos if todos is not None else list(CentroCusto.objects.values_list('pk', 'pai_id'))
        filhos = {}
        for pk, pai in todos:
            filhos.setdefault(pai, []).append(pk)
        saida, fila = [], [self.pk]
        while fila:
            atual = fila.pop()
            saida.append(atual)
            fila.extend(filhos.get(atual, []))
        return saida

    def pode_aprovar(self, user, valor):
        return bool(user and self.responsavel_id == user.pk and valor <= self.limite_aprovacao)


class ContaContabil(ModeloDaOrganizacao):
    GRUPOS = [
        ('receita', 'Receita bruta'),
        ('deducoes', 'Impostos e deduções sobre vendas'),
        ('materia_prima', 'Matéria-prima e embalagens'),
        ('custo_producao', 'Outros custos de produção'),
        ('despesa_comercial', 'Despesas comerciais e logística'),
        ('despesa_administrativa', 'Despesas administrativas'),
        ('financeiro', 'Resultado financeiro'),
        ('investimento', 'Investimentos (CAPEX)'),
    ]

    codigo = models.CharField('Código', max_length=20)
    nome = models.CharField(max_length=80)
    grupo = models.CharField(max_length=25, choices=GRUPOS)
    ativa = models.BooleanField(default=True)

    class Meta:
        ordering = ['codigo']
        verbose_name = 'conta do plano de contas'
        verbose_name_plural = 'plano de contas'
        constraints = [models.UniqueConstraint(fields=['organizacao', 'codigo'], name='conta_contabil_codigo_unico')]

    def __str__(self):
        return f'{self.codigo} {self.nome}'

    @property
    def eh_receita(self):
        return self.grupo == 'receita'


class Parceiro(ModeloDaOrganizacao):
    TIPOS = [('fornecedor', 'Fornecedor'), ('cliente', 'Cliente'), ('ambos', 'Fornecedor e cliente')]

    nome = models.CharField(max_length=120)
    documento = models.CharField('CNPJ/CPF', max_length=18, blank=True, default='')
    tipo = models.CharField(max_length=10, choices=TIPOS, default='fornecedor')
    categoria = models.CharField(max_length=60, blank=True, default='', help_text='Ex.: polpas, embalagens, transporte.')
    email = models.EmailField(blank=True, default='')
    telefone = models.CharField(max_length=30, blank=True, default='')
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ['nome']

    def __str__(self):
        return self.nome


class ContaBancaria(ModeloDaOrganizacao):
    nome = models.CharField(max_length=60, help_text='Ex.: Banco X — conta movimento.')
    saldo_inicial = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    data_saldo_inicial = models.DateField(default=timezone.localdate)
    ativa = models.BooleanField(default=True)

    class Meta:
        ordering = ['nome']
        verbose_name = 'conta bancária'
        verbose_name_plural = 'contas bancárias'

    def __str__(self):
        return self.nome

    def saldo(self, ate=None):
        baixas = self.baixas.filter(titulo__status__in=('aberto', 'pago'))
        if ate:
            baixas = baixas.filter(data__lte=ate)
        entradas = baixas.filter(titulo__tipo='receber').aggregate(s=Sum('valor'))['s'] or ZERO
        saidas = baixas.filter(titulo__tipo='pagar').aggregate(s=Sum('valor'))['s'] or ZERO
        return self.saldo_inicial + entradas - saidas


class Titulo(ModeloDaOrganizacao):
    TIPOS = [('pagar', 'A pagar'), ('receber', 'A receber')]
    STATUS = [('aberto', 'Em aberto'), ('pago', 'Quitado'), ('cancelado', 'Cancelado')]
    ORIGENS = [('manual', 'Lançado no financeiro'), ('compras', 'Pedido de compra'), ('vendas', 'Venda'), ('folha', 'Folha'), ('impostos', 'Impostos')]

    tipo = models.CharField(max_length=10, choices=TIPOS)
    parceiro = models.ForeignKey(Parceiro, on_delete=models.PROTECT, null=True, blank=True, related_name='titulos')
    descricao = models.CharField('Descrição', max_length=150)
    documento = models.CharField('Documento', max_length=40, blank=True, default='', help_text='Número da nota, boleto ou contrato.')
    parcela = models.CharField(max_length=10, blank=True, default='', help_text='Ex.: 1/3')
    competencia = models.DateField('Competência', help_text='Mês em que o custo ou a receita acontece (DRE).')
    vencimento = models.DateField()
    valor = models.DecimalField(max_digits=14, decimal_places=2)
    status = models.CharField(max_length=10, choices=STATUS, default='aberto')
    origem = models.CharField(max_length=10, choices=ORIGENS, default='manual')
    pedido = models.ForeignKey('suprimentos.Pedido', on_delete=models.SET_NULL, null=True, blank=True, related_name='titulos')
    criado_em = models.DateTimeField(auto_now_add=True)
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['vencimento', 'pk']
        verbose_name = 'título'

    def __str__(self):
        return f'{self.descricao} {self.parcela}'.strip()

    def get_absolute_url(self):
        return reverse('financas_titulo', args=[self.pk])

    @property
    def valor_baixado(self):
        if hasattr(self, '_baixado'):
            return self._baixado
        return self.baixas.aggregate(s=Sum('valor'))['s'] or ZERO

    @property
    def saldo(self):
        return max(ZERO, self.valor - self.valor_baixado)

    @property
    def situacao(self):
        if self.status in ('pago', 'cancelado'):
            return self.status
        if self.vencimento < timezone.localdate():
            return 'vencido'
        return 'parcial' if self.valor_baixado > 0 else 'aberto'


class Rateio(ModeloDaOrganizacao):
    titulo = models.ForeignKey(Titulo, on_delete=models.CASCADE, related_name='rateios')
    centro = models.ForeignKey(CentroCusto, on_delete=models.PROTECT, related_name='rateios', verbose_name='Centro de custo')
    conta = models.ForeignKey(ContaContabil, on_delete=models.PROTECT, related_name='rateios', verbose_name='Conta')
    valor = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ['pk']


class Baixa(ModeloDaOrganizacao):
    titulo = models.ForeignKey(Titulo, on_delete=models.CASCADE, related_name='baixas')
    conta_bancaria = models.ForeignKey(ContaBancaria, on_delete=models.PROTECT, related_name='baixas', verbose_name='Conta')
    data = models.DateField(default=timezone.localdate)
    valor = models.DecimalField(max_digits=14, decimal_places=2)
    observacao = models.CharField(max_length=120, blank=True, default='')
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['-data', '-pk']


class Orcamento(ModeloDaOrganizacao):
    centro = models.ForeignKey(CentroCusto, on_delete=models.CASCADE, related_name='orcamentos')
    conta = models.ForeignKey(ContaContabil, on_delete=models.CASCADE, related_name='orcamentos')
    mes = models.DateField(help_text='Primeiro dia do mês.')
    valor = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ['mes', 'centro__codigo']
        constraints = [models.UniqueConstraint(fields=['organizacao', 'centro', 'conta', 'mes'], name='orcamento_unico')]
