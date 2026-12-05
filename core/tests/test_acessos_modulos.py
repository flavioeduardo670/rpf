"""Tela de Acessos: só as colunas dos módulos ligados; o acesso de um módulo desligado fica guardado."""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import Morador, Organizacao


class AcessosSoModulosLigadosTests(TestCase):
    def setUp(self):
        self.ana = Morador.objects.create(nome='Ana', acesso_reunioes_visualizar=True, acesso_rock_editar=True)
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))

    def test_todas_as_colunas_com_tudo_ligado(self):
        pagina = self.client.get(reverse('gerenciar_acessos'))
        for rotulo in ('Financeiro', 'Compras', 'Almoxarifado', 'Ordens de serviço', 'Rocks', 'Reuniões'):
            self.assertContains(pagina, f'colspan="2">{rotulo}</th>', count=2, html=False)
        self.assertContains(pagina, 'name="form-0-acesso_reunioes_visualizar"')

    def test_modulos_desligados_somem_e_o_acesso_fica_guardado(self):
        Organizacao.objects.update(modulos=['moradores', 'financeiro', 'compras'])
        pagina = self.client.get(reverse('gerenciar_acessos'))
        self.assertContains(pagina, 'colspan="2">Financeiro</th>', html=False)
        self.assertNotContains(pagina, 'colspan="2">Reuniões</th>', html=False)
        self.assertNotContains(pagina, 'acesso_reunioes_visualizar')
        self.assertNotContains(pagina, 'acesso_rock_editar')
        # Salvar só com as colunas visíveis: marca compras e não apaga reuniões/rock.
        resposta = self.client.post(reverse('gerenciar_acessos'), {
            'form-TOTAL_FORMS': '1', 'form-INITIAL_FORMS': '1', 'form-MIN_NUM_FORMS': '0', 'form-MAX_NUM_FORMS': '1000',
            'form-0-id': self.ana.pk, 'form-0-acesso_compras_visualizar': 'on',
            'usuarios-TOTAL_FORMS': '0', 'usuarios-INITIAL_FORMS': '0', 'usuarios-MIN_NUM_FORMS': '0', 'usuarios-MAX_NUM_FORMS': '1000',
        })
        self.assertRedirects(resposta, reverse('gerenciar_acessos'))
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.acesso_compras_visualizar)
        self.assertTrue(self.ana.acesso_reunioes_visualizar)
        self.assertTrue(self.ana.acesso_rock_editar)
        # Religando o módulo, a coluna volta já marcada.
        Organizacao.objects.update(modulos=[])
        pagina = self.client.get(reverse('gerenciar_acessos'))
        self.assertContains(pagina, 'name="form-0-acesso_reunioes_visualizar" id="id_form-0-acesso_reunioes_visualizar" checked', html=False)

    def test_vocabulario_no_rotulo_dos_eventos(self):
        Organizacao.objects.update(termos={'evento': ['festa', 'festas', 'f']})
        self.assertContains(self.client.get(reverse('gerenciar_acessos')), 'colspan="2">Festas</th>', html=False)
