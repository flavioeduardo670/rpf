from django import forms

from core.models import Morador

from .models import Acao, Causa, Ideia, ItemPareto, Projeto

DATA = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
TEXTO_CURTO = forms.Textarea(attrs={'rows': 3})


class IdeiaForm(forms.ModelForm):
    class Meta:
        model = Ideia
        fields = ['titulo', 'area', 'descricao', 'ganho_estimado']
        widgets = {'descricao': forms.Textarea(attrs={'rows': 4})}


class AvaliarIdeiaForm(forms.ModelForm):
    class Meta:
        model = Ideia
        fields = ['gravidade', 'urgencia', 'tendencia', 'status', 'parecer']
        widgets = {'parecer': TEXTO_CURTO}
        help_texts = {
            'gravidade': '1 = sem gravidade … 5 = extremamente grave',
            'urgencia': '1 = pode esperar … 5 = ação imediata',
            'tendencia': '1 = não piora … 5 = piora rápido',
        }


class ProjetoForm(forms.ModelForm):
    class Meta:
        model = Projeto
        fields = [
            'titulo', 'metodo', 'area', 'centro_custo', 'lider', 'inicio', 'prazo',
            'contexto', 'situacao_atual', 'indicador', 'unidade', 'valor_inicial', 'valor_meta', 'valor_atual',
            'verificacao', 'padronizacao', 'ganho_estimado', 'ganho_real',
        ]
        widgets = {
            'inicio': DATA, 'prazo': DATA,
            'contexto': TEXTO_CURTO, 'situacao_atual': TEXTO_CURTO,
            'verificacao': TEXTO_CURTO, 'padronizacao': TEXTO_CURTO,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['lider'].queryset = Morador.objects.filter(ativo=True)
        self.fields['centro_custo'].queryset = self.fields['centro_custo'].queryset.filter(ativo=True)


class ItemParetoForm(forms.ModelForm):
    class Meta:
        model = ItemPareto
        fields = ['categoria', 'ocorrencias']
        labels = {'categoria': 'Categoria', 'ocorrencias': 'Ocorrências'}


class CausaForm(forms.ModelForm):
    class Meta:
        model = Causa
        fields = ['categoria', 'descricao', 'porques', 'causa_raiz']
        widgets = {'porques': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Por que acontece?\nE por que isso acontece?\n…'})}


class AcaoForm(forms.ModelForm):
    class Meta:
        model = Acao
        fields = ['o_que', 'por_que', 'causa', 'onde', 'quem', 'quando', 'como', 'quanto']
        widgets = {'quando': DATA}

    def __init__(self, *args, projeto=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['causa'].queryset = projeto.causas.all() if projeto else Causa.objects.none()


class DecisaoForm(forms.Form):
    comentario = forms.CharField(label='Comentário', required=False, widget=TEXTO_CURTO)
