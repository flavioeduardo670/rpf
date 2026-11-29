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


@login_required
def pessoas_da_organizacao(request):
    """Gestor cadastra pessoas, muda o papel e tira pessoas da organização em uso."""
    from core.forms import NovaPessoaForm
    from core.models import Morador, Organizacao, Vinculo

    if not eh_gestor(request.user):
        raise PermissionDenied('Só o gestor da organização pode cadastrar pessoas.')
    org = Organizacao.atual()
    if not org.pk:
        raise PermissionDenied('Escolha uma organização primeiro.')

    form = NovaPessoaForm()
    if request.method == 'POST':
        acao = request.POST.get('acao')
        if acao == 'criar':
            form = NovaPessoaForm(request.POST)
            if form.is_valid():
                usuario = form.save()
                messages.success(request, f'{usuario.username} cadastrado. Passe o login e a senha inicial para a pessoa.')
                return redirect('pessoas_da_organizacao')
        elif acao in ('papel', 'remover'):
            vinculo = Vinculo.objects.filter(organizacao=org, pk=request.POST.get('vinculo')).select_related('usuario').first()
            if vinculo is None:
                messages.error(request, 'Pessoa não encontrada nesta organização.')
            elif vinculo.usuario_id == request.user.pk:
                messages.error(request, 'Você não pode mudar o seu próprio papel nem se remover.')
            elif vinculo.usuario.is_superuser:
                messages.error(request, 'Essa conta é da equipe da plataforma.')
            elif acao == 'papel' and request.POST.get('papel') in ('membro', 'gestor'):
                vinculo.papel = request.POST['papel']
                vinculo.save(update_fields=['papel'])
                messages.success(request, f'{vinculo.usuario.username} agora é {vinculo.get_papel_display().lower()}.')
            elif acao == 'remover':
                # Sai da organização; o cadastro de membro e o histórico ficam (só perde o login).
                Morador.objects.filter(user=vinculo.usuario).update(user=None)
                nome = vinculo.usuario.username
                vinculo.delete()
                messages.success(request, f'{nome} não tem mais acesso a {org.nome}.')
            return redirect('pessoas_da_organizacao')

    vinculos = (
        Vinculo.objects.filter(organizacao=org, usuario__is_superuser=False)
        .select_related('usuario').order_by('usuario__username')
    )
    membros = {m.user_id: m for m in Morador.objects.filter(user__in=[v.usuario_id for v in vinculos])}
    pessoas = [{'vinculo': v, 'membro': membros.get(v.usuario_id)} for v in vinculos]
    return render(request, 'core/pessoas.html', {'form': form, 'pessoas': pessoas})
