from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.core.files.base import ContentFile
from django.db import models, transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.utils import timezone


# =====================================================
# PLATAFORMA: ORGANIZAÇÕES (CLIENTES DO ERP)
# =====================================================

class Organizacao(models.Model):
    """Um cliente do ERP (uma casa, um bar, um mercado...).

    Tudo que antes estava fixo no código com o nome da República Portão dos
    Fundos (títulos, PDFs, recebedor do PIX, assinatura dos emails) vem daqui.
    Por enquanto o sistema atende uma organização por instalação
    (``Organizacao.atual()``); o vínculo de cada registro com sua organização
    entra nos próximos passos.
    """
    SEGMENTO_CHOICES = [
        ('moradia', 'Moradia compartilhada (república, casa)'),
        ('bar', 'Bar / restaurante'),
        ('mercado', 'Mercado / varejo'),
        ('agro', 'Propriedade agrícola'),
        ('saude', 'Saúde'),
        ('industria', 'Indústria'),
        ('outro', 'Outro'),
    ]
    TEMA_CHOICES = [
        ('padrao', 'Padrão do ERP'),
        ('portao', 'República Portão dos Fundos (boneco, chopp, quadriculado)'),
        ('industria', 'Indústria (menu lateral, laranja)'),
    ]

    nome = models.CharField('Nome', max_length=120, help_text='Como a organização aparece nas telas. Ex.: República Portão dos Fundos.')
    nome_curto = models.CharField('Nome curto', max_length=30, help_text='Sigla ou apelido, usado no app instalado e em espaços pequenos. Ex.: RPF.')
    razao_social = models.CharField('Razão social', max_length=150, blank=True, default='', help_text='Nome do beneficiário em boletos e recibos. Vazio = usa o nome.')
    documento = models.CharField('CNPJ/CPF', max_length=18, blank=True, default='')
    cidade = models.CharField('Cidade', max_length=60, blank=True, default='', help_text='Usada no QR Code do PIX.')
    nome_recebedor_pix = models.CharField(
        'Nome do recebedor no PIX', max_length=25, blank=True, default='',
        help_text='Até 25 letras, sem acento. Vazio = usa o início do nome do beneficiário.',
    )
    slug = models.SlugField(unique=True, help_text='Identificador na URL (sem espaços nem acentos).')
    segmento = models.CharField(max_length=20, choices=SEGMENTO_CHOICES, default='outro')
    tema = models.CharField('Tema visual', max_length=20, choices=TEMA_CHOICES, default='padrao')
    TEMA_LOJA_CHOICES = [
        ('', 'Igual ao sistema'),
        ('por_do_samba', 'Pôr do Samba (bordô e creme)'),
    ]
    tema_loja = models.CharField(
        'Visual da loja de ingressos', max_length=30, choices=TEMA_LOJA_CHOICES, blank=True, default='',
        help_text='Cara das páginas que os clientes veem (cadastro, compra, conta, ingressos).',
    )
    termos = models.JSONField(
        'Ajustes de vocabulário', default=dict, blank=True,
        help_text=(
            'Opcional. Por padrão os termos vêm do segmento (república: morador, aluguel, rock, casa, quarto). '
            'Para trocar algum: {"membro": ["sócio", "sócios", "m"], "evento": ["festa", "festas", "f"]}. '
            'Termos: membro, local, cobranca, evento, unidade.'
        ),
    )
    modulos = models.JSONField(
        'Módulos ligados', default=list, blank=True,
        help_text='Vazio = pacote padrão do segmento. Ver core/modulos.py.',
    )
    email_contato = models.EmailField(
        'Email de contato', blank=True, default='',
        help_text='Recebe as respostas dos emails enviados aos membros (recibos).',
    )
    # Contato público (site oficial e loja de ingressos).
    whatsapp = models.CharField(
        'WhatsApp', max_length=20, blank=True, default='',
        help_text='Com DDD, só números. Ex.: 31999990000. Aparece no site (aluguel de som e luz, morar, contato).',
    )
    instagram = models.CharField('Instagram', max_length=60, blank=True, default='', help_text='Sem o @. Ex.: portaodosfundos')
    endereco_publico = models.CharField(
        'Endereço (público)', max_length=200, blank=True, default='',
        help_text='Como aparece no site. Pode ser só o bairro.',
    )
    # Cifrados (core/credenciais.py); use as propriedades mercadopago_*.
    mercadopago_access_token_cifrado = models.TextField(blank=True, default='', editable=False)
    mercadopago_webhook_secret_cifrado = models.TextField(blank=True, default='', editable=False)
    # Ligado quando alguém apaga as credenciais no Admin: daí em diante as
    # variáveis do servidor não valem para esta organização.
    ignorar_credenciais_do_servidor = models.BooleanField(default=False, editable=False)
    ativa = models.BooleanField(default=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        verbose_name = 'Organização'
        verbose_name_plural = 'Organizações'

    def __str__(self):
        return self.nome

    def clean(self):
        from core.terminologia import validar_termos

        erros = validar_termos(self.termos or {})
        if erros:
            raise ValidationError({'termos': erros})

    @property
    def remetente_email(self):
        """Remetente dos emails deste cliente: o endereço do servidor com o nome dele.

        Com um cliente só, mantém o DEFAULT_FROM_EMAIL como está configurado.
        """
        from email.utils import formataddr, parseaddr

        from django.conf import settings

        padrao = settings.DEFAULT_FROM_EMAIL
        _nome, endereco = parseaddr(padrao)
        if not self.pk or not endereco or Organizacao.objects.filter(ativa=True).count() <= 1:
            return padrao
        return formataddr((self.nome, endereco))

    @property
    def mercadopago_access_token(self):
        from core.credenciais import decifrar

        return decifrar(self.mercadopago_access_token_cifrado)

    @mercadopago_access_token.setter
    def mercadopago_access_token(self, valor):
        from core.credenciais import cifrar

        self.mercadopago_access_token_cifrado = cifrar(valor)

    @property
    def mercadopago_webhook_secret(self):
        from core.credenciais import decifrar

        return decifrar(self.mercadopago_webhook_secret_cifrado)

    @mercadopago_webhook_secret.setter
    def mercadopago_webhook_secret(self, valor):
        from core.credenciais import cifrar

        self.mercadopago_webhook_secret_cifrado = cifrar(valor)

    @property
    def modulos_ativos(self):
        """Chaves dos módulos ligados (core/modulos.py)."""
        from core.modulos import resolver_ativos

        return resolver_ativos(self.segmento, self.modulos)

    @property
    def vocabulario(self):
        """Termos do segmento com os ajustes da organização (ver core/terminologia.py)."""
        from core.terminologia import Termos

        return Termos(self.segmento, self.termos)

    @property
    def beneficiario(self):
        return self.razao_social or self.nome

    @property
    def dados_pix(self):
        """(nome do recebedor, cidade) no formato do QR Code PIX: maiúsculas, sem acento."""
        import unicodedata

        def _ascii(texto):
            return unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode('ascii').upper().strip()

        nome = _ascii(self.nome_recebedor_pix or self.beneficiario)[:25] or 'RECEBEDOR'
        cidade = _ascii(self.cidade)[:15] or 'SAO PAULO'
        return nome, cidade

    @property
    def nome_partes(self):
        """(primeira palavra, resto) para a assinatura visual: 'República' leve,
        'Portão dos Fundos' em negrito. Nome de uma palavra só fica todo em negrito."""
        partes = self.nome.split(' ', 1)
        return (partes[0], partes[1]) if len(partes) == 2 else ('', self.nome)

    @classmethod
    def atual(cls):
        """A organização do acesso em andamento.

        1. A escolhida para o usuário logado (core/organizacao_atual.py, por requisição).
        2. Sem usuário (login, webhooks, comandos): a única organização ativa, se houver só uma.
        3. Com várias e nenhuma escolhida (ex.: tela de login): a marca neutra do produto.
        """
        from django.conf import settings

        from core.organizacao_atual import organizacao_da_requisicao

        org = organizacao_da_requisicao()
        if org is not None:
            return org
        ativas = list(cls.objects.filter(ativa=True).order_by('id')[:2])
        if len(ativas) == 1:
            return ativas[0]
        return cls(nome=settings.PRODUTO_NOME, nome_curto=settings.PRODUTO_NOME, slug='', segmento='outro')


class Vinculo(models.Model):
    """Usuário (login) que participa de uma organização. Uma pessoa pode ter vários."""
    PAPEL_CHOICES = [
        ('membro', 'Membro'),
        ('gestor', 'Gestor'),
    ]

    usuario = models.ForeignKey(User, on_delete=models.CASCADE, related_name='vinculos')
    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name='vinculos')
    papel = models.CharField(max_length=20, choices=PAPEL_CHOICES, default='membro')
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['organizacao_id', 'usuario__username']
        unique_together = ('usuario', 'organizacao')
        verbose_name = 'Vínculo com organização'
        verbose_name_plural = 'Vínculos com organizações'

    def __str__(self):
        return f'{self.usuario} em {self.organizacao}'


