"""Qual organização (cliente) está em uso em cada acesso.

O usuário logado pode participar de várias organizações (modelo Vinculo).
O middleware escolhe uma por requisição: a que ele trocou por último (guardada
na sessão) ou a primeira dele. Superusuários (equipe da plataforma) podem abrir
qualquer organização ativa.

``Organizacao.atual()`` lê daqui; o valor vale só durante a requisição
(contextvars), então não vaza entre acessos de usuários diferentes.
"""
from contextvars import ContextVar


CHAVE_SESSAO = 'organizacao_id'

_organizacao: ContextVar = ContextVar('organizacao_atual', default=None)


def organizacao_da_requisicao():
    return _organizacao.get()


def definir_organizacao(org):
    """Para testes e rotinas que agem em nome de uma organização. Devolve o token para desfazer."""
    return _organizacao.set(org)


def desfazer(token):
    _organizacao.reset(token)


def organizacao_da_instalacao():
    """O cliente original da instalação (a primeira organização ativa).

    Dono das credenciais que ainda ficam nas variáveis do servidor (certificado
    da NF-e, caixa de email das notas).
    """
    from core.models import Organizacao

    return Organizacao.objects.filter(ativa=True).order_by('id').first()


class na_organizacao:
    """``with na_organizacao(org):`` age em nome de uma organização (webhooks, rotinas, recibos)."""

    def __init__(self, org):
        self.org = org

    def __enter__(self):
        self._token = _organizacao.set(self.org)
        return self.org

    def __exit__(self, *exc):
        _organizacao.reset(self._token)
        return False


def organizacoes_do_usuario(user):
    from core.models import Organizacao

    if not getattr(user, 'is_authenticated', False):
        return Organizacao.objects.none()
    ativas = Organizacao.objects.filter(ativa=True).order_by('id')
    if user.is_superuser:
        return ativas
    return ativas.filter(vinculos__usuario=user).distinct()


def escolher_organizacao(request):
    """A organização deste acesso, ou None (sem login / sem vínculo)."""
    disponiveis = organizacoes_do_usuario(request.user)
    escolhida = request.session.get(CHAVE_SESSAO) if hasattr(request, 'session') else None
    if escolhida:
        org = disponiveis.filter(pk=escolhida).first()
        if org:
            return org
    return disponiveis.first()


class OrganizacaoAtualMiddleware:
    """Define a organização do acesso logo depois da autenticação."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith(PREFIXO_LOJA):
            # Loja de ingressos: a organização vem do endereço, não do login
            # (o cliente da loja não participa de organização nenhuma).
            return self._com_organizacao(request, organizacao_da_loja(request.path))
        user = request.user
        if eh_cliente_da_loja(user) and not _caminho_livre_para_cliente(request.path):
            # Cliente da loja não vê o sistema interno: volta para a loja.
            from django.shortcuts import redirect

            return redirect(PREFIXO_LOJA)
        org = escolher_organizacao(request)
        if (org is None and user.is_authenticated and not user.is_superuser
                and request.path != '/logout/' and _ha_varias_organizacoes()):
            # Logado, mas sem vínculo com nenhuma organização: não pode ver dados de
            # ninguém. Página própria (não o 403 padrão) para ter o botão Sair.
            from django.shortcuts import render

            return render(request, 'core/sem_organizacao.html', status=403)
        return self._com_organizacao(request, org)

    def _com_organizacao(self, request, org):
        request.organizacao = org
        token = _organizacao.set(org)
        try:
            return self.get_response(request)
        finally:
            _organizacao.reset(token)


PREFIXO_LOJA = '/ingressos/'
CAMINHOS_LIVRES_CLIENTE = ('/logout/', '/static/', '/media/', '/favicon.ico', '/healthz', '/manifest.webmanifest', '/sw.js')


def _caminho_livre_para_cliente(caminho):
    return caminho.startswith(CAMINHOS_LIVRES_CLIENTE) or '/pix/webhook/' in caminho


def eh_cliente_da_loja(user):
    """Login de cliente da loja (PerfilCliente) que não participa de nenhuma organização."""
    if not getattr(user, 'is_authenticated', False) or user.is_superuser:
        return False
    if '_cliente_da_loja' not in user.__dict__:
        from core.models import PerfilCliente

        user.__dict__['_cliente_da_loja'] = (
            PerfilCliente.objects.filter(usuario=user).exists() and not user.vinculos.exists()
        )
    return user.__dict__['_cliente_da_loja']


def organizacao_da_loja(caminho):
    """/ingressos/<slug>/... -> a organização ativa com esse slug, ou None."""
    from core.models import Organizacao

    slug = caminho[len(PREFIXO_LOJA):].split('/', 1)[0]
    if not slug:
        return None
    return Organizacao.objects.filter(slug=slug, ativa=True).first()


class LojaPorDominioMiddleware:
    """Loja de ingressos num (sub)domínio próprio (settings.LOJA_HOSTS).

    ingressos.exemplo.com.br/evento/3/ é atendido como /ingressos/<slug>/evento/3/.
    Endereços que já começam com /ingressos/ (links gerados pelo sistema) passam direto.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.conf import settings

        slug = getattr(settings, 'LOJA_HOSTS', {}).get(request.get_host().split(':')[0].lower())
        if slug and not request.path_info.startswith((PREFIXO_LOJA, '/static/', '/media/')):
            request.path_info = f'{PREFIXO_LOJA}{slug}{request.path_info}'
            request.path = request.path_info
        return self.get_response(request)


def instalar_filtro_nos_formularios():
    """Listas de seleção de formulário (ModelChoiceField) só com dados da organização em uso.

    O Django monta essas listas quando o formulário é definido (ao iniciar o
    sistema, fora de qualquer acesso), então o filtro do gerenciador não pega.
    Cada formulário criado copia seus campos (__deepcopy__): é aí que filtramos.
    """
    from django.forms import models as form_models

    from core.models import ModeloDaOrganizacao

    original = form_models.ModelChoiceField.__deepcopy__
    if getattr(original, '_filtra_organizacao', False):
        return

    def deepcopy_com_filtro(self, memo):
        copia = original(self, memo)
        queryset = copia.queryset
        org = organizacao_da_requisicao()
        if org is not None and queryset is not None and issubclass(queryset.model, ModeloDaOrganizacao):
            copia.queryset = queryset.filter(organizacao=org)
        return copia

    deepcopy_com_filtro._filtra_organizacao = True
    form_models.ModelChoiceField.__deepcopy__ = deepcopy_com_filtro


def _ha_varias_organizacoes():
    from core.models import Organizacao

    return Organizacao.objects.filter(ativa=True).count() > 1
