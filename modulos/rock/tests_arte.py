"""Arte do rock: imagens reduzidas no banco, vídeos por link, capa, tema perto do rock e "Neste dia"."""
import io
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from core.models import ArteRock, LoteIngressoRock, Morador, Organizacao, RockEvento
from core.services.arte_rock import cor_do_texto, momento_do_rock


def imagem(nome='arte.png', tamanho=(2400, 1200), cor=(200, 30, 60)):
    buffer = io.BytesIO()
    Image.new('RGB', tamanho, cor).save(buffer, 'PNG')
    return SimpleUploadedFile(nome, buffer.getvalue(), content_type='image/png')


class ArteDoRockTests(TestCase):
    def setUp(self):
        self.hoje = date.today()
        self.rock = RockEvento.objects.create(nome='Rock Junino', tipo='nosso', data=self.hoje + timedelta(days=3), dias_tema=7)
        LoteIngressoRock.objects.create(rock_evento=self.rock, nome='1º lote', quantidade_total=50, preco=Decimal('30'))
        self.client.force_login(User.objects.create_superuser('dono', 'dono@example.com', 'x'))
        self.url = reverse('arte_rock', args=[self.rock.pk])

    def test_enviar_imagens_reduz_e_primeira_divulgacao_vira_capa(self):
        self.client.post(self.url, {'acao': 'enviar', 'tipo': 'divulgacao', 'imagens': [imagem('a.png'), imagem('b.png', (800, 800))]})
        artes = list(ArteRock.objects.filter(rock_evento=self.rock).order_by('id'))
        self.assertEqual(len(artes), 2)
        self.assertEqual((artes[0].largura, artes[0].altura), (1600, 800))
        self.assertEqual([a.capa for a in artes], [True, False])
        grande = self.client.get(reverse('arte_rock_imagem', args=[artes[0].pk]))
        self.assertEqual(grande['Content-Type'], 'image/jpeg')
        self.assertEqual(Image.open(io.BytesIO(grande.content)).size, (1600, 800))
        mini = self.client.get(reverse('arte_rock_imagem', args=[artes[0].pk]) + '?t=m')
        self.assertEqual(max(Image.open(io.BytesIO(mini.content)).size), 480)
        baixar = self.client.get(reverse('arte_rock_imagem', args=[artes[0].pk]) + '?baixar=1')
        self.assertIn('attachment', baixar['Content-Disposition'])
        # Trocar a capa.
        self.client.post(self.url, {'acao': 'capa', 'arte': artes[1].pk})
        self.assertEqual(list(ArteRock.objects.filter(capa=True).values_list('pk', flat=True)), [artes[1].pk])

    def test_arquivo_invalido_e_video(self):
        ruim = SimpleUploadedFile('x.png', b'nao e imagem', content_type='image/png')
        resposta = self.client.post(self.url, {'acao': 'enviar', 'tipo': 'foto', 'imagens': [ruim]}, follow=True)
        self.assertContains(resposta, 'não conseguimos abrir')
        self.client.post(self.url, {'acao': 'video', 'link_video': 'nao-e-link'})
        self.client.post(self.url, {'acao': 'video', 'link_video': 'https://www.instagram.com/reel/abc/', 'titulo': 'Aftermovie'})
        self.assertEqual(list(ArteRock.objects.values_list('tipo', 'link_video')), [('video', 'https://www.instagram.com/reel/abc/')])
        self.assertContains(self.client.get(self.url), 'Aftermovie')

    def test_tema_perto_do_rock_no_sistema_e_na_loja(self):
        self.client.post(self.url, {'acao': 'tema', 'cor_principal': '#1A0033', 'cor_destaque': '#FFD000', 'dias_tema': '7'})
        self.client.post(self.url, {'acao': 'enviar', 'tipo': 'divulgacao', 'imagens': [imagem()]})
        self.rock.refresh_from_db()
        self.assertEqual((self.rock.cor_principal, self.rock.cor_destaque), ('#1a0033', '#ffd000'))
        inicio = self.client.get(reverse('home'))
        self.assertContains(inicio, 'Faltam 3 dias para Rock Junino')
        self.assertContains(inicio, '--rock-principal: #1a0033')
        self.assertContains(inicio, '--amarelo: #ffd000')  # destaque claro entra nos botões
        self.assertContains(inicio, reverse('arte_rock_imagem', args=[ArteRock.objects.get().pk]))
        # Loja: a mesma faixa com link para comprar, a capa pública na vitrine.
        self.client.logout()
        slug = Organizacao.objects.get().slug
        vitrine = self.client.get(reverse('loja_vitrine', kwargs={'org': slug}))
        self.assertContains(vitrine, 'Faltam 3 dias para Rock Junino')
        capa = reverse('loja_capa_evento', kwargs={'org': slug, 'evento_id': self.rock.pk})
        self.assertContains(vitrine, capa)
        self.assertEqual(self.client.get(capa)['Content-Type'], 'image/jpeg')
        self.assertNotContains(vitrine, '--rock-principal')  # loja com tema próprio (Pôr do Samba) mantém as cores dela
        Organizacao.objects.update(tema_loja='')
        self.assertContains(self.client.get(reverse('loja_vitrine', kwargs={'org': slug})), '--rock-principal: #1a0033')
        # Fora dos dias de tema, nada muda.
        RockEvento.objects.filter(pk=self.rock.pk).update(dias_tema=2)
        self.assertNotContains(self.client.get(reverse('loja_vitrine', kwargs={'org': slug})), 'Faltam 3 dias')

    def test_destaque_escuro_nao_troca_os_botoes(self):
        RockEvento.objects.filter(pk=self.rock.pk).update(cor_principal='#ffffff', cor_destaque='#000080')
        self.assertEqual(cor_do_texto('#000080'), '#ffffff')
        inicio = self.client.get(reverse('home'))
        self.assertContains(inicio, '--rock-destaque: #000080')
        self.assertNotContains(inicio, '--amarelo: #000080')

    def test_neste_dia_com_fotos_e_cores_do_rock_antigo(self):
        RockEvento.objects.filter(pk=self.rock.pk).update(dias_tema=0)
        try:
            antiga = self.hoje.replace(year=self.hoje.year - 2)
        except ValueError:  # 29/02
            self.skipTest('Sem o mesmo dia dois anos atrás.')
        antigo = RockEvento.objects.create(nome='Rock da Lua', tipo='nosso', data=antiga, cor_principal='#003300', cor_destaque='#99ff99')
        self.client.post(reverse('arte_rock', args=[antigo.pk]), {'acao': 'enviar', 'tipo': 'foto', 'imagens': [imagem('f1.png'), imagem('f2.png')]})
        momento = momento_do_rock(self.hoje)
        self.assertIsNone(momento['proximo'])
        self.assertEqual((momento['lembrancas'][0]['anos'], len(momento['lembrancas'][0]['fotos'])), (2, 2))
        self.assertEqual(momento['tema']['motivo'], 'lembranca')
        inicio = self.client.get(reverse('home'))
        self.assertContains(inicio, 'Neste dia, há 2 anos: Rock da Lua')
        self.assertContains(inicio, '--rock-principal: #003300')

    def test_quem_so_ve_nao_altera_e_membro_sem_rock_ve_faixa_sem_link(self):
        RockEvento.objects.filter(pk=self.rock.pk).update(cor_principal='#1a0033', cor_destaque='#ffd000')
        so_ve = User.objects.create_user('ve', password='x')
        Morador.objects.create(nome='Vê', user=so_ve, acesso_rock_visualizar=True)
        self.client.force_login(so_ve)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.post(self.url, {'acao': 'tema', 'cor_principal': '#000000', 'cor_destaque': '#ffffff'}).status_code, 403)
        sem_rock = User.objects.create_user('sem', password='x')
        Morador.objects.create(nome='Sem', user=sem_rock)
        self.client.force_login(sem_rock)
        inicio = self.client.get(reverse('home'))
        self.assertContains(inicio, 'Faltam 3 dias para Rock Junino')
        self.assertNotContains(inicio, 'Ver o rock')