class PerfilCliente(models.Model):
    """Cliente da loja de ingressos: compra pela internet, não é membro de nenhuma organização.

    O login é o email (User.username = email). Não tem Vinculo, então não entra
    no sistema interno; só na loja (/ingressos/<organização>/).
    """
    usuario = models.OneToOneField(User, on_delete=models.CASCADE, related_name='perfil_cliente')
    cpf = models.CharField('CPF', max_length=11, unique=True, help_text='Só números.')
    telefone = models.CharField(max_length=30, blank=True, default='')
    # Loja onde a pessoa se cadastrou (a equipe dessa organização vê o cadastro).
    organizacao_origem = models.ForeignKey(
        'Organizacao', on_delete=models.SET_NULL, null=True, blank=True, related_name='clientes_da_loja',
    )
    # Foto do perfil já reduzida (quadrada, JPEG). Fica no banco porque o disco do
    # servidor é apagado a cada deploy; são poucos KB por pessoa.
    foto = models.BinaryField(null=True, blank=True, editable=False)
    foto_atualizada_em = models.DateTimeField(null=True, blank=True, editable=False)
    # Aceite dos Termos de compra e da Política de privacidade (prova do consentimento/ciência).
    termos_aceitos_em = models.DateTimeField(null=True, blank=True, editable=False)
    termos_versao = models.CharField(max_length=20, blank=True, default='', editable=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    @property
    def tem_foto(self):
        return bool(self.foto_atualizada_em)

    class Meta:
        verbose_name = 'Cliente da loja'
        verbose_name_plural = 'Clientes da loja'

    def __str__(self):
        return f'{self.usuario.get_full_name() or self.usuario.username} ({self.usuario.username})'


@receiver(post_save, sender=User)
def vincular_usuario_novo(sender, instance, created, raw=False, **kwargs):
    """Usuário criado (cadastro, Admin, create_admin) entra na organização do acesso.

    Sem organização definida (ex.: várias ativas e nenhuma escolhida), fica sem
    vínculo e alguém vincula pelo Admin.
    """
    if not created or raw or getattr(instance, '_cliente_loja', False):
        return
    org = Organizacao.atual()
    if org.pk:
        Vinculo.objects.get_or_create(usuario=instance, organizacao=org)


# =====================================================
# PLATAFORMA: DADOS SEPARADOS POR ORGANIZAÇÃO
# =====================================================

class OrganizacaoManager(models.Manager):
    """Consulta só os registros da organização em uso (core/organizacao_atual.py).

    Sem organização em uso (comandos, webhooks, tela de login) não filtra: é o
    que permite ao webhook do PIX achar a cobrança de qualquer cliente pelo TXID.
    """

    def get_queryset(self):
        from core.organizacao_atual import organizacao_da_requisicao

        queryset = super().get_queryset()
        org = organizacao_da_requisicao()
        return queryset.filter(organizacao=org) if org is not None else queryset

    def bulk_create(self, objs, *args, **kwargs):
        # bulk_create não chama save(): preenche a organização aqui.
        objs = list(objs)
        for obj in objs:
            if obj.organizacao_id is None:
                obj.organizacao_id = obj._organizacao_do_novo_registro()
        return super().bulk_create(objs, *args, **kwargs)


class ModeloDaOrganizacao(models.Model):
    """Base de todo dado de cliente: cada registro pertence a uma organização."""

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name='+', editable=False)

    objects = OrganizacaoManager()
    # Sem filtro, para a plataforma (migrações de dados, relatórios gerais).
    todas_as_organizacoes = models.Manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.organizacao_id is None:
            self.organizacao_id = self._organizacao_do_novo_registro()
            if self.organizacao_id is None:
                raise ValueError(
                    f'{type(self).__name__} sem organização: crie dentro de um acesso de usuário '
                    'ou use core.organizacao_atual.definir_organizacao().'
                )
            update_fields = kwargs.get('update_fields')
            if update_fields is not None:
                kwargs['update_fields'] = {*update_fields, 'organizacao'}
        return super().save(*args, **kwargs)

    def validate_unique(self, exclude=None):
        # O campo organizacao não aparece nos formulários, e o Django pularia as
        # regras de "único" que o envolvem (ex.: um desconto por mês em cada
        # organização), deixando o erro estourar no banco. Checa com ele.
        if self.organizacao_id is None:
            self.organizacao_id = self._organizacao_do_novo_registro()
        if exclude:
            exclude = set(exclude) - {'organizacao'}
        return super().validate_unique(exclude=exclude)

    def _organizacao_do_novo_registro(self):
        from core.organizacao_atual import organizacao_da_requisicao

        # 1. A organização do acesso em andamento.
        org = organizacao_da_requisicao()
        if org is not None:
            return org.pk
        # 2. A do registro "pai" (ex.: a mensalidade criada pelo webhook herda a do morador).
        for campo in self._meta.concrete_fields:
            if campo.is_relation and campo.many_to_one and issubclass(campo.related_model, ModeloDaOrganizacao):
                id_pai = getattr(self, campo.attname)
                if id_pai:
                    org_id = (campo.related_model.todas_as_organizacoes
                              .filter(pk=id_pai).values_list('organizacao_id', flat=True).first())
                    if org_id:
                        return org_id
        # 3. A única organização ativa (instalação com um cliente só).
        return Organizacao.atual().pk


# =====================================================
# MÓDULO: MORADORES E MENSALIDADES
# =====================================================



class Morador(ModeloDaOrganizacao):

    # Um login pode ser membro em várias organizações, mas só uma vez em cada
    # (ver Meta.constraints). Use core.views.common.get_user_morador(user).
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='moradores'
    )

    nome = models.CharField(max_length=100)
    apelido = models.CharField(max_length=50, blank=True, null=True)
    email = models.EmailField(blank=True, null=True)
    quarto = models.CharField(max_length=100, null=True, blank=True)
    codigo_quarto = models.CharField(max_length=10, null=True, blank=True)
    peso_quarto = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    curso = models.CharField(max_length=120, blank=True, null=True)
    funcoes = models.TextField(blank=True, null=True)
    foto_perfil = models.ImageField(upload_to='perfil_fotos/', null=True, blank=True)
    ordem_hierarquia = models.PositiveIntegerField(default=0)
    ativo = models.BooleanField(default=True)
    ultima_visualizacao_os = models.DateTimeField(blank=True, null=True)

    # Permissões internas do sistema
    acesso_financeiro_visualizar = models.BooleanField(default=False)
    acesso_financeiro_editar = models.BooleanField(default=False)
    acesso_compras_visualizar = models.BooleanField(default=False)
    acesso_compras_editar = models.BooleanField(default=False)
    acesso_estoque_visualizar = models.BooleanField(default=False)
    acesso_estoque_editar = models.BooleanField(default=False)
    acesso_manutencao_visualizar = models.BooleanField(default=False)
    acesso_manutencao_editar = models.BooleanField(default=False)
    acesso_rock_visualizar = models.BooleanField(default=False)
    acesso_rock_editar = models.BooleanField(default=False)
    acesso_reunioes_visualizar = models.BooleanField(default=False)
    acesso_reunioes_editar = models.BooleanField(default=False)
    acesso_melhoria_visualizar = models.BooleanField(default=False)
    acesso_melhoria_editar = models.BooleanField(default=False)
    acesso_utilidades_visualizar = models.BooleanField(default=False)
    acesso_utilidades_editar = models.BooleanField(default=False)
    acesso_demanda_visualizar = models.BooleanField(default=False)
    acesso_demanda_editar = models.BooleanField(default=False)
    acesso_producao_visualizar = models.BooleanField(default=False)
    acesso_producao_editar = models.BooleanField(default=False)
    acesso_financas_visualizar = models.BooleanField(default=False)
    acesso_financas_editar = models.BooleanField(default=False)
    acesso_suprimentos_visualizar = models.BooleanField(default=False)
    acesso_suprimentos_editar = models.BooleanField(default=False)

    class Meta:
        ordering = ['ordem_hierarquia', 'nome']
        constraints = [
            models.UniqueConstraint(
                fields=['organizacao', 'user'], condition=models.Q(user__isnull=False),
                name='morador_um_por_login_em_cada_organizacao',
            ),
        ]

    def __str__(self):
        return self.nome



