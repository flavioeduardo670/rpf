from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from core.models import Morador, OrdemServico


def setor_required(group_name=None, morador_attr=None, morador_view_attr=None, morador_edit_attr=None):
    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            user = request.user
            if eh_gestor(user):
                return view_func(request, *args, **kwargs)
            if group_name and user.groups.filter(name=group_name).exists():
                return view_func(request, *args, **kwargs)

            morador = get_user_morador(user)
            can_view = False
            can_edit = False
            if morador:
                if morador_attr:
                    can_view = getattr(morador, morador_attr, False)
                    can_edit = can_view
                if morador_view_attr:
                    can_view = can_view or getattr(morador, morador_view_attr, False)
                if morador_edit_attr:
                    can_edit = can_edit or getattr(morador, morador_edit_attr, False)
            else:
                acesso_usuario = get_acesso_usuario(user)
                if acesso_usuario:
                    if morador_attr:
                        can_view = getattr(acesso_usuario, morador_attr, False)
                        can_edit = can_view
                    if morador_view_attr:
                        can_view = can_view or getattr(acesso_usuario, morador_view_attr, False)
                    if morador_edit_attr:
                        can_edit = can_edit or getattr(acesso_usuario, morador_edit_attr, False)

            if request.method in ('GET', 'HEAD', 'OPTIONS'):
                if can_view or can_edit:
                    return view_func(request, *args, **kwargs)
            elif can_edit:
                return view_func(request, *args, **kwargs)

            raise PermissionDenied('Voce nao tem permissao para acessar este modulo.')

        return _wrapped

    return decorator


# Grupo do Django que concede acesso total a cada módulo. Precisa ser o mesmo
# nome usado em ``setor_required(group_name=...)`` nas views.
GRUPO_POR_MODULO = {
    'financeiro': 'Financeiro',
    'compras': 'Compras',
    'estoque': 'Estoque',
    'manutencao': 'Manutencao',
    'rock': 'Rock',
    'reunioes': 'Reunioes',
    'melhoria': 'Melhoria',
    'utilidades': 'Utilidades',
    'demanda': 'Demanda',
    'producao': 'Producao',
    'financas': 'Financas',
    'suprimentos': 'Suprimentos',
}


def _grupo_do_atributo(attr_name):
    # 'acesso_financeiro_editar' -> 'financeiro'
    partes = attr_name.split('_')
    if len(partes) >= 3 and partes[0] == 'acesso':
        return GRUPO_POR_MODULO.get('_'.join(partes[1:-1]))
    return None


def can_edit(request, attr_name):
    if eh_gestor(request.user):
        return True
    grupo = _grupo_do_atributo(attr_name)
    if grupo and request.user.groups.filter(name=grupo).exists():
        # Coerente com setor_required: o grupo já libera GET e POST no módulo.
        return True
    morador = get_user_morador(request.user)
    if morador:
        return bool(getattr(morador, attr_name, False))
    acesso_usuario = get_acesso_usuario(request.user)
    return bool(acesso_usuario and getattr(acesso_usuario, attr_name, False))


def eh_gestor(user):
    """Administra a organização em uso: superusuário da plataforma ou gestor (Vinculo.papel).

    O gestor é um administrador local: vê e edita todos os módulos ligados da
    própria organização, cuida dos acessos, das configurações e dos dados dela.
    Não vale em outras organizações nem no Admin do Django.
    """
    if not getattr(user, 'is_authenticated', False) or not user.pk:
        return False
    if user.is_superuser:
        return True
    from core.models import Vinculo
    from core.organizacao_atual import organizacao_da_requisicao

    org = organizacao_da_requisicao()
    if org is None or not org.pk:
        return False
    guardados = user.__dict__.setdefault('_gestor_por_organizacao', {})
    if org.pk not in guardados:
        guardados[org.pk] = Vinculo.objects.filter(usuario=user, organizacao=org, papel='gestor').exists()
    return guardados[org.pk]


def get_acesso_usuario(user):
    """Permissões de visitante (AcessoUsuario) deste login na organização em uso, ou None.

    Guardado no objeto do usuário por organização, como get_user_morador.
    """
    if not getattr(user, 'is_authenticated', False) or not user.pk:
        return None
    from core.models import AcessoUsuario
    from core.organizacao_atual import organizacao_da_requisicao

    org = organizacao_da_requisicao()
    chave = org.pk if org is not None else None
    guardados = user.__dict__.setdefault('_acesso_por_organizacao', {})
    if chave not in guardados:
        guardados[chave] = AcessoUsuario.objects.filter(user=user).first()
    return guardados[chave]


def get_user_morador(user):
    """O membro (Morador) deste login na organização em uso, ou None.

    Guardado no próprio objeto do usuário (por organização), porque o menu
    consulta isto uma vez por módulo em cada página.
    """
    if not getattr(user, 'is_authenticated', False) or not user.pk:
        return None
    from core.organizacao_atual import organizacao_da_requisicao

    org = organizacao_da_requisicao()
    chave = org.pk if org is not None else None
    guardados = user.__dict__.setdefault('_morador_por_organizacao', {})
    if chave not in guardados:
        guardados[chave] = Morador.objects.filter(user=user).first()
    return guardados[chave]


def organizar_ordens_por_setor(ordens):
    setor_labels = dict(OrdemServico.SETOR_CHOICES)
    ordens_ativas_por_setor = {setor: [] for setor, _ in OrdemServico.SETOR_CHOICES}
    ordens_finalizadas = []

    for ordem in ordens:
        if ordem.status == 'finalizada':
            ordens_finalizadas.append(ordem)
            continue
        ordens_ativas_por_setor.setdefault(ordem.setor, []).append(ordem)

    secoes_setor = [
        {
            'setor': setor,
            'label': setor_labels.get(setor, setor.title()),
            'ordens': ordens_ativas_por_setor.get(setor, []),
        }
        for setor, _ in OrdemServico.SETOR_CHOICES
    ]
    return secoes_setor, ordens_finalizadas
