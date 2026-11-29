"""Telas da plataforma (não pertencem a nenhum módulo)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from core.organizacao_atual import CHAVE_SESSAO, organizacoes_do_usuario
from core.views.common import eh_gestor


@login_required
@require_POST
def trocar_organizacao(request):
    """Troca a organização em uso, entre as que o usuário participa."""
    org = organizacoes_do_usuario(request.user).filter(pk=request.POST.get('organizacao')).first()
    if org is None:
        messages.error(request, 'Você não participa dessa organização.')
    else:
        request.session[CHAVE_SESSAO] = org.pk
        messages.success(request, f'Agora você está em {org.nome}.')
    return redirect('home')


@login_required
def minha_organizacao(request):
    """Dados, módulos, vocabulário e Mercado Pago da organização em uso (gestor)."""
    from core.forms import MinhaOrganizacaoForm
    from core.models import Organizacao
    from core.services.pix_gateway import url_notificacao_mercado_pago

    if not eh_gestor(request.user):
        raise PermissionDenied('Só o gestor da organização pode mudar estes dados.')
    org = Organizacao.atual()
    if not org.pk:
        raise PermissionDenied('Escolha uma organização primeiro.')
    form = MinhaOrganizacaoForm(request.POST or None, instance=org)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Dados da organização atualizados.')
        return redirect('minha_organizacao')
    return render(request, 'core/minha_organizacao.html', {
        'form': form,
        'url_webhook': url_notificacao_mercado_pago(org),
    })
