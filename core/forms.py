from collections import OrderedDict
import os
import uuid
from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.utils.text import get_valid_filename
from .models import (
    ChoiceList,
    ChoiceOption,
    AcessoUsuario,
    Organizacao,
    FormFieldConfig,
    Morador,
)


def termos_do_cliente():
    """Vocabulário da organização (core/terminologia.py) para rótulos de formulário."""
    from .models import Organizacao

    return Organizacao.atual().vocabulario


def apply_form_config(form, form_key):
    configs = list(FormFieldConfig.objects.filter(form_key=form_key))
    if not configs:
        return

    config_map = {cfg.field_name: cfg for cfg in configs}
    fields = list(form.fields.items())
    for name, field in fields:
        cfg = config_map.get(name)
        if not cfg:
            continue
        if cfg.label:
            field.label = cfg.label
        if not cfg.visible:
            field.required = False
            field.widget = forms.HiddenInput()

    def sort_key(item):
        name = item[0]
        cfg = config_map.get(name)
        if cfg:
            return (0, cfg.order, name)
        return (1, 9999, name)

    form.fields = OrderedDict(sorted(form.fields.items(), key=sort_key))


def get_choice_options(list_key, default_choices):
    choice_list = ChoiceList.objects.filter(key=list_key).first()
    if not choice_list:
        return default_choices
    options = ChoiceOption.objects.filter(choice_list=choice_list, active=True).order_by('order', 'label')
    if not options.exists():
        return default_choices
    return [(opt.value, opt.label) for opt in options]