class AcessoUsuario(ModeloDaOrganizacao):
    """Permissões de quem acessa sem ser membro (ex.: visitante), por organização.

    Use core.views.common.get_acesso_usuario(user).
    """
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='acessos_usuario')
    acesso_financeiro_visualizar = models.BooleanField(default=False)
    acesso_financeiro_editar = models.BooleanField(default=False)
    acesso_compras_visualizar = models.BooleanField(default=False)
    acesso_compras_editar = models.BooleanField(default=False)
    acesso_estoque_visualizar = models.BooleanField(default=False)
    acesso_estoque_editar = models.BooleanField(default=False)
    acesso_manutencao_visualizar = models.BooleanField(default=False)
    acesso_manutencao_editar = models.BooleanField(default=False)
    acesso_rock_visualizar = models.BooleanField(default=False)
    acesso_rock_editar = models.BooleanField(default=False)
    acesso_reunioes_visualizar = models.BooleanField(default=False)
    acesso_reunioes_editar = models.BooleanField(default=False)
    acesso_melhoria_visualizar = models.BooleanField(default=False)
    acesso_melhoria_editar = models.BooleanField(default=False)
    acesso_utilidades_visualizar = models.BooleanField(default=False)
    acesso_utilidades_editar = models.BooleanField(default=False)
    acesso_demanda_visualizar = models.BooleanField(default=False)
    acesso_demanda_editar = models.BooleanField(default=False)
    acesso_producao_visualizar = models.BooleanField(default=False)
    acesso_producao_editar = models.BooleanField(default=False)
    acesso_financas_visualizar = models.BooleanField(default=False)
    acesso_financas_editar = models.BooleanField(default=False)
    acesso_suprimentos_visualizar = models.BooleanField(default=False)
    acesso_suprimentos_editar = models.BooleanField(default=False)

    class Meta:
        unique_together = ('organizacao', 'user')

    def __str__(self):
        return self.user.username


class Mensalidade(ModeloDaOrganizacao):
    """
    Representa a mensalidade que cada morador deve pagar.
    """
    morador = models.ForeignKey(Morador, on_delete=models.CASCADE)
    # Se o morador for excluído, suas mensalidades também serão

    mes_referencia = models.DateField()  # Mês referente ao pagamento
    valor = models.DecimalField(max_digits=8, decimal_places=2)  # Valor da mensalidade

    pago = models.BooleanField(default=False)  # Indica se já foi pago
    data_pagamento = models.DateField(blank=True, null=True)  # Data em que foi pago

    def __str__(self):
        return f"{self.morador.nome} - {self.mes_referencia}"


# =====================================================
# MÓDULO: FINANCEIRO (NOTAS FISCAIS)
# =====================================================

class NotaFiscal(ModeloDaOrganizacao):
    """
    Representa despesas registradas no setor financeiro.
    Pode vir de compras, manutenção ou outros setores.
    """

    # Opções de status da nota
    STATUS_CHOICES = [
        ('pendente', 'Pendente'),
        ('pago', 'Pago'),
    ]

    # Setores responsáveis pela nota
    SETOR_CHOICES = [
        ('compras', 'Compras'),
        ('manutencao', 'Manutenção'),
        ('outros', 'Outros'),
    ]

    setor = models.CharField(
        max_length=20,
        choices=SETOR_CHOICES,
        default='outros'
    )

    descricao = models.CharField(max_length=200)  # Descrição da despesa
    fornecedor = models.CharField(max_length=100)  # Nome do fornecedor
    setor_estoque = models.ForeignKey('Setor', on_delete=models.SET_NULL, null=True, blank=True)
    local_estoque = models.ForeignKey('LocalArmazenamento', on_delete=models.SET_NULL, null=True, blank=True)
    tipo_item = models.CharField(max_length=100, blank=True, null=True)
    quantidade = models.IntegerField(default=0)
    qualidade = models.CharField(max_length=100, blank=True, null=True)
    adicionar_estoque = models.BooleanField(default=True)
    cobrar_no_aluguel = models.BooleanField(default=True)
    parcelado = models.BooleanField(default=False)
    quantidade_parcelas = models.IntegerField(default=1)
    categoria_compra = models.CharField(max_length=20, default='geral')
    valor = models.DecimalField(max_digits=10, decimal_places=2)  # Valor total da nota

    data_emissao = models.DateField()  # Data em que foi emitida
    data_vencimento = models.DateField()  # Data limite para pagamento

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='pendente'
    )

    data_pagamento = models.DateField(blank=True, null=True)  # Data em que foi paga
    forma_pagamento = models.CharField(max_length=50, blank=True, null=True)
    observacao = models.TextField(blank=True, null=True)
    rock_evento = models.ForeignKey('RockEvento', on_delete=models.SET_NULL, null=True, blank=True)
    # Chave de acesso (44 dígitos) quando a compra veio do QR Code da NFC-e.
    chave_acesso = models.CharField(max_length=44, blank=True, default='', db_index=True)

    def __str__(self):
        return f"{self.descricao} - {self.fornecedor}"


class ControleDistribuicaoNFe(ModeloDaOrganizacao):
    """Onde parou a leitura da Distribuição de DF-e da Receita (notas emitidas
    para o CNPJ da república). A SEFAZ bloqueia quem consulta de novo sem
    novidade antes de 1 hora, por isso guardamos quando pode consultar."""

    cnpj = models.CharField(max_length=14)
    ult_nsu = models.CharField(max_length=15, default='000000000000000')
    max_nsu = models.CharField(max_length=15, default='000000000000000')
    ultima_consulta = models.DateTimeField(null=True, blank=True)
    proxima_consulta_apos = models.DateTimeField(null=True, blank=True)
    ultimo_status = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        unique_together = ('organizacao', 'cnpj')

    def __str__(self):
        return f'Distribuição NF-e {self.cnpj} (NSU {self.ult_nsu})'


class RockEvento(ModeloDaOrganizacao):
    """Uma operação: rock nosso, festa de terceiros (na casa ou só na plataforma) ou aluguel de equipamento.

    Faturamento (core/services/faturamento.py):
    - Nosso Rock: tudo é nosso (ingressos + valor arrecadado).
    - Aluguel da Casa: valor do aluguel + comissão sobre cada ingresso vendido.
    - Só a plataforma: só a comissão sobre cada ingresso.
    - Aluguel de equipamento: o valor do aluguel (som, canhão de luz...).
    - Festa contratada: o valor do contrato (nasce de um orçamento aprovado).
    """
    TIPO_CHOICES = [
        ('nosso', 'Nosso Rock'),
        ('aluguel', 'Aluguel da Casa'),
        ('plataforma', 'Festa de terceiros (só a plataforma)'),
        ('equipamento', 'Aluguel de equipamento'),
        ('contratada', 'Festa contratada (nós produzimos)'),
    ]
    # Tipos que vendem ingresso (aparecem na loja), de terceiros (comissão) e com valor de aluguel.
    TIPOS_COM_INGRESSO = ('nosso', 'aluguel', 'plataforma')
    TIPOS_DE_TERCEIROS = ('aluguel', 'plataforma')
    TIPOS_COM_ALUGUEL = ('aluguel', 'equipamento')
    COMISSAO_PADRAO = Decimal('1.00')

    nome = models.CharField(max_length=200)
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES)
    organizador = models.CharField(
        'Quem contratou', max_length=150, blank=True, default='',
        help_text='Organizador da festa ou cliente do aluguel (operações de terceiros).',
    )
    organizador_contato = models.CharField('Contato de quem contratou', max_length=120, blank=True, default='')
    comissao_percentual = models.DecimalField(
        'Comissão por ingresso (%)', max_digits=5, decimal_places=2, default=COMISSAO_PADRAO,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
        help_text='Festas de terceiros: quanto fica com a casa de cada ingresso vendido.',
    )
    quantidade_pessoas = models.IntegerField(default=0)
    horario_inicio = models.TimeField(null=True, blank=True)
    horario_fim = models.TimeField(null=True, blank=True)
    observacoes = models.TextField(blank=True, null=True)
    data = models.DateField()
    valor_arrecadado = models.DecimalField(
        'Valor arrecadado / do aluguel', max_digits=10, decimal_places=2, default=0,
        help_text='Nosso Rock: outras receitas (bar etc.). Aluguel da casa ou de equipamento: o valor cobrado pelo aluguel. Festa contratada: o valor do contrato.',
    )
    # Arte do rock: tema do sistema e da loja nos dias antes do rock (e no "Neste dia").
    cor_principal = models.CharField(
        'Cor principal', max_length=7, blank=True, default='', validators=[RegexValidator(r'^#[0-9a-fA-F]{6}$', 'Use uma cor no formato #RRGGBB.')],
        help_text='Faixa e destaques do tema do rock. Vazio = sem tema.',
    )
    cor_destaque = models.CharField(
        'Cor de destaque', max_length=7, blank=True, default='', validators=[RegexValidator(r'^#[0-9a-fA-F]{6}$', 'Use uma cor no formato #RRGGBB.')],
        help_text='Botões e realces (fica no lugar do dourado).',
    )
    dias_tema = models.PositiveSmallIntegerField(
        'Dias de tema antes do rock', default=7,
        help_text='Quantos dias antes o sistema e a loja usam as cores e a capa. 0 = não muda o visual.',
    )

    @property
    def cota_meia_entrada(self):
        """Lei 12.933/2013: meia-entrada garantida em 40% dos ingressos do evento."""
        from math import ceil

        total = meia = 0
        for lote in self.lotes.all():
            total += lote.quantidade_total
            if lote.meia_entrada:
                meia += lote.quantidade_total
        minimo = ceil(total * 0.4)
        return {'total': total, 'meia': meia, 'minimo': minimo, 'falta': max(minimo - meia, 0)}

    def __str__(self):
        return self.nome

    @property
    def vende_ingresso(self):
        return self.tipo in self.TIPOS_COM_INGRESSO

    @property
    def de_terceiros(self):
        return self.tipo in self.TIPOS_DE_TERCEIROS




