"""Utilidades: sensores da fábrica (água, vapor, ar comprimido, energia).

Os aparelhos (sensor com gateway, CLP, Raspberry, ESP32) mandam as leituras
por HTTP para ``/utilidades/api/leituras/`` com uma chave da organização.
Cada leitura é comparada com a faixa do sensor; ao sair da faixa abre um
alerta (e, com a melhoria contínua ligada, uma ideia na fila do comitê);
ao voltar, o alerta se encerra sozinho.
"""
import hashlib
import secrets

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.models import ModeloDaOrganizacao

GRANDEZAS = [
    # chave, nome, unidade padrão
    ('cloro_livre', 'Cloro livre', 'mg/L'),
    ('ph', 'pH', ''),
    ('turbidez', 'Turbidez', 'NTU'),
    ('condutividade', 'Condutividade', 'µS/cm'),
    ('temperatura', 'Temperatura', '°C'),
    ('vazao', 'Vazão de água', 'm³/h'),
    ('pressao_ar', 'Pressão do ar comprimido', 'bar'),
    ('pressao_vapor', 'Pressão do vapor', 'bar'),
    ('energia', 'Potência elétrica', 'kW'),
    ('nivel', 'Nível de tanque', '%'),
    ('outro', 'Outra medida', ''),
]
UNIDADE_PADRAO = {chave: unidade for chave, _nome, unidade in GRANDEZAS}

SISTEMAS = [
    ('agua', 'Água'),
    ('vapor', 'Vapor'),
    ('ar', 'Ar comprimido'),
    ('energia', 'Energia elétrica'),
    ('processo', 'Processo'),
]


class Sensor(ModeloDaOrganizacao):
    codigo = models.SlugField('Código', max_length=40, help_text='Identificador que o aparelho envia. Ex.: cloro-reservatorio.')
    nome = models.CharField('Nome', max_length=80)
    sistema = models.CharField('Sistema', max_length=10, choices=SISTEMAS, default='agua')
    grandeza = models.CharField('Medida', max_length=20, choices=[(c, n) for c, n, _u in GRANDEZAS], default='cloro_livre')
    unidade = models.CharField('Unidade', max_length=15, blank=True, default='')
    local = models.CharField('Local', max_length=80, blank=True, default='')
    limite_min = models.DecimalField('Mínimo aceitável', max_digits=12, decimal_places=3, null=True, blank=True)
    limite_max = models.DecimalField('Máximo aceitável', max_digits=12, decimal_places=3, null=True, blank=True)
    minutos_sem_sinal = models.PositiveIntegerField(
        'Avisar sem sinal após (min)', default=15,
        help_text='Se nenhuma leitura chegar neste tempo, o sensor aparece como "sem sinal".',
    )
    ativo = models.BooleanField(default=True)
    ultimo_valor = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True, editable=False)
    ultima_leitura_em = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ['sistema', 'nome']
        constraints = [models.UniqueConstraint(fields=['organizacao', 'codigo'], name='sensor_codigo_unico_por_org')]

    def __str__(self):
        return self.nome

    def get_absolute_url(self):
        return reverse('utilidades_sensor', args=[self.pk])

    def save(self, *args, **kwargs):
        if not self.unidade:
            self.unidade = UNIDADE_PADRAO.get(self.grandeza, '')
        super().save(*args, **kwargs)

    def situacao_do_valor(self, valor):
        """'abaixo', 'acima' ou 'ok'."""
        if valor is None:
            return 'ok'
        if self.limite_min is not None and valor < self.limite_min:
            return 'abaixo'
        if self.limite_max is not None and valor > self.limite_max:
            return 'acima'
        return 'ok'

    @property
    def sem_sinal(self):
        if not self.ultima_leitura_em:
            return True
        return (timezone.now() - self.ultima_leitura_em).total_seconds() > self.minutos_sem_sinal * 60

    @property
    def situacao(self):
        """Para a cor do cartão: 'sem_sinal', 'abaixo', 'acima' ou 'ok'."""
        if self.sem_sinal:
            return 'sem_sinal'
        return self.situacao_do_valor(self.ultimo_valor)

    @property
    def faixa_texto(self):
        unidade = f' {self.unidade}' if self.unidade else ''
        minimo, maximo = self.limite_min, self.limite_max
        fmt = lambda v: f'{v.normalize():f}'.replace('.', ',')
        if minimo is not None and maximo is not None:
            return f'{fmt(minimo)} a {fmt(maximo)}{unidade}'
        if minimo is not None:
            return f'mínimo {fmt(minimo)}{unidade}'
        if maximo is not None:
            return f'máximo {fmt(maximo)}{unidade}'
        return 'sem faixa definida'


