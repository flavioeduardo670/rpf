"""Aparelhos da organização ligados ao sistema pela internet.

O aparelho (ex.: um ESP32 na campainha) chama ``/iot/api/sincronizar/`` de tempos
em tempos com a própria chave: conta o que aconteceu (Evento) e leva o que tem
para fazer (Comando). É sempre ele que chama, então não precisa abrir porta no
roteador. O contrato está em docs/iot.md.
"""
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.models import ModeloDaOrganizacao

from .catalogo import OPCOES_DE_TIPO, acoes_do_tipo, alerta_do_tipo, nome_do_evento

PREFIXO_CHAVE = 'iot_'
VALIDADE_DO_COMANDO = timedelta(minutes=1)
ESPERA_DA_CONFIRMACAO = timedelta(minutes=2)
TAMANHO_DO_MOTIVO = 80  # cabe inteiro numa telinha de 20x4


class Aparelho(ModeloDaOrganizacao):
    nome = models.CharField('Nome', max_length=80, help_text='Ex.: Campainha da entrada.')
    tipo = models.CharField('Tipo', max_length=20, choices=OPCOES_DE_TIPO, default='campainha')
    local = models.CharField('Local', max_length=80, blank=True, default='')
    minutos_sem_sinal = models.PositiveSmallIntegerField(
        'Sem sinal após (minutos)', default=2,
        help_text='Sem contato por esse tempo, o aparelho aparece como "sem sinal".',
    )
    ativo = models.BooleanField('Ativo', default=True, help_text='Desmarcado, o sistema recusa a chave do aparelho.')
    # Só o começo e o resumo (hash) da chave ficam guardados.
    chave_prefixo = models.CharField(max_length=8, blank=True, default='', editable=False, db_index=True)
    chave_resumo = models.CharField(max_length=64, blank=True, default='', editable=False)
    ultimo_contato = models.DateTimeField(null=True, blank=True, editable=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nome', 'id']

    def __str__(self):
        return self.nome

    def get_absolute_url(self):
        return reverse('iot_aparelho', args=[self.pk])

    @staticmethod
    def _resumir(chave):
        return hashlib.sha256(chave.encode()).hexdigest()

    def gerar_chave(self):
        """Troca a chave e devolve o texto dela, que não pode ser lido depois."""
        segredo = secrets.token_urlsafe(24)
        chave = PREFIXO_CHAVE + segredo
        self.chave_prefixo, self.chave_resumo = segredo[:8], self._resumir(chave)
        self.save(update_fields=['chave_prefixo', 'chave_resumo'])
        return chave

    @classmethod
    def da_chave(cls, chave):
        """O aparelho ativo dono da chave, de qualquer organização, ou None."""
        if not chave.startswith(PREFIXO_CHAVE):
            return None
        inicio = len(PREFIXO_CHAVE)
        candidatos = cls.todas_as_organizacoes.filter(
            chave_prefixo=chave[inicio:inicio + 8], ativo=True,
        ).select_related('organizacao')
        resumo = cls._resumir(chave)
        return next((a for a in candidatos if secrets.compare_digest(a.chave_resumo, resumo)), None)

    @property
    def sem_sinal(self):
        if self.ultimo_contato is None:
            return True
        return timezone.now() - self.ultimo_contato > timedelta(minutes=self.minutos_sem_sinal)

    @property
    def acoes(self):
        return acoes_do_tipo(self.tipo)

    @property
    def acoes_diretas(self):
        """Ações com botão próprio na tela. A do alerta só acontece ao abrir um alerta."""
        alerta = alerta_do_tipo(self.tipo)
        return {acao: rotulo for acao, rotulo in self.acoes.items() if not alerta or acao != alerta['acao']}


class Evento(ModeloDaOrganizacao):
    """Algo que o aparelho avisou (ex.: alguém apertou o botão)."""

    aparelho = models.ForeignKey(Aparelho, on_delete=models.CASCADE, related_name='eventos')
    tipo = models.CharField(max_length=40)
    # Número dado pelo aparelho: se ele reenviar o mesmo aviso, não duplica.
    identificador = models.CharField(max_length=64, blank=True, default='')
    dados = models.JSONField(default=dict, blank=True)
    em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-em', '-id']
        indexes = [
            models.Index(fields=['organizacao', '-em'], name='iot_evento_org_em'),
            models.Index(fields=['aparelho', '-em'], name='iot_evento_aparelho_em'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['aparelho', 'identificador'], condition=~models.Q(identificador=''),
                name='iot_evento_sem_repetir',
            ),
        ]

    def __str__(self):
        return f'{self.aparelho}: {self.descricao}'

    @property
    def descricao(self):
        return nome_do_evento(self.aparelho.tipo, self.tipo)


class Comando(ModeloDaOrganizacao):
    """Um pedido para o aparelho. Vale por pouco tempo: campainha não toca com atraso."""

    STATUS = [
        ('pendente', 'Aguardando o aparelho'), ('entregue', 'Entregue'),
        ('executado', 'Feito'), ('falhou', 'Falhou'), ('cancelado', 'Cancelado'),
    ]

    aparelho = models.ForeignKey(Aparelho, on_delete=models.CASCADE, related_name='comandos')
    acao = models.CharField(max_length=40)
    status = models.CharField(max_length=10, choices=STATUS, default='pendente')
    detalhe = models.CharField(max_length=200, blank=True, default='')
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    criado_em = models.DateTimeField(default=timezone.now)
    expira_em = models.DateTimeField()
    entregue_em = models.DateTimeField(null=True, blank=True)
    concluido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-criado_em', '-id']
        indexes = [models.Index(fields=['aparelho', 'status'], name='iot_comando_fila')]

    def __str__(self):
        return f'{self.aparelho}: {self.nome_da_acao}'

    @property
    def nome_da_acao(self):
        return self.aparelho.acoes.get(self.acao, self.acao)

    @property
    def situacao(self):
        """Texto do status, contando o tempo que já passou."""
        agora = timezone.now()
        if self.status == 'pendente' and self.expira_em <= agora:
            return 'Expirou: o aparelho não buscou'
        if self.status == 'entregue' and agora - self.entregue_em > ESPERA_DA_CONFIRMACAO:
            return 'Entregue, sem confirmação'
        return self.get_status_display()


class Alerta(ModeloDaOrganizacao):
    """Um chamado: o sistema toca a campainha e alguém confirma que atendeu, no botão ou na tela."""

    ATENDIDO_POR = [('botao', 'No botão'), ('sistema', 'No sistema')]

    aparelho = models.ForeignKey(Aparelho, on_delete=models.CASCADE, related_name='alertas')
    motivo = models.CharField('Motivo', max_length=TAMANHO_DO_MOTIVO)
    # Quem disparou: 'painel' ou o nome da rotina/módulo que chamar servicos.abrir_alerta().
    origem = models.CharField(max_length=30, default='painel')
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    criado_em = models.DateTimeField(default=timezone.now)
    atendido_em = models.DateTimeField(null=True, blank=True)
    atendido_como = models.CharField(max_length=10, choices=ATENDIDO_POR, blank=True, default='')
    atendido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )

    class Meta:
        ordering = ['-criado_em', '-id']
        indexes = [models.Index(fields=['aparelho', 'atendido_em'], name='iot_alerta_aberto')]

    def __str__(self):
        return f'{self.aparelho}: {self.motivo}'
