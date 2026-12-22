"""Tipos de aparelho: o que cada um avisa (eventos) e o que ele sabe fazer (ações).

Para integrar um aparelho novo, acrescente uma entrada em ``TIPOS``: as telas, a
API e as validações leem daqui. O circuito e o firmware ficam por conta do
aparelho; o sistema só conhece estes nomes.
"""

TIPOS = {
    'campainha': {
        'nome': 'Campainha',
        'eventos': {'atendido': 'Botão apertado'},
        'acoes': {'tocar': 'Tocar'},
        # Aparelho que chama as pessoas: a ação que um alerta dispara e o evento que o encerra.
        'alerta': {'acao': 'tocar', 'atendido': 'atendido'},
    },
    'interruptor': {
        'nome': 'Interruptor ou tomada',
        'eventos': {'ligou': 'Ligou', 'desligou': 'Desligou'},
        'acoes': {'ligar': 'Ligar', 'desligar': 'Desligar'},
    },
    'sensor_porta': {
        'nome': 'Sensor de porta',
        'eventos': {'abriu': 'Abriu', 'fechou': 'Fechou'},
        'acoes': {},
    },
    # Para experimentar um aparelho antes de criar o tipo dele: aceita qualquer evento.
    'outro': {'nome': 'Outro (só avisos)', 'eventos': None, 'acoes': {}},
}

OPCOES_DE_TIPO = [(chave, tipo['nome']) for chave, tipo in TIPOS.items()]


def acoes_do_tipo(tipo):
    return TIPOS.get(tipo, TIPOS['outro'])['acoes']


def alerta_do_tipo(tipo):
    """{'acao', 'atendido'} de quem serve para alertas, ou None."""
    return TIPOS.get(tipo, TIPOS['outro']).get('alerta')


TIPOS_COM_ALERTA = [chave for chave in TIPOS if alerta_do_tipo(chave)]


def aceita_evento(tipo, evento):
    eventos = TIPOS.get(tipo, TIPOS['outro'])['eventos']
    return eventos is None or evento in eventos


def nome_do_evento(tipo, evento):
    eventos = TIPOS.get(tipo, TIPOS['outro'])['eventos'] or {}
    return eventos.get(evento, evento)
