"""Temas visuais por organização (campo ``Organizacao.tema``).

- ``portao``: a identidade da República Portão dos Fundos — boneco animado nos
  cabeçalhos e atalhos, logo, fundo quadriculado, animação da porta na troca de
  página e destaque dourado (o chopp).
- ``padrao``: tema neutro do ERP para qualquer outro cliente — mesmas telas e
  componentes, sem boneco nem marca da Portão, fundo liso, destaque azul e o
  nome curto da organização no lugar do logo.
- ``industria``: visual da versão para indústria — menu lateral com ícones de
  linha, laranja como destaque, verde-água para o que está bom, cartões
  arredondados e títulos sem caixa alta.

Os templates leem ``tema`` (context processor ``core.context_processors.marca``).
"""
from django.templatetags.static import static

TEMAS = {
    'portao': {
        'boneco': True,
        'classe_corpo': 'rpf-quadriculado',
        'css': None,
        'favicon': 'core/brand/favicon.svg',
        'icone_192': 'core/brand/app-192.png',
        'icone_512': 'core/brand/app-512.png',
        'cor': '#000000',
        'frase_entrada': 'Pela porta da frente, desta vez.',
    },
    'padrao': {
        'boneco': False,
        'classe_corpo': 'tema-padrao',
        'css': 'core/tema/padrao/tema.css',
        'favicon': 'core/tema/padrao/favicon.svg',
        'icone_192': 'core/tema/padrao/app-192.png',
        'icone_512': 'core/tema/padrao/app-512.png',
        'cor': '#1d2b3a',
        'frase_entrada': 'Use seu usuário e senha.',
    },
    'industria': {
        'boneco': False,
        'lateral': True,  # menu lateral com ícones em vez do menu do topo
        'classe_corpo': 'tema-padrao tema-industria',
        'css': 'core/tema/industria/tema.css',
        'favicon': 'core/tema/industria/favicon.svg',
        'icone_192': 'core/tema/padrao/app-192.png',
        'icone_512': 'core/tema/padrao/app-512.png',
        'cor': '#e8702a',
        'frase_entrada': 'Use seu usuário e senha.',
    },
}


# Visual da loja de ingressos (campo ``Organizacao.tema_loja``): só as páginas dos clientes.
TEMAS_LOJA = {
    'por_do_samba': {
        'css': 'core/loja/temas/por-do-samba/tema.css',
        'favicon': 'core/loja/temas/por-do-samba/favicon.svg',
        'cor': '#800020',
        'classe': 'loja-tema-por-do-samba',
    },
}


def tema_da_loja(organizacao):
    """Tema da loja ou None (usa o tema do sistema)."""
    base = TEMAS_LOJA.get(getattr(organizacao, 'tema_loja', '') or '')
    if not base:
        return None
    tema = dict(base)
    for chave in ('css', 'favicon'):
        tema[chave] = static(tema[chave])
    return tema


def tema_da_organizacao(organizacao):
    """Configuração do tema da organização, com os arquivos já como URL."""
    base = TEMAS.get(getattr(organizacao, 'tema', ''), TEMAS['padrao'])
    tema = dict(base)
    for chave in ('css', 'favicon', 'icone_192', 'icone_512'):
        if tema[chave]:
            tema[chave] = static(tema[chave])
    return tema