class Orcamento(ModeloDaOrganizacao):
    """Orçamento para quando somos contratados para fazer a festa de alguém.

    Itens livres (descrição, quantidade, valor), desconto e validade; sai em PDF.
    Aprovado, vira uma operação "Festa contratada" (RockEvento) com o valor do contrato.
    """
    STATUS_CHOICES = [
        ('rascunho', 'Rascunho'),
        ('enviado', 'Enviado ao cliente'),
        ('aprovado', 'Aprovado'),
        ('recusado', 'Recusado'),
    ]

    numero = models.PositiveIntegerField('Número', editable=False)
    titulo = models.CharField('Nome da festa', max_length=200, help_text='Ex.: Aniversário de 15 anos da Ana.')
    cliente_nome = models.CharField('Cliente', max_length=150)
    cliente_contato = models.CharField('Contato do cliente', max_length=120, blank=True, default='', help_text='Telefone ou email.')
    cliente_documento = models.CharField('CPF/CNPJ do cliente', max_length=18, blank=True, default='')
    data_evento = models.DateField('Data da festa')
    horario_inicio = models.TimeField('Início', null=True, blank=True)
    horario_fim = models.TimeField('Fim', null=True, blank=True)
    convidados = models.PositiveIntegerField('Convidados', default=0)
    local = models.CharField('Local', max_length=200, blank=True, default='')
    observacoes = models.TextField('Observações', blank=True, default='', help_text='Aparece no PDF (condições, forma de pagamento...).')
    desconto = models.DecimalField('Desconto (R$)', max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(Decimal('0'))])
    validade = models.DateField('Válido até', null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='rascunho')
    rock_evento = models.OneToOneField(
        'RockEvento', on_delete=models.SET_NULL, null=True, blank=True, related_name='orcamento', editable=False,
    )
    criado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', editable=False)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-criado_em']
        unique_together = ('organizacao', 'numero')
        verbose_name = 'Orçamento'
        verbose_name_plural = 'Orçamentos'

    def __str__(self):
        return f'Orçamento {self.numero} - {self.cliente_nome}'

    def save(self, *args, **kwargs):
        if not self.numero:
            if not self.organizacao_id:
                self.organizacao = Organizacao.atual()
            ultimo = (
                Orcamento.todas_as_organizacoes.filter(organizacao_id=self.organizacao_id)
                .aggregate(maior=models.Max('numero'))['maior'] or 0
            )
            self.numero = ultimo + 1
        super().save(*args, **kwargs)

    @property
    def subtotal(self):
        return sum((item.total for item in self.itens.all()), Decimal('0.00'))

    @property
    def total(self):
        return max(self.subtotal - (self.desconto or Decimal('0.00')), Decimal('0.00'))

    @property
    def editavel(self):
        return self.status in ('rascunho', 'enviado')


class OrcamentoItem(ModeloDaOrganizacao):
    orcamento = models.ForeignKey(Orcamento, on_delete=models.CASCADE, related_name='itens')
    descricao = models.CharField('Item', max_length=200)
    quantidade = models.DecimalField(max_digits=10, decimal_places=2, default=1, validators=[MinValueValidator(Decimal('0.01'))])
    valor_unitario = models.DecimalField('Valor unitário (R$)', max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(Decimal('0'))])
    ordem = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['ordem', 'id']
        verbose_name = 'Item do orçamento'
        verbose_name_plural = 'Itens do orçamento'

    def __str__(self):
        return self.descricao

    @property
    def total(self):
        return ((self.quantidade or 0) * (self.valor_unitario or 0)).quantize(Decimal('0.01'))


class ArteRock(ModeloDaOrganizacao):
    """Arte de divulgação, foto ou vídeo (link) de um rock.

    Imagens ficam no banco já reduzidas (o disco do Render apaga a cada deploy),
    com uma miniatura para a galeria. Vídeos entram como link (Instagram, YouTube, Drive).
    """
    TIPO_CHOICES = [
        ('divulgacao', 'Arte de divulgação'),
        ('foto', 'Foto do rock'),
        ('video', 'Vídeo (link)'),
    ]

    rock_evento = models.ForeignKey('RockEvento', on_delete=models.CASCADE, related_name='artes')
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default='foto')
    titulo = models.CharField('Legenda', max_length=150, blank=True, default='')
    imagem = models.BinaryField(null=True, blank=True, editable=False)
    miniatura = models.BinaryField(null=True, blank=True, editable=False)
    largura = models.PositiveIntegerField(default=0, editable=False)
    altura = models.PositiveIntegerField(default=0, editable=False)
    link_video = models.URLField('Link do vídeo', blank=True, default='')
    capa = models.BooleanField('Capa do rock', default=False)
    ordem = models.PositiveIntegerField(default=0)
    criado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', editable=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-capa', 'ordem', '-criado_em']
        verbose_name = 'Arte do rock'
        verbose_name_plural = 'Artes do rock'

    def __str__(self):
        return self.titulo or f'{self.get_tipo_display()} de {self.rock_evento}'

    @property
    def tem_imagem(self):
        return bool(self.largura)


class NotaParcela(ModeloDaOrganizacao):
    """
    Parcelas vinculadas a uma nota fiscal.
    """

    STATUS_CHOICES = [
        ('pendente', 'Pendente'),
        ('pago', 'Pago'),
    ]

    nota = models.ForeignKey(NotaFiscal, on_delete=models.CASCADE, related_name='parcelas')
    numero = models.PositiveIntegerField()
    valor = models.DecimalField(max_digits=10, decimal_places=2)
    vencimento = models.DateField()
    mes_referencia = models.DateField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pendente')

    class Meta:
        ordering = ['vencimento', 'id']

    def __str__(self):
        return f"{self.nota.descricao} - Parcela {self.numero}"


class DescontoMensal(ModeloDaOrganizacao):
    mes_referencia = models.DateField()
    valor_total = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        unique_together = ('organizacao', 'mes_referencia')

    def __str__(self):
        return f"Desconto {self.mes_referencia.strftime('%m/%Y')}"


class PendenciaMensal(ModeloDaOrganizacao):
    mes_referencia = models.DateField()
    valor_total = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        unique_together = ('organizacao', 'mes_referencia')

    def __str__(self):
        return f"Pendencia {self.mes_referencia.strftime('%m/%Y')}"


class PendenciaMensalItem(ModeloDaOrganizacao):
    TIPO_CHOICES = [
        ('extra', 'Extra'),
        ('desconto', 'Desconto'),
    ]

    mes_referencia = models.DateField()
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default='extra')
    motivo = models.CharField(max_length=200, default='')
    descricao = models.CharField(max_length=200, blank=True, default='')
    valor = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        ordering = ['id']

    def __str__(self):
        descricao = self.motivo or self.descricao or 'Sem motivo'
        return f"{descricao} ({self.mes_referencia.strftime('%m/%Y')})"


class ParcelaRateioExclusao(ModeloDaOrganizacao):
    parcela = models.ForeignKey(NotaParcela, on_delete=models.CASCADE, related_name='rateio_exclusoes')
    morador = models.ForeignKey(Morador, on_delete=models.CASCADE)

    class Meta:
        unique_together = ('parcela', 'morador')

    def __str__(self):
        return f"Exclusao de {self.morador.nome} na parcela {self.parcela_id}"


class AjusteMorador(ModeloDaOrganizacao):
    TIPO_CHOICES = [
        ('extra', 'Extra'),
        ('desconto', 'Desconto'),
    ]

    morador = models.ForeignKey(Morador, on_delete=models.CASCADE)
    mes_referencia = models.DateField()
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES)
    valor = models.DecimalField(max_digits=10, decimal_places=2)
    motivo = models.CharField(max_length=200)

    def __str__(self):
        return f"{self.morador.nome} - {self.tipo}"


class ComprovantePagamentoMorador(ModeloDaOrganizacao):
    morador = models.ForeignKey(Morador, on_delete=models.CASCADE, related_name='comprovantes_pagamento')
    mes_referencia = models.DateField()
    arquivo = models.FileField(upload_to='comprovantes_pagamento/%Y/%m/')
    enviado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('morador', 'mes_referencia')
        ordering = ['-mes_referencia', '-enviado_em']

    def __str__(self):
        return f"{self.morador.nome} - {self.mes_referencia.strftime('%m/%Y')}"




