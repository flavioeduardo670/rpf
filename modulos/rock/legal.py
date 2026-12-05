"""Páginas legais da loja de ingressos: Política de privacidade (com cookies) e Termos de compra.

Os textos usam os dados de cada organização (razão social, CNPJ/CPF, endereço e contatos,
preenchidos em "Minha organização"), porque quem vende e decide sobre os dados dos
clientes é a organização. O sistema (a plataforma) só processa os dados em nome dela.

TERMOS_VERSAO muda sempre que o conteúdo mudar de forma relevante: o aceite gravado no
cadastro (PerfilCliente.termos_versao) diz qual versão cada cliente aceitou.
"""
from django.conf import settings
from django.shortcuts import render

TERMOS_VERSAO = '2026-12-05'
PRAZO_ARREPENDIMENTO_DIAS = 7
ANTECEDENCIA_REEMBOLSO_HORAS = 48


def identificacao_do_vendedor(organizacao):
    """Dados que a lei do comércio eletrônico (Decreto 7.962/2013) pede na loja; falta = None."""
    whatsapp = ''.join(c for c in (organizacao.whatsapp or '') if c.isdigit())
    return {
        'nome': organizacao.razao_social or organizacao.nome,
        'documento': organizacao.documento,
        'endereco': ', '.join(p for p in (organizacao.endereco_publico, organizacao.cidade) if p),
        'email': organizacao.email_contato,
        'whatsapp': whatsapp,
        'instagram': organizacao.instagram,
        'completa': bool(organizacao.documento and organizacao.email_contato and (organizacao.endereco_publico or organizacao.cidade)),
    }


def _contexto(organizacao):
    return {
        'loja': organizacao,
        'vendedor': identificacao_do_vendedor(organizacao),
        'produto_nome': settings.PRODUTO_NOME,
        'versao': TERMOS_VERSAO,
        'prazo_arrependimento': PRAZO_ARREPENDIMENTO_DIAS,
        'antecedencia_horas': ANTECEDENCIA_REEMBOLSO_HORAS,
    }


def privacidade(request, org):
    from .loja import _organizacao_da_loja

    return render(request, 'rock/loja/privacidade.html', _contexto(_organizacao_da_loja()))


def termos(request, org):
    from .loja import _organizacao_da_loja

    return render(request, 'rock/loja/termos.html', _contexto(_organizacao_da_loja()))
