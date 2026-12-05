"""Arte do rock: imagens reduzidas no banco e o tema do momento (rock chegando ou "Neste dia")."""
import io
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError

TAMANHO_MAXIMO_ENVIO = 15 * 1024 * 1024
LADO_MAIOR = 1600   # imagem grande (arte para baixar/postar)
LADO_MINIATURA = 480
QUALIDADE = 84
_FORMATOS_ACEITOS = {'JPEG', 'PNG', 'WEBP', 'MPO', 'GIF'}
FOTOS_POR_LEMBRANCA = 6


def _jpeg(imagem, qualidade=QUALIDADE):
    saida = io.BytesIO()
    imagem.save(saida, 'JPEG', quality=qualidade, optimize=True, progressive=True)
    return saida.getvalue()


def preparar_imagem(arquivo):
    """(grande, miniatura, largura, altura) em JPEG, ou ValidationError."""
    if arquivo.size > TAMANHO_MAXIMO_ENVIO:
        raise ValidationError(f'{arquivo.name}: a imagem deve ter no máximo 15 MB.')
    try:
        imagem = Image.open(arquivo)
        formato = imagem.format
        imagem.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValidationError(f'{arquivo.name}: não conseguimos abrir essa imagem. Use JPG, PNG ou WEBP.')
    if formato not in _FORMATOS_ACEITOS:
        raise ValidationError(f'{arquivo.name}: use JPG, PNG ou WEBP.')
    imagem = ImageOps.exif_transpose(imagem)
    if imagem.mode in ('RGBA', 'LA', 'P'):
        fundo = Image.new('RGB', imagem.size, (255, 255, 255))
        imagem = imagem.convert('RGBA')
        fundo.paste(imagem, mask=imagem.split()[-1])
        imagem = fundo
    else:
        imagem = imagem.convert('RGB')
    grande = imagem.copy()
    grande.thumbnail((LADO_MAIOR, LADO_MAIOR), Image.Resampling.LANCZOS)
    mini = imagem.copy()
    mini.thumbnail((LADO_MINIATURA, LADO_MINIATURA), Image.Resampling.LANCZOS)
    return _jpeg(grande), _jpeg(mini, 80), grande.width, grande.height


def cor_do_texto(cor_hex):
    """Preto ou branco, o que tiver mais contraste sobre a cor dada (#RRGGBB)."""
    try:
        r, g, b = (int(cor_hex[i:i + 2], 16) / 255 for i in (1, 3, 5))
    except (TypeError, ValueError):
        return '#000000'

    def canal(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    luminancia = 0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b)
    return '#000000' if luminancia > 0.179 else '#ffffff'


def _cores(evento):
    if not (evento.cor_principal or evento.cor_destaque):
        return None
    principal = evento.cor_principal or evento.cor_destaque
    destaque = evento.cor_destaque or evento.cor_principal
    return {
        'principal': principal, 'destaque': destaque,
        'texto_principal': cor_do_texto(principal), 'texto_destaque': cor_do_texto(destaque),
    }


def _capa(evento):
    from core.models import ArteRock

    return ArteRock.objects.filter(rock_evento=evento, capa=True, largura__gt=0).values_list('pk', flat=True).first()


def momento_do_rock(hoje=None):
    """O que o visual mostra hoje.

    {'tema': {...} | None, 'proximo': {...} | None, 'lembrancas': [...]}
    - proximo: o rock que está chegando (dentro dos "dias de tema"), com capa e contagem.
    - lembrancas: rocks passados que aconteceram neste mesmo dia em anos anteriores.
    - tema: as cores do rock que está chegando ou, se não houver, do rock lembrado hoje.
    """
    from core.models import ArteRock, RockEvento

    hoje = hoje or timezone.localdate()
    resultado = {'tema': None, 'proximo': None, 'lembrancas': []}

    candidatos = RockEvento.objects.filter(data__gte=hoje, data__lte=hoje + timedelta(days=60), dias_tema__gt=0).order_by('data', 'horario_inicio')
    for evento in candidatos:
        dias = (evento.data - hoje).days
        if dias <= evento.dias_tema:
            resultado['proximo'] = {'evento': evento, 'dias': dias, 'capa': _capa(evento)}
            cores = _cores(evento)
            if cores:
                resultado['tema'] = {**cores, 'evento': evento, 'motivo': 'proximo'}
            break

    lembrados = RockEvento.objects.filter(data__month=hoje.month, data__day=hoje.day, data__year__lt=hoje.year).order_by('-data')
    for evento in lembrados[:3]:
        fotos = list(
            ArteRock.objects.filter(rock_evento=evento, largura__gt=0).order_by('-capa', 'tipo', 'ordem', 'id')
            .values_list('pk', flat=True)[:FOTOS_POR_LEMBRANCA]
        )
        resultado['lembrancas'].append({'evento': evento, 'anos': hoje.year - evento.data.year, 'fotos': fotos})
        if resultado['tema'] is None and _cores(evento):
            resultado['tema'] = {**_cores(evento), 'evento': evento, 'motivo': 'lembranca'}
    return resultado
