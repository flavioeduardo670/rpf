"""Melhoria contínua: o caminho de uma ideia até o ganho medido.

Fluxo (segue as etapas de um programa de melhoria como o PROMEC):

1. **Ideia** — qualquer pessoa envia; o comitê prioriza pela matriz GUT
   (gravidade × urgência × tendência) e aprova, reprova ou transforma em projeto.
2. **Projeto** — A3 com o ciclo PDCA: problema, meta, análise de causa
   (Pareto e Ishikawa com 5 porquês), plano de ação 5W2H, verificação e
   padronização. Um Kaizen é um projeto curto com a mesma estrutura.
3. **Aprovação** — cada passagem de etapa pede o aval do gestor e fica no histórico.
4. **Indicadores** — ganho estimado contra ganho real, no painel da diretoria.
"""
from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.models import ModeloDaOrganizacao, Morador

AREAS = [
    ('producao', 'Produção'),
    ('qualidade', 'Qualidade'),
    ('manutencao', 'Manutenção'),
    ('utilidades', 'Utilidades (água, vapor, ar, energia)'),
    ('logistica', 'Logística e PCP'),
    ('seguranca', 'Segurança e meio ambiente'),
    ('administrativo', 'Administrativo'),
]

NOTAS_GUT = [(n, str(n)) for n in range(1, 6)]


class Ideia(ModeloDaOrganizacao):
    STATUS = [
        ('recebida', 'Recebida'),
        ('avaliacao', 'Em avaliação'),
        ('aprovada', 'Aprovada'),
        ('projeto', 'Virou projeto'),
        ('implementada', 'Implementada'),
        ('reprovada', 'Reprovada'),
    ]

    titulo = models.CharField('Título', max_length=150)
    descricao = models.TextField('O que você viu e o que propõe')
    area = models.CharField('Área', max_length=20, choices=AREAS, default='producao')
    autor = models.ForeignKey(Morador, verbose_name='Quem enviou', on_delete=models.SET_NULL, null=True, blank=True, related_name='ideias_melhoria')
    gravidade = models.PositiveSmallIntegerField('Gravidade', choices=NOTAS_GUT, default=3)
    urgencia = models.PositiveSmallIntegerField('Urgência', choices=NOTAS_GUT, default=3)
    tendencia = models.PositiveSmallIntegerField('Tendência', choices=NOTAS_GUT, default=3)
    ganho_estimado = models.DecimalField('Ganho estimado por ano (R$)', max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=15, choices=STATUS, default='recebida')
    parecer = models.TextField('Parecer do comitê', blank=True, default='')
    criada_em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-criada_em']

    def __str__(self):
        return self.titulo

    @property
    def prioridade(self):
        """Nota GUT: 1 a 125. Quanto maior, mais cedo entra na fila."""
        return self.gravidade * self.urgencia * self.tendencia

    @property
    def faixa_prioridade(self):
        nota = self.prioridade
        return 'alta' if nota >= 64 else 'media' if nota >= 27 else 'baixa'


class Projeto(ModeloDaOrganizacao):
    METODOS = [
        ('a3', 'A3 (PDCA)'),
        ('kaizen', 'Kaizen (evento rápido)'),
        ('dmaic', 'DMAIC (Seis Sigma)'),
    ]
    ETAPAS = [
        ('planejar', 'Planejar'),
        ('executar', 'Executar'),
        ('verificar', 'Verificar'),
        ('agir', 'Padronizar'),
        ('concluido', 'Concluído'),
    ]
    SITUACAO_APROVACAO = [
        ('livre', 'Em andamento'),
        ('aguardando', 'Aguardando aprovação'),
    ]

    codigo = models.CharField('Código', max_length=20, blank=True, default='')
    titulo = models.CharField('Título', max_length=150)
    ideia = models.ForeignKey(Ideia, on_delete=models.SET_NULL, null=True, blank=True, related_name='projetos')
    metodo = models.CharField('Método', max_length=10, choices=METODOS, default='a3')
    area = models.CharField('Área', max_length=20, choices=AREAS, default='producao')
    lider = models.ForeignKey(Morador, verbose_name='Líder', on_delete=models.SET_NULL, null=True, blank=True, related_name='projetos_melhoria')
    centro_custo = models.ForeignKey('financas.CentroCusto', on_delete=models.SET_NULL, null=True, blank=True, related_name='projetos_melhoria',
                                     verbose_name='Centro de custo', help_text='Onde o ganho aparece no financeiro.')
    etapa = models.CharField(max_length=10, choices=ETAPAS, default='planejar')
    aprovacao = models.CharField(max_length=10, choices=SITUACAO_APROVACAO, default='livre')

    # A3: lado esquerdo (Planejar)
    contexto = models.TextField('Contexto: por que este problema importa', blank=True, default='')
    situacao_atual = models.TextField('Situação atual (com números)', blank=True, default='')
    indicador = models.CharField('Indicador', max_length=80, blank=True, default='', help_text='Ex.: perda de xarope, consumo de água por litro envasado.')
    unidade = models.CharField('Unidade', max_length=20, blank=True, default='', help_text='Ex.: %, L/L, kWh/t.')
    valor_inicial = models.DecimalField('Valor de partida', max_digits=12, decimal_places=2, null=True, blank=True)
    valor_meta = models.DecimalField('Meta', max_digits=12, decimal_places=2, null=True, blank=True)
    valor_atual = models.DecimalField('Valor medido agora', max_digits=12, decimal_places=2, null=True, blank=True)
    # A3: lado direito (Executar, Verificar, Padronizar)
    verificacao = models.TextField('Verificação: o que os números mostraram', blank=True, default='')
    padronizacao = models.TextField('Padronização: o que virou regra (POP, check-list, treinamento)', blank=True, default='')

    ganho_estimado = models.DecimalField('Ganho estimado por ano (R$)', max_digits=12, decimal_places=2, default=0)
    ganho_real = models.DecimalField('Ganho comprovado por ano (R$)', max_digits=12, decimal_places=2, default=0)
    inicio = models.DateField('Início', default=timezone.localdate)
    prazo = models.DateField('Prazo', null=True, blank=True)
    concluido_em = models.DateField(null=True, blank=True)
    criado_em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-criado_em']

    def __str__(self):
        return f'{self.codigo} {self.titulo}'.strip()

    def get_absolute_url(self):
        return reverse('melhoria_projeto', args=[self.pk])

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.codigo:
            self.codigo = f'MC-{self.inicio:%Y}-{self.pk:03d}'
            super().save(update_fields=['codigo'])

    @property
    def proxima_etapa(self):
        chaves = [chave for chave, _ in self.ETAPAS]
        posicao = chaves.index(self.etapa)
        return chaves[posicao + 1] if posicao + 1 < len(chaves) else None

    @property
    def nome_proxima_etapa(self):
        return dict(self.ETAPAS).get(self.proxima_etapa, '')

    @property
    def progresso_meta(self):
        """Quanto do caminho até a meta já foi andado (0 a 100), ou None sem números."""
        inicial, meta, atual = self.valor_inicial, self.valor_meta, self.valor_atual
        if inicial is None or meta is None or atual is None or inicial == meta:
            return None
        andado = (inicial - atual) / (inicial - meta) * 100
        return max(0, min(100, round(andado)))

    @property
    def atrasado(self):
        return bool(self.prazo and self.etapa != 'concluido' and self.prazo < timezone.localdate())