class Leitura(ModeloDaOrganizacao):
    sensor = models.ForeignKey(Sensor, on_delete=models.CASCADE, related_name='leituras')
    valor = models.DecimalField(max_digits=12, decimal_places=3)
    em = models.DateTimeField(default=timezone.now, db_index=True)
    fora_da_faixa = models.BooleanField(default=False)

    class Meta:
        ordering = ['-em']
        indexes = [models.Index(fields=['sensor', 'em'], name='leitura_sensor_em')]

    def __str__(self):
        return f'{self.sensor.codigo} {self.valor} @ {self.em:%d/%m %H:%M}'


class Alerta(ModeloDaOrganizacao):
    TIPOS = [('abaixo', 'Abaixo do mínimo'), ('acima', 'Acima do máximo')]
    STATUS = [('aberto', 'Aberto'), ('reconhecido', 'Em tratamento'), ('encerrado', 'Encerrado')]

    sensor = models.ForeignKey(Sensor, on_delete=models.CASCADE, related_name='alertas')
    tipo = models.CharField(max_length=10, choices=TIPOS)
    inicio = models.DateTimeField(default=timezone.now)
    fim = models.DateTimeField(null=True, blank=True)
    valor_extremo = models.DecimalField('Pior valor', max_digits=12, decimal_places=3)
    leituras_fora = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=12, choices=STATUS, default='aberto')
    reconhecido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    observacao = models.TextField(blank=True, default='')
    ideia = models.ForeignKey('melhoria.Ideia', on_delete=models.SET_NULL, null=True, blank=True, related_name='alertas_utilidades')

    class Meta:
        ordering = ['-inicio']

    def __str__(self):
        return f'{self.sensor} — {self.get_tipo_display()}'

    @property
    def em_curso(self):
        return self.fim is None

    @property
    def duracao_minutos(self):
        fim = self.fim or timezone.now()
        return max(0, round((fim - self.inicio).total_seconds() / 60))


class ChaveDispositivo(ModeloDaOrganizacao):
    """Chave que os aparelhos usam para mandar leituras. Só o resumo (hash) fica guardado."""

    nome = models.CharField('Nome', max_length=80, help_text='Ex.: Gateway da casa de utilidades.')
    prefixo = models.CharField(max_length=8, editable=False, db_index=True)
    resumo = models.CharField(max_length=64, editable=False)
    criada_em = models.DateTimeField(default=timezone.now)
    ultimo_uso = models.DateTimeField(null=True, blank=True)
    ativa = models.BooleanField(default=True)

    class Meta:
        ordering = ['-criada_em']

    def __str__(self):
        return f'{self.nome} ({self.prefixo}…)'

    @staticmethod
    def _resumir(chave):
        return hashlib.sha256(chave.encode()).hexdigest()

    @classmethod
    def gerar(cls, nome):
        """Cria a chave e devolve (registro, chave em texto). O texto só aparece esta vez."""
        chave = 'erp_' + secrets.token_urlsafe(24)
        registro = cls.objects.create(nome=nome, prefixo=chave[4:12], resumo=cls._resumir(chave))
        return registro, chave

    @classmethod
    def validar(cls, chave):
        """A chave ativa que confere, de qualquer organização, ou None."""
        if not chave or not chave.startswith('erp_'):
            return None
        candidata = cls.todas_as_organizacoes.filter(prefixo=chave[4:12], ativa=True).select_related('organizacao').first()
        if candidata and secrets.compare_digest(candidata.resumo, cls._resumir(chave)):
            return candidata
        return None
