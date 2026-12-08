"""Cria uma organização de demonstração do segmento indústria (fábrica de sucos).

Todos os dados são inventados: servem para apresentar o módulo de melhoria
contínua sem usar informação real de nenhuma empresa.

    python manage.py criar_demo_industria --nome "Fábrica de Sucos (demo)"

Também cria 30 dias de lotes de produção com o consumo de matéria-prima, os
sensores de utilidades com 7 dias de leituras e uma chave de
aparelho (linha ``demo-industria-chave=`` em .dev-credentials.txt) para o
comando simular_sensores.

Logins criados (mesma senha): ``demo.gestora`` (gestora, aprova etapas) e
``demo.operador`` (só envia ideias e vê). A senha vem de ``--senha`` ou é
gerada e gravada em ``.dev-credentials.txt`` (fora do git).
Rodar de novo apaga e recria os dados da demonstração.
"""
import secrets
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.models import Morador, Organizacao, Vinculo
from core.organizacao_atual import definir_organizacao, desfazer
from modulos.melhoria.models import Acao, Aprovacao, Causa, Ideia, ItemPareto, Projeto
from modulos.demanda.models import ItemPlano, Produto, Venda
from modulos.producao.models import Consumo, ItemReceita, Linha, Lote, MateriaPrima, Receita
from modulos.producao.simulacao import carregar as carregar_producao
from modulos.financas import simulacao as simulacao_financas
from modulos.financas.models import Baixa, CentroCusto, ContaBancaria, ContaContabil, Orcamento, Parceiro, Rateio, Titulo
from modulos.suprimentos.models import Cotacao, ItemCotacao, ItemRequisicao, Pedido, Requisicao
from modulos.demanda.simulacao import gerar as gerar_demanda, ultimo_mes_fechado
from modulos.utilidades.models import Alerta, ChaveDispositivo, Leitura, Sensor
from modulos.utilidades.servicos import registrar_leitura
from modulos.utilidades.simulacao import PERFIS, historico

SLUG = 'demo-industria'

PESSOAS = [
    # username, nome, apelido, função, gestor, edita melhoria
    ('demo.gestora', 'Ana Ribeiro', 'Ana', 'Coordenadora de Qualidade e Melhoria Contínua', True, True),
    ('demo.operador', 'Bruno Lima', 'Bruno', 'Operador de envase — linha 200 ml', False, False),
    (None, 'Carla Mendes', 'Carla', 'Técnica de manutenção', False, True),
    (None, 'Diego Souza', 'Diego', 'Supervisor de utilidades', False, True),
    (None, 'Elisa Prado', 'Elisa', 'Analista de PCP', False, True),
]


