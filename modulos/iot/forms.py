from django import forms

from .catalogo import TIPOS_COM_ALERTA
from .models import TAMANHO_DO_MOTIVO, Aparelho


class AparelhoForm(forms.ModelForm):
    class Meta:
        model = Aparelho
        fields = ['nome', 'tipo', 'local', 'minutos_sem_sinal', 'ativo']
        widgets = {'minutos_sem_sinal': forms.NumberInput(attrs={'min': 1})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            # O histórico e o firmware dependem do tipo: para mudar, cadastre outro aparelho.
            self.fields['tipo'].disabled = True
        else:
            del self.fields['ativo']

    def clean_minutos_sem_sinal(self):
        minutos = self.cleaned_data['minutos_sem_sinal']
        if minutos < 1:
            raise forms.ValidationError('Use pelo menos 1 minuto.')
        return minutos


class AlertaForm(forms.Form):
    motivo = forms.CharField(
        label='Motivo', max_length=TAMANHO_DO_MOTIVO, help_text='Aparece na telinha do aparelho, sem acentos.',
        widget=forms.TextInput(attrs={'placeholder': 'Ex.: chegou entrega'}),
    )
    aparelho = forms.ModelChoiceField(label='Onde tocar', queryset=Aparelho.objects.none(), empty_label=None)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['aparelho'].queryset = Aparelho.objects.filter(tipo__in=TIPOS_COM_ALERTA, ativo=True)
