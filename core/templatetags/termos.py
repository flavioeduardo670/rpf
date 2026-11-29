"""{% concorda 'cadastrado' 'evento' %} -> "cadastrado" (rock) ou "cadastrada" (festa).

Concordância de gênero e número com o vocabulário do cliente (core/terminologia.py).
"""
from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def concorda(context, adjetivo, nome):
    termos = context.get('termos')
    if termos is None:
        return adjetivo
    return termos.concordar(adjetivo, nome)