class CobrancaAluguel(ModeloDaOrganizacao):
    STATUS_CHOICES = [
        ('aguardando_pagamento', 'Aguardando pagamento'),
        ('pago', 'Pago'),
        ('cancelado', 'Cancelado'),
    ]

    morador = models.ForeignKey(Morador, on_delete=models.CASCADE, related_name='cobrancas_aluguel')
    mes_referencia = models.DateField()
    valor = models.DecimalField(max_digits=10, decimal_places=2)
    txid = models.CharField(max_length=40, blank=True, default='', db_index=True)
    payload_pix = models.TextField(blank=True, default='')
    payment_id = models.CharField(max_length=80, blank=True, default='', db_index=True)
    qr_code = models.TextField(blank=True, default='')
    qr_code_base64 = models.TextField(blank=True, default='')
    ticket_url = models.URLField(blank=True, default='')
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='aguardando_pagamento')
    status_gateway = models.CharField(max_length=40, blank=True, default='')
    provider_payload = models.JSONField(default=dict, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    webhook_recebido_em = models.DateTimeField(blank=True, null=True)
    pago_em = models.DateTimeField(blank=True, null=True)
    # Preenchido só quando o recibo chega ao servidor de email; enquanto vazio
    # numa cobrança paga, o envio é tentado de novo.
    comprovante_enviado_em = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ['-mes_referencia', 'morador__nome']
        unique_together = ('morador', 'mes_referencia')

    def __str__(self):
        return f"Aluguel {self.morador.nome} - {self.mes_referencia.strftime('%m/%Y')}"


class NotificacaoMorador(ModeloDaOrganizacao):
    TIPO_CHOICES = [
        ('lembrete_aluguel', 'Lembrete de aluguel'),
    ]

    morador = models.ForeignKey(Morador, on_delete=models.CASCADE, related_name='notificacoes')
    mes_referencia = models.DateField()
    tipo = models.CharField(max_length=40, choices=TIPO_CHOICES, default='lembrete_aluguel')
    titulo = models.CharField(max_length=120)
    mensagem = models.TextField(blank=True, default='')
    lida = models.BooleanField(default=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-criado_em']
        unique_together = ('morador', 'mes_referencia', 'tipo')

    def __str__(self):
        return f"{self.morador.nome} - {self.titulo}"


# =====================================================
# MÓDULO: ESTOQUE
# =====================================================


class ConfiguracaoFinanceira(ModeloDaOrganizacao):
    """
    Configuracao de valores base do financeiro.
    """

    valor_aluguel = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    valor_agua = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    valor_luz = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    conta_principal_pix = models.CharField(max_length=255, blank=True, default='')
    conta_recebimentos_pix = models.CharField(max_length=255, blank=True, default='')
    conta_pagamentos_pix = models.CharField(max_length=255, blank=True, default='')
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Configuracao Financeira'
        verbose_name_plural = 'Configuracoes Financeiras'

    def __str__(self):
        return f"Aluguel: R$ {self.valor_aluguel} | PIX recebimentos: {self.conta_recebimentos_pix or '-'}"


class ContaFixa(ModeloDaOrganizacao):
    nome = models.CharField(max_length=100)
    valor = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    ativo = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.nome} - R$ {self.valor}"


class ContaFixaMensal(ModeloDaOrganizacao):
    conta_fixa = models.ForeignKey(
        ContaFixa,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='valores_mensais',
    )
    mes_referencia = models.DateField()
    nome = models.CharField(max_length=100)
    valor = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ['mes_referencia', 'nome', 'id']
        indexes = [models.Index(fields=['mes_referencia', 'ativo'])]
        verbose_name = 'Conta fixa mensal'
        verbose_name_plural = 'Contas fixas mensais'

    def __str__(self):
        return f"{self.nome} - {self.mes_referencia.strftime('%m/%Y')} - R$ {self.valor}"



class ContaCasa(ModeloDaOrganizacao):
    nome = models.CharField(max_length=100)
    data_vencimento = models.DateField()
    mes_cobranca_aluguel = models.DateField()
    valor = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    forma_pagamento = models.CharField(max_length=100, blank=True, default='')
    repetir_meses_futuros = models.BooleanField(default=False)
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ['mes_cobranca_aluguel', 'data_vencimento', 'nome', 'id']
        indexes = [
            models.Index(fields=['mes_cobranca_aluguel', 'ativo']),
            models.Index(fields=['data_vencimento']),
        ]
        verbose_name = 'Conta da casa'
        verbose_name_plural = 'Contas da casa'

    def __str__(self):
        return f"{self.nome} - {self.mes_cobranca_aluguel.strftime('%m/%Y')} - R$ {self.valor}"


class RegistroFinanceiroMensal(ModeloDaOrganizacao):
    mes_referencia = models.DateField()
    valor_aluguel = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    valor_fixas_total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_caixinha_mes = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_parcelas_mes_rateio = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    desconto_total_mes = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pendencia_total_mes = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_rateio = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_a_arrecadar = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_moradores = models.PositiveIntegerField(default=0)
    salvo_em = models.DateTimeField(auto_now=True)
    salvo_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ['-mes_referencia']
        unique_together = ('organizacao', 'mes_referencia')
        verbose_name = 'Registro financeiro mensal'
        verbose_name_plural = 'Registros financeiros mensais'

    def __str__(self):
        return f"Registro financeiro {self.mes_referencia.strftime('%m/%Y')}"


class RegistroFinanceiroMorador(ModeloDaOrganizacao):
    registro = models.ForeignKey(RegistroFinanceiroMensal, on_delete=models.CASCADE, related_name='moradores')
    morador = models.ForeignKey(Morador, on_delete=models.SET_NULL, null=True, blank=True)
    morador_nome = models.CharField(max_length=100)
    morador_apelido = models.CharField(max_length=50, blank=True, default='')
    ordem_hierarquia = models.PositiveIntegerField(default=0)
    peso_quarto = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    aluguel = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    fixas = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    fixas_detalhe = models.JSONField(default=list, blank=True)
    caixinha = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    parcelas = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    desconto = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    extra = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    valor = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        ordering = ['ordem_hierarquia', 'morador_nome']
        verbose_name = 'Registro financeiro por morador'
        verbose_name_plural = 'Registros financeiros por morador'

    @property
    def morador_label(self):
        return self.morador_apelido or self.morador_nome

    def __str__(self):
        return f"{self.morador_label} - {self.registro.mes_referencia.strftime('%m/%Y')}"

class Setor(ModeloDaOrganizacao):
    """
    Representa um setor do sistema (Compras, Manutenção etc).
    """
    nome = models.CharField(max_length=100)

    def __str__(self):
        return self.nome



class Andar(ModeloDaOrganizacao):
    nome = models.CharField(max_length=100)

    class Meta:
        ordering = ['nome']
        unique_together = ('organizacao', 'nome')

    def __str__(self):
        return self.nome


class Comodo(ModeloDaOrganizacao):
    nome = models.CharField(max_length=150, blank=True, default='')
    andar = models.ForeignKey(Andar, on_delete=models.CASCADE, related_name='comodos')

    class Meta:
        unique_together = ('nome', 'andar')
        ordering = ['andar__nome', 'nome']

    def __str__(self):
        return f"{self.nome} ({self.andar.nome})"




class LocalArmazenamento(ModeloDaOrganizacao):
    """
    Local físico onde os produtos ficam armazenados.
    """
    nome = models.CharField(max_length=100)
    descricao = models.TextField(blank=True, null=True)
    comodo = models.ForeignKey(Comodo, on_delete=models.SET_NULL, null=True, blank=True, related_name='locais')

    def __str__(self):
        return self.nome


class RockItem(ModeloDaOrganizacao):
    rock_evento = models.ForeignKey(RockEvento, on_delete=models.CASCADE, related_name='itens')
    produto = models.ForeignKey('Produto', on_delete=models.SET_NULL, null=True, blank=True)
    quantidade = models.IntegerField(default=1)
    valor_unitario = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    observacao = models.TextField(blank=True, null=True)
    consumo = models.OneToOneField('ConsumoEstoque', on_delete=models.SET_NULL, null=True, blank=True)

    def __str__(self):
        return (self.produto.nome if self.produto else 'Item')


class IngressoRock(ModeloDaOrganizacao):
    STATUS_CHOICES = [
        ('pendente', 'Pendente'),
        ('pago', 'Pago'),
        ('estornado', 'Estornado'),
    ]

    rock_evento = models.ForeignKey(RockEvento, on_delete=models.CASCADE, related_name='ingressos')
    nome = models.CharField(max_length=150)
    telefone = models.CharField(max_length=30, blank=True, null=True)
    quantidade_ingressos = models.PositiveIntegerField(default=1)
    valor_unitario = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status_pagamento = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pendente')
    observacao = models.CharField(max_length=200, blank=True, null=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    # Ingresso digital (loja): um por pessoa, com código do QR Code e entrada na portaria.
    pedido = models.ForeignKey(
        'PedidoIngressoRock', on_delete=models.SET_NULL, null=True, blank=True, related_name='ingressos',
    )
    codigo = models.CharField(max_length=32, unique=True, null=True, blank=True, editable=False)
    presente_em = models.DateTimeField('Entrou em', null=True, blank=True)

    @property
    def eh_meia_entrada(self):
        return bool(self.pedido_id and self.pedido.lote_id and self.pedido.lote.meia_entrada)

    @property
    def valor_total(self):
        return self.quantidade_ingressos * self.valor_unitario

    def __str__(self):
        return f"{self.nome} - {self.rock_evento.nome}"


class LoteIngressoRock(ModeloDaOrganizacao):
    rock_evento = models.ForeignKey(RockEvento, on_delete=models.CASCADE, related_name='lotes')
    nome = models.CharField(max_length=100)
    quantidade_total = models.PositiveIntegerField(default=0)
    quantidade_vendida = models.PositiveIntegerField(default=0)
    preco = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    meia_entrada = models.BooleanField(
        'Meia-entrada', default=False,
        help_text='Lote de meia (Lei 12.933/2013): quem compra mostra o documento do benefício na portaria.',
    )

    @property
    def quantidade_disponivel(self):
        disponivel = self.quantidade_total - self.quantidade_vendida
        return disponivel if disponivel > 0 else 0

    def __str__(self):
        return f"{self.rock_evento.nome} - {self.nome}"


class PedidoIngressoRock(ModeloDaOrganizacao):
    STATUS_CHOICES = [
        ('aguardando_pagamento', 'Aguardando pagamento'),
        ('pago', 'Pago'),
        ('estornado', 'Estornado'),
    ]
    ORIGEM_ESTORNO_CHOICES = [
        ('mercado_pago', 'Devolvido pelo sistema (Mercado Pago)'),
        ('manual', 'Devolvido por fora (PIX manual)'),
        ('painel_mercado_pago', 'Devolvido no painel do Mercado Pago'),
    ]

    rock_evento = models.ForeignKey(RockEvento, on_delete=models.CASCADE, related_name='pedidos_ingresso')
    lote = models.ForeignKey(LoteIngressoRock, on_delete=models.PROTECT, related_name='pedidos')
    usuario = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    nome_comprador = models.CharField(max_length=150)
    telefone = models.CharField(max_length=30, blank=True, null=True)
    email = models.EmailField(blank=True, default='')
    cpf = models.CharField(max_length=11, blank=True, default='')
    # Loja: um nome por ingresso; cada nome vira um IngressoRock com QR Code ao pagar.
    nomes_ingressos = models.JSONField(default=list, blank=True)
    email_enviado_em = models.DateTimeField(blank=True, null=True)
    quantidade = models.PositiveIntegerField(default=1)
    valor_total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='aguardando_pagamento')
    txid = models.CharField(max_length=40, blank=True, default='')
    payload_pix = models.TextField(blank=True, default='')
    status_gateway = models.CharField(max_length=40, blank=True, default='')
    webhook_recebido_em = models.DateTimeField(blank=True, null=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    pago_em = models.DateTimeField(blank=True, null=True)
    # Pagamento aprovado no Mercado Pago (é ele que o estorno devolve).
    payment_id = models.CharField(max_length=40, blank=True, default='')
    # Estorno: dinheiro devolvido ao comprador e ingressos cancelados.
    estornado_em = models.DateTimeField(blank=True, null=True)
    estornado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    estorno_motivo = models.CharField(max_length=200, blank=True, default='')
    estorno_origem = models.CharField(max_length=30, choices=ORIGEM_ESTORNO_CHOICES, blank=True, default='')
    estorno_id = models.CharField('Id do estorno no Mercado Pago', max_length=40, blank=True, default='')

    @property
    def pode_estornar(self):
        return self.status == 'pago'

    def __str__(self):
        return f"Pedido {self.id} - {self.nome_comprador}"


class FormFieldConfig(ModeloDaOrganizacao):
    form_key = models.CharField(max_length=100)
    field_name = models.CharField(max_length=100)
    label = models.CharField(max_length=200, blank=True)
    visible = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ('organizacao', 'form_key', 'field_name')
        ordering = ['form_key', 'order', 'field_name']

    def __str__(self):
        return f"{self.form_key}:{self.field_name}"


class ChoiceList(ModeloDaOrganizacao):
    key = models.CharField(max_length=100)
    label = models.CharField(max_length=200)

    class Meta:
        ordering = ['label', 'key']
        unique_together = ('organizacao', 'key')

    def __str__(self):
        return self.label


class ChoiceOption(ModeloDaOrganizacao):
    choice_list = models.ForeignKey(ChoiceList, on_delete=models.CASCADE, related_name='options')
    value = models.CharField(max_length=100)
    label = models.CharField(max_length=200)
    order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        unique_together = ('choice_list', 'value')
        ordering = ['order', 'label']

    def __str__(self):
        return f"{self.choice_list.key}:{self.label}"


class EventoCalendario(ModeloDaOrganizacao):
    titulo = models.CharField(max_length=200)
    data = models.DateField()
    cor = models.CharField(max_length=7, default='#ececec')
    dia_todo = models.BooleanField(default=True)
    horario = models.TimeField(blank=True, null=True)
    recorrente = models.BooleanField(default=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-data', 'titulo']

    def clean(self):
        if self.dia_todo:
            self.horario = None
        elif not self.horario:
            raise ValidationError({'horario': 'Informe o horário ou marque "Dia todo".'})

    def __str__(self):
        return f"{self.data} - {self.titulo}"


class Reuniao(ModeloDaOrganizacao):
    TIPO_CHOICES = [
        ('geral', 'Geral'),
        ('setorial', 'Setorial'),
    ]
    STATUS_CHOICES = [
        ('marcada', 'Marcada'),
        ('realizada', 'Realizada'),
        ('cancelada', 'Cancelada'),
    ]
    SETOR_CHOICES = [
        ('administrativo', 'Administrativo'),
        ('compras', 'Compras'),
        ('infraestrutura', 'Infraestrutura'),
        ('hotelaria', 'Hotelaria'),
        ('manutencao', 'Manutenção'),
        ('rock', 'Rock'),
        ('financeiro', 'Financeiro'),
        ('outros', 'Outros'),
    ]

    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default='geral')
    setor = models.CharField(max_length=30, choices=SETOR_CHOICES, blank=True, null=True)
    data = models.DateField()
    horario_marcado = models.TimeField()
    local = models.CharField(max_length=150)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='marcada')

    class Meta:
        ordering = ['-data', '-horario_marcado']

    def clean(self):
        if self.tipo == 'setorial' and not self.setor:
            raise ValidationError({'setor': 'Informe o setor para reuniões setoriais.'})
        if self.tipo == 'geral':
            self.setor = None

    def __str__(self):
        return f"Reunião {self.get_tipo_display()} - {self.data:%d/%m/%Y}"


class AtaReuniao(ModeloDaOrganizacao):
    STATUS_CHOICES = [
        ('rascunho', 'Rascunho'),
        ('registrada', 'Registrada'),
    ]

    reuniao = models.OneToOneField(Reuniao, on_delete=models.CASCADE, related_name='ata')
    numero_sequencial = models.PositiveIntegerField(editable=False)
    ano = models.PositiveIntegerField(editable=False)
    escopo_numeracao = models.CharField(max_length=40, editable=False)
    identificador_formatado = models.CharField(max_length=80, editable=False)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='rascunho')
    horario_inicio_real = models.TimeField(blank=True, null=True)
    horario_fim_real = models.TimeField(blank=True, null=True)
    texto_abertura = models.TextField(blank=True, default='')
    encerramento_texto = models.TextField(blank=True, default='')
    gerou_os = models.BooleanField(default=False)
    pdf_final = models.FileField(upload_to='atas/%Y/%m/', blank=True, null=True)
    registrada_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='atas_registradas',
    )
    registrada_em = models.DateTimeField(blank=True, null=True)
    criado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-ano', '-numero_sequencial']
        unique_together = (('organizacao', 'ano', 'escopo_numeracao', 'numero_sequencial'),)

    def _setor_identificador(self):
        if self.reuniao.tipo == 'setorial':
            return (self.reuniao.setor or 'setorial').upper()
        return self.reuniao.tipo.upper()

    def _escopo_numeracao(self):
        if self.reuniao.tipo == 'setorial':
            return f"setorial:{(self.reuniao.setor or 'setorial').lower()}"
        return self.reuniao.tipo

    def _proximo_numero(self):
        return (
            AtaReuniao.objects.filter(ano=self.ano, escopo_numeracao=self.escopo_numeracao)
            .exclude(pk=self.pk)
            .aggregate(max_num=models.Max('numero_sequencial'))
            .get('max_num') or 0
        ) + 1

    def _identificador(self):
        return f"ATA {self._setor_identificador()} {self.numero_sequencial:02d}/{self.ano}"

    def save(self, *args, **kwargs):
        if not self.ano:
            self.ano = self.reuniao.data.year

        self.escopo_numeracao = self._escopo_numeracao()

        if not self.numero_sequencial:
            self.numero_sequencial = self._proximo_numero()

        self.identificador_formatado = self._identificador()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.identificador_formatado

    @property
    def pode_editar(self):
        return self.status == 'rascunho'

    def _validar_para_registro(self):
        erros = {}
        if not self.reuniao.data:
            erros['data'] = 'Informe a data da reunião.'
        if not self.horario_inicio_real:
            erros['horario_inicio_real'] = 'Informe o horário de início real.'
        if not self.horario_fim_real:
            erros['horario_fim_real'] = 'Informe o horário de fim real.'
        if self.horario_inicio_real and self.horario_fim_real and self.horario_fim_real <= self.horario_inicio_real:
            erros['horario_fim_real'] = 'O horário de fim deve ser maior que o horário de início.'
        if not self.participantes.filter(presente=True).exists():
            erros['participantes'] = 'Inclua ao menos um participante presente.'
        if not self.topicos.filter(texto__isnull=False).exclude(texto='').exists():
            erros['topicos'] = 'Inclua ao menos um tópico.'
        if erros:
            raise ValidationError(erros)

    def _montar_pdf_final(self):
        # Import tardio para evitar import circular (services importa models).
        from core.services.pdf import gerar_pdf_texto

        linhas = [
            f"Status: {self.get_status_display()}",
            f"Data: {self.reuniao.data:%d/%m/%Y}",
            f"Local: {self.reuniao.local}",
            f"Horário real: {self.horario_inicio_real.strftime('%H:%M')} - {self.horario_fim_real.strftime('%H:%M')}",
        ]
        if self.texto_abertura:
            linhas += ["", "Abertura:", self.texto_abertura]
        linhas += ["", "Participantes:"]
        for participante in self.participantes.order_by('nome'):
            if participante.presente:
                linhas.append(f"- {participante.nome}")
        linhas += ["", "Tópicos:"]
        for topico in self.topicos.order_by('ordem', 'id'):
            for indice, parte in enumerate((topico.texto or '').splitlines() or ['']):
                linhas.append(f"{topico.ordem}. {parte}" if indice == 0 else f"   {parte}")
        linhas_5w2h = list(self.linhas_5w2h.all())
        if linhas_5w2h:
            linhas += ["", "Plano de ação (5W2H):"]
            for linha in linhas_5w2h:
                linhas.append(f"- O quê: {linha.o_que} | Quem: {linha.quem} | Onde: {linha.onde}")
                if linha.quando:
                    linhas.append(f"  Quando: {linha.quando:%d/%m/%Y}")
        if self.encerramento_texto:
            linhas += ["", "Encerramento:", self.encerramento_texto]
        return ContentFile(gerar_pdf_texto(self.identificador_formatado, linhas))

    def _gerar_os_das_linhas_5w2h(self):
        if self.gerou_os:
            return 0

        criadas = 0
        setor_os = self.reuniao.setor or 'outros'
        if setor_os not in dict(OrdemServico.SETOR_CHOICES):
            setor_os = 'outros'

        for linha in self.linhas_5w2h.filter(ordem_servico__isnull=True):
            if not linha.is_valida_para_os:
                continue

            os_criada = OrdemServico.objects.create(
                setor=setor_os,
                descricao=f"{linha.o_que}\n\nPor quê: {linha.por_que}\nComo: {linha.como}",
                observacao=f"Onde: {linha.onde}\nQuanto: {linha.quanto}",
                data_inicio=timezone.now(),
                executado_por=linha.quem,
                status='aberta',
            )
            linha.ordem_servico = os_criada
            linha.save(update_fields=['ordem_servico'])
            criadas += 1

        self.gerou_os = True
        self.save(update_fields=['gerou_os'])
        return criadas

    @transaction.atomic
    def registrar(self, registrado_por=None):
        if self.status == 'registrada':
            return 0

        self._validar_para_registro()
        quantidade_os = self._gerar_os_das_linhas_5w2h()

        # O status muda antes de montar o PDF para o documento sair como
        # "Registrada" (antes saía "Rascunho"). Tem que ser depois de gerar as
        # OS, porque as linhas 5W2H só podem ser salvas com a ata em rascunho.
        self.status = 'registrada'
        self.registrada_por = registrado_por
        self.registrada_em = timezone.now()

        pdf_content = self._montar_pdf_final()
        nome_pdf = f"ata_{self.ano}_{self.numero_sequencial:02d}.pdf"
        self.pdf_final.save(nome_pdf, pdf_content, save=False)
        self.save(update_fields=['pdf_final', 'status', 'registrada_por', 'registrada_em'])
        return quantidade_os


