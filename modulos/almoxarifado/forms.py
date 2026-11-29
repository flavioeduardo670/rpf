"""Formulários do almoxarifado: produto, movimentação e consumo de estoque."""
from django import forms
from django.db.models import Case, IntegerField, When

from core.forms import apply_form_config, get_choice_options
from core.models import Comodo, ConsumoEstoque, LocalArmazenamento, Morador, MovimentacaoEstoque, Produto, RockEvento, Setor


class ProdutoForm(forms.ModelForm):
    comodo = forms.ModelChoiceField(
        queryset=Comodo.objects.none(),
        required=False,
        label='Cômodo',
    )

    class Meta:
        model = Produto
        fields = ['nome', 'descricao', 'setor', 'local', 'quantidade', 'estoque_minimo']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['local'].required = False
        self.fields['descricao'] = forms.ChoiceField(
            choices=get_choice_options(
                'produto_descricao',
                [
                    ('', '---'),
                    ('Bem de Uso', 'Bem de Uso'),
                    ('Bem de Consumo', 'Bem de Consumo'),
                    ('Bem de Troca', 'Bem de Troca'),
                ],
            ),
            required=False,
        )
        if self.data:
            descricao_key = self.add_prefix('descricao')
            descricao_val = self.data.get(descricao_key)
            if descricao_val:
                escolhas = {choice[0] for choice in self.fields['descricao'].choices}
                if descricao_val not in escolhas:
                    self.fields['descricao'].choices.append((descricao_val, descricao_val))
        self.fields['descricao'].widget.attrs.update({'style': 'min-height:34px;'})

        setor_nomes = ['Infraestrutura', 'Hotelaria', 'Rock', 'Estoque']
        setor_qs = Setor.objects.filter(nome__in=setor_nomes)
        if setor_qs.exists():
            setor_ordem = Case(
                *[When(nome=nome, then=pos) for pos, nome in enumerate(setor_nomes)],
                output_field=IntegerField(),
            )
            self.fields['setor'].queryset = setor_qs.order_by(setor_ordem)

        self.fields['comodo'].queryset = Comodo.objects.select_related('andar').order_by('andar__nome', 'nome')
        selected_comodo = None
        if self.data:
            comodo_val = self.data.get(self.add_prefix('comodo'))
            if comodo_val:
                selected_comodo = Comodo.objects.filter(pk=comodo_val).first()
        elif self.instance and self.instance.pk and self.instance.local and self.instance.local.comodo_id:
            selected_comodo = self.instance.local.comodo

        if selected_comodo:
            self.fields['local'].queryset = LocalArmazenamento.objects.filter(
                comodo=selected_comodo
            ).order_by('nome')
            self.fields['comodo'].initial = selected_comodo
        else:
            self.fields['local'].queryset = LocalArmazenamento.objects.none()
        apply_form_config(self, 'produto_form')


class MovimentacaoForm(forms.ModelForm):
    class Meta:
        model = MovimentacaoEstoque
        fields = ['produto', 'tipo', 'quantidade']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo'].choices = get_choice_options(
            'movimentacao_tipo',
            [('entrada', 'Entrada'), ('saida', 'Saida')],
        )
        apply_form_config(self, 'movimentacao_form')

    def clean_quantidade(self):
        quantidade = self.cleaned_data['quantidade']
        if quantidade <= 0:
            raise forms.ValidationError('A quantidade deve ser maior que zero.')
        return quantidade

    def clean(self):
        cleaned_data = super().clean()
        produto = cleaned_data.get('produto')
        tipo = cleaned_data.get('tipo')
        quantidade = cleaned_data.get('quantidade')

        if produto and tipo == 'saida' and quantidade and quantidade > produto.quantidade:
            self.add_error(
                'quantidade',
                f'Estoque insuficiente para {produto.nome}. Disponivel: {produto.quantidade}.',
            )

        return cleaned_data


class ConsumoForm(forms.ModelForm):
    class Meta:
        model = ConsumoEstoque
        fields = ['morador', 'data', 'produto', 'quantidade', 'setor', 'rock_evento']
        widgets = {
            'data': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['morador'].queryset = Morador.objects.filter(ativo=True).order_by('ordem_hierarquia', 'nome')
        self.fields['morador'].label_from_instance = (
            lambda m: (m.apelido or m.nome)
        )
        self.fields['rock_evento'].queryset = RockEvento.objects.order_by('-data')
        self.fields['rock_evento'].required = False
        self.fields['setor'].choices = get_choice_options(
            'consumo_setor',
            [
                ('infraestrutura', 'Infraestrutura'),
                ('rock', 'Rock'),
                ('outros', 'Outros'),
            ],
        )
        apply_form_config(self, 'consumo_form')

    def clean_quantidade(self):
        quantidade = self.cleaned_data['quantidade']
        if quantidade <= 0:
            raise forms.ValidationError('A quantidade deve ser maior que zero.')
        return quantidade

    def clean(self):
        cleaned_data = super().clean()
        produto = cleaned_data.get('produto')
        quantidade = cleaned_data.get('quantidade')

        if produto and quantidade and quantidade > produto.quantidade:
            self.add_error(
                'quantidade',
                f'Estoque insuficiente para {produto.nome}. Disponivel: {produto.quantidade}.',
            )

        return cleaned_data
