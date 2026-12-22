"""Regras do contato com os aparelhos: receber eventos, entregar comandos e guardar resultados."""
import re
import unicodedata
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .catalogo import aceita_evento, alerta_do_tipo
from .models import TAMANHO_DO_MOTIVO, VALIDADE_DO_COMANDO, Alerta, Aparelho, Comando, Evento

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
        evento, novo = Evento.objects.create(aparelho=aparelho, **campos), True
    else:
        evento, novo = Evento.objects.get_or_create(aparelho=aparelho, identificador=identificador, defaults=campos)
    alerta = alerta_do_tipo(aparelho.tipo)
    if novo and alerta and tipo == alerta['atendido']:
        # Um toque no botão guardado sem internet só vale para os alertas que já existiam.
        atender_alertas(aparelho, 'botao', em=evento.em)
    return evento, novo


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


def texto_para_tela(texto):
    """Só letras simples: as telinhas LCD comuns não têm acentos nem emojis."""
    simples = unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode()
    return ' '.join(re.sub(r'[^ -~]', ' ', simples).split())[:TAMANHO_DO_MOTIVO]


def alertas_para_o_aparelho(aparelho):
    """Quantos alertas estão abertos e o texto do mais recente ('' = tela normal)."""
    motivos = list(aparelho.alertas.filter(atendido_em__isnull=True).values_list('motivo', flat=True))
    mensagem = (texto_para_tela(motivos[0]) or 'Alerta') if motivos else ''
    return {'alertas_abertos': len(motivos), 'mensagem': mensagem}


@transaction.atomic
def abrir_alerta(aparelho: Aparelho, motivo, origem='painel', usuario=None):
    """Abre um alerta e faz o aparelho tocar.

    É a entrada para qualquer origem: o painel, outro módulo ou uma rotina. Fora de
    um acesso de usuário, chame dentro de ``na_organizacao(aparelho.organizacao)``.
    Repetir o motivo de um alerta ainda aberto toca de novo, sem criar outro.
    """
    alerta_do_aparelho = alerta_do_tipo(aparelho.tipo)
    if not alerta_do_aparelho:
        raise DadosInvalidos('Este aparelho não serve para alertas.')
    enviar_comando(aparelho, alerta_do_aparelho['acao'], usuario)
    motivo = motivo.strip()[:TAMANHO_DO_MOTIVO]
    aberto = aparelho.alertas.filter(atendido_em__isnull=True, motivo=motivo).first()
    return aberto or Alerta.objects.create(aparelho=aparelho, motivo=motivo, origem=origem, criado_por=usuario)


@transaction.atomic
def atender_alertas(aparelho, como, usuario=None, em=None, alerta_id=None):
    """Encerra os alertas abertos do aparelho (ou só um). Devolve quantos."""
    em = em or timezone.now()
    abertos = aparelho.alertas.filter(atendido_em__isnull=True, criado_em__lte=em)
    if alerta_id is not None:
        abertos = abertos.filter(pk=alerta_id)
    quantos = abertos.update(atendido_em=em, atendido_como=como, atendido_por=usuario)
    if quantos and not aparelho.alertas.filter(atendido_em__isnull=True).exists():
        # Já atenderam: o que ainda não chegou ao aparelho não precisa mais tocar.
        aparelho.comandos.filter(status='pendente', acao=alerta_do_tipo(aparelho.tipo)['acao']).update(status='cancelado')
    return quantos
