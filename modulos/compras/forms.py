"""Formulário das notas de compra."""
from django import forms

from core.forms import apply_form_config, get_choice_options, SemNegativosMixin, termos_do_cliente
from core.models import Comodo, LocalArmazenamento, NotaFiscal, RockEvento, Setor


class NotaFiscalForm(SemNegativosMixin, forms.ModelForm):
    campos_nao_negativos = ('valor',)

    comodo_estoque = forms.ModelChoiceField(queryset=Comodo.objects.none(), required=False, label='Cômodo')
    rock_evento = forms.ModelChoiceField(queryset=RockEvento.objects.none(), required=False, label='Rock', empty_label='Geral')

    class Meta:
        model = NotaFiscal
        fields = [
            'descricao', 'fornecedor', 'categoria_compra', 'setor_estoque', 'comodo_estoque', 'local_estoque', 'rock_evento',
            'tipo_item', 'quantidade', 'qualidade', 'adicionar_estoque', 'cobrar_no_aluguel', 'parcelado', 'quantidade_parcelas',
            'valor', 'data_emissao', 'data_vencimento', 'status', 'data_pagamento', 'forma_pagamento', 'observacao',
        ]
        labels = {'descricao': 'Item', 'valor': 'Valor unitario'}
        widgets = {
            k: forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'})
            for k in ['data_emissao', 'data_vencimento', 'data_pagamento']
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        setores = {s.nome: s for s in Setor.objects.filter(nome__in=['Infraestrutura', 'Hotelaria', 'Rock'])}
        self.fields['setor_estoque'].choices = [(setores[n].id, setores[n].nome) for n in ['Infraestrutura', 'Hotelaria', 'Rock'] if n in setores]
        self.fields['setor_estoque'].required = False
        self.fields['comodo_estoque'].queryset = Comodo.objects.select_related('andar').order_by('andar__nome', 'nome')
        selected_comodo = None
        if self.data and self.data.get(self.add_prefix('comodo_estoque')):
            selected_comodo = Comodo.objects.filter(pk=self.data.get(self.add_prefix('comodo_estoque'))).first()
        elif self.instance and self.instance.pk and self.instance.local_estoque and self.instance.local_estoque.comodo_id:
            selected_comodo = self.instance.local_estoque.comodo
        self.fields['local_estoque'].queryset = LocalArmazenamento.objects.filter(comodo=selected_comodo).order_by('nome') if selected_comodo else LocalArmazenamento.objects.none()
        self.fields['local_estoque'].required = False
        self.fields['rock_evento'].queryset = RockEvento.objects.order_by('-data', 'nome')
        self.fields['tipo_item'] = forms.ChoiceField(choices=get_choice_options('nota_tipo_item', [('', '---'), ('Bem de Uso', 'Bem de Uso'), ('Bem Material', 'Bem Material'), ('Bem de Consumo', 'Bem de Consumo'), ('Bem de Troca', 'Bem de Troca')]), required=True)
        termos = termos_do_cliente()
        self.fields['rock_evento'].label = termos['Evento']
        self.fields['cobrar_no_aluguel'].label = 'Cobrar {no_cobranca}'.format_map(termos)
        self.fields['categoria_compra'].choices = get_choice_options('categoria_compra', [('geral', 'Geral'), ('rock', termos['Evento'])])
        self.fields['quantidade_parcelas'].min_value = 1
        self.fields['quantidade_parcelas'].label = 'Quantidade de parcelas'
        adicionar = self._get_adicionar_estoque_value()
        self.fields['setor_estoque'].required = adicionar
        self.fields['comodo_estoque'].required = adicionar
        self.fields['local_estoque'].required = adicionar
        self.fields['quantidade'].required = adicionar
        self._so_o_que_esta_ligado()
        apply_form_config(self, 'nota_fiscal_form')

    def _so_o_que_esta_ligado(self):
        """Cada módulo funciona sozinho: some o pedaço que depende de um módulo desligado.

        - sem Almoxarifado: nada de "adicionar ao estoque" (setor, cômodo, local);
        - sem Financeiro: nada de "cobrar no aluguel" (rateio);
        - sem o módulo de eventos: nada de ligar a compra a um rock.
        Notas antigas mantêm o que já tinham (o campo só sai do formulário).
        """
        from core.models import Organizacao

        ativos = Organizacao.atual().modulos_ativos
        nova = not (self.instance and self.instance.pk)
        if 'almoxarifado' not in ativos:
            for nome in ('setor_estoque', 'comodo_estoque', 'local_estoque', 'adicionar_estoque'):
                self.fields.pop(nome, None)
            self.fields['quantidade'].required = False
            if nova:
                self.instance.adicionar_estoque = False
        if 'financeiro' not in ativos:
            self.fields.pop('cobrar_no_aluguel', None)
            if nova:
                self.instance.cobrar_no_aluguel = False
        if 'rock' not in ativos:
            self.fields.pop('rock_evento', None)
            self.fields['categoria_compra'].choices = [c for c in self.fields['categoria_compra'].choices if c[0] != 'rock']

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('categoria_compra') != 'rock':
            cleaned['rock_evento'] = None
        return cleaned

    def _get_adicionar_estoque_value(self):
        if self.data:
            val = self.data.get(self.add_prefix('adicionar_estoque'))
            if val is not None:
                return val in ('on', 'true', 'True', '1')
        if self.instance and self.instance.pk:
            return bool(self.instance.adicionar_estoque)
        return True
