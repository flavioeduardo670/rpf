from django import forms

from .models import Baixa, CentroCusto, ContaBancaria, ContaContabil, Orcamento, Parceiro, Titulo

DATA = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
MES = forms.DateInput(attrs={'type': 'month'}, format='%Y-%m')


class TituloForm(forms.Form):
    tipo = forms.ChoiceField(choices=Titulo.TIPOS, initial='pagar')
    parceiro = forms.ModelChoiceField(queryset=Parceiro.objects.filter(ativo=True), required=False, label='Fornecedor ou cliente')
    descricao = forms.CharField(label='Descrição', max_length=150)
    documento = forms.CharField(label='Nº da nota/documento', max_length=40, required=False)
    valor = forms.DecimalField(label='Valor total (R$)', min_value=0.01, max_digits=14, decimal_places=2)
    vencimento = forms.DateField(label='Vencimento da 1ª parcela', widget=DATA)
    parcelas = forms.IntegerField(label='Parcelas mensais', min_value=1, max_value=36, initial=1)
    competencia = forms.DateField(label='Competência', widget=DATA, required=False, help_text='Vazio = mês do vencimento.')


class RateioForm(forms.Form):
    centro = forms.ModelChoiceField(queryset=CentroCusto.objects.filter(ativo=True), required=False, label='Centro de custo')
    conta = forms.ModelChoiceField(queryset=ContaContabil.objects.filter(ativa=True), required=False, label='Conta')
    percentual = forms.DecimalField(label='%', min_value=0.01, max_value=100, max_digits=6, decimal_places=2, required=False)


RateioFormSet = forms.formset_factory(RateioForm, extra=4, max_num=4)


class BaixaForm(forms.ModelForm):
    class Meta:
        model = Baixa
        fields = ['conta_bancaria', 'data', 'valor', 'observacao']
        widgets = {'data': DATA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['conta_bancaria'].queryset = ContaBancaria.objects.filter(ativa=True)


class OrcamentoForm(forms.Form):
    conta = forms.ModelChoiceField(queryset=ContaContabil.objects.filter(ativa=True))
    mes = forms.DateField(label='Mês', widget=DATA, help_text='Qualquer dia do mês.')
    valor = forms.DecimalField(label='Valor (R$)', min_value=0, max_digits=14, decimal_places=2)
    repetir = forms.IntegerField(label='Repetir por (meses)', min_value=1, max_value=12, initial=1)


class CentroForm(forms.ModelForm):
    class Meta:
        model = CentroCusto
        fields = ['codigo', 'nome', 'tipo', 'pai', 'responsavel', 'limite_aprovacao']

    def __init__(self, *args, usuarios=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['pai'].queryset = CentroCusto.objects.filter(ativo=True)
        if usuarios is not None:
            self.fields['responsavel'].queryset = usuarios


class ContaForm(forms.ModelForm):
    class Meta:
        model = ContaContabil
        fields = ['codigo', 'nome', 'grupo']


class ParceiroForm(forms.ModelForm):
    class Meta:
        model = Parceiro
        fields = ['nome', 'documento', 'tipo', 'categoria', 'email', 'telefone']


class ContaBancariaForm(forms.ModelForm):
    class Meta:
        model = ContaBancaria
        fields = ['nome', 'saldo_inicial', 'data_saldo_inicial']
        widgets = {'data_saldo_inicial': DATA}