class ItemPareto(ModeloDaOrganizacao):
    """Uma categoria de ocorrência (ex.: tipo de perda) e quantas vezes aconteceu."""

    projeto = models.ForeignKey(Projeto, on_delete=models.CASCADE, related_name='itens_pareto')
    categoria = models.CharField(max_length=80)
    ocorrencias = models.PositiveIntegerField()

    class Meta:
        ordering = ['-ocorrencias', 'categoria']

    def __str__(self):
        return f'{self.categoria} ({self.ocorrencias})'


class Causa(ModeloDaOrganizacao):
    """Uma espinha do diagrama de Ishikawa, com os 5 porquês."""

    CATEGORIAS = [
        ('metodo', 'Método'),
        ('maquina', 'Máquina'),
        ('mao_de_obra', 'Mão de obra'),
        ('material', 'Material'),
        ('medida', 'Medida'),
        ('meio_ambiente', 'Meio ambiente'),
    ]

    projeto = models.ForeignKey(Projeto, on_delete=models.CASCADE, related_name='causas')
    categoria = models.CharField(max_length=15, choices=CATEGORIAS)
    descricao = models.CharField('Causa', max_length=120)
    porques = models.TextField('5 porquês', blank=True, default='', help_text='Um porquê por linha.')
    causa_raiz = models.BooleanField('É causa raiz', default=False)

    class Meta:
        ordering = ['categoria', '-causa_raiz', 'descricao']

    def __str__(self):
        return self.descricao

    @property
    def lista_porques(self):
        return [linha.strip() for linha in self.porques.splitlines() if linha.strip()]


class Acao(ModeloDaOrganizacao):
    """Linha do plano de ação 5W2H."""

    STATUS = [
        ('pendente', 'A fazer'),
        ('andamento', 'Fazendo'),
        ('concluida', 'Feita'),
    ]

    projeto = models.ForeignKey(Projeto, on_delete=models.CASCADE, related_name='acoes')
    causa = models.ForeignKey(Causa, verbose_name='Ataca a causa', on_delete=models.SET_NULL, null=True, blank=True, related_name='acoes')
    o_que = models.CharField('O quê', max_length=150)
    por_que = models.CharField('Por quê', max_length=150, blank=True, default='')
    onde = models.CharField('Onde', max_length=80, blank=True, default='')
    quem = models.CharField('Quem', max_length=80, blank=True, default='')
    quando = models.DateField('Quando', null=True, blank=True)
    como = models.CharField('Como', max_length=200, blank=True, default='')
    quanto = models.DecimalField('Quanto custa (R$)', max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=10, choices=STATUS, default='pendente')

    class Meta:
        ordering = ['quando', 'pk']

    def __str__(self):
        return self.o_que

    @property
    def atrasada(self):
        return bool(self.quando and self.status != 'concluida' and self.quando < timezone.localdate())


class Aprovacao(ModeloDaOrganizacao):
    """Histórico das passagens de etapa: pedido e decisão do gestor."""

    DECISOES = [
        ('pedido', 'Pediu aprovação'),
        ('aprovado', 'Aprovado'),
        ('ajustes', 'Pediu ajustes'),
    ]

    projeto = models.ForeignKey(Projeto, on_delete=models.CASCADE, related_name='aprovacoes')
    etapa = models.CharField(max_length=10, choices=Projeto.ETAPAS)
    decisao = models.CharField(max_length=10, choices=DECISOES)
    comentario = models.TextField(blank=True, default='')
    por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-em', '-pk']

    def __str__(self):
        return f'{self.projeto} — {self.get_decisao_display()}'
