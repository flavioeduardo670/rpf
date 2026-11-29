"""Formulários do módulo de eventos (rock): evento, itens, lotes e ingressos."""
from django import forms
from django.db.models import F

from core.forms import apply_form_config
from core.models import IngressoRock, LoteIngressoRock, Produto, RockEvento, RockItem


class RockEventoForm(forms.ModelForm):
    class Meta:
        model = RockEvento
        fields = [
            'nome',
            'tipo',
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


class RockItemForm(forms.ModelForm):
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


class LoteIngressoRockForm(forms.ModelForm):
    class Meta:
        model = LoteIngressoRock
        fields = ['nome', 'quantidade_total', 'preco']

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
    cpf = forms.CharField(max_length=14, label='CPF')
    senha = forms.CharField(label='Senha', widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))
    senha_confirmacao = forms.CharField(label='Repita a senha', widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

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
        if senha and repetida and senha != repetida:
            self.add_error('senha_confirmacao', 'As senhas não são iguais.')
        elif senha:
            try:
                password_validation.validate_password(senha, User(username=cleaned.get('email') or '', first_name=cleaned.get('nome') or ''))
            except forms.ValidationError as erro:
                self.add_error('senha', erro)
        return cleaned

    def save(self):
        """Cria o login do cliente (sem organização) e o PerfilCliente."""
        from django.contrib.auth.models import User
        from django.db import transaction

        from core.models import PerfilCliente

        dados = self.cleaned_data
        primeiro, _, resto = dados['nome'].strip().partition(' ')
        with transaction.atomic():
            usuario = User(username=dados['email'], email=dados['email'], first_name=primeiro[:150], last_name=resto[:150])
            usuario.set_password(dados['senha'])
            usuario._cliente_loja = True  # não entra em organização nenhuma (sinais de User)
            usuario.save()
            PerfilCliente.objects.create(usuario=usuario, cpf=dados['cpf'], telefone=dados['telefone'].strip())
        return usuario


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
            lambda lote: f'{lote.nome} — R$ {lote.preco:.2f}'.replace('.', ',') + f' ({lote.quantidade_disponivel} disponíveis)'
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
