"""Regras do contato com os aparelhos: receber eventos, entregar comandos e guardar resultados."""
import re
from datetime import timedelta

from django.utils import timezone

from .catalogo import aceita_evento
from .models import VALIDADE_DO_COMANDO, Aparelho, Comando, Evento

ATRASO_MAXIMO = 7 * 24 * 3600  # evento guardado pelo aparelho enquanto a internet caiu
# O aparelho chama a cada poucos segundos; não vale gravar o contato em toda chamada.
INTERVALO_DO_CONTATO = timedelta(seconds=20)
FORMATO_DO_EVENTO = re.compile(r'[a-z0-9_]{1,40}')


class DadosInvalidos(ValueError):
    pass


def registrar_contato(aparelho):
    agora = timezone.now()
    if aparelho.ultimo_contato is None or agora - aparelho.ultimo_contato >= INTERVALO_DO_CONTATO:
        aparelho.ultimo_contato = agora
        aparelho.save(update_fields=['ultimo_contato'])


def registrar_evento(aparelho, item):
    """Grava um evento enviado pelo aparelho. Devolve (evento, novo)."""
    if not isinstance(item, dict):
        raise DadosInvalidos('cada evento precisa ser um objeto')
    tipo = item.get('tipo')
    if not isinstance(tipo, str) or not FORMATO_DO_EVENTO.fullmatch(tipo) or not aceita_evento(aparelho.tipo, tipo):
        raise DadosInvalidos('tipo de evento desconhecido para este aparelho')
    identificador = item.get('id', '')
    if isinstance(identificador, bool) or not isinstance(identificador, (str, int)):
        raise DadosInvalidos('id inválido')
    identificador = str(identificador)
    if len(identificador) > 64:
        raise DadosInvalidos('id com mais de 64 caracteres')
    atraso = item.get('ha_segundos', 0)
    if isinstance(atraso, bool) or not isinstance(atraso, (int, float)) or not 0 <= atraso <= ATRASO_MAXIMO:
        raise DadosInvalidos('ha_segundos inválido')
    dados = item.get('dados', {})
    if not isinstance(dados, dict):
        raise DadosInvalidos('dados precisa ser um objeto')

    campos = {'tipo': tipo, 'dados': dados, 'em': timezone.now() - timedelta(seconds=atraso)}
    if not identificador:
        return Evento.objects.create(aparelho=aparelho, **campos), True
    return Evento.objects.get_or_create(aparelho=aparelho, identificador=identificador, defaults=campos)


def registrar_resultado(aparelho, item):
    """Guarda se o comando deu certo. Repetir o mesmo aviso não muda nada."""
    if not isinstance(item, dict) or type(item.get('comando')) is not int or not isinstance(item.get('ok'), bool):
        raise DadosInvalidos('resultado precisa de "comando" (número) e "ok" (true ou false)')
    Comando.objects.filter(pk=item['comando'], aparelho=aparelho, status='entregue').update(
        status='executado' if item['ok'] else 'falhou',
        detalhe=str(item.get('detalhe', ''))[:200],
        concluido_em=timezone.now(),
    )


def entregar_comandos(aparelho):
    """Comandos válidos na fila, marcados como entregues. Cada um sai uma única vez."""
    agora = timezone.now()
    fila = aparelho.comandos.filter(status='pendente', expira_em__gt=agora).order_by('criado_em', 'id')
    entregues = []
    for comando in fila[:10]:
        # Duas chamadas ao mesmo tempo: só a que mudar o status leva o comando.
        if Comando.objects.filter(pk=comando.pk, status='pendente').update(status='entregue', entregue_em=agora):
            entregues.append(comando)
    return entregues


def enviar_comando(aparelho: Aparelho, acao, usuario):
    """Põe um comando na fila; cliques repetidos aproveitam o que ainda está esperando."""
    if not aparelho.ativo:
        raise DadosInvalidos('Este aparelho está desativado.')
    if acao not in aparelho.acoes:
        raise DadosInvalidos('Este aparelho não faz isso.')
    agora = timezone.now()
    # Só o último da fila: em "ligar, desligar, ligar", o terceiro pedido precisa ir também.
    ultimo = aparelho.comandos.filter(status='pendente', expira_em__gt=agora).first()
    if ultimo and ultimo.acao == acao:
        return ultimo
    return Comando.objects.create(
        aparelho=aparelho, acao=acao, criado_por=usuario, criado_em=agora, expira_em=agora + VALIDADE_DO_COMANDO,
    )
