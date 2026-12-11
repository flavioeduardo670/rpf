from django.contrib import admin

from .models import Cotacao, ItemCotacao, ItemRequisicao, Pedido, Requisicao


class ItemInline(admin.TabularInline):
    model = ItemRequisicao
    extra = 0


@admin.register(Requisicao)
class RequisicaoAdmin(admin.ModelAdmin):
    list_display = ('numero', 'centro', 'solicitante', 'status', 'prioridade', 'criada_em')
    list_filter = ('status', 'prioridade')
    inlines = [ItemInline]


class ItemCotacaoInline(admin.TabularInline):
    model = ItemCotacao
    extra = 0


@admin.register(Cotacao)
class CotacaoAdmin(admin.ModelAdmin):
    list_display = ('requisicao', 'fornecedor', 'prazo_entrega_dias', 'condicao_pagamento')
    inlines = [ItemCotacaoInline]


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ('numero', 'fornecedor', 'total', 'previsao_entrega', 'status', 'nota_fiscal')
    list_filter = ('status',)