class AtaBloqueioEdicaoMixin(ModeloDaOrganizacao):
    class Meta:
        abstract = True

    def _validar_edicao_permitida(self):
        if self.ata_id and self.ata.status != 'rascunho':
            raise ValidationError('A edição é permitida apenas para atas em rascunho.')

    def save(self, *args, **kwargs):
        self._validar_edicao_permitida()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        self._validar_edicao_permitida()
        return super().delete(*args, **kwargs)


class AtaParticipante(AtaBloqueioEdicaoMixin):
    ata = models.ForeignKey(AtaReuniao, on_delete=models.CASCADE, related_name='participantes')
    morador = models.ForeignKey('Morador', on_delete=models.SET_NULL, null=True, blank=True)
    nome = models.CharField(max_length=150, blank=True, default='')
    presente = models.BooleanField(default=True)

    class Meta:
        ordering = ['nome']

    def __str__(self):
        return self.nome

    def save(self, *args, **kwargs):
        if self.morador and not self.nome:
            self.nome = self.morador.nome
        super().save(*args, **kwargs)


class AtaTopico(AtaBloqueioEdicaoMixin):
    ata = models.ForeignKey(AtaReuniao, on_delete=models.CASCADE, related_name='topicos')
    ordem = models.PositiveIntegerField(default=1)
    texto = models.TextField()

    class Meta:
        ordering = ['ordem', 'id']

    def __str__(self):
        return f"Tópico {self.ordem}"


