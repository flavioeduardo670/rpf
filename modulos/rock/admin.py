from django.contrib import admin

from core.models import PerfilCliente


@admin.register(PerfilCliente)
class PerfilClienteAdmin(admin.ModelAdmin):
    """Clientes da loja de ingressos (não participam de organização nenhuma)."""

    list_display = ('usuario', 'cpf', 'telefone', 'criado_em')
    search_fields = ('usuario__username', 'usuario__first_name', 'usuario__last_name', 'cpf', 'telefone')
    readonly_fields = ('criado_em',)
