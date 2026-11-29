from django.db import migrations


def preencher(apps, schema_editor):
    """As permissões de visitantes que já existem são da primeira organização (a Portão)."""
    Organizacao = apps.get_model('core', 'Organizacao')
    AcessoUsuario = apps.get_model('core', 'AcessoUsuario')
    org = Organizacao.objects.order_by('id').first()
    if org is not None:
        AcessoUsuario.objects.filter(organizacao__isnull=True).update(organizacao=org)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0078_acesso_usuario_e_credenciais'),
    ]

    operations = [
        migrations.RunPython(preencher, migrations.RunPython.noop),
    ]
