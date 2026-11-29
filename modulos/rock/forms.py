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
