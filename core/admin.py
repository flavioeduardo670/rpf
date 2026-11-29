from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.contrib.auth.models import User
from django import forms

from .models import (
    SlideInicio,
    AcessoUsuario,
    AtaLinha5W2H,
    AtaParticipante,
    AtaReuniao,
    AtaTopico,
    CobrancaAluguel,
    ConfiguracaoFinanceira,
    Morador,
    Mensalidade,
    NotaFiscal,
    Organizacao,
    Reuniao,
    Vinculo,
)


# =====================================================
# ORGANIZAÇÕES (CLIENTES DO ERP)
# =====================================================

class OrganizacaoAdminForm(forms.ModelForm):
    """Módulos como caixas de seleção, em vez de editar a lista JSON à mão."""

    modulos = forms.MultipleChoiceField(
        label='Módulos ligados', required=False, widget=forms.CheckboxSelectMultiple,
        help_text='Desmarcar tudo = pacote padrão do segmento. Pessoas fica sempre ligado.',
    )
    # Credenciais: nunca são mostradas; em branco = mantém a atual.
    novo_mercadopago_access_token = forms.CharField(
        label='Token do Mercado Pago (Access Token de produção)', required=False,
        widget=forms.PasswordInput(render_value=False, attrs={'autocomplete': 'off'}),
    )
    novo_mercadopago_webhook_secret = forms.CharField(
        label='Assinatura secreta do webhook do Mercado Pago', required=False,
        widget=forms.PasswordInput(render_value=False, attrs={'autocomplete': 'off'}),
    )
    apagar_credenciais_mercadopago = forms.BooleanField(
        label='Apagar token e assinatura do Mercado Pago', required=False,
    )

    class Meta:
        model = Organizacao
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        from core.credenciais import mascarar
        from core.modulos import opcoes_para_formulario
        from core.services.pix_gateway import url_notificacao_mercado_pago

        super().__init__(*args, **kwargs)
        org = self.instance
        self.fields['modulos'].choices = opcoes_para_formulario(org.vocabulario)
        if org.pk:
            self.initial['modulos'] = sorted(org.modulos_ativos)
        atual_token = mascarar(org.mercadopago_access_token) if org.pk else ''
        atual_segredo = 'cadastrada' if org.pk and org.mercadopago_webhook_secret else ''
        self.fields['novo_mercadopago_access_token'].help_text = (
            f'Atual: {atual_token or "nenhum"}. Deixe em branco para manter.'
        )
        url = url_notificacao_mercado_pago(org) if org.pk else ''
        self.fields['novo_mercadopago_webhook_secret'].help_text = (
            f'Atual: {atual_segredo or "nenhuma"}. No painel do Mercado Pago, cadastre o webhook '
            f'{("em " + url) if url else "(defina MERCADOPAGO_NOTIFICATION_URL no servidor)"}.'
        )

    def save(self, commit=True):
        org = super().save(commit=False)
        if self.cleaned_data.get('apagar_credenciais_mercadopago'):
            org.mercadopago_access_token = ''
            org.mercadopago_webhook_secret = ''
            # Apagar vale de verdade: não cai de volta nas variáveis do servidor.
            org.ignorar_credenciais_do_servidor = True
        else:
            if self.cleaned_data.get('novo_mercadopago_access_token'):
                org.mercadopago_access_token = self.cleaned_data['novo_mercadopago_access_token']
                org.ignorar_credenciais_do_servidor = False
            if self.cleaned_data.get('novo_mercadopago_webhook_secret'):
                org.mercadopago_webhook_secret = self.cleaned_data['novo_mercadopago_webhook_secret']
        if commit:
            org.save()
            self.save_m2m()
        return org

    def clean_modulos(self):
        from core.modulos import OBRIGATORIOS, TODOS

        escolhidos = set(self.cleaned_data.get('modulos') or [])
        if not escolhidos:
            return []
        # Guarda na ordem do registro, sempre com os obrigatórios.
        return [m for m in TODOS if m in escolhidos | OBRIGATORIOS]


class VinculoDaOrganizacaoInline(admin.TabularInline):
    model = Vinculo
    fk_name = 'organizacao'
    extra = 0
    autocomplete_fields = ('usuario',)
    verbose_name = 'Usuário'
    verbose_name_plural = 'Usuários que participam'


@admin.register(Organizacao)
class OrganizacaoAdmin(admin.ModelAdmin):
    form = OrganizacaoAdminForm
    inlines = (VinculoDaOrganizacaoInline,)
    list_display = ('nome', 'nome_curto', 'segmento', 'tema', 'ativa')
    list_filter = ('segmento', 'ativa')
    search_fields = ('nome', 'nome_curto', 'razao_social', 'documento')
    prepopulated_fields = {'slug': ('nome',)}


