from django.contrib import admin

from .models import Acao, Aprovacao, Causa, Ideia, ItemPareto, Projeto


@admin.register(Ideia)
class IdeiaAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'area', 'status', 'criada_em')
    list_filter = ('status', 'area')
    search_fields = ('titulo',)


class ItemParetoInline(admin.TabularInline):
    model = ItemPareto
    extra = 0


class CausaInline(admin.TabularInline):
    model = Causa
    extra = 0


class AcaoInline(admin.TabularInline):
    model = Acao
    extra = 0
    fields = ('o_que', 'quem', 'quando', 'quanto', 'status')


class AprovacaoInline(admin.TabularInline):
    model = Aprovacao
    extra = 0


@admin.register(Projeto)
class ProjetoAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'titulo', 'metodo', 'area', 'etapa', 'ganho_estimado', 'ganho_real')
    list_filter = ('etapa', 'metodo', 'area')
    search_fields = ('codigo', 'titulo')
    inlines = [ItemParetoInline, CausaInline, AcaoInline, AprovacaoInline]
