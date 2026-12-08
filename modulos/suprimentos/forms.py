from django import forms

from modulos.financas.models import CentroCusto, ContaContabil, Parceiro

from .models import Requisicao

DATA = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')


class RequisicaoForm(forms.ModelForm):
    class Meta:
        model = Requisicao
        fields = ['centro', 'conta', 'prioridade', 'necessaria_em', 'projeto', 'justificativa']
        widgets = {'necessaria_em': DATA, 'justificativa': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, com_melhoria=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['centro'].queryset = CentroCusto.objects.filter(ativo=True)
        self.fields['conta'].queryset = ContaContabil.objects.filter(ativa=True).exclude(grupo__in=('receita', 'deducoes'))
        if not com_melhoria:
            del self.fields['projeto']


class ItemForm(forms.Form):
    materia_prima = forms.ModelChoiceField(queryset=None, required=False, label='Matéria-prima')
    descricao = forms.CharField(label='Item', max_length=120, required=False)
    quantidade = forms.DecimalField(min_value=0.001, max_digits=12, decimal_places=3, required=False)
    unidade = forms.CharField(max_length=6, required=False, initial='un')
    preco_estimado = forms.DecimalField(label='Preço estimado', min_value=0, max_digits=12, decimal_places=4, required=False)

    def __init__(self, *args, materias=None, **kwargs):
        super().__init__(*args, **kwargs)
        if materias is None:
            del self.fields['materia_prima']
        else:
            self.fields['materia_prima'].queryset = materias

    def clean(self):
        dados = super().clean()
        materia = dados.get('materia_prima')
        if materia is not None:
            dados['descricao'] = dados.get('descricao') or materia.nome
            dados['unidade'] = materia.unidade  # a receita mede nessa unidade
            if dados.get('preco_estimado') in (None, ''):
                dados['preco_estimado'] = materia.custo_unitario
        if (dados.get('descricao') or materia) and not dados.get('quantidade'):
            self.add_error('quantidade', 'Informe a quantidade.')
        return dados


ItemFormSet = forms.formset_factory(ItemForm, extra=5, max_num=5)


class CotacaoForm(forms.Form):
    fornecedor = forms.ModelChoiceField(queryset=Parceiro.objects.filter(ativo=True).exclude(tipo='cliente'))
    prazo_entrega_dias = forms.IntegerField(label='Prazo (dias)', min_value=0, max_value=365, initial=7)
    condicao_pagamento = forms.CharField(label='Condição de pagamento', max_length=30, initial='28', help_text='28, 30/60/90 ou à vista')
    frete = forms.DecimalField(min_value=0, max_digits=12, decimal_places=2, initial=0)
    observacao = forms.CharField(label='Observação', max_length=200, required=False)


class RecebimentoForm(forms.Form):
    nota_fiscal = forms.CharField(label='Nº da nota fiscal', max_length=40)
    data = forms.DateField(label='Data da entrada', widget=DATA)
