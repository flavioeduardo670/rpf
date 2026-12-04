"""Foto do perfil do cliente da loja: valida, corta quadrada e reduz antes de guardar."""
import io

from django.core.exceptions import ValidationError
from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError

TAMANHO_MAXIMO_ENVIO = 8 * 1024 * 1024  # fotos de celular passam de 2 MB com folga
LADO = 400  # px; a foto aparece no máximo a 120 px (400 cobre telas de alta densidade)
QUALIDADE = 82
_FORMATOS_ACEITOS = {'JPEG', 'PNG', 'WEBP', 'MPO', 'GIF'}


def preparar_foto(arquivo):
    """Bytes JPEG quadrados (LADO x LADO) a partir do arquivo enviado, ou ValidationError."""
    if arquivo.size > TAMANHO_MAXIMO_ENVIO:
        raise ValidationError('A foto deve ter no máximo 8 MB.')
    try:
        imagem = Image.open(arquivo)
        formato = imagem.format
        imagem.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValidationError('Não conseguimos abrir essa imagem. Use uma foto JPG, PNG ou WEBP.')
    if formato not in _FORMATOS_ACEITOS:
        raise ValidationError('Use uma foto JPG, PNG ou WEBP.')
    imagem = ImageOps.exif_transpose(imagem)  # foto de celular "deitada"
    if imagem.mode in ('RGBA', 'LA', 'P'):
        fundo = Image.new('RGB', imagem.size, (255, 255, 255))
        imagem = imagem.convert('RGBA')
        fundo.paste(imagem, mask=imagem.split()[-1])
        imagem = fundo
    else:
        imagem = imagem.convert('RGB')
    # Corte central quadrado, puxado um pouco para cima (rostos ficam no terço de cima).
    imagem = ImageOps.fit(imagem, (LADO, LADO), method=Image.Resampling.LANCZOS, centering=(0.5, 0.35))
    saida = io.BytesIO()
    imagem.save(saida, 'JPEG', quality=QUALIDADE, optimize=True, progressive=True)
    return saida.getvalue()


def salvar_foto(perfil, arquivo):
    perfil.foto = preparar_foto(arquivo)
    perfil.foto_atualizada_em = timezone.now()
    perfil.save(update_fields=['foto', 'foto_atualizada_em'])


def remover_foto(perfil):
    perfil.foto = None
    perfil.foto_atualizada_em = None
    perfil.save(update_fields=['foto', 'foto_atualizada_em'])


def resposta_foto(perfil):
    """HttpResponse com a foto (cache privado; a URL muda quando a foto muda)."""
    from django.http import Http404, HttpResponse

    if not perfil or not perfil.tem_foto or not perfil.foto:
        raise Http404
    resposta = HttpResponse(bytes(perfil.foto), content_type='image/jpeg')
    resposta['Cache-Control'] = 'private, max-age=31536000, immutable'
    resposta['X-Content-Type-Options'] = 'nosniff'
    return resposta


def versao_foto(perfil):  # usado na lista de clientes da equipe
    return int(perfil.foto_atualizada_em.timestamp()) if perfil and perfil.foto_atualizada_em else 0
