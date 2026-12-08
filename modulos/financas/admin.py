from django.contrib import admin

from .models import Baixa, CentroCusto, ContaBancaria, ContaContabil, Orcamento, Parceiro, Rateio, Titulo


@admin.register(CentroCusto)
class CentroCustoAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nome', 'tipo', 'responsavel', 'limite_aprovacao', 'ativo')


@admin.register(ContaContabil)
class ContaContabilAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nome', 'grupo', 'ativa')
    list_filter = ('grupo',)


@admin.register(Parceiro)
class ParceiroAdmin(admin.ModelAdmin):
    list_display = ('nome', 'documento', 'tipo', 'categoria')
    search_fields = ('nome', 'documento')


admin.site.register(ContaBancaria)
admin.site.register(Orcamento)


class RateioInline(admin.TabularInline):
    model = Rateio
    extra = 0


class BaixaInline(admin.TabularInline):
    model = Baixa
    extra = 0


@admin.register(Titulo)
class TituloAdmin(admin.ModelAdmin):
    list_display = ('descricao', 'parcela', 'tipo', 'parceiro', 'vencimento', 'valor', 'status', 'origem')
    list_filter = ('tipo', 'status', 'origem')
    inlines = [RateioInline, BaixaInline]