# =====================================================
# MORADOR
# =====================================================

@admin.register(Morador)
class MoradorAdmin(admin.ModelAdmin):

    list_display = (
        'ordem_hierarquia',
        'nome',
        'apelido',
        'quarto',
        'codigo_quarto',
        'peso_quarto',
        'curso',
        'funcoes',
        'ativo',
        'acesso_financeiro_visualizar',
        'acesso_financeiro_editar',
        'acesso_compras_visualizar',
        'acesso_compras_editar',
        'acesso_estoque_visualizar',
        'acesso_estoque_editar',
        'acesso_manutencao_visualizar',
        'acesso_manutencao_editar',
        'acesso_rock_visualizar',
        'acesso_rock_editar',
        'acesso_reunioes_visualizar',
        'acesso_reunioes_editar',
    )

    list_filter = (
        'ativo',
        'acesso_financeiro_visualizar',
        'acesso_financeiro_editar',
        'acesso_compras_visualizar',
        'acesso_compras_editar',
        'acesso_estoque_visualizar',
        'acesso_estoque_editar',
        'acesso_manutencao_visualizar',
        'acesso_manutencao_editar',
        'acesso_rock_visualizar',
        'acesso_rock_editar',
        'acesso_reunioes_visualizar',
        'acesso_reunioes_editar',
    )

    search_fields = ('nome', 'apelido', 'email')

    fieldsets = (
        ('Dados Pessoais', {
            'fields': (
                'ordem_hierarquia',
                'nome',
                'apelido',
                'email',
                'quarto',
                'codigo_quarto',
                'peso_quarto',
                'curso',
                'funcoes',
                'ativo',
            )
        }),
        ('Permissoes de Acesso', {
            'fields': (
                'acesso_financeiro_visualizar',
                'acesso_financeiro_editar',
                'acesso_compras_visualizar',
                'acesso_compras_editar',
                'acesso_estoque_visualizar',
                'acesso_estoque_editar',
                'acesso_manutencao_visualizar',
                'acesso_manutencao_editar',
                'acesso_rock_visualizar',
                'acesso_rock_editar',
                'acesso_reunioes_visualizar',
                'acesso_reunioes_editar',
            )
        }),
    )

    ordering = ('ordem_hierarquia', 'nome')


# =====================================================
# OUTROS MODELS
# =====================================================

admin.site.register(Mensalidade)
admin.site.register(NotaFiscal)


@admin.register(Reuniao)
class ReuniaoAdmin(admin.ModelAdmin):
    list_display = ('id', 'tipo', 'setor', 'data', 'horario_marcado', 'local', 'status')
    list_filter = ('tipo', 'setor', 'status', 'data')
    search_fields = ('local',)
    ordering = ('-data', '-horario_marcado')


class AtaParticipanteInline(admin.TabularInline):
    model = AtaParticipante
    extra = 0
    autocomplete_fields = ('morador',)
    fields = ('morador', 'nome', 'presente')


class AtaTopicoInline(admin.StackedInline):
    model = AtaTopico
    extra = 0
    fields = ('ordem', 'texto')
    ordering = ('ordem', 'id')


class AtaLinha5W2HInline(admin.TabularInline):
    model = AtaLinha5W2H
    extra = 0
    fields = ('o_que', 'por_que', 'quem', 'quando', 'onde', 'como', 'quanto', 'ordem_servico')
    readonly_fields = ('ordem_servico',)


@admin.register(AtaReuniao)
class AtaReuniaoAdmin(admin.ModelAdmin):
    list_display = (
        'identificador_formatado',
        'reuniao',
        'numero_sequencial',
        'ano',
        'escopo_numeracao',
        'horario_inicio_real',
        'horario_fim_real',
        'criado_por',
        'criado_em',
    )
    list_filter = ('ano', 'escopo_numeracao', 'criado_em')
    search_fields = ('identificador_formatado', 'reuniao__local', 'reuniao__setor')
    autocomplete_fields = ('reuniao', 'criado_por')
    ordering = ('-ano', '-numero_sequencial')
    inlines = (AtaParticipanteInline, AtaTopicoInline, AtaLinha5W2HInline)


@admin.register(CobrancaAluguel)
class CobrancaAluguelAdmin(admin.ModelAdmin):
    list_display = (
        'morador',
        'mes_referencia',
        'valor',
        'status',
        'status_gateway',
        'txid',
        'criado_em',
        'pago_em',
    )
    list_filter = ('status', 'status_gateway', 'mes_referencia')
    search_fields = ('morador__nome', 'morador__apelido', 'txid')
    readonly_fields = (
        'txid',
        'payload_pix',
        'status_gateway',
        'provider_payload',
        'criado_em',
        'atualizado_em',
        'webhook_recebido_em',
        'pago_em',
    )
    autocomplete_fields = ('morador',)
    ordering = ('-mes_referencia', 'morador__nome')

