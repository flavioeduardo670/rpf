"""Formulários do financeiro: configuração, descontos, pendências, ajustes e contas."""
from django import forms

from core.forms import apply_form_config, SemNegativosMixin, termos_do_cliente
from core.models import (
    AjusteMorador,
    ConfiguracaoFinanceira,
    ContaCasa,
    ContaFixa,
    ContaFixaMensal,
    DescontoMensal,
    Morador,
    PendenciaMensal,
    PendenciaMensalItem,
    RockEvento,
)


class ConfiguracaoFinanceiraForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('valor_aluguel', 'valor_agua', 'valor_luz')

    class Meta:
        model = ConfiguracaoFinanceira
        fields = [
            'valor_aluguel',
            'valor_agua',
            'valor_luz',
            'conta_principal_pix',
            'conta_recebimentos_pix',
            'conta_pagamentos_pix',
        ]
        labels = {
            'valor_aluguel': 'Aluguel',
            'valor_agua': 'Conta de agua',
            'valor_luz': 'Conta de luz',
            'conta_principal_pix': 'PIX conta principal',
            'conta_recebimentos_pix': 'PIX conta de recebimentos',
            'conta_pagamentos_pix': 'PIX conta de pagamentos',
        }
        widgets = {
            'valor_aluguel': forms.NumberInput(attrs={'step': '0.01', 'min': '0'}),
            'valor_agua': forms.NumberInput(attrs={'step': '0.01', 'min': '0'}),
            'valor_luz': forms.NumberInput(attrs={'step': '0.01', 'min': '0'}),
            'conta_principal_pix': forms.TextInput(attrs={'placeholder': 'Chave PIX da conta principal'}),
            'conta_recebimentos_pix': forms.TextInput(attrs={'placeholder': 'Chave PIX para receber pagamentos'}),
            'conta_pagamentos_pix': forms.TextInput(attrs={'placeholder': 'Chave PIX da conta de pagamentos'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_config(self, 'configuracao_financeira_form')


class DescontoMensalForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('valor_total',)

    class Meta:
        model = DescontoMensal
        fields = ['valor_total']
        labels = {'valor_total': 'Desconto total do mes'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_config(self, 'desconto_mensal_form')


class PendenciaMensalForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('valor_total',)

    class Meta:
        model = PendenciaMensal
        fields = ['valor_total']
        labels = {'valor_total': 'Pendencia total do mes'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_config(self, 'pendencia_mensal_form')


class PendenciaMensalItemForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('valor',)

    class Meta:
        model = PendenciaMensalItem
        fields = ['tipo', 'valor', 'motivo']
        labels = {'tipo': 'Tipo', 'valor': 'Valor', 'motivo': 'Motivo'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['motivo'].required = False
        apply_form_config(self, 'pendencia_mensal_item_form')


class AjusteMoradorForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('valor',)

    class Meta:
        model = AjusteMorador
        fields = ['morador', 'tipo', 'valor', 'motivo']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['morador'].queryset = Morador.objects.filter(ativo=True).order_by('ordem_hierarquia', 'nome')
        self.fields['morador'].label_from_instance = lambda m: (m.apelido or m.nome)
        self.fields['motivo'].required = False
        apply_form_config(self, 'ajuste_morador_form')


class ContaFixaForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('valor',)

    class Meta:
        model = ContaFixa
        fields = ['nome', 'valor', 'ativo']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_config(self, 'conta_fixa_form')


class ContaFixaMensalForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('valor',)

    class Meta:
        model = ContaFixaMensal
        fields = ['nome', 'valor', 'ativo']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_form_config(self, 'conta_fixa_form')


class ContaCasaForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('valor',)

    class Meta:
        model = ContaCasa
        fields = ['nome', 'data_vencimento', 'mes_cobranca_aluguel', 'valor', 'forma_pagamento', 'repetir_meses_futuros', 'ativo']
        widgets = {
            'data_vencimento': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'mes_cobranca_aluguel': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
        }
        labels = {
            'data_vencimento': 'Data de vencimento',
            'forma_pagamento': 'Forma de pagamento',
            'repetir_meses_futuros': 'Repetir nos meses futuros',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['mes_cobranca_aluguel'].label = 'Mês de cobrança {no_cobranca}'.format_map(termos_do_cliente())
        apply_form_config(self, 'conta_casa_form')


class LancamentoFaturamentoForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('valor_arrecadado',)

    """Só o que entra na conta do faturamento, editado direto na página de faturamento."""

    class Meta:
        model = RockEvento
        fields = ['tipo', 'organizador', 'organizador_contato', 'comissao_percentual', 'valor_arrecadado']
