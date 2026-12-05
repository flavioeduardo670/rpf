from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        import core.limite_login  # noqa: F401 - conecta os sinais de login
        from core.organizacao_atual import instalar_filtro_nos_formularios

        instalar_filtro_nos_formularios()
