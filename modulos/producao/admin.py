from django.contrib import admin

from .models import Consumo, ItemReceita, Linha, Lote, MateriaPrima, Receita


@admin.register(MateriaPrima)
class MateriaPrimaAdmin(admin.ModelAdmin):
    list_display = ('nome', 'codigo', 'unidade', 'custo_unitario')
    search_fields = ('nome', 'codigo')


@admin.register(Linha)
class LinhaAdmin(admin.ModelAdmin):
    list_display = ('nome', 'codigo')


class ItemReceitaInline(admin.TabularInline):
    model = ItemReceita
    extra = 1


@admin.register(Receita)
class ReceitaAdmin(admin.ModelAdmin):
    list_display = ('nome', 'volume_base', 'ativa')
    inlines = [ItemReceitaInline]


@admin.register(Lote)
class LoteAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'receita', 'linha', 'volume_planejado', 'volume_produzido', 'inicio', 'status')
    list_filter = ('status', 'linha')


@admin.register(Consumo)
class ConsumoAdmin(admin.ModelAdmin):
    list_display = ('lote', 'materia_prima', 'quantidade', 'origem', 'em')
    list_filter = ('origem',)
