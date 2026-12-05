"""Arte do rock: artes de divulgação, fotos, vídeos (link) e o tema de cores do rock."""
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core.models import ArteRock, RockEvento
from core.services.arte_rock import cor_do_texto, preparar_imagem
from core.views.common import can_edit, setor_required

MAX_ARQUIVOS_POR_ENVIO = 20
_COR = re.compile(r'^#[0-9a-fA-F]{6}$')


@setor_required(group_name='Rock', morador_view_attr='acesso_rock_visualizar', morador_edit_attr='acesso_rock_editar')
def arte_rock(request, evento_id):
    evento = get_object_or_404(RockEvento, id=evento_id)
    pode_editar = can_edit(request, 'acesso_rock_editar')
    if request.method == 'POST':
        if not pode_editar:
            raise PermissionDenied('Voce nao tem permissao para alterar a arte do rock.')
        acao = request.POST.get('acao')
        tratar = {'enviar': _enviar_imagens, 'video': _adicionar_video, 'capa': _marcar_capa, 'excluir': _excluir, 'tema': _salvar_tema}.get(acao)
        if tratar:
            tratar(request, evento)
        return redirect(reverse('arte_rock', args=[evento.pk]))

    artes = list(ArteRock.objects.filter(rock_evento=evento).defer('imagem', 'miniatura'))
    return render(request, 'rock/arte_rock.html', {
        'evento': evento,
        'divulgacao': [a for a in artes if a.tipo == 'divulgacao'],
        'fotos': [a for a in artes if a.tipo == 'foto'],
        'videos': [a for a in artes if a.tipo == 'video'],
        'pode_editar': pode_editar,
        'tipos_imagem': [t for t in ArteRock.TIPO_CHOICES if t[0] != 'video'],
        'texto_principal': cor_do_texto(evento.cor_principal) if evento.cor_principal else '#000000',
        'texto_destaque': cor_do_texto(evento.cor_destaque) if evento.cor_destaque else '#000000',
    })


def _enviar_imagens(request, evento):
    arquivos = request.FILES.getlist('imagens')[:MAX_ARQUIVOS_POR_ENVIO]
    tipo = request.POST.get('tipo') if request.POST.get('tipo') in ('divulgacao', 'foto') else 'foto'
    titulo = (request.POST.get('titulo') or '').strip()[:150]
    if not arquivos:
        messages.error(request, 'Escolha pelo menos uma imagem.')
        return
    salvas, erros = 0, []
    sem_capa = not ArteRock.objects.filter(rock_evento=evento, capa=True).exists()
    for arquivo in arquivos:
        try:
            grande, mini, largura, altura = preparar_imagem(arquivo)
        except ValidationError as erro:
            erros.append(erro.messages[0])
            continue
        ArteRock.objects.create(
            rock_evento=evento, tipo=tipo, titulo=titulo, imagem=grande, miniatura=mini, largura=largura, altura=altura,
            # A primeira arte de divulgação vira a capa, se ainda não houver capa.
            capa=sem_capa and tipo == 'divulgacao' and salvas == 0, criado_por=request.user,
        )
        salvas += 1
    if salvas:
        messages.success(request, f'{salvas} imagem(ns) salva(s).')
    for erro in erros:
        messages.error(request, erro)


def _adicionar_video(request, evento):
    link = (request.POST.get('link_video') or '').strip()
    try:
        URLValidator(schemes=['http', 'https'])(link)
    except ValidationError:
        messages.error(request, 'Cole o link completo do vídeo (começando com https://).')
        return
    ArteRock.objects.create(rock_evento=evento, tipo='video', link_video=link, titulo=(request.POST.get('titulo') or '').strip()[:150], criado_por=request.user)
    messages.success(request, 'Vídeo adicionado.')


def _marcar_capa(request, evento):
    arte = get_object_or_404(ArteRock, pk=request.POST.get('arte'), rock_evento=evento, largura__gt=0)
    with transaction.atomic():
        ArteRock.objects.filter(rock_evento=evento, capa=True).update(capa=False)
        arte.capa = True
        arte.save(update_fields=['capa'])
    messages.success(request, 'Capa do rock atualizada.')


def _excluir(request, evento):
    arte = get_object_or_404(ArteRock, pk=request.POST.get('arte'), rock_evento=evento)
    arte.delete()
    messages.success(request, 'Removido.')


def _salvar_tema(request, evento):
    if request.POST.get('sem_tema'):
        evento.cor_principal = evento.cor_destaque = ''
    else:
        principal, destaque = (request.POST.get('cor_principal') or '').strip(), (request.POST.get('cor_destaque') or '').strip()
        if not (_COR.match(principal) and _COR.match(destaque)):
            messages.error(request, 'Escolha as duas cores.')
            return
        evento.cor_principal, evento.cor_destaque = principal.lower(), destaque.lower()
    dias = request.POST.get('dias_tema', '')
    evento.dias_tema = max(0, min(int(dias), 60)) if dias.isdigit() else evento.dias_tema
    evento.save(update_fields=['cor_principal', 'cor_destaque', 'dias_tema'])
    messages.success(request, 'Tema do rock salvo.')


def _resposta_imagem(arte, miniatura):
    dados = arte.miniatura if miniatura else arte.imagem
    if not dados:
        raise Http404
    resposta = HttpResponse(bytes(dados), content_type='image/jpeg')
    resposta['Cache-Control'] = 'private, max-age=86400'
    resposta['X-Content-Type-Options'] = 'nosniff'
    return resposta


@login_required
def arte_imagem(request, arte_id):
    """Imagem de uma arte (qualquer membro logado da organização; a capa aparece na página inicial)."""
    arte = get_object_or_404(ArteRock, pk=arte_id, largura__gt=0)
    if request.GET.get('baixar'):
        resposta = _resposta_imagem(arte, miniatura=False)
        resposta['Content-Disposition'] = f'attachment; filename="rock-{arte.rock_evento_id}-arte-{arte.pk}.jpg"'
        return resposta
    return _resposta_imagem(arte, miniatura=request.GET.get('t') == 'm')