@admin.register(ConfiguracaoFinanceira)
class ConfiguracaoFinanceiraAdmin(admin.ModelAdmin):
    list_display = (
        'valor_aluguel',
        'valor_agua',
        'valor_luz',
        'conta_principal_pix',
        'conta_recebimentos_pix',
        'conta_pagamentos_pix',
        'atualizado_em',
    )
    fieldsets = (
        ('Valores base', {'fields': ('valor_aluguel', 'valor_agua', 'valor_luz')}),
        (
            'Contas da casa (PIX)',
            {
                'fields': (
                    'conta_principal_pix',
                    'conta_recebimentos_pix',
                    'conta_pagamentos_pix',
                )
            },
        ),
    )


# Re-registra o User com formulario que permite vincular Morador.
try:
    admin.site.unregister(User)
except admin.sites.NotRegistered:
    pass


class UserAdminCreationForm(UserCreationForm):
    perfil_tipo = forms.ChoiceField(
        choices=[('visitante', 'Visitante de fora'), ('morador', 'Morador')],
        initial='visitante',
        label='Tipo de perfil',
    )
    morador = forms.ModelChoiceField(
        queryset=Morador.objects.none(),
        required=False,
        label='Morador vinculado',
        help_text='Selecione um morador apenas quando o tipo for Morador.',
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['morador'].queryset = Morador.objects.filter(user__isnull=True).order_by('ordem_hierarquia', 'nome')

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('perfil_tipo') == 'morador' and not cleaned_data.get('morador'):
            self.add_error('morador', 'Selecione um morador para vincular este usuario.')
        return cleaned_data


class UserAdminChangeForm(UserChangeForm):
    perfil_tipo = forms.ChoiceField(
        choices=[('visitante', 'Visitante de fora'), ('morador', 'Morador')],
        initial='visitante',
        label='Tipo de perfil',
    )
    morador = forms.ModelChoiceField(
        queryset=Morador.objects.none(),
        required=False,
        label='Morador vinculado',
        help_text='Selecione um morador apenas quando o tipo for Morador.',
    )

    class Meta(UserChangeForm.Meta):
        model = User
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        morador_atual = Morador.objects.filter(user=self.instance).first() if self.instance.pk else None

        queryset = Morador.objects.filter(user__isnull=True)
        if morador_atual:
            queryset = Morador.objects.filter(pk=morador_atual.pk) | queryset
            self.initial['perfil_tipo'] = 'morador'
            self.initial['morador'] = morador_atual
        self.fields['morador'].queryset = queryset.order_by('ordem_hierarquia', 'nome')

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('perfil_tipo') == 'morador' and not cleaned_data.get('morador'):
            self.add_error('morador', 'Selecione um morador para vincular este usuario.')
        return cleaned_data


class VinculoDoUsuarioInline(admin.TabularInline):
    model = Vinculo
    fk_name = 'usuario'
    extra = 0
    verbose_name = 'Organização'
    verbose_name_plural = 'Organizações de que participa'


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    add_form = UserAdminCreationForm
    form = UserAdminChangeForm
    inlines = (VinculoDoUsuarioInline,)
    list_display = ('username', 'email', 'is_staff', 'is_superuser', 'tipo_cadastro')

    fieldsets = BaseUserAdmin.fieldsets + (
        ('Vinculo com a casa', {'fields': ('perfil_tipo', 'morador')}),
    )
    add_fieldsets = (
        (
            None,
            {
                'classes': ('wide',),
                'fields': ('username', 'email', 'perfil_tipo', 'morador', 'password1', 'password2'),
            },
        ),
    )

    @admin.display(description='Tipo')
    def tipo_cadastro(self, obj):
        return 'Morador' if Morador.objects.filter(user=obj).exists() else 'Visitante'

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        AcessoUsuario.objects.get_or_create(user=obj)

        perfil_tipo = form.cleaned_data.get('perfil_tipo')
        morador_selecionado = form.cleaned_data.get('morador')

        morador_atual = Morador.objects.filter(user=obj).first()

        if perfil_tipo == 'visitante':
            if morador_atual:
                morador_atual.user = None
                morador_atual.save(update_fields=['user'])
            return

        if morador_atual and (not morador_selecionado or morador_atual.pk != morador_selecionado.pk):
            morador_atual.user = None
            morador_atual.save(update_fields=['user'])

        if morador_selecionado:
            morador_selecionado.user = obj
            morador_selecionado.save(update_fields=['user'])


@admin.register(SlideInicio)
class SlideInicioAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'legenda', 'ordem', 'ativo')
    list_editable = ('ordem', 'ativo')
    search_fields = ('titulo', 'legenda')
