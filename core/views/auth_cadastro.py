from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone

from core.models import Organizacao, Reuniao, RockEvento

from .common import eh_gestor, get_user_morador


# Atalhos da página inicial: (variante do boneco, rota, título, descrição, módulo de permissão)
# Textos entre chaves vêm do vocabulário do cliente (core/terminologia.py).
ATALHOS = [
    ('financeiro', 'financeiro', 'Financeiro', '{Cobranca}, rateio e prestação de contas.', 'financeiro'),
    ('compras', 'compras', 'Compras', 'Notas fiscais e parcelas {do_local}.', 'compras'),
    ('almoxarifado', 'almoxarifado', 'Almoxarifado', 'Estoque e consumo de produtos.', 'estoque'),
    ('manutencao', 'manutencao', 'Ordens de serviço', 'O que precisa de conserto.', 'manutencao'),
    # Faturamento antes de Rocks: Rocks ocupa a linha toda e a grade não fica fora de ordem.
    ('faturamento', 'faturamento_rock', 'Faturamento', 'Quanto cada {evento} e aluguel rendeu.', 'rock'),
    ('rock', 'rock', '{Eventos}', 'Datas, lotes e ingressos.', 'rock'),
    ('reunioes', 'reunioes', 'Reuniões', 'Pautas e atas registradas.', 'reunioes'),
    ('calendario', 'calendario', 'Calendário', 'Tudo que vai acontecer no mês.', 'calendario'),
    ('moradores', 'moradores', '{Membros}', '{Unidades}, cursos e funções.', None),
    ('perfil', 'perfil', 'Meu perfil', 'Seus dados e comprovantes.', None),
]


# Atalho que usa o boneco e o módulo de outra seção.
IMAGEM_DO_ATALHO = {'faturamento': 'financeiro'}
MODULO_DO_ATALHO = {'faturamento': 'rock'}

# Blocos que ganham destaque na grade de atalhos (os demais ficam com contorno).
ESTILO_ATALHO = {'financeiro': 'destaque', 'rock': 'escuro', 'calendario': 'largo'}


def _saudacao(agora):
    if 5 <= agora.hour < 12:
        return 'Bom dia'
    if 12 <= agora.hour < 18:
        return 'Boa tarde'
    return 'Boa noite'


def _resumo_areas(termos, ativos):
    """'contas, compras, rocks e reuniões', só com os módulos ligados."""
    partes = [
        texto for modulo, texto in (
            ('financeiro', 'contas'), ('compras', 'compras'), ('rock', termos['eventos']), ('reunioes', 'reuniões'),
        ) if modulo in ativos
    ]
    if len(partes) > 1:
        return f"{', '.join(partes[:-1])} e {partes[-1]}"
    return partes[0] if partes else ''


def _avisos_casa(termos, ativos):
    """Próximo evento (rock) e próxima reunião, se esses módulos estiverem ligados."""
    hoje = timezone.localdate()
    avisos = []
    if 'rock' in ativos:
        rock = RockEvento.objects.filter(data__gte=hoje).order_by('data').first()
        avisos.append(
            f'{termos["Proximo_evento"]}: {rock.nome}, {rock.data:%d/%m}' if rock
            else f'{termos["Nenhum_evento"]} {termos.concordar("marcado", "evento")} ainda'
        )
    if 'reunioes' in ativos:
        reuniao = Reuniao.objects.filter(data__gte=hoje, status='marcada').order_by('data', 'horario_marcado').first()
        avisos.append(
            f'Próxima reunião: {reuniao.data:%d/%m}, às {reuniao.horario_marcado:%H:%M}'
            if reuniao else 'Nenhuma reunião marcada'
        )
    return avisos


@login_required
def home(request):
    from django.urls import reverse

    from core.context_processors import imagens_boneco, pode_ver_modulo

    morador = get_user_morador(request.user)
    organizacao = Organizacao.atual()
    termos = organizacao.vocabulario
    ativos = organizacao.modulos_ativos

    atalhos = []
    for variante, rota, titulo, descricao, modulo in ATALHOS:
        if variante != 'perfil' and MODULO_DO_ATALHO.get(variante, variante) not in ativos:
            continue
        if variante == 'faturamento' and morador is None and not eh_gestor(request.user):
            continue  # cliente da loja só vê o atalho de ingressos
        if variante == 'rock' and morador is None and not eh_gestor(request.user):
            # Quem não é membro da organização só compra ingressos.
            atalhos.append({'variante': 'rock', 'url': reverse('comprar_rocks'), 'titulo': 'Ingressos',
                            'descricao': 'Compre ingressos para {os_eventos}.'.format_map(termos),
                            'estilo': ESTILO_ATALHO['rock']})
            continue
        if pode_ver_modulo(request.user, modulo):
            atalhos.append({'variante': variante, 'imagem': IMAGEM_DO_ATALHO.get(variante, variante), 'url': reverse(rota),
                            'titulo': titulo.format_map(termos), 'descricao': descricao.format_map(termos),
                            'estilo': ESTILO_ATALHO.get(variante, '')})

    # Botões da saudação: financeiro e calendário, quando a pessoa pode abrir essas seções.
    rotulos_acao = {'financeiro': 'Abrir financeiro', 'calendario': 'Ver calendário'}
    acoes = [{'url': a['url'], 'rotulo': rotulos_acao[a['variante']]} for a in atalhos if a['variante'] in rotulos_acao]

    return render(request, 'core/home.html', {
        'usuario_sem_vinculo': morador is None,
        'atalhos': atalhos,
        'acoes': acoes,
        'saudacao': _saudacao(timezone.localtime()),
        'avisos': _avisos_casa(termos, ativos),
        'resumo_areas': _resumo_areas(termos, ativos),
        'loop_inicio': imagens_boneco('inicio')['loop'] if organizacao.tema == 'portao' else None,
    })


def cadastro(request):
    raise Http404('Cadastro publico desativado.')
