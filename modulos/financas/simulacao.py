"""Dados inventados do financeiro e de compras para a demonstração.

Empresas, valores e nomes são fictícios. A fábrica fatura perto de R$ 1,1 mi
por mês; a linha 200 ml gasta mais matéria-prima que o orçado (o mesmo problema
que o módulo de produção mostra nos lotes), e há compras em todas as etapas.
"""
import random
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from . import servicos
from .models import CentroCusto, ContaBancaria, ContaContabil, Orcamento, Parceiro, Titulo

CENTROS = [
    # código, nome, tipo, alçada
    ('1', 'Administrativo', 'administrativo', 0),
    ('1.01', 'Diretoria e finanças', 'administrativo', 5000),
    ('1.02', 'Gente e gestão', 'administrativo', 3000),
    ('2', 'Produção', 'produtivo', 0),
    ('2.1', 'Envase', 'produtivo', 0),
    ('2.1.01', 'Linha 200 ml', 'produtivo', 2000),
    ('2.1.02', 'Linha 250 ml', 'produtivo', 2000),
    ('2.1.03', 'Linha 1 L', 'produtivo', 2000),
    ('2.2', 'Xaroparia e preparo', 'produtivo', 3000),
    ('2.3', 'Qualidade e laboratório', 'apoio', 3000),
    ('3', 'Utilidades e manutenção', 'apoio', 0),
    ('3.01', 'Tratamento de água', 'apoio', 4000),
    ('3.02', 'Caldeira e ar comprimido', 'apoio', 4000),
    ('3.03', 'Manutenção', 'apoio', 5000),
    ('4', 'Comercial e logística', 'comercial', 0),
    ('4.01', 'Vendas e marketing', 'comercial', 5000),
    ('4.02', 'Expedição e fretes', 'comercial', 3000),
]
CONTAS = [
    ('1.1', 'Venda de produtos', 'receita'),
    ('2.1', 'Impostos sobre vendas', 'deducoes'),
    ('3.1', 'Polpas e concentrados', 'materia_prima'),
    ('3.2', 'Açúcar e insumos', 'materia_prima'),
    ('3.3', 'Embalagens', 'materia_prima'),
    ('4.1', 'Energia elétrica', 'custo_producao'),
    ('4.2', 'Água e tratamento', 'custo_producao'),
    ('4.3', 'Manutenção e peças', 'custo_producao'),
    ('4.4', 'Mão de obra da produção', 'custo_producao'),
    ('4.5', 'Produtos químicos e limpeza', 'custo_producao'),
    ('5.1', 'Fretes de venda', 'despesa_comercial'),
    ('5.2', 'Marketing e trade', 'despesa_comercial'),
    ('6.1', 'Salários administrativos', 'despesa_administrativa'),
    ('6.2', 'Sistemas e serviços', 'despesa_administrativa'),
    ('7.1', 'Juros e tarifas bancárias', 'financeiro'),
    ('8.1', 'Máquinas e equipamentos', 'investimento'),
]
FORNECEDORES = [
    ('Polpas do Vale Ltda.', 'polpas'), ('Usina Doce Serra', 'açúcar'), ('Embalagens Pet Sul', 'embalagens'),
    ('Química Clara', 'químicos e tratamento de água'), ('Energia Zona da Mata', 'energia'),
    ('Transportes Serra Verde', 'fretes'), ('ManuTec Industrial', 'manutenção e peças'),
    ('Frutas Mantiqueira', 'polpas'), ('Açúcar Bom Campo', 'açúcar'), ('Inox Válvulas Sanitárias', 'peças inox'),
]
CLIENTES = ['Rede Bom Preço Supermercados', 'Atacado Central Minas', 'Distribuidora Zona Norte', 'Empório Natural']
# gasto mensal: (conta, fração da receita, [(centro, peso)], fornecedor, parcelas por mês)
GASTOS = [
    ('3.1', .27, [('2.1.01', 45), ('2.1.02', 10), ('2.1.03', 45)], 'Polpas do Vale Ltda.', 3),
    ('3.2', .065, [('2.1.01', 40), ('2.1.02', 20), ('2.1.03', 40)], 'Usina Doce Serra', 2),
    ('3.3', .11, [('2.1.01', 40), ('2.1.02', 20), ('2.1.03', 40)], 'Embalagens Pet Sul', 2),
    ('4.1', .042, [('3.02', 35), ('2.1.01', 20), ('2.1.02', 15), ('2.1.03', 20), ('3.01', 10)], 'Energia Zona da Mata', 1),
    ('4.2', .009, [('3.01', 100)], 'Química Clara', 1),
    ('4.3', .018, [('3.03', 100)], 'ManuTec Industrial', 2),
    ('4.4', .085, [('2.1', 60), ('2.2', 25), ('2.3', 15)], None, 1),
    ('4.5', .011, [('2.3', 50), ('3.01', 50)], 'Química Clara', 1),
    ('5.1', .048, [('4.02', 100)], 'Transportes Serra Verde', 2),
    ('5.2', .022, [('4.01', 100)], None, 1),
    ('6.1', .055, [('1.01', 55), ('1.02', 45)], None, 1),
    ('6.2', .006, [('1.01', 100)], None, 1),
    ('7.1', .007, [('1.01', 100)], None, 1),
]
RECEITA_MENSAL = 1_120_000
DEDUCOES = .18


