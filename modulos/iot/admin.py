from django.contrib import admin

from .models import Alerta, Aparelho, Comando, Evento


@admin.register(Aparelho)
class AparelhoAdmin(admin.ModelAdmin):
    list_display = ('nome', 'tipo', 'local', 'organizacao', 'ativo', 'ultimo_contato')
    list_filter = ('organizacao', 'tipo', 'ativo')
    search_fields = ('nome', 'local')


@admin.register(Evento)
class EventoAdmin(admin.ModelAdmin):
    list_display = ('aparelho', 'tipo', 'em')
    list_filter = ('tipo',)
    date_hierarchy = 'em'


@admin.register(Comando)
class ComandoAdmin(admin.ModelAdmin):
    list_display = ('aparelho', 'acao', 'status', 'criado_por', 'criado_em')
    list_filter = ('status',)


@admin.register(Alerta)
class AlertaAdmin(admin.ModelAdmin):
    list_display = ('motivo', 'aparelho', 'origem', 'criado_em', 'atendido_em', 'atendido_como')
    list_filter = ('origem', 'atendido_como')
