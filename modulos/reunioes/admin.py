from django.contrib import admin

from core.models import AtaLinha5W2H, AtaParticipante, AtaReuniao, AtaTopico, Reuniao


@admin.register(Reuniao)
class ReuniaoAdmin(admin.ModelAdmin):
    list_display = ('id', 'tipo', 'setor', 'data', 'horario_marcado', 'local', 'status')
    list_filter = ('tipo', 'setor', 'status', 'data')
    search_fields = ('local',)
    ordering = ('-data', '-horario_marcado')


class AtaParticipanteInline(admin.TabularInline):
    model = AtaParticipante
    extra = 0
    autocomplete_fields = ('morador',)
    fields = ('morador', 'nome', 'presente')


class AtaTopicoInline(admin.StackedInline):
    model = AtaTopico
    extra = 0
    fields = ('ordem', 'texto')
    ordering = ('ordem', 'id')


class AtaLinha5W2HInline(admin.TabularInline):
    model = AtaLinha5W2H
    extra = 0
    fields = ('o_que', 'por_que', 'quem', 'quando', 'onde', 'como', 'quanto', 'ordem_servico')
    readonly_fields = ('ordem_servico',)


@admin.register(AtaReuniao)
class AtaReuniaoAdmin(admin.ModelAdmin):
    list_display = (
        'identificador_formatado',
        'reuniao',
        'numero_sequencial',
        'ano',
        'escopo_numeracao',
        'horario_inicio_real',
        'horario_fim_real',
        'criado_por',
        'criado_em',
    )
    list_filter = ('ano', 'escopo_numeracao', 'criado_em')
    search_fields = ('identificador_formatado', 'reuniao__local', 'reuniao__setor')
    autocomplete_fields = ('reuniao', 'criado_por')
    ordering = ('-ano', '-numero_sequencial')
    inlines = (AtaParticipanteInline, AtaTopicoInline, AtaLinha5W2HInline)
