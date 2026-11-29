"""Formulários das ordens de serviço."""
from django import forms
from django.utils import timezone

from core.forms import apply_form_config, termos_do_cliente
from core.models import MaterialUtilizado, Morador, OrdemServico, Produto


class OrdemServicoForm(forms.ModelForm):
    class Meta:
        model = OrdemServico
        fields = [
            'setor',
            'descricao',
            'observacao',
            'data_inicio',
            'data_fim',
            'executado_por',
            'status'
        ]
        widgets = {
            'data_inicio': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M',
                attrs={'type': 'datetime-local'}
            ),
            'data_fim': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M',
                attrs={'type': 'datetime-local'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        moradores = Morador.objects.filter(ativo=True).order_by('ordem_hierarquia', 'nome')
        self.fields['executado_por'] = forms.ChoiceField(
            choices=[('', '---')] + [
                (m.nome, m.apelido or m.nome) for m in moradores
            ],
            required=True,
            label='Executado por',
        )
        apply_form_config(self, 'ordem_servico_form')


class TransferirSituacaoOSForm(forms.ModelForm):
    class Meta:
        model = OrdemServico
        fields = ['executado_por', 'data_inicio', 'data_fim', 'status']
        widgets = {
            'data_inicio': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M',
                attrs={'type': 'datetime-local'},
            ),
            'data_fim': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M',
                attrs={'type': 'datetime-local'},
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        moradores = Morador.objects.filter(ativo=True).order_by('ordem_hierarquia', 'nome')
        self.fields['executado_por'] = forms.ChoiceField(
            choices=[('', '---')] + [(m.apelido or m.nome, m.apelido or m.nome) for m in moradores],
            required=True,
            label='{Membro} responsável'.format_map(termos_do_cliente()),
        )
        self.fields['status'].choices = [
            ('finalizada', 'Finalizada'),
            ('nao_atendida', 'Não atendida'),
            ('andamento', 'Em andamento'),
            ('aguardando_orcamento', 'Aguardando orçamento'),
        ]


class MaterialUtilizadoForm(forms.ModelForm):
    class Meta:
        model = MaterialUtilizado
        fields = [
            'produto',
            'quantidade',
            'morador',
            'data_consumo',
        ]
        widgets = {
            'data_consumo': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        setores = ['Infraestrutura', 'Manutencao']
        self.fields['produto'].queryset = Produto.objects.filter(
            setor__nome__in=setores
        ).select_related('setor', 'local').order_by('nome')
        self.fields['morador'].queryset = Morador.objects.filter(
            ativo=True
        ).order_by('ordem_hierarquia', 'nome')
        self.fields['morador'].label_from_instance = (
            lambda m: (m.apelido or m.nome)
        )
        self.fields['data_consumo'].required = True
        if not self.instance.pk and not self.initial.get('data_consumo'):
            self.initial['data_consumo'] = timezone.localdate()
        apply_form_config(self, 'material_utilizado_form')

    def clean_quantidade(self):
        quantidade = self.cleaned_data['quantidade']
        if quantidade <= 0:
            raise forms.ValidationError('A quantidade deve ser maior que zero.')
        return quantidade

    def clean(self):
        cleaned_data = super().clean()
        produto = cleaned_data.get('produto')
        quantidade = cleaned_data.get('quantidade')
        setor = cleaned_data.get('setor')
        rock_evento = cleaned_data.get('rock_evento')

        if produto and quantidade:
            consumo = getattr(self.instance, 'consumo', None)
            if consumo and consumo.produto_id == produto.id:
                disponivel = produto.quantidade + consumo.quantidade
            else:
                disponivel = produto.quantidade

            if quantidade > disponivel:
                self.add_error(
                    'quantidade',
                    f'Estoque insuficiente para {produto.nome}. Disponivel: {disponivel}.',
                )

        if setor == 'rock' and not rock_evento:
            self.add_error('rock_evento', 'Selecione o rock relacionado.')

        return cleaned_data