class AtaLinha5W2H(AtaBloqueioEdicaoMixin):
    ata = models.ForeignKey(AtaReuniao, on_delete=models.CASCADE, related_name='linhas_5w2h')
    o_que = models.CharField(max_length=255, blank=True, default='')
    por_que = models.TextField(blank=True, default='')
    onde = models.CharField(max_length=255, blank=True, default='')
    quem = models.CharField(max_length=150, blank=True, default='')
    quando = models.DateField(blank=True, null=True)
    como = models.TextField(blank=True, default='')
    quanto = models.CharField(max_length=120, blank=True, default='')
    ordem_servico = models.OneToOneField(
        'OrdemServico',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='origem_5w2h',
    )

    @property
    def is_valida_para_os(self):
        return bool(self.o_que and self.por_que and self.onde and self.quem and self.como)


class Produto(ModeloDaOrganizacao):
    """
    Produto controlado no estoque.
    """
    nome = models.CharField(max_length=200)
    descricao = models.TextField(blank=True, null=True)

    setor = models.ForeignKey(Setor, on_delete=models.CASCADE)
    # Se o setor for excluído, os produtos também serão

    local = models.ForeignKey(
        LocalArmazenamento,
        on_delete=models.SET_NULL,
        null=True
    )
    # Se o local for excluído, o produto não será apagado

    quantidade = models.IntegerField(default=0)  # Quantidade atual em estoque
    estoque_minimo = models.IntegerField(default=0)  # Quantidade mínima aceitável

    data_cadastro = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.nome

    def estoque_baixo(self):
        """
        Retorna True se o estoque estiver abaixo ou igual ao mínimo.
        """
        return self.quantidade <= self.estoque_minimo


class MovimentacaoEstoque(ModeloDaOrganizacao):
    """
    Registra entradas e saídas de produtos.
    """

    TIPO_CHOICES = [
        ('entrada', 'Entrada'),
        ('saida', 'Saída'),
    ]

    produto = models.ForeignKey(Produto, on_delete=models.CASCADE)
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES)
    quantidade = models.IntegerField()
    data = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.produto.nome} - {self.tipo}"


class ConsumoEstoque(ModeloDaOrganizacao):
    """
    Registra consumo de produtos do estoque.
    """

    SETOR_CHOICES = [
        ('infraestrutura', 'Infraestrutura'),
        ('rock', 'Rock'),
        ('outros', 'Outros'),
    ]

    morador = models.ForeignKey(Morador, on_delete=models.CASCADE)
    produto = models.ForeignKey(Produto, on_delete=models.CASCADE)
    quantidade = models.IntegerField()
    data = models.DateField()
    setor = models.CharField(max_length=20, choices=SETOR_CHOICES, default='infraestrutura')
    rock_evento = models.ForeignKey('RockEvento', on_delete=models.SET_NULL, null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.morador.nome} - {self.produto.nome}"


# =====================================================
# MÓDULO: MANUTENÇÃO
# =====================================================

