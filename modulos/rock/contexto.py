"""Context processor do tema do rock: cores, capa e contagem nos dias antes do rock, e "Neste dia"."""


def momento_do_rock(request):
    from core.models import Organizacao

    org = Organizacao.atual()
    if not org.pk or 'rock' not in org.modulos_ativos:
        return {}
    if not hasattr(request, '_momento_do_rock'):
        from core.services.arte_rock import momento_do_rock as calcular

        momento = calcular()
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated:
            from core.context_processors import pode_ver_modulo

            momento['ve_rock'] = pode_ver_modulo(user, 'rock')
        request._momento_do_rock = momento
    return {'momento_rock': request._momento_do_rock}
