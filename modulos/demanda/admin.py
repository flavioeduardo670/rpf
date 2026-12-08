from django.contrib import admin

from .models import ItemPlano, Produto, Venda


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):
    list_display = ('marca', 'categoria', 'volume_ml', 'codigo', 'ativo')
    list_filter = ('marca', 'categoria', 'ativo')


@admin.register(Venda)
class VendaAdmin(admin.ModelAdmin):
    list_display = ('produto', 'mes', 'quantidade')
    list_filter = ('mes',)


@admin.register(ItemPlano)
class ItemPlanoAdmin(admin.ModelAdmin):
    list_display = ('produto', 'mes', 'versao', 'quantidade')
    list_filter = ('mes', 'versao')