class Command(BaseCommand):
    help = 'Cria (ou recria) a organização de demonstração da indústria com dados de melhoria contínua.'

    def add_arguments(self, parser):
        parser.add_argument('--nome', default='Fábrica de Sucos (demonstração)')
        parser.add_argument('--nome-curto', default='DEMO')
        parser.add_argument('--senha', default='')

    @transaction.atomic
    def handle(self, *args, **opts):
        org, _ = Organizacao.objects.update_or_create(
            slug=SLUG,
            defaults={
                'nome': opts['nome'], 'nome_curto': opts['nome_curto'][:30], 'segmento': 'industria',
                'tema': 'industria', 'cidade': 'Viçosa', 'modulos': [], 'ativa': True,
            },
        )
        token = definir_organizacao(org)
        try:
            CentroCusto.todas_as_organizacoes.filter(organizacao=org).update(pai=None)  # a árvore protege o pai
            for modelo in (Baixa, Rateio, Titulo, Orcamento, Pedido, ItemCotacao, Cotacao, ItemRequisicao, Requisicao, Consumo, Lote, ItemReceita, Receita, Linha, MateriaPrima, Venda, ItemPlano, Produto, Alerta, Leitura, Sensor, ChaveDispositivo, Acao, Aprovacao, Causa, ItemPareto, Projeto, Ideia, CentroCusto, ContaContabil, Parceiro, ContaBancaria):
                modelo.todas_as_organizacoes.filter(organizacao=org).delete()
            senha = opts['senha'] or self._senha_gravada() or secrets.token_urlsafe(9)
            pessoas = self._pessoas(org, senha)
            self._dados(pessoas)
            chave = self._utilidades()
            self._demanda()
            self._financas_e_compras()
        finally:
            desfazer(token)
        self._gravar('demo-industria-chave', chave)
        if not opts['senha']:
            self._gravar('demo-industria', senha)
        self.stdout.write(self.style.SUCCESS(
            f'Demonstração pronta: {org.nome}. Logins demo.gestora e demo.operador; '
            f'senha em .dev-credentials.txt' if not opts['senha'] else f'Demonstração pronta: {org.nome}.'
        ))

    # --- senha local (fora do git) -------------------------------------------------
    def _arquivo(self):
        return Path(settings.BASE_DIR) / '.dev-credentials.txt'

    def _senha_gravada(self):
        arquivo = self._arquivo()
        if arquivo.exists():
            for linha in arquivo.read_text(encoding='utf-8').splitlines():
                if linha.startswith('demo-industria='):
                    return linha.split('=', 1)[1].strip()
        return ''

    def _gravar(self, nome, valor):
        arquivo = self._arquivo()
        linhas = arquivo.read_text(encoding='utf-8').splitlines() if arquivo.exists() else []
        linhas = [l for l in linhas if not l.startswith(f'{nome}=')] + [f'{nome}={valor}']
        arquivo.write_text('\n'.join(linhas) + '\n', encoding='utf-8')

    # --- pessoas -------------------------------------------------------------------
    def _pessoas(self, org, senha):
        User = get_user_model()
        pessoas = {}
        for ordem, (username, nome, apelido, funcao, gestor, edita) in enumerate(PESSOAS):
            user = None
            if username:
                user, _ = User.objects.get_or_create(username=username, defaults={'first_name': apelido})
                user.set_password(senha)
                user.first_name = nome.split()[0]
                user.last_name = nome.split()[-1]
                user.save()
                Vinculo.objects.update_or_create(usuario=user, organizacao=org, defaults={'papel': 'gestor' if gestor else 'membro'})
            morador, _ = Morador.objects.update_or_create(
                nome=nome,
                defaults={
                    'user': user, 'apelido': apelido, 'funcoes': funcao, 'ordem_hierarquia': ordem, 'ativo': True,
                    'acesso_melhoria_visualizar': True, 'acesso_melhoria_editar': edita,
                    'acesso_utilidades_visualizar': True, 'acesso_utilidades_editar': edita,
                    'acesso_demanda_visualizar': True, 'acesso_demanda_editar': edita,
                    'acesso_producao_visualizar': True, 'acesso_producao_editar': edita,
                    'acesso_financas_visualizar': True, 'acesso_financas_editar': edita,
                    'acesso_suprimentos_visualizar': True, 'acesso_suprimentos_editar': edita,
                    'acesso_reunioes_visualizar': True, 'acesso_manutencao_visualizar': True,
                },
            )
            pessoas[apelido] = morador
        return pessoas

    # --- dados de melhoria contínua -----------------------------------------------
    def _dados(self, p):
        hoje = timezone.localdate()
        agora = timezone.now()

        def dias(n):
            return hoje + timedelta(days=n)

        ideias = {}
        for chave, titulo, area, autor, g, u, t, ganho, status, idade, descricao in [
            ('agua_cip', 'Reaproveitar a água do último enxágue do CIP', 'utilidades', 'Diego', 4, 3, 4, 38000, 'projeto', 70,
             'A água do enxágue final do CIP sai quase limpa e vai direto para o esgoto. Dá para guardar num tanque e usar na lavagem de pisos e caixas.'),
            ('setup_200', 'Check-list de troca de sabor na envasadora 200 ml', 'producao', 'Bruno', 4, 4, 3, 52000, 'projeto', 95,
             'Cada turno faz a troca de sabor de um jeito. Perdemos produto na drenagem e na purga até acertar o Brix.'),
            ('nivel_xarope', 'Sensor de nível no tanque de xarope', 'manutencao', 'Carla', 5, 4, 4, 27000, 'aprovada', 20,
             'O tanque de xarope transbordou duas vezes no mês. Um sensor de nível com alarme evitaria a perda e a limpeza.'),
            ('fefo', 'Etiqueta colorida por validade nos lotes de polpa', 'logistica', 'Elisa', 3, 3, 3, 15000, 'avaliacao', 12,
             'Às vezes usamos polpa nova antes da antiga. Cores por mês de validade ajudam a seguir o FEFO no almoxarifado.'),
            ('compressor', 'Desligar o compressor reserva fora do horário de produção', 'utilidades', 'Diego', 3, 4, 3, 21000, 'projeto', 120,
             'O compressor reserva fica ligado no fim de semana sem necessidade.'),
            ('cloro', 'Medir o cloro livre da água de processo em tempo real', 'qualidade', 'Ana', 5, 5, 4, 18000, 'projeto', 8,
             'Hoje a medição é manual a cada 4 horas. De madrugada o cloro cai abaixo de 0,5 mg/L e só descobrimos depois.'),
            ('tampas', 'Reduzir paradas por falta de tampa na linha 1 L', 'logistica', 'Bruno', 4, 3, 4, 30000, 'recebida', 3,
             'A linha 1 L parou 6 vezes em novembro esperando tampa chegar do almoxarifado.'),
            ('vazamento_ar', 'Ronda de vazamentos de ar comprimido com ultrassom', 'manutencao', 'Carla', 3, 2, 4, 14000, 'recebida', 2,
             'Ouvimos vazamentos nas conexões da linha 1 L. Uma ronda mensal resolveria.'),
            ('sugestoes', 'Mural digital de sugestões no refeitório', 'administrativo', 'Elisa', 2, 2, 2, 0, 'reprovada', 40,
             'Um QR Code no refeitório para mandar ideias pelo celular.'),
        ]:
            ideia = Ideia.objects.create(
                titulo=titulo, area=area, autor=p[autor], gravidade=g, urgencia=u, tendencia=t,
                ganho_estimado=Decimal(ganho), status=status, descricao=descricao,
                criada_em=agora - timedelta(days=idade),
                parecer='Já existe o envio pelo próprio sistema.' if status == 'reprovada' else '',
            )
            ideias[chave] = ideia

        # 1. A3 em execução: perda na troca de sabor
        setup = Projeto.objects.create(
            titulo='Reduzir a perda de produto na troca de sabor da linha 200 ml', ideia=ideias['setup_200'],
            metodo='a3', area='producao', lider=p['Ana'], etapa='executar', inicio=dias(-80), prazo=dias(25),
            contexto='A linha 200 ml troca de sabor até 4 vezes por dia. Cada troca joga fora produto na drenagem e na purga, e o tempo de setup varia muito entre os turnos.',
            situacao_atual='Perda média de 3,8% do volume produzido nos dias com troca (set–out). Setup leva de 35 a 70 minutos.',
            indicador='Perda de produto na troca de sabor', unidade='%',
            valor_inicial=Decimal('3.8'), valor_meta=Decimal('2.0'), valor_atual=Decimal('2.9'),
            ganho_estimado=Decimal('96000'),
        )
        for cat, qtd in [('Drenagem do tanque de mistura', 42), ('Purga até acertar o Brix', 31), ('Ajuste do volume de enchimento', 14),
                         ('Embalagens perdidas no setup', 9), ('Amostras de laboratório', 4)]:
            ItemPareto.objects.create(projeto=setup, categoria=cat, ocorrencias=qtd)
        causas = {}
        for chave, cat, desc, raiz, porques in [
            ('sequencia', 'metodo', 'Sem sequência padrão de troca', True,
             'Cada turno faz a troca de um jeito\nNunca foi escrito um procedimento\nO conhecimento está com dois operadores antigos'),
            ('brix', 'medida', 'Brix medido só no laboratório', True,
             'A linha espera o resultado do laboratório para liberar\nNão há refratômetro na linha\nNunca foi orçado'),
            ('valvula', 'maquina', 'Válvula de dreno pequena', False, ''),
            ('treino', 'mao_de_obra', 'Operadores novos sem treino de setup', False, ''),
            ('xarope', 'material', 'Brix do xarope varia entre lotes', False, ''),
            ('calor', 'meio_ambiente', 'Calor do verão aumenta a espuma', False, ''),
        ]:
            causas[chave] = Causa.objects.create(projeto=setup, categoria=cat, descricao=desc, causa_raiz=raiz, porques=porques)
        for o_que, causa, quem, quando, quanto, status, como in [
            ('Escrever o POP de troca de sabor com fotos', 'sequencia', 'Ana', -30, 0, 'concluida', 'Cronometrar 3 trocas e juntar o melhor de cada turno'),
            ('Treinar os 3 turnos no novo POP', 'sequencia', 'Bruno', -5, 0, 'andamento', 'Treinamento prático na própria linha, 1 hora por turno'),
            ('Comprar refratômetro digital para a linha', 'brix', 'Elisa', -2, 4800, 'pendente', 'Cotação com 3 fornecedores'),
            ('Medir a perda por troca durante 4 semanas', None, 'Ana', 20, 0, 'pendente', 'Planilha de perda por turno, lançada no sistema'),
        ]:
            Acao.objects.create(
                projeto=setup, causa=causas.get(causa), o_que=o_que, por_que='Eliminar a causa raiz' if causa else 'Comprovar o ganho',
                onde='Linha 200 ml', quem=quem, quando=dias(quando), como=como, quanto=Decimal(quanto), status=status,
            )
        Aprovacao.objects.create(projeto=setup, etapa='planejar', decisao='pedido', comentario='A3 completo, com causas raiz confirmadas.', em=agora - timedelta(days=40))
        Aprovacao.objects.create(projeto=setup, etapa='planejar', decisao='aprovado', comentario='Pode executar. Incluir o refratômetro no orçamento.', em=agora - timedelta(days=38))

        # 2. A3 em verificação: água por litro envasado
        agua = Projeto.objects.create(
            titulo='Reduzir o consumo de água por litro envasado', ideia=ideias['agua_cip'], metodo='a3', area='utilidades',
            lider=p['Diego'], etapa='verificar', inicio=dias(-65), prazo=dias(10),
            contexto='Água é o maior custo de utilidades depois da energia, e a outorga do poço está perto do limite.',
            situacao_atual='3,1 litros de água para cada litro de produto envasado (média de 3 meses).',
            indicador='Água por litro envasado', unidade='L/L', valor_inicial=Decimal('3.1'), valor_meta=Decimal('2.4'),
            valor_atual=Decimal('2.6'), ganho_estimado=Decimal('38000'),
            verificacao='Depois do tanque de reúso, o consumo caiu para 2,6 L/L em 3 semanas. Falta atacar a lavagem de pisos.',
        )
        for cat, qtd in [('Limpeza CIP', 48), ('Lavagem de pisos e caixas', 22), ('Resfriamento de garrafas', 15), ('Vazamentos', 10), ('Outros', 5)]:
            ItemPareto.objects.create(projeto=agua, categoria=cat, ocorrencias=qtd)
        reuso = Causa.objects.create(projeto=agua, categoria='metodo', descricao='Água do enxágue final vai para o esgoto', causa_raiz=True,
                                     porques='O CIP descarta tudo\nNão havia onde guardar a água\nNinguém mediu a qualidade dela')
        Causa.objects.create(projeto=agua, categoria='maquina', descricao='Mangueiras sem bico de fechamento', causa_raiz=False)
        Causa.objects.create(projeto=agua, categoria='medida', descricao='Sem hidrômetro por setor', causa_raiz=True)
        Acao.objects.create(projeto=agua, causa=reuso, o_que='Instalar tanque de reúso de 5 m³', quem='Diego', quando=dias(-35), quanto=Decimal('12500'), status='concluida', onde='Casa de utilidades')
        Acao.objects.create(projeto=agua, o_que='Bicos de fechamento em todas as mangueiras', quem='Carla', quando=dias(-10), quanto=Decimal('900'), status='concluida', onde='Produção')
        Acao.objects.create(projeto=agua, o_que='Hidrômetros por setor ligados ao sistema', quem='Diego', quando=dias(15), quanto=Decimal('6000'), status='andamento', onde='CIP, envase e pisos',
                            como='Leitura automática (sensores) para o painel de utilidades')
        for etapa, dias_atras in (('planejar', 50), ('executar', 12)):
            Aprovacao.objects.create(projeto=agua, etapa=etapa, decisao='pedido', em=agora - timedelta(days=dias_atras + 1))
            Aprovacao.objects.create(projeto=agua, etapa=etapa, decisao='aprovado', em=agora - timedelta(days=dias_atras))

        # 3. Planejamento aguardando aprovação: cloro livre
        cloro = Projeto.objects.create(
            titulo='Cloro livre fora da faixa na água de processo', ideia=ideias['cloro'], metodo='a3', area='qualidade',
            lider=p['Ana'], etapa='planejar', aprovacao='aguardando', inicio=dias(-7), prazo=dias(60),
            contexto='A água de processo entra no produto e na limpeza. Cloro abaixo da faixa é risco microbiológico; acima, altera o sabor.',
            situacao_atual='7,5% das leituras manuais de novembro ficaram fora de 0,5–2,0 mg/L. As leituras são a cada 4 horas.',
            indicador='Leituras de cloro fora da faixa', unidade='%', valor_inicial=Decimal('7.5'), valor_meta=Decimal('1.0'),
            ganho_estimado=Decimal('18000'),
        )
        for cat, qtd in [('Abaixo de 0,5 mg/L na madrugada', 19), ('Acima de 2,0 após reposição', 8), ('Leitura não registrada', 6)]:
            ItemPareto.objects.create(projeto=cloro, categoria=cat, ocorrencias=qtd)
        Causa.objects.create(projeto=cloro, categoria='medida', descricao='Medição manual a cada 4 horas', causa_raiz=True,
                             porques='Não há analisador online\nO problema só aparece na leitura seguinte\nNinguém é avisado na hora')
        Causa.objects.create(projeto=cloro, categoria='metodo', descricao='Dosagem fixa, sem ajuste pela vazão', causa_raiz=False)
        Causa.objects.create(projeto=cloro, categoria='meio_ambiente', descricao='Consumo de água cai de madrugada', causa_raiz=False)
        Acao.objects.create(projeto=cloro, o_que='Analisador de cloro livre online com alarme', quem='Diego', quando=dias(30), quanto=Decimal('15000'),
                            como='Sensor ligado ao módulo de utilidades do sistema; alerta por e-mail fora da faixa', onde='Saída do reservatório')
        Aprovacao.objects.create(projeto=cloro, etapa='planejar', decisao='pedido', comentario='Pedimos aprovação para comprar o analisador.', em=agora - timedelta(days=1))

        # 4. Padronização: compressor reserva
        comp = Projeto.objects.create(
            titulo='Desligar o compressor reserva fora do horário de produção', ideia=ideias['compressor'], metodo='kaizen',
            area='utilidades', lider=p['Diego'], etapa='agir', inicio=dias(-110), prazo=dias(-3),
            indicador='Energia do ar comprimido', unidade='kWh/mês', valor_inicial=Decimal('21400'), valor_meta=Decimal('17000'),
            valor_atual=Decimal('17600'), ganho_estimado=Decimal('21000'), ganho_real=Decimal('18500'),
            verificacao='Consumo caiu 18% em 2 meses.', padronizacao='Item incluído no check-list de fim de turno da utilidades.',
        )
        Acao.objects.create(projeto=comp, o_que='Temporizador no compressor reserva', quem='Carla', quando=dias(-90), quanto=Decimal('650'), status='concluida')

        # 5. Kaizen concluído: 5S no almoxarifado de peças
        Projeto.objects.create(
            titulo='5S no almoxarifado de peças da envasadora', metodo='kaizen', area='manutencao', lider=p['Carla'],
            etapa='concluido', inicio=dias(-150), prazo=dias(-120), concluido_em=dias(-118),
            indicador='Tempo para achar uma peça', unidade='min', valor_inicial=Decimal('14'), valor_meta=Decimal('3'),
            valor_atual=Decimal('2.5'), ganho_estimado=Decimal('10000'), ganho_real=Decimal('12000'),
            verificacao='Tempo médio caiu de 14 para 2,5 minutos.', padronizacao='Auditoria 5S mensal com nota no painel.',
        )

    # --- utilidades: sensores com 7 dias de leituras ------------------------------
    def _utilidades(self):
        sensores = {}
        for codigo, nome, sistema, grandeza, local, minimo, maximo, *_resto, sem_sinal in PERFIS:
            sensores[codigo] = Sensor.objects.create(
                codigo=codigo, nome=nome, sistema=sistema, grandeza=grandeza, local=local,
                limite_min=None if minimo is None else Decimal(str(minimo)),
                limite_max=None if maximo is None else Decimal(str(maximo)),
                minutos_sem_sinal=sem_sinal,
            )
        fim = timezone.localtime()
        for codigo, momento, valor in historico(fim - timedelta(days=7), fim):
            registrar_leitura(sensores[codigo], Decimal(str(valor)), momento)
        primeiro = Alerta.objects.filter(sensor__codigo='cloro-reservatorio').order_by('inicio').first()
        if primeiro:
            primeiro.status = 'encerrado'
            primeiro.observacao = 'Reposição manual de hipoclorito pelo operador da madrugada.'
            primeiro.save(update_fields=['status', 'observacao'])
        _registro, chave = ChaveDispositivo.gerar('Gateway da casa de utilidades (simulador)')
        return chave

    # --- produção, financeiro e compras (ligados pelo centro de custo) --------------
    def _financas_e_compras(self):
        from modulos.producao.models import Linha, MateriaPrima

        User = get_user_model()
        gestora, operador = User.objects.get(username='demo.gestora'), User.objects.get(username='demo.operador')
        agora = timezone.now()
        carregar_producao(agora, operador=operador)
        centros, contas, parceiros = simulacao_financas.carregar(agora, gestor=gestora, operador=operador)
        for codigo, centro in (('linha-200', '2.1.01'), ('linha-250', '2.1.02'), ('linha-1000', '2.1.03')):
            Linha.objects.filter(codigo=codigo).update(centro_custo=centros[centro])
        por_area = {'producao': '2.1', 'qualidade': '2.3', 'utilidades': '3.01', 'manutencao': '3.03', 'logistica': '4.02', 'administrativo': '1.01', 'seguranca': '1.02'}
        setup = None
        for projeto in Projeto.objects.all():
            codigo = '2.1.01' if '200 ml' in projeto.titulo else por_area.get(projeto.area, '1.01')
            projeto.centro_custo = centros[codigo]
            projeto.save(update_fields=['centro_custo'])
            if '200 ml' in projeto.titulo:
                setup = projeto
        simulacao_financas.compras(agora, centros, contas, parceiros, gestora, operador, projeto=setup,
                                   materias={m.codigo: m for m in MateriaPrima.objects.all()})

    # --- demanda: 18 meses de vendas, planos e revisões ------------------------------
    def _demanda(self):
        vendas, planos = gerar_demanda(ultimo_mes_fechado(timezone.localdate()))
        produtos = {}
        for (marca, categoria, ml) in {chave for chave, *_ in vendas}:
            produtos[(marca, categoria, ml)] = Produto.objects.create(marca=marca, categoria=categoria, volume_ml=ml)
        Venda.objects.bulk_create(Venda(produto=produtos[c], mes=m, quantidade=q) for c, m, q in vendas)
        ItemPlano.objects.bulk_create(ItemPlano(produto=produtos[c], mes=m, versao=v, quantidade=q) for c, m, v, q in planos)
