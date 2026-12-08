"""Módulos do ERP e quais estão ligados para cada cliente.

Cada organização liga só o que usa. Um módulo desligado some do menu e da
página inicial, suas páginas respondem 404 e os itens dele saem do
calendário e do perfil.

Chave do módulo = "variante" usada no menu e no boneco (core/context_processors.py).
Textos entre chaves vêm do vocabulário do cliente (core/terminologia.py).
"""
from django.http import Http404

# chave -> (rótulo, descrição, obrigatório)
MODULOS = {
    'moradores': ('{Membros}', 'Cadastro das pessoas, {unidades} e funções.', True),
    'financeiro': ('Financeiro', '{Cobranca}, rateio das contas, boleto PIX e prestação de contas.', False),
    'compras': ('Compras', 'Notas fiscais (inclusive pelo QR Code) e parcelas.', False),
    'almoxarifado': ('Almoxarifado', 'Estoque, locais de armazenamento e consumo de produtos.', False),
    'manutencao': ('Ordens de serviço', 'Pedidos de conserto e materiais usados.', False),
    'rock': ('{Eventos}', '{Eventos} com lotes e venda de ingressos por PIX.', False),
    'reunioes': ('Reuniões', 'Pautas, atas e plano de ação.', False),
    'calendario': ('Calendário', 'Agenda do mês, com os itens dos outros módulos.', False),
    'melhoria': ('Melhoria contínua', 'Ideias, projetos A3/PDCA, Kaizen, Pareto, Ishikawa e aprovações.', False),
    'utilidades': ('Utilidades', 'Sensores de água, vapor, ar comprimido e energia, com limites e alertas.', False),
    'demanda': ('Demanda (S&OP)', 'Plano de vendas, revisões, WMAPE, aderência e previsão estatística por produto.', False),
    'producao': ('Produção', 'Receitas, lotes e consumo de matéria-prima previsto × real, com balanças e coletores.', False),
    'financas': ('Financeiro gerencial', 'Centros de custo, plano de contas, contas a pagar e receber, fluxo de caixa, DRE e orçado × realizado.', False),
    'suprimentos': ('Compras com aprovação', 'Requisição com centro de custo, aprovação por alçada, mapa de cotação, pedido e recebimento. Liga junto o Financeiro gerencial.', False),
}

TODOS = list(MODULOS)
OBRIGATORIOS = {chave for chave, (_r, _d, obrigatorio) in MODULOS.items() if obrigatorio}

# Módulo que só funciona com outro: ligar o primeiro liga o segundo junto.
# (As compras com aprovação usam os centros de custo e o plano de contas do
# financeiro gerencial, e o recebimento lança lá as contas a pagar.)
REQUISITOS = {
    'suprimentos': ('financas',),
}

# Pacote inicial de cada segmento. É só o ponto de partida: qualquer
# organização pode ligar qualquer módulo (Admin ou "Minha organização").
PADRAO_POR_SEGMENTO = {
    'moradia': [m for m in TODOS if m not in ('melhoria', 'utilidades', 'demanda', 'producao', 'financas', 'suprimentos')],
    'bar': ['moradores', 'financeiro', 'compras', 'almoxarifado', 'manutencao', 'rock', 'calendario'],
    'mercado': ['moradores', 'financeiro', 'compras', 'almoxarifado', 'manutencao', 'calendario'],
    'agro': ['moradores', 'financeiro', 'compras', 'almoxarifado', 'manutencao', 'calendario'],
    'saude': ['moradores', 'financeiro', 'compras', 'almoxarifado', 'manutencao', 'reunioes', 'calendario'],
    'industria': ['moradores', 'financas', 'suprimentos', 'almoxarifado', 'manutencao', 'reunioes', 'calendario', 'melhoria', 'utilidades', 'demanda', 'producao'],
    'outro': ['moradores', 'financeiro', 'compras', 'calendario'],
}

# Endereços que continuam abertos mesmo com o módulo desligado: notificações
# do Mercado Pago chegam por eles e não podem ser perdidas.
CAMINHOS_LIVRES = ('/rock/pix/webhook/', '/financeiro/pix/webhook/', '/utilidades/api/', '/producao/api/')


def modulos_do_segmento(segmento):
    return list(PADRAO_POR_SEGMENTO.get(segmento) or PADRAO_POR_SEGMENTO['outro'])


def resolver_ativos(segmento, escolhidos):
    """Módulos ligados: os escolhidos (ou o pacote do segmento) + os obrigatórios."""
    base = set(m for m in (escolhidos or []) if m in MODULOS) or set(modulos_do_segmento(segmento))
    for modulo in list(base):
        base.update(REQUISITOS.get(modulo, ()))
    return frozenset(base) | OBRIGATORIOS


def opcoes_para_formulario(termos):
    """(chave, 'Rótulo — descrição') para as caixas de seleção do Admin."""
    return [
        (chave, f'{rotulo.format_map(termos)} — {descricao.format_map(termos)}' + (' (sempre ligado)' if obrigatorio else ''))
        for chave, (rotulo, descricao, obrigatorio) in MODULOS.items()
    ]


def modulo_do_caminho(caminho):
    """Módulo dono de uma URL (pelo prefixo do menu), ou None."""
    from core.context_processors import SECOES

    for prefixo, variante, _rotulo, _rota, _permissao in SECOES:
        if variante in MODULOS and (caminho == prefixo or caminho.startswith(prefixo + '/')):
            return variante
    return None


class ModuloAtivoMiddleware:
    """Responde 404 para páginas de módulos que o cliente não ligou."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        caminho = request.path
        if not caminho.startswith(CAMINHOS_LIVRES):
            modulo = modulo_do_caminho(caminho)
            if modulo:
                from core.models import Organizacao

                if modulo not in Organizacao.atual().modulos_ativos:
                    raise Http404('Módulo não disponível para esta organização.')
        return self.get_response(request)