class PerfilFotoForm(forms.ModelForm):
    ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
    ALLOWED_CONTENT_TYPES = {'image/jpeg', 'image/png', 'image/webp'}
    MAX_FILE_SIZE = 2 * 1024 * 1024  # 2MB

    class Meta:
        model = Morador
        fields = ['foto_perfil']
        labels = {'foto_perfil': 'Foto de perfil'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_config(self, 'perfil_foto_form')

    def clean_foto_perfil(self):
        foto = self.cleaned_data.get('foto_perfil')
        if not foto:
            return foto

        original_name = foto.name or 'foto-perfil'
        _, ext = os.path.splitext(original_name)
        ext = ext.lower()
        if ext not in self.ALLOWED_EXTENSIONS:
            raise forms.ValidationError('Use uma imagem JPG, JPEG, PNG ou WEBP.')

        content_type = (getattr(foto, 'content_type', '') or '').lower()
        if content_type not in self.ALLOWED_CONTENT_TYPES:
            raise forms.ValidationError('O arquivo enviado nao e uma imagem valida.')

        if foto.size > self.MAX_FILE_SIZE:
            raise forms.ValidationError('A imagem deve ter no maximo 2MB.')

        nome_base = get_valid_filename(os.path.splitext(original_name)[0]) or 'foto-perfil'
        foto.name = f'{nome_base}-{uuid.uuid4().hex[:8]}{ext}'
        return foto


class CadastroForm(UserCreationForm):
    email = forms.EmailField(required=False, label='Email')

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ['username', 'email', 'password1', 'password2']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_config(self, 'cadastro_form')

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit and Organizacao.atual().pk:
            AcessoUsuario.objects.get_or_create(user=user)
        return user


class AcessoMoradorForm(forms.ModelForm):
    class Meta:
        model = Morador
        fields = [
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
            'acesso_melhoria_visualizar',
            'acesso_melhoria_editar',
            'acesso_utilidades_visualizar',
            'acesso_utilidades_editar',
            'acesso_demanda_visualizar',
            'acesso_demanda_editar',
            'acesso_producao_visualizar',
            'acesso_producao_editar',
            'acesso_financas_visualizar',
            'acesso_financas_editar',
            'acesso_suprimentos_visualizar',
            'acesso_suprimentos_editar',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_config(self, 'acesso_morador_form')


class AcessoUsuarioForm(forms.ModelForm):
    class Meta:
        model = AcessoUsuario
        fields = [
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
            'acesso_melhoria_visualizar',
            'acesso_melhoria_editar',
            'acesso_utilidades_visualizar',
            'acesso_utilidades_editar',
            'acesso_demanda_visualizar',
            'acesso_demanda_editar',
            'acesso_producao_visualizar',
            'acesso_producao_editar',
            'acesso_financas_visualizar',
            'acesso_financas_editar',
            'acesso_suprimentos_visualizar',
            'acesso_suprimentos_editar',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_config(self, 'acesso_morador_form')


class MoradorEdicaoForm(forms.ModelForm):
    class Meta:
        model = Morador
        fields = [
            'ordem_hierarquia',
            'nome',
            'apelido',
            'email',
            'codigo_quarto',
            'quarto',
            'curso',
            'funcoes',
            'ativo',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['funcoes'] = forms.ChoiceField(
            choices=get_choice_options(
                'morador_funcoes',
                [
                    ('Financeiro', 'Financeiro'),
                    ('Rock', 'Rock'),
                    ('Infraestrutura', 'Infraestrutura'),
                    ('Hotelaria', 'Hotelaria'),
                    ('Almoxarifado', 'Almoxarifado'),
                    ('Marketing', 'Marketing'),
                ],
            ),
            required=False,
            label='Funcoes',
        )
        apply_form_config(self, 'morador_edicao_form')


ATTRS_SEM_AUTOPREENCHIMENTO = {
    'autocomplete': 'new-password', 'spellcheck': 'false',
    'data-lpignore': 'true', 'data-1p-ignore': 'true', 'data-bwignore': 'true',
}
PREFIXOS_TOKEN_MERCADO_PAGO = ('APP_USR-', 'TEST-')


class OrganizacaoForm(forms.ModelForm):
    """Dados, módulos e credenciais de uma organização (Admin e tela do gestor).

    Módulos como caixas de seleção; credenciais nunca são mostradas (em branco = mantém).
    """

    modulos = forms.MultipleChoiceField(
        label='Módulos ligados', required=False, widget=forms.CheckboxSelectMultiple,
        help_text='Desmarcar tudo = pacote padrão do segmento. Pessoas fica sempre ligado.',
    )
    # Credenciais: nunca são mostradas; em branco = mantém a atual.
    # "new-password" impede o navegador de colocar aqui a senha salva de quem está logado
    # (e o login no campo de texto anterior); os data-* fazem o mesmo nos gerenciadores de senha.
    novo_mercadopago_access_token = forms.CharField(
        label='Token do Mercado Pago (Access Token de produção)', required=False, strip=True,
        widget=forms.PasswordInput(render_value=False, attrs=ATTRS_SEM_AUTOPREENCHIMENTO),
    )
    novo_mercadopago_webhook_secret = forms.CharField(
        label='Assinatura secreta do webhook do Mercado Pago', required=False, strip=True,
        widget=forms.PasswordInput(render_value=False, attrs=ATTRS_SEM_AUTOPREENCHIMENTO),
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
        # O navegador costuma pôr o login salvo no campo de texto antes de um campo de senha.
        if 'email_contato' in self.fields:
            self.fields['email_contato'].widget.attrs.update({'autocomplete': 'off', 'data-lpignore': 'true', 'data-1p-ignore': 'true'})

    def clean_novo_mercadopago_access_token(self):
        token = (self.cleaned_data.get('novo_mercadopago_access_token') or '').strip()
        if token and (not token.startswith(PREFIXOS_TOKEN_MERCADO_PAGO) or len(token) < 20 or any(c.isspace() for c in token)):
            raise forms.ValidationError(
                'Isso não parece um token do Mercado Pago (começa com APP_USR- ou TEST-). '
                'Se o navegador preencheu sozinho, apague o campo para manter o token atual.'
            )
        return token

    def clean_novo_mercadopago_webhook_secret(self):
        segredo = (self.cleaned_data.get('novo_mercadopago_webhook_secret') or '').strip()
        if segredo and (len(segredo) < 20 or any(c.isspace() for c in segredo)):
            raise forms.ValidationError(
                'Isso não parece a assinatura secreta do Mercado Pago (um código longo, sem espaços). '
                'Se o navegador preencheu sozinho, apague o campo para manter a atual.'
            )
        return segredo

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


# Rótulos do vocabulário na tela do gestor.
ROTULOS_TERMOS = {
    'membro': 'Pessoas da organização',
    'local': 'A organização (lugar)',
    'cobranca': 'Cobrança mensal',
    'evento': 'Eventos',
    'unidade': 'Unidades (quartos, setores...)',
}


class MinhaOrganizacaoForm(OrganizacaoForm):
    """O que o gestor do cliente ajusta sozinho: dados, módulos, vocabulário e Mercado Pago.

    Slug, segmento, tema e "ativa" continuam com a equipe da plataforma (Admin).
    """

    class Meta(OrganizacaoForm.Meta):
        fields = [
            'nome', 'nome_curto', 'razao_social', 'documento', 'cidade',
            'nome_recebedor_pix', 'email_contato', 'whatsapp', 'instagram', 'endereco_publico', 'modulos',
        ]

    def __init__(self, *args, **kwargs):
        from core.terminologia import CHAVES, PRESETS

        super().__init__(*args, **kwargs)
        org = self.instance
        padrao = PRESETS.get(org.segmento) or PRESETS['outro']
        ajustes = org.termos if isinstance(org.termos, dict) else {}
        self.termos_campos = []
        for chave in CHAVES:
            sing, plur, gen = padrao[chave]
            atual = ajustes.get(chave) or ['', '', '']
            nomes = (f'termo_{chave}_singular', f'termo_{chave}_plural', f'termo_{chave}_genero')
            self.fields[nomes[0]] = forms.CharField(
                label=f'{ROTULOS_TERMOS[chave]}: singular', required=False, max_length=40,
                initial=atual[0], widget=forms.TextInput(attrs={'placeholder': sing}),
            )
            self.fields[nomes[1]] = forms.CharField(
                label='plural', required=False, max_length=40,
                initial=atual[1], widget=forms.TextInput(attrs={'placeholder': plur}),
            )
            self.fields[nomes[2]] = forms.ChoiceField(
                label='gênero', required=False, initial=atual[2],
                choices=[('', f'padrão ({"masculino" if gen == "m" else "feminino"})'),
                         ('m', 'masculino (o, um)'), ('f', 'feminino (a, uma)')],
            )
            self.termos_campos.append({
                'rotulo': ROTULOS_TERMOS[chave],
                'padrao': f'{sing} / {plur}',
                'campos': [self[n] for n in nomes],
            })

    @property
    def campos_dados(self):
        return [self[nome] for nome in self.Meta.fields if nome != 'modulos']

    def clean(self):
        from core.terminologia import CHAVES, validar_termos

        cleaned = super().clean()
        termos = {}
        for chave in CHAVES:
            sing = (cleaned.get(f'termo_{chave}_singular') or '').strip()
            plur = (cleaned.get(f'termo_{chave}_plural') or '').strip()
            gen = cleaned.get(f'termo_{chave}_genero') or ''
            if not (sing or plur or gen):
                continue  # usa o padrão do segmento
            if not (sing and plur and gen):
                self.add_error(f'termo_{chave}_singular',
                               'Para trocar este termo, preencha singular, plural e gênero (ou deixe os três em branco).')
                continue
            termos[chave] = [sing.lower(), plur.lower(), gen]
        for erro in validar_termos(termos):
            self.add_error(None, erro)
        self.termos_escolhidos = termos
        return cleaned

    def save(self, commit=True):
        self.instance.termos = getattr(self, 'termos_escolhidos', self.instance.termos)
        return super().save(commit=commit)


class NovaPessoaForm(forms.Form):
    """Gestor cria o login de uma pessoa nova já dentro da própria organização."""

    nome = forms.CharField(max_length=100, label='Nome')
    username = forms.CharField(
        max_length=150, label='Login',
        help_text='Como a pessoa vai entrar. Letras, números e @ . + - _ (sem espaços).',
    )
    email = forms.EmailField(required=False, label='Email')
    senha = forms.CharField(
        label='Senha inicial', widget=forms.PasswordInput(render_value=False, attrs={'autocomplete': 'new-password'}),
        help_text='Passe para a pessoa; ela troca em "Meu perfil".',
    )
    papel = forms.ChoiceField(label='Papel', choices=[('membro', 'Membro'), ('gestor', 'Gestor (administra a organização)')])
    e_membro = forms.BooleanField(
        required=False, initial=True, label='Entra na lista de membros',
        help_text='Desmarque para um visitante (só acessa o que você liberar em Acessos).',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        termos = termos_do_cliente()
        self.fields['e_membro'].label = f'Entra na lista de {termos["membros"]}'

    def clean_username(self):
        from django.contrib.auth.validators import UnicodeUsernameValidator

        username = self.cleaned_data['username'].strip()
        UnicodeUsernameValidator()(username)
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise forms.ValidationError(
                'Esse login já existe. Escolha outro (se for a mesma pessoa de outra organização, '
                'peça à equipe da plataforma para vinculá-la).'
            )
        return username

    def clean(self):
        from django.contrib.auth import password_validation

        cleaned = super().clean()
        senha = cleaned.get('senha')
        if senha:
            usuario = get_user_model()(username=cleaned.get('username') or '', email=cleaned.get('email') or '')
            try:
                password_validation.validate_password(senha, usuario)
            except forms.ValidationError as erro:
                self.add_error('senha', erro)
        return cleaned

    def save(self):
        """Cria login + vínculo (pelo sinal de User) + membro, na organização em uso."""
        from django.db import transaction

        from .models import Vinculo

        dados = self.cleaned_data
        with transaction.atomic():
            usuario = get_user_model().objects.create_user(
                username=dados['username'], email=dados.get('email') or '', password=dados['senha'],
                first_name=dados['nome'].split(' ')[0][:150],
            )
            org = Organizacao.atual()
            vinculo, _ = Vinculo.objects.get_or_create(usuario=usuario, organizacao=org)
            if vinculo.papel != dados['papel']:
                vinculo.papel = dados['papel']
                vinculo.save(update_fields=['papel'])
            if dados.get('e_membro'):
                Morador.objects.create(nome=dados['nome'], email=dados.get('email') or None, user=usuario)
        return usuario


class _AvisaBloqueioMixin:
    """Mostra o motivo quando a conta está esperando (o backend recusa de qualquer forma)."""

    bloqueado = False

    def clean(self):
        from core.limite_login import MENSAGEM_BLOQUEIO, esta_bloqueado

        if esta_bloqueado(self.data.get('username')):
            self.bloqueado = True
            raise forms.ValidationError(MENSAGEM_BLOQUEIO, code='bloqueado')
        return super().clean()


class LoginComLimiteForm(_AvisaBloqueioMixin, AuthenticationForm):
    pass


class AdminLoginComLimiteForm(_AvisaBloqueioMixin, AdminAuthenticationForm):
    pass

class SemNegativosMixin:
    """Campos de dinheiro/quantidade que não podem ser negativos (ex.: lote a R$ -50 ou nota de -R$ 10)."""

    campos_nao_negativos = ()

    def __init__(self, *args, **kwargs):
        from django.core.validators import MinValueValidator

        super().__init__(*args, **kwargs)
        for nome in self.campos_nao_negativos:
            campo = self.fields.get(nome)
            if campo is None:
                continue
            campo.min_value = 0
            campo.validators.append(MinValueValidator(0, message='O valor não pode ser negativo.'))
            campo.widget.attrs.setdefault('min', '0')