class OrdemServico(ModeloDaOrganizacao):
    """
    Representa uma Ordem de Serviço (OS).
    """

    SETOR_CHOICES = [
        ('manutencao', 'Manutencao'),
        ('infraestrutura', 'Infraestrutura'),
        ('hotelaria', 'Hotelaria'),
        ('rock', 'Rock'),
        ('outros', 'Outros'),
    ]

    STATUS_CHOICES = [
        ('aberta', 'Aberta'),
        ('andamento', 'Em andamento'),
        ('aguardando_orcamento', 'Aguardando orçamento'),
        ('nao_atendida', 'Não atendida'),
        ('finalizada', 'Finalizada'),
    ]

    numero = models.AutoField(primary_key=True)
    setor = models.CharField(max_length=20, choices=SETOR_CHOICES, default='manutencao')
    descricao = models.TextField()
    observacao = models.TextField(blank=True, null=True)
    solicitante = models.CharField(max_length=150, blank=True, default='')

    data_inicio = models.DateTimeField()
    data_fim = models.DateTimeField(blank=True, null=True)

    executado_por = models.CharField(max_length=150)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='aberta'
    )

    @property
    def executado_por_exibicao(self):
        executado_por = (self.executado_por or '').strip()
        if not executado_por:
            return '-'

        morador = Morador.objects.filter(nome=executado_por).only('apelido').first()
        if morador and morador.apelido:
            return morador.apelido
        return executado_por

    @property
    def solicitante_exibicao(self):
        return (self.solicitante or '').strip() or '-'

    # Indica se já foi gerada despesa no financeiro
    despesa_gerada = models.BooleanField(default=False)

    @property
    def valor_total(self):
        """
        Soma o valor total de todos os materiais utilizados na OS.
        """
        return sum(material.valor_total for material in self.materiais.all())

    def __str__(self):
        return f"OS #{self.numero} - {self.status}"

    def gerar_despesa(self):
        """
        Gera automaticamente uma Nota Fiscal no financeiro
        com base nos materiais utilizados na OS.
        """
        NotaFiscal.objects.create(
            setor='manutencao',
            descricao=f"Manutenção OS #{self.numero}",
            fornecedor="Setor de Manutenção",
            valor=self.valor_total,
            data_emissao=timezone.now().date(),
            data_vencimento=timezone.now().date(),
            status='pago',
            data_pagamento=timezone.now().date(),
            forma_pagamento="Interno"
        )

        self.despesa_gerada = True
        self.save()


class MaterialUtilizado(ModeloDaOrganizacao):
    """
    Representa um material utilizado em uma Ordem de Serviço.
    """

    ordem_servico = models.ForeignKey(
        OrdemServico,
        on_delete=models.CASCADE,
        related_name='materiais'
    )

    nome_material = models.CharField(max_length=200, blank=True, null=True)
    produto = models.ForeignKey(Produto, on_delete=models.SET_NULL, null=True, blank=True)
    quantidade = models.IntegerField()
    morador = models.ForeignKey(Morador, on_delete=models.SET_NULL, null=True, blank=True)
    data_consumo = models.DateField(null=True, blank=True)
    consumo = models.OneToOneField('ConsumoEstoque', on_delete=models.SET_NULL, null=True, blank=True)

    valor_unitario = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    @property
    def valor_total(self):
        """
        Calcula automaticamente o valor total do material.
        """
        return self.quantidade * self.valor_unitario

    def __str__(self):
        return f"{self.nome_material} - OS {self.ordem_servico.numero}"


class AuditoriaEvento(ModeloDaOrganizacao):
    TIPO_CHOICES = [
        ('configuracao_financeira_pix', 'Configuracao financeira PIX'),
        ('vinculo_user_morador', 'Vinculo User/Morador'),
        ('pedido_ingresso_status', 'Status de pedido de ingresso'),
    ]

    tipo = models.CharField(max_length=60, choices=TIPO_CHOICES)
    descricao = models.CharField(max_length=255)
    entidade = models.CharField(max_length=80, blank=True, default='')
    entidade_id = models.PositiveIntegerField(null=True, blank=True)
    dados = models.JSONField(blank=True, default=dict)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-criado_em', '-id']

    def __str__(self):
        return f"{self.get_tipo_display()} - {self.criado_em:%d/%m/%Y %H:%M}"


def _registrar_auditoria_evento(*, tipo, descricao, entidade='', entidade_id=None, dados=None):
    AuditoriaEvento.objects.create(
        tipo=tipo,
        descricao=descricao,
        entidade=entidade,
        entidade_id=entidade_id,
        dados=dados or {},
    )


@receiver(post_save, sender=User)
def garantir_acesso_usuario_para_user(sender, instance, created, raw=False, **kwargs):
    # Na organização do acesso em andamento (a mesma do Vínculo criado acima).
    # Sem organização definida, fica para quando alguém vincular o usuário.
    if created and not raw and not getattr(instance, '_cliente_loja', False) and Organizacao.atual().pk:
        AcessoUsuario.objects.get_or_create(user=instance)


@receiver(pre_save, sender=ConfiguracaoFinanceira)
def _cache_configuracao_financeira_pix(sender, instance, **kwargs):
    anterior = None
    if instance.pk:
        anterior = sender.objects.filter(pk=instance.pk).values(
            'conta_principal_pix',
            'conta_recebimentos_pix',
            'conta_pagamentos_pix',
        ).first()
    instance._auditoria_pix_anterior = anterior


@receiver(post_save, sender=ConfiguracaoFinanceira)
def _auditar_configuracao_financeira_pix(sender, instance, created, **kwargs):
    novo = {
        'conta_principal_pix': instance.conta_principal_pix,
        'conta_recebimentos_pix': instance.conta_recebimentos_pix,
        'conta_pagamentos_pix': instance.conta_pagamentos_pix,
    }
    anterior = getattr(instance, '_auditoria_pix_anterior', None)
    if created:
        _registrar_auditoria_evento(
            tipo='configuracao_financeira_pix',
            descricao='Configuracao financeira PIX criada.',
            entidade='ConfiguracaoFinanceira',
            entidade_id=instance.id,
            dados={'anterior': None, 'novo': novo},
        )
        return

    if anterior and anterior != novo:
        _registrar_auditoria_evento(
            tipo='configuracao_financeira_pix',
            descricao='Configuracao financeira PIX alterada.',
            entidade='ConfiguracaoFinanceira',
            entidade_id=instance.id,
            dados={'anterior': anterior, 'novo': novo},
        )


@receiver(pre_save, sender=Morador)
def _cache_vinculo_morador_user(sender, instance, **kwargs):
    user_id_anterior = None
    if instance.pk:
        user_id_anterior = sender.objects.filter(pk=instance.pk).values_list('user_id', flat=True).first()
    instance._auditoria_user_id_anterior = user_id_anterior


@receiver(post_save, sender=Morador)
def _auditar_vinculo_morador_user(sender, instance, created, **kwargs):
    if created:
        return

    user_id_anterior = getattr(instance, '_auditoria_user_id_anterior', None)
    user_id_novo = instance.user_id
    if user_id_anterior == user_id_novo:
        return

    username_anterior = User.objects.filter(id=user_id_anterior).values_list('username', flat=True).first()
    username_novo = User.objects.filter(id=user_id_novo).values_list('username', flat=True).first()

    if user_id_anterior and user_id_novo:
        descricao = 'Vinculo User/Morador alterado.'
    elif user_id_novo:
        descricao = 'User vinculado a morador.'
    else:
        descricao = 'User desvinculado de morador.'

    _registrar_auditoria_evento(
        tipo='vinculo_user_morador',
        descricao=descricao,
        entidade='Morador',
        entidade_id=instance.id,
        dados={
            'morador_id': instance.id,
            'morador_nome': instance.nome,
            'user_id_anterior': user_id_anterior,
            'username_anterior': username_anterior,
            'user_id_novo': user_id_novo,
            'username_novo': username_novo,
        },
    )


@receiver(pre_save, sender=PedidoIngressoRock)
def _cache_status_pedido_ingresso(sender, instance, **kwargs):
    status_anterior = None
    if instance.pk:
        status_anterior = sender.objects.filter(pk=instance.pk).values_list('status', flat=True).first()
    instance._auditoria_status_anterior = status_anterior


@receiver(post_save, sender=PedidoIngressoRock)
def _auditar_status_pedido_ingresso(sender, instance, created, **kwargs):
    if created:
        return

    status_anterior = getattr(instance, '_auditoria_status_anterior', None)
    status_novo = instance.status
    if not status_anterior or status_anterior == status_novo:
        return

    _registrar_auditoria_evento(
        tipo='pedido_ingresso_status',
        descricao='Status do pedido de ingresso alterado.',
        entidade='PedidoIngressoRock',
        entidade_id=instance.id,
        dados={
            'pedido_id': instance.id,
            'evento_id': instance.rock_evento_id,
            'status_anterior': status_anterior,
            'status_novo': status_novo,
        },
    )


# =====================================================
# PÁGINA INICIAL: ROLETA DE IMAGENS
# =====================================================

class SlideInicio(ModeloDaOrganizacao):
    """Imagem da roleta do título da página inicial (gerenciada pelo admin).

    Enquanto não houver nenhum slide ativo, a página usa ilustrações padrão.
    """
    titulo = models.CharField('Descrição da imagem', max_length=120, help_text='Texto alternativo, para quem não enxerga a imagem.')
    legenda = models.CharField(max_length=160, blank=True, default='', help_text='Frase curta que aparece sobre a imagem.')
    imagem = models.ImageField(upload_to='roleta/', help_text='De preferência horizontal (proporção 5:2), com pelo menos 1600 px de largura.')
    ordem = models.PositiveIntegerField(default=0)
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['ordem', 'id']
        verbose_name = 'Imagem da roleta'
        verbose_name_plural = 'Imagens da roleta (página inicial)'

    def __str__(self):
        return self.titulo
