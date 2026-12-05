"""Limite de tentativas de senha: depois de N erros seguidos a conta espera alguns minutos.

Vale para todo login com senha (sistema, /admin e loja), porque o bloqueio fica no
backend de autenticação. A contagem é por conta (usuário ou email digitado), não por
IP: atrás do proxy do Render o IP de quem acessa não é confiável e um bloqueio por IP
travaria todo mundo junto.
"""
import hashlib

from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver

MAX_TENTATIVAS = 10
JANELA_SEGUNDOS = 15 * 60
MENSAGEM_BLOQUEIO = 'Muitas tentativas de senha erradas. Espere 15 minutos e tente de novo (ou entre pelo link do email).'


def _chave(identificador):
    normalizado = (identificador or '').strip().lower()
    return 'login-falhas:' + hashlib.sha256(normalizado.encode('utf-8')).hexdigest()


def esta_bloqueado(identificador):
    if not identificador:
        return False
    return (cache.get(_chave(identificador)) or 0) >= MAX_TENTATIVAS


def registrar_falha(identificador):
    if not identificador:
        return
    chave = _chave(identificador)
    if cache.add(chave, 1, JANELA_SEGUNDOS):
        return
    try:
        cache.incr(chave)
    except ValueError:  # expirou entre o add e o incr
        cache.add(chave, 1, JANELA_SEGUNDOS)


def limpar(identificador):
    if identificador:
        cache.delete(_chave(identificador))


class LimiteDeTentativasBackend(ModelBackend):
    """ModelBackend que recusa a conta enquanto ela estiver bloqueada (mesmo com a senha certa)."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if esta_bloqueado(username):
            raise PermissionDenied(MENSAGEM_BLOQUEIO)
        return super().authenticate(request, username=username, password=password, **kwargs)


@receiver(user_login_failed)
def _ao_falhar(sender, credentials, request=None, **kwargs):
    registrar_falha(credentials.get('username'))


@receiver(user_logged_in)
def _ao_entrar(sender, request, user, **kwargs):
    limpar(user.get_username())
    if user.email:
        limpar(user.email)
