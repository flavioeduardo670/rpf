from django.contrib import admin

from .models import Alerta, ChaveDispositivo, Sensor


@admin.register(Sensor)
class SensorAdmin(admin.ModelAdmin):
    list_display = ('nome', 'codigo', 'sistema', 'grandeza', 'limite_min', 'limite_max', 'ultimo_valor', 'ultima_leitura_em', 'ativo')
    list_filter = ('sistema', 'grandeza', 'ativo')
    search_fields = ('nome', 'codigo')


@admin.register(Alerta)
class AlertaAdmin(admin.ModelAdmin):
    list_display = ('sensor', 'tipo', 'inicio', 'fim', 'valor_extremo', 'status')
    list_filter = ('status', 'tipo')


@admin.register(ChaveDispositivo)
class ChaveDispositivoAdmin(admin.ModelAdmin):
    list_display = ('nome', 'prefixo', 'criada_em', 'ultimo_uso', 'ativa')
    readonly_fields = ('prefixo', 'resumo')
