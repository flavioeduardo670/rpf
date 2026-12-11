"""Regras das leituras: gravar, comparar com a faixa, abrir e encerrar alertas."""
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from core.models import Organizacao

from .models import Alerta, Leitura, Sensor

GRANDEZAS_DE_QUALIDADE = {'cloro_livre', 'ph', 'turbidez', 'condutividade'}


class LeituraInvalida(ValueError):
    pass


def converter_valor(bruto):
    try:
        valor = Decimal(str(bruto).replace(',', '.'))
    except (InvalidOperation, ValueError):
        raise LeituraInvalida(f'valor inválido: {bruto!r}')
    if not valor.is_finite():
        raise LeituraInvalida(f'valor inválido: {bruto!r}')
    return valor.quantize(Decimal('0.001'))


def converter_momento(bruto):
    if not bruto:
        return timezone.now()
    momento = parse_datetime(str(bruto))
    if momento is None:
        raise LeituraInvalida(f'data inválida: {bruto!r}')
    if timezone.is_naive(momento):
        momento = timezone.make_aware(momento)
    if momento > timezone.now() + timedelta(minutes=5):
        raise LeituraInvalida('data no futuro')
    return momento


@transaction.atomic
def registrar_leitura(sensor, valor, em=None, abrir_ideia=True):
    """Grava a leitura e cuida do alerta do sensor. Devolve a Leitura."""
    em = em or timezone.now()
    situacao = sensor.situacao_do_valor(valor)
    leitura = Leitura.objects.create(sensor=sensor, valor=valor, em=em, fora_da_faixa=situacao != 'ok')

    if sensor.ultima_leitura_em is None or em >= sensor.ultima_leitura_em:
        sensor.ultimo_valor, sensor.ultima_leitura_em = valor, em
        sensor.save(update_fields=['ultimo_valor', 'ultima_leitura_em'])
    else:
        return leitura  # leitura atrasada (reenvio do aparelho): guarda, mas não mexe em alertas

    aberto = sensor.alertas.filter(fim__isnull=True).first()
    if situacao == 'ok':
        if aberto:
            aberto.fim = em
            if aberto.status == 'aberto':
                aberto.status = 'encerrado'
            aberto.save(update_fields=['fim', 'status'])
        return leitura

    if aberto and aberto.tipo == situacao:
        pior = min(aberto.valor_extremo, valor) if situacao == 'abaixo' else max(aberto.valor_extremo, valor)
        aberto.valor_extremo = pior
        aberto.leituras_fora += 1
        aberto.save(update_fields=['valor_extremo', 'leituras_fora'])
        return leitura
    if aberto:  # passou direto de abaixo para acima (ou o contrário)
        aberto.fim = em
        aberto.save(update_fields=['fim'])
    alerta = Alerta.objects.create(sensor=sensor, tipo=situacao, inicio=em, valor_extremo=valor)
    if abrir_ideia:
        _ligar_a_melhoria(alerta)
    return leitura


def _ligar_a_melhoria(alerta):
    """Com a melhoria contínua ligada, o desvio entra na fila do comitê como ideia.

    Uma ideia por sensor enquanto ela estiver na fila: os alertas seguintes se
    juntam a ela em vez de criar outra.
    """
    org = Organizacao.objects.get(pk=alerta.organizacao_id)
    if 'melhoria' not in org.modulos_ativos:
        return
    from modulos.melhoria.models import Ideia

    sensor = alerta.sensor
    ideia = (Ideia.objects.filter(alertas_utilidades__sensor=sensor, status__in=('recebida', 'avaliacao'))
             .order_by('-criada_em').first())
    if ideia is None:
        qualidade = sensor.grandeza in GRANDEZAS_DE_QUALIDADE
        ideia = Ideia.objects.create(
            titulo=f'Desvio em {sensor.nome}'[:150],
            area='qualidade' if qualidade else 'utilidades',
            descricao=(
                f'Aberta automaticamente pelo módulo de utilidades.\n'
                f'O sensor "{sensor.nome}" ({sensor.local or "sem local"}) saiu da faixa {sensor.faixa_texto}: '
                f'{alerta.get_tipo_display().lower()} em {timezone.localtime(alerta.inicio):%d/%m %H:%M}, '
                f'valor {alerta.valor_extremo.normalize():f} {sensor.unidade}.\n'
                f'Investigar a causa (Ishikawa) e propor ação.'
            ),
            gravidade=5 if qualidade else 4, urgencia=5 if qualidade else 3, tendencia=3,
        )
    alerta.ideia = ideia
    alerta.save(update_fields=['ideia'])


def receber_lote(organizacao, itens):
    """Leituras vindas da API: [{"sensor": código, "valor": n, "em": iso?}, ...].

    Devolve (aceitas, erros) — erros é uma lista de {"indice", "erro"}.
    """
    codigos = {str(item.get('sensor', '')) for item in itens if isinstance(item, dict)}
    sensores = {s.codigo: s for s in Sensor.objects.filter(codigo__in=codigos, ativo=True)}
    aceitas, erros = 0, []
    preparados = []
    for indice, item in enumerate(itens):
        try:
            if not isinstance(item, dict):
                raise LeituraInvalida('cada leitura deve ser um objeto')
            sensor = sensores.get(str(item.get('sensor', '')))
            if sensor is None:
                raise LeituraInvalida(f'sensor desconhecido ou inativo: {item.get("sensor")!r}')
            preparados.append((converter_momento(item.get('em')), sensor, converter_valor(item.get('valor'))))
        except LeituraInvalida as erro:
            erros.append({'indice': indice, 'erro': str(erro)})
    for em, sensor, valor in sorted(preparados, key=lambda p: p[0]):
        sensor.refresh_from_db(fields=['ultimo_valor', 'ultima_leitura_em'])
        registrar_leitura(sensor, valor, em)
        aceitas += 1
    return aceitas, erros
