from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.forms import modelformset_factory
from django.shortcuts import redirect, render

from core.forms import AcessoMoradorForm, AcessoUsuarioForm
from core.models import AcessoUsuario, Morador, Organizacao
from core.views.common import eh_gestor

AcessoMoradorFormSet = modelformset_factory(Morador, form=AcessoMoradorForm, extra=0)
AcessoUsuarioFormSet = modelformset_factory(AcessoUsuario, form=AcessoUsuarioForm, extra=0)


ACCESS_FIELDS = [
    'acesso_financeiro_visualizar',
    'acesso_financeiro_editar',
    'acesso_compras_visualizar',
    'acesso_compras_editar',
    'acesso_estoque_visualizar',
    'acesso_estoque_editar',
    'acesso_manutencao_visualizar',
    'acesso_manutencao_editar',
    'acesso_rock_visualizar',
    'acesso_rock_editar',
    'acesso_reunioes_visualizar',
    'acesso_reunioes_editar',
    'acesso_melhoria_visualizar',
    'acesso_melhoria_editar',
    'acesso_utilidades_visualizar',
    'acesso_utilidades_editar',
    'acesso_demanda_visualizar',
    'acesso_demanda_editar',
    'acesso_producao_visualizar',
    'acesso_producao_editar',
    'acesso_financas_visualizar',
    'acesso_financas_editar',
    'acesso_suprimentos_visualizar',
    'acesso_suprimentos_editar',
]


# Prefixo do campo de acesso -> (módulo em core/modulos.py, rótulo; chaves vêm do vocabulário).
MODULOS_DE_ACESSO = [
    ('financeiro', 'financeiro', 'Financeiro'),
    ('compras', 'compras', 'Compras'),
    ('estoque', 'almoxarifado', 'Almoxarifado'),
    ('manutencao', 'manutencao', 'Ordens de serviço'),
    ('rock', 'rock', '{Eventos}'),
    ('reunioes', 'reunioes', 'Reuniões'),
    ('melhoria', 'melhoria', 'Melhoria contínua'),
    ('utilidades', 'utilidades', 'Utilidades'),
    ('demanda', 'demanda', 'Demanda (S&OP)'),
    ('producao', 'producao', 'Produção'),
    ('financas', 'financas', 'Financeiro (indústria)'),
    ('suprimentos', 'suprimentos', 'Compras (indústria)'),
]


def modulos_de_acesso_visiveis(organizacao):
    """Só os módulos ligados aparecem na tela de Acessos (os outros guardam o valor de antes)."""
    ativos = organizacao.modulos_ativos
    termos = organizacao.vocabulario
    return [
        {'prefixo': prefixo, 'rotulo': rotulo.format_map(termos)}
        for prefixo, modulo, rotulo in MODULOS_DE_ACESSO if modulo in ativos
    ]


def _so_modulos_ligados(formset, visiveis):
    """Tira dos formulários os campos dos módulos desligados (não aparecem e não são alterados)."""
    prefixos = {m['prefixo'] for m in visiveis}
    ocultos = [
        f'acesso_{prefixo}_{acao}'
        for prefixo, _modulo, _rotulo in MODULOS_DE_ACESSO if prefixo not in prefixos
        for acao in ('visualizar', 'editar')
    ]
    for form in formset.forms:
        for campo in ocultos:
            form.fields.pop(campo, None)
        form.campos_modulos = [
            (form[f'acesso_{m["prefixo"]}_visualizar'], form[f'acesso_{m["prefixo"]}_editar']) for m in visiveis
        ]


def sincronizar_acessos_usuario_para_morador(acesso_usuario, morador):
    for field in ACCESS_FIELDS:
        setattr(morador, field, getattr(acesso_usuario, field, False))
    morador.user = acesso_usuario.user
    morador.save(update_fields=['user', *ACCESS_FIELDS])


@login_required
def gerenciar_acessos(request):
    if not eh_gestor(request.user):
        raise PermissionDenied('Voce nao tem permissao para acessar este modulo.')

    User = get_user_model()
    moradores_qs = Morador.objects.order_by('ordem_hierarquia', 'nome')
    # Só logins desta organização que ainda não são membros dela.
    com_morador = Morador.objects.filter(user__isnull=False).values('user')
    usuarios_sem_morador = (
        User.objects.filter(vinculos__organizacao=Organizacao.atual(), is_superuser=False)
        .exclude(pk__in=com_morador).distinct().order_by('username')
    )
    for usuario in usuarios_sem_morador:
        AcessoUsuario.objects.get_or_create(user=usuario)
    acessos_usuarios_qs = AcessoUsuario.objects.select_related('user').filter(user__in=usuarios_sem_morador).order_by('user__username')
    moradores_sem_usuario = Morador.objects.filter(user__isnull=True).order_by('ordem_hierarquia', 'nome')

    visiveis = modulos_de_acesso_visiveis(Organizacao.atual())
    if request.method == 'POST':
        formset = AcessoMoradorFormSet(request.POST, queryset=moradores_qs)
        usuario_formset = AcessoUsuarioFormSet(request.POST, queryset=acessos_usuarios_qs, prefix='usuarios')
        _so_modulos_ligados(formset, visiveis)
        _so_modulos_ligados(usuario_formset, visiveis)
        if formset.is_valid() and usuario_formset.is_valid():
            formset.save(); usuario_formset.save()
            moradores_livres = {m.id: m for m in Morador.objects.filter(user__isnull=True)}
            for acesso_usuario in acessos_usuarios_qs:
                morador_id = request.POST.get(f'vinculo_morador_{acesso_usuario.user_id}')
                if morador_id and str(morador_id).isdigit() and int(morador_id) in moradores_livres:
                    morador = moradores_livres[int(morador_id)]
                    sincronizar_acessos_usuario_para_morador(acesso_usuario, morador)
                    moradores_livres.pop(int(morador_id), None)
            messages.success(request, 'Acessos atualizados com sucesso.')
            return redirect('gerenciar_acessos')
        messages.error(request, 'Nao foi possivel salvar os acessos. Revise os campos destacados.')
    else:
        formset = AcessoMoradorFormSet(queryset=moradores_qs)
        usuario_formset = AcessoUsuarioFormSet(queryset=acessos_usuarios_qs, prefix='usuarios')
    _so_modulos_ligados(formset, visiveis)
    _so_modulos_ligados(usuario_formset, visiveis)

    return render(request, 'core/gerenciar_acessos.html', {
        'formset': formset, 'usuario_formset': usuario_formset, 'moradores_sem_usuario': moradores_sem_usuario,
        'modulos_visiveis': visiveis, 'colunas': 2 + 2 * len(visiveis),
    })
