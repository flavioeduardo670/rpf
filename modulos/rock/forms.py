"""Formulários do módulo de eventos (rock): evento, itens, lotes e ingressos."""
from django import forms
from django.db.models import F

from core.forms import apply_form_config, SemNegativosMixin
from core.models import IngressoRock, LoteIngressoRock, Produto, RockEvento, RockItem


class RockEventoForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('valor_arrecadado',)

    class Meta:
        model = RockEvento
        fields = [
            'nome',
            'tipo',
            'organizador',
            'organizador_contato',
            'comissao_percentual',
            'quantidade_pessoas',
            'horario_inicio',
            'horario_fim',
            'observacoes',
            'data',
            'valor_arrecadado',
        ]
        widgets = {
            'data': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'horario_inicio': forms.TimeInput(attrs={'type': 'time'}),
            'horario_fim': forms.TimeInput(attrs={'type': 'time'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_config(self, 'rock_evento_form')


class RockItemForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('valor_unitario',)

    class Meta:
        model = RockItem
        fields = ['produto', 'quantidade', 'valor_unitario', 'observacao']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['produto'].queryset = Produto.objects.filter(descricao='Bem de Troca').order_by('nome')
        self.fields['produto'].required = True

    def clean(self):
        cleaned = super().clean()
        produto = cleaned.get('produto')
        if not produto:
            raise forms.ValidationError('Selecione um produto para o item do rock.')
        return cleaned


class IngressoRockForm(forms.ModelForm):
    lote = forms.ModelChoiceField(
        queryset=LoteIngressoRock.objects.none(),
        label='Lote',
    )

    class Meta:
        model = IngressoRock
        fields = ['nome', 'telefone', 'lote', 'quantidade_ingressos', 'status_pagamento', 'observacao']

    def __init__(self, *args, evento=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['quantidade_ingressos'].widget = forms.NumberInput(attrs={'min': '1'})
        lotes = LoteIngressoRock.objects.none()
        if evento:
            lotes = evento.lotes.filter(quantidade_total__gt=F('quantidade_vendida')).order_by('id')
        self.fields['lote'].queryset = lotes

    def clean(self):
        cleaned = super().clean()
        lote = cleaned.get('lote')
        quantidade = cleaned.get('quantidade_ingressos') or 0
        if lote and quantidade > lote.quantidade_disponivel:
            raise forms.ValidationError('Quantidade solicitada maior que o disponivel no lote.')
        return cleaned

    def save(self, commit=True):
        lote = self.cleaned_data.get('lote')
        self.instance.valor_unitario = lote.preco if lote else 0
        if lote and not self.instance.observacao:
            self.instance.observacao = f'Lote: {lote.nome}'
        return super().save(commit=commit)


class LoteIngressoRockForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('preco',)

    class Meta:
        model = LoteIngressoRock
        fields = ['nome', 'quantidade_total', 'preco', 'meia_entrada']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['quantidade_total'].widget = forms.NumberInput(attrs={'min': '1'})
        self.fields['preco'].widget = forms.NumberInput(attrs={'step': '0.01', 'min': '0'})


class CompraIngressoRockForm(forms.Form):
    lote = forms.ModelChoiceField(queryset=LoteIngressoRock.objects.none(), label='Lote')
    nome_comprador = forms.CharField(max_length=150, label='Nome')
    telefone = forms.CharField(max_length=30, required=False, label='Telefone')
    quantidade = forms.IntegerField(min_value=1, initial=1, label='Quantidade de ingressos')

    def __init__(self, *args, lotes_queryset=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['lote'].queryset = lotes_queryset or LoteIngressoRock.objects.none()

    def clean(self):
        cleaned = super().clean()
        lote = cleaned.get('lote')
        quantidade = cleaned.get('quantidade') or 0
        if lote and quantidade > lote.quantidade_disponivel:
            raise forms.ValidationError('Quantidade solicitada maior que o disponivel no lote.')
        return cleaned


# =========================
# LOJA DE INGRESSOS (clientes)
# =========================

def cpf_valido(cpf: str) -> bool:
    if len(cpf) != 11 or not cpf.isdigit() or cpf == cpf[0] * 11:
        return False
    for tamanho in (9, 10):
        soma = sum(int(cpf[i]) * (tamanho + 1 - i) for i in range(tamanho))
        digito = (soma * 10) % 11 % 10
        if digito != int(cpf[tamanho]):
            return False
    return True


class CadastroClienteForm(forms.Form):
    nome = forms.CharField(max_length=150, label='Nome completo')
    email = forms.EmailField(label='Email', help_text='É o seu login e onde chegam os ingressos.')
    telefone = forms.CharField(max_length=30, label='Telefone (WhatsApp)')
    cpf = forms.CharField(
        max_length=14, label='CPF',
        help_text='Para identificar quem compra com segurança, evitar fraudes e achar sua compra se você pedir ajuda ou reembolso.',
    )
    senha = forms.CharField(
        label='Senha (opcional)', required=False,
        help_text='Sem senha, você entra pelo link que mandamos no seu email.',
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
    )
    senha_confirmacao = forms.CharField(label='Repita a senha', required=False, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))
    aceite = forms.BooleanField(
        required=True, label='Tenho 18 anos ou mais e li e aceito os Termos de compra e a Política de privacidade.',
        error_messages={'required': 'Para criar a conta é preciso aceitar os Termos de compra e a Política de privacidade.'},
    )

    def __init__(self, *args, organizacao=None, **kwargs):
        super().__init__(*args, **kwargs)
        slug = getattr(organizacao, 'slug', '')
        if slug:
            from django.urls import reverse
            from django.utils.html import format_html

            self.fields['aceite'].label = format_html(
                'Tenho 18 anos ou mais e li e aceito os <a href="{}" target="_blank" rel="noopener">Termos de compra</a> '
                'e a <a href="{}" target="_blank" rel="noopener">Política de privacidade</a>.',
                reverse('loja_termos', kwargs={'org': slug}), reverse('loja_privacidade', kwargs={'org': slug}),
            )

    def clean_email(self):
        from django.contrib.auth.models import User

        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(username__iexact=email).exists() or User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Este email já tem cadastro. Entre com ele.')
        return email

    def clean_cpf(self):
        from core.models import PerfilCliente

        cpf = ''.join(c for c in self.cleaned_data['cpf'] if c.isdigit())
        if not cpf_valido(cpf):
            raise forms.ValidationError('CPF inválido.')
        if PerfilCliente.objects.filter(cpf=cpf).exists():
            raise forms.ValidationError('Este CPF já tem cadastro. Entre com o email cadastrado.')
        return cpf

    def clean(self):
        from django.contrib.auth import password_validation
        from django.contrib.auth.models import User

        cleaned = super().clean()
        senha, repetida = cleaned.get('senha'), cleaned.get('senha_confirmacao')
        if senha and senha != repetida:
            self.add_error('senha_confirmacao', 'As senhas não são iguais.')
        elif senha:
            try:
                password_validation.validate_password(senha, User(username=cleaned.get('email') or '', first_name=cleaned.get('nome') or ''))
            except forms.ValidationError as erro:
                self.add_error('senha', erro)
        return cleaned

    def save(self, organizacao=None):
        """Cria o login do cliente (sem organização) e o PerfilCliente."""
        from django.contrib.auth.models import User
        from django.db import transaction

        from django.utils import timezone

        from core.models import PerfilCliente
        from modulos.rock.legal import TERMOS_VERSAO

        dados = self.cleaned_data
        primeiro, _, resto = ' '.join(dados['nome'].split()).partition(' ')
        with transaction.atomic():
            usuario = User(username=dados['email'], email=dados['email'], first_name=primeiro[:150], last_name=resto[:150])
            if dados.get('senha'):
                usuario.set_password(dados['senha'])
            else:
                usuario.set_unusable_password()  # entra pelo link no email
            usuario._cliente_loja = True  # não entra em organização nenhuma (sinais de User)
            usuario.save()
            PerfilCliente.objects.create(
                usuario=usuario, cpf=dados['cpf'], telefone=dados['telefone'].strip(),
                organizacao_origem=organizacao if getattr(organizacao, 'pk', None) else None,
                termos_aceitos_em=timezone.now(), termos_versao=TERMOS_VERSAO,
            )
        return usuario


class LinkEntrarForm(forms.Form):
    email = forms.EmailField(label='Seu email')


class ContaClienteForm(forms.Form):
    """Dados salvos do cliente (preenchem as próximas compras)."""

    nome = forms.CharField(max_length=150, label='Nome completo')
    email = forms.EmailField(label='Email', help_text='É o seu login e onde chegam os ingressos.')
    telefone = forms.CharField(max_length=30, label='Telefone (WhatsApp)')
    cpf = forms.CharField(max_length=14, label='CPF')

    def __init__(self, *args, usuario=None, **kwargs):
        self.usuario = usuario
        perfil = usuario.perfil_cliente
        kwargs.setdefault('initial', {
            'nome': usuario.get_full_name(), 'email': usuario.email or usuario.username,
            'telefone': perfil.telefone, 'cpf': perfil.cpf,
        })
        super().__init__(*args, **kwargs)

    def clean_email(self):
        from django.contrib.auth.models import User

        email = self.cleaned_data['email'].strip().lower()
        outros = User.objects.exclude(pk=self.usuario.pk)
        if outros.filter(username__iexact=email).exists() or outros.filter(email__iexact=email).exists():
            raise forms.ValidationError('Este email já é de outra conta.')
        return email

    def clean_cpf(self):
        from core.models import PerfilCliente

        cpf = ''.join(c for c in self.cleaned_data['cpf'] if c.isdigit())
        if not cpf_valido(cpf):
            raise forms.ValidationError('CPF inválido.')
        if PerfilCliente.objects.filter(cpf=cpf).exclude(usuario=self.usuario).exists():
            raise forms.ValidationError('Este CPF já é de outra conta.')
        return cpf

    def save(self):
        dados = self.cleaned_data
        primeiro, _, resto = ' '.join(dados['nome'].split()).partition(' ')
        usuario = self.usuario
        usuario.first_name, usuario.last_name = primeiro[:150], resto[:150]
        usuario.username = usuario.email = dados['email']
        usuario.save(update_fields=['first_name', 'last_name', 'username', 'email'])
        perfil = usuario.perfil_cliente
        perfil.cpf, perfil.telefone = dados['cpf'], dados['telefone'].strip()
        perfil.save(update_fields=['cpf', 'telefone'])
        return usuario


class FotoPerfilForm(forms.Form):
    foto = forms.ImageField(
        label='Escolher foto', required=True,
        widget=forms.FileInput(attrs={'accept': 'image/jpeg,image/png,image/webp'}),
        error_messages={'invalid_image': 'Esse arquivo não é uma foto. Use JPG, PNG ou WEBP.', 'required': 'Escolha uma foto.'},
    )

    def clean_foto(self):
        from django.core.exceptions import ValidationError
        from core.services.foto_cliente import preparar_foto

        arquivo = self.cleaned_data['foto']
        arquivo.seek(0)
        try:
            self.foto_pronta = preparar_foto(arquivo)
        except ValidationError as erro:
            raise forms.ValidationError(erro.messages)
        return arquivo


class EntrarLojaForm(forms.Form):
    email = forms.EmailField(label='Email')
    senha = forms.CharField(label='Senha', widget=forms.PasswordInput(attrs={'autocomplete': 'current-password'}))

    def __init__(self, *args, request=None, **kwargs):
        self.request = request
        self.usuario = None
        super().__init__(*args, **kwargs)

    def clean(self):
        from django.contrib.auth import authenticate

        cleaned = super().clean()
        email, senha = (cleaned.get('email') or '').strip().lower(), cleaned.get('senha')
        if email and senha:
            from core.limite_login import MENSAGEM_BLOQUEIO, esta_bloqueado

            if esta_bloqueado(email):
                raise forms.ValidationError(MENSAGEM_BLOQUEIO)
            self.usuario = authenticate(self.request, username=email, password=senha)
            if self.usuario is None:
                raise forms.ValidationError('Email ou senha incorretos.')
        return cleaned


MAX_INGRESSOS_POR_COMPRA = 10


class CompraLojaForm(forms.Form):
    """Escolha do lote + um nome por ingresso (campos nome_1, nome_2...)."""

    lote = forms.ModelChoiceField(queryset=LoteIngressoRock.objects.none(), label='Lote', empty_label=None)

    def __init__(self, *args, evento=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.evento = evento
        self.fields['lote'].queryset = evento.lotes.filter(quantidade_total__gt=F('quantidade_vendida')).order_by('preco', 'id')
        self.fields['lote'].label_from_instance = (
            lambda lote: f'{lote.nome} — R$ {lote.preco:.2f}'.replace('.', ',')
            + (' · meia-entrada (documento na entrada)' if lote.meia_entrada else '')
            + f' ({lote.quantidade_disponivel} disponíveis)'
        )

    def clean(self):
        cleaned = super().clean()
        nomes = [
            ' '.join((self.data.get(f'nome_{i}') or '').split())[:150]
            for i in range(1, MAX_INGRESSOS_POR_COMPRA + 1)
        ]
        nomes = [nome for nome in nomes if nome]
        if not nomes:
            raise forms.ValidationError('Informe o nome de quem vai usar cada ingresso.')
        lote = cleaned.get('lote')
        if lote and len(nomes) > lote.quantidade_disponivel:
            raise forms.ValidationError(f'Só restam {lote.quantidade_disponivel} ingressos neste lote.')
        cleaned['nomes'] = nomes
        return cleaned


# =========================
# ORÇAMENTO (festa contratada)
# =========================

class OrcamentoForm(forms.ModelForm):
    class Meta:
        from core.models import Orcamento

        model = Orcamento
        fields = [
            'titulo', 'cliente_nome', 'cliente_contato', 'cliente_documento', 'data_evento', 'horario_inicio',
            'horario_fim', 'convidados', 'local', 'desconto', 'validade', 'observacoes',
        ]
        widgets = {
            'data_evento': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'validade': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'horario_inicio': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
            'horario_fim': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
            'desconto': forms.NumberInput(attrs={'step': '0.01', 'min': '0'}),
            'observacoes': forms.Textarea(attrs={'rows': 3}),
        }


class OrcamentoItemForm(forms.ModelForm):
    class Meta:
        from core.models import OrcamentoItem

        model = OrcamentoItem
        fields = ['descricao', 'quantidade', 'valor_unitario']
        widgets = {
            'quantidade': forms.NumberInput(attrs={'step': '0.01', 'min': '0.01'}),
            'valor_unitario': forms.NumberInput(attrs={'step': '0.01', 'min': '0'}),
        }