def _cent(v):
    return Decimal(str(round(v, 2)))


def carregar(agora, gestor=None, operador=None, meses=4, semente=11):
    rng = random.Random(semente)
    hoje = timezone.localdate(agora)
    mes_atual = servicos.primeiro_dia(hoje)

    centros = {}
    for codigo, nome, tipo, alcada in CENTROS:
        pai = centros.get(codigo.rsplit('.', 1)[0]) if '.' in codigo else None
        centros[codigo] = CentroCusto.objects.create(codigo=codigo, nome=nome, tipo=tipo, pai=pai, limite_aprovacao=Decimal(alcada),
                                                     responsavel=gestor if codigo[0] in '134' and alcada else operador if alcada else None)
    contas = {c: ContaContabil.objects.create(codigo=c, nome=n, grupo=g) for c, n, g in CONTAS}
    parceiros = {n: Parceiro.objects.create(nome=n, tipo='fornecedor', categoria=cat) for n, cat in FORNECEDORES}
    parceiros.update({n: Parceiro.objects.create(nome=n, tipo='cliente', categoria='varejo') for n in CLIENTES})
    inicio = servicos.soma_meses(mes_atual, -meses)
    banco = ContaBancaria.objects.create(nome='Banco A — conta movimento', saldo_inicial=Decimal('420000'), data_saldo_inicial=inicio)
    ContaBancaria.objects.create(nome='Banco B — aplicação', saldo_inicial=Decimal('180000'), data_saldo_inicial=inicio)

    def lancar(tipo, conta, descricao, valor, vencimento, competencia, rateio, parceiro=None, origem='manual', documento=''):
        partes = servicos.dividir(_cent(valor), [p for _c, p in rateio])
        return servicos.lancar(tipo, descricao, vencimento, _cent(valor), [(centros[c], contas[conta], v) for (c, _p), v in zip(rateio, partes)],
                               parceiro=parceiros.get(parceiro) if parceiro else None, competencia=competencia, origem=origem, documento=documento)

    for n in range(-meses, 2):  # meses passados, o atual e o seguinte (só o que já está contratado)
        mes = servicos.soma_meses(mes_atual, n)
        if n == 1:
            receita_mes = 0
        else:
            receita_mes = RECEITA_MENSAL * (1 + rng.uniform(-.06, .07))  # no mês atual só as quinzenas que já passaram
        # Vendas: uma nota por cliente por quinzena, recebe em 28 dias.
        faturado = 0
        for quinzena in (5, 20):
            if n == 0 and mes.replace(day=quinzena) > hoje:
                continue
            for cliente, peso in zip(CLIENTES, (40, 30, 20, 10)):
                if not receita_mes:
                    continue
                emissao = mes.replace(day=quinzena)
                faturado += receita_mes / 2 * peso / 100
                lancar('receber', '1.1', f'Venda NF {rng.randint(10000, 99999)} — {cliente}', receita_mes / 2 * peso / 100,
                       emissao + timedelta(days=28), mes, [('4.01', 1)], cliente, 'vendas')
        if faturado:
            lancar('pagar', '2.1', f'Impostos sobre vendas {mes:%m/%Y}', faturado * DEDUCOES, servicos.soma_meses(mes, 1).replace(day=20), mes,
                   [('1.01', 1)], origem='impostos')
        base = RECEITA_MENSAL * (.35 if n == 1 else 1)
        for conta, fracao, rateio, fornecedor, vezes in GASTOS:
            for v in range(vezes):
                dia = 5 + v * (20 // vezes) + rng.randint(0, 4)
                emissao = mes.replace(day=min(dia, 27))
                if n == 0 and emissao > hoje:
                    continue
                if n == 1 and conta not in ('6.1', '4.4', '6.2', '4.1'):
                    continue
                rateio_real = rateio
                excesso = 1
                if conta in ('3.1', '3.2'):  # a linha 200 ml gasta 12% a mais que a receita (purga na troca de sabor)
                    rateio_real = [(c, p * 1.12 if c == '2.1.01' else p) for c, p in rateio]
                    excesso = sum(p for _c, p in rateio_real) / sum(p for _c, p in rateio)
                valor = base * fracao / vezes * rng.uniform(.96, 1.03) * excesso
                prazo = 28 if fornecedor else 5
                origem = 'compras' if conta.startswith('3') else ('folha' if conta in ('4.4', '6.1') else 'manual')
                lancar('pagar', conta, f'{dict((c, nm) for c, nm, _g in CONTAS)[conta]} {emissao:%d/%m}' + (f' — {fornecedor}' if fornecedor else ''),
                       valor, emissao + timedelta(days=prazo), mes, rateio_real, fornecedor, origem, documento=str(rng.randint(1000, 9999)))
        # Orçamento do mês (passados, atual e o próximo).
        for conta, fracao, rateio, _f, _v in GASTOS:
            total = RECEITA_MENSAL * fracao * 1.04  # orçamento com 4% de folga
            for (c, p), valor in zip(rateio, servicos.dividir(_cent(total), [p for _c, p in rateio])):
                if conta in ('3.1', '3.2') and c == '2.1.01':
                    valor = valor * Decimal('0.97')  # meta da linha 200 ml: perder menos na troca de sabor
                Orcamento.objects.update_or_create(centro=centros[c], conta=contas[conta], mes=mes, defaults={'valor': valor})

    # Baixas: o que venceu está pago/recebido, menos dois atrasos para a demonstração.
    atrasados = 0
    for t in Titulo.objects.filter(vencimento__lt=hoje).order_by('-vencimento'):
        if t.tipo == 'receber' and atrasados < 1 and 'Empório' in t.descricao:
            atrasados += 1
            continue
        if t.tipo == 'pagar' and 'ManuTec' in t.descricao and atrasados < 2:
            atrasados += 1
            continue
        servicos.baixar(t, banco, t.valor, data=t.vencimento)
    return centros, contas, parceiros


def compras(agora, centros, contas, parceiros, gestor, operador, projeto=None, materias=None):
    """Requisições em todas as etapas (usa as regras do módulo de compras)."""
    from modulos.suprimentos import servicos as sp
    from modulos.suprimentos.models import ItemRequisicao, Pedido, Requisicao

    materias = materias or {}

    def nova(solicitante, centro, conta, justificativa, itens, dias_atras, prioridade='normal', projeto_=None):
        r = Requisicao.objects.create(solicitante=solicitante, centro=centros[centro], conta=contas[conta], justificativa=justificativa,
                                      prioridade=prioridade, projeto=projeto_, criada_em=agora - timedelta(days=dias_atras),
                                      necessaria_em=timezone.localdate(agora) + timedelta(days=max(3, 15 - dias_atras)))
        for desc, qtd, un, preco, materia in itens:
            ItemRequisicao.objects.create(requisicao=r, descricao=desc, quantidade=Decimal(str(qtd)), unidade=un,
                                          preco_estimado=Decimal(str(preco)), materia_prima=materias.get(materia))
        return r

    def cotar(r, cotacoes):
        itens = list(r.itens.all())
        for fornecedor, fatores, prazo, cond, frete in cotacoes:
            sp.registrar_cotacao(r, parceiros[fornecedor], {i.pk: (i.preco_estimado * Decimal(str(f))).quantize(Decimal('0.0001')) for i, f in zip(itens, fatores)},
                                 prazo, cond, Decimal(frete))

    # 1. Dentro da alçada do operador (responsável pela linha 200 ml): está com ele.
    nova(operador, '2.1.01', '4.3', 'Trocar as vedações da enchedora antes da parada de sábado.',
         [('Kit de vedações da enchedora', 2, 'un', 480, None), ('Graxa grau alimentício 1 kg', 3, 'un', 95, None)], 1)
    # 2. Acima da alçada: vai para a gestão.
    nova(operador, '3.01', '4.5', 'Estoque de hipoclorito para 60 dias: o cloro livre ficou abaixo da faixa duas vezes este mês.',
         [('Hipoclorito de sódio 12% (bombona 50 L)', 24, 'un', 210, None)], 2, 'urgente')
    # 3. Aprovada, duas cotações (falta uma).
    r = nova(operador, '2.3', '4.5', 'Reagentes DPD para medição de cloro livre no laboratório.',
             [('Reagente DPD (caixa 100 testes)', 10, 'un', 145, None), ('Solução padrão de pH 7', 4, 'un', 60, None)], 4)
    sp.decidir(r, gestor, True)
    cotar(r, [('Química Clara', (1.02, .95), 5, '28', 40), ('ManuTec Industrial', (.97, 1.1), 9, '30/60', 0)])
    # 4. Pedido emitido e atrasado.
    r = nova(operador, '3.02', '4.3', 'Elemento filtrante do compressor 2 (troca preventiva vencida).',
             [('Elemento separador ar/óleo', 1, 'un', 1850, None), ('Filtro de ar admissão', 2, 'un', 320, None)], 12)
    sp.decidir(r, gestor, True)
    cotar(r, [('ManuTec Industrial', (.96, 1), 4, '28', 0), ('Inox Válvulas Sanitárias', (1.05, 1.08), 7, '28', 60), ('Química Clara', (1.12, 1.2), 10, '28', 0)])
    p = sp.emitir_pedido(r, r.cotacoes.order_by('pk').first(), gestor)
    Pedido.objects.filter(pk=p.pk).update(emitido_em=agora - timedelta(days=10), previsao_entrega=timezone.localdate(agora) - timedelta(days=3))
    # 5. Recebida: açúcar ligado à matéria-prima (atualiza o custo da receita) e títulos a pagar.
    r = nova(gestor, '2.1.01', '3.2', 'Reposição de açúcar cristal para as próximas 2 semanas.',
             [('Açúcar cristal (saco 50 kg)', 9000, 'kg', 3.80, 'acucar-cristal')], 20)
    sp.decidir(r, gestor, True)
    cotar(r, [('Usina Doce Serra', (1.0,), 3, '28', 0), ('Açúcar Bom Campo', (.96,), 5, '30/60', 450), ('Polpas do Vale Ltda.', (1.07,), 6, '28', 0)])
    melhor = min(r.cotacoes.all(), key=lambda c: c.total)
    p = sp.emitir_pedido(r, melhor, gestor)
    sp.receber(p, '48213', gestor, timezone.localdate(agora) - timedelta(days=8))
    # 6. Recebida, compra de um projeto de melhoria (investimento).
    r = nova(gestor, '2.1.01', '8.1', 'Válvulas de dreno sanitárias para reduzir a perda na troca de sabor (projeto A3).',
             [('Válvula borboleta sanitária DN50 com atuador', 4, 'un', 2900, None)], 30, projeto_=projeto)
    sp.decidir(r, gestor, True)
    cotar(r, [('Inox Válvulas Sanitárias', (.93,), 15, '30/60/90', 0), ('ManuTec Industrial', (1.04,), 20, '28', 0), ('Embalagens Pet Sul', (1.15,), 25, '28', 0)])
    p = sp.emitir_pedido(r, r.cotacoes.order_by('pk').first(), gestor)
    sp.receber(p, '7731', gestor, timezone.localdate(agora) - timedelta(days=14))
    # 7. Reprovada.
    r = nova(operador, '4.02', '5.1', 'Frete dedicado para cliente novo em outro estado.', [('Frete carreta fechada', 1, 'un', 6800, None)], 6)
    sp.decidir(r, gestor, False, 'Cliente ainda sem pedido mínimo; usar a rota compartilhada.')
