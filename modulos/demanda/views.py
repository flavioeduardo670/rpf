"""Telas do S&OP: acurácia mensal (WMAPE), revisões semanais (S&OE), previsão e importação."""
from collections import defaultdict
from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.models import Organizacao
from core.views.common import can_edit, get_user_morador, setor_required

from .calculos import META_WMAPE, aderencia, curva_abc, faixa_aderencia, prever, soma_meses, wmape
from .importacao import ErroDeImportacao, importar, modelo_csv
from .models import ItemPlano, Produto, Venda

VER = dict(group_name='Demanda', morador_view_attr='acesso_demanda_visualizar', morador_edit_attr='acesso_demanda_editar')
EDITAR = dict(group_name='Demanda', morador_edit_attr='acesso_demanda_editar')
NOMES_MES = ['JAN', 'FEV', 'MAR', 'ABR', 'MAI', 'JUN', 'JUL', 'AGO', 'SET', 'OUT', 'NOV', 'DEZ']


def _pode_editar(request):
    return can_edit(request, 'acesso_demanda_editar')


def _nome_mes(mes):
    return f'{NOMES_MES[mes.month - 1]}/{mes:%y}'


def _dados():
    """(produtos, vendas {(produto_id, mes): qtd}, planos {(produto_id, mes, versao): qtd})."""
    produtos = list(Produto.objects.filter(ativo=True))
    vendas = {(p, m): float(q) for p, m, q in Venda.objects.values_list('produto_id', 'mes', 'quantidade')}
    planos = {(p, m, v): float(q) for p, m, v, q in ItemPlano.objects.values_list('produto_id', 'mes', 'versao', 'quantidade')}
    return produtos, vendas, planos


def _mes_do_pedido(request, padrao):
    texto = request.GET.get('mes', '')
    try:
        ano, mes = (int(x) for x in texto.split('-'))
        return date(ano, mes, 1)
    except (ValueError, TypeError):
        return padrao


def _celula(valor, tipo):
    """Número já formatado + classe de cor para o template."""
    if valor is None:
        return {'texto': '—', 'classe': ''}
    if tipo == 'mape':
        classe = 'dm-boa' if valor <= META_WMAPE else 'dm-atencao' if valor <= META_WMAPE * 1.5 else 'dm-ruim'
    else:
        classe = {'boa': 'dm-boa', 'atencao': 'dm-atencao', 'ruim': 'dm-ruim'}[faixa_aderencia(valor)]
    return {'texto': f'{valor:.1f}%'.replace('.', ','), 'classe': classe, 'valor': valor}


@setor_required(**VER)
def acuracia(request):
    produtos, vendas, planos = _dados()
    meses_com_dado = sorted({m for (_p, m) in vendas} & {m for (_p, m, v) in planos if v == 0})
    if not meses_com_dado:
        return render(request, 'demanda/acuracia.html', {'vazio': True, 'pode_editar': _pode_editar(request)})
    ultimo = _mes_do_pedido(request, meses_com_dado[-1])
    meses = [soma_meses(ultimo, -2), soma_meses(ultimo, -1), ultimo]
    por_id = {p.pk: p for p in produtos}
    volumes = {p.pk: sum(vendas.get((p.pk, m), 0) for m in meses) for p in produtos}
    volumes = {pk: v for pk, v in volumes.items() if v}
    curva = curva_abc(volumes)

    def linha(ids, nome, tipo):
        mapes, aders, total_pares = [], [], []
        for mes in meses:
            pares = [(vendas.get((pk, mes)), planos.get((pk, mes, 0))) for pk in ids]
            pares = [(r, p) for r, p in pares if r is not None and p is not None]
            mapes.append(_celula(wmape(pares), 'mape'))
            aders.append(_celula(aderencia(sum(r for r, _ in pares), sum(p for _, p in pares)) if pares else None, 'ader'))
            total_pares += pares
        return {
            'nome': nome, 'tipo': tipo, 'mapes': mapes, 'aders': aders,
            'mape_total': _celula(wmape(total_pares), 'mape'),
            'ader_total': _celula(aderencia(sum(r for r, _ in total_pares), sum(p for _, p in total_pares)) if total_pares else None, 'ader'),
            'ids': ids,
        }

    linhas, foras_a = [], []
    for letra in 'ABC':
        ids = sorted((pk for pk, c in curva.items() if c == letra), key=lambda pk: -volumes[pk])
        if not ids:
            continue
        linhas.append(linha(ids, letra, 'grupo'))
        for pk in ids:
            item = linha([pk], str(por_id[pk]), 'item')
            item['produto'] = por_id[pk]
            linhas.append(item)
            if letra == 'A' and item['mape_total']['texto'] != '—' and item['mape_total']['valor'] > META_WMAPE:
                foras_a.append(item)
    total = linha(list(volumes), 'Total geral', 'total')

    # Leituras automáticas, no estilo da apresentação do S&OP.
    insights = []
    ultimo_wmape = total['mapes'][-1]
    if ultimo_wmape['texto'] != '—':
        dentro = ultimo_wmape['valor'] <= META_WMAPE
        insights.append(f'O WMAPE de {_nome_mes(ultimo)} ficou {"dentro" if dentro else "fora"} da meta ({ultimo_wmape["texto"]} contra {META_WMAPE:.0f}%).')
    if foras_a:
        insights.append('Curva A fora da meta no trimestre: ' + '; '.join(f'{i["nome"]} ({i["mape_total"]["texto"]})' for i in foras_a) + '.')
    itens = [l for l in linhas if l['tipo'] == 'item' and l['ader_total']['texto'] != '—']
    longe = sorted(itens, key=lambda l: -abs(l['ader_total']['valor'] - 100))[:3]
    if longe:
        insights.append('Vendas mais longe do planejado: ' + '; '.join(
            f'{l["nome"]} ({"acima" if l["ader_total"]["valor"] > 100 else "abaixo"} do plano, aderência {l["ader_total"]["texto"]})' for l in longe) + '.')

    melhoria_ligada = 'melhoria' in Organizacao.atual().modulos_ativos
    return render(request, 'demanda/acuracia.html', {
        'linhas': linhas, 'total': total, 'meses': [_nome_mes(m) for m in meses], 'ultimo': ultimo,
        'meses_disponiveis': [(f'{m:%Y-%m}', _nome_mes(m)) for m in reversed(meses_com_dado)],
        'wmape_medio': _celula(total['mape_total'].get('valor'), 'mape'), 'meta': META_WMAPE,
        'insights': insights, 'foras_a': len(foras_a),
        'pode_editar': _pode_editar(request), 'melhoria_ligada': melhoria_ligada,
    })


@setor_required(**VER)
def revisoes(request):
    produtos, vendas, planos = _dados()
    meses_com_rev = sorted({m for (_p, m, v) in planos if v > 0} & {m for (_p, m) in vendas})
    if not meses_com_rev:
        return render(request, 'demanda/revisoes.html', {'vazio': True, 'pode_editar': _pode_editar(request)})
    mes = _mes_do_pedido(request, meses_com_rev[-1])
    versoes = sorted({v for (_p, m, v) in planos if m == mes})
    linhas, nao_ajudou = [], []
    soma_real, soma_plano = 0.0, defaultdict(float)
    soma_media_rev = 0.0
    for produto in produtos:
        real = vendas.get((produto.pk, mes))
        if real is None or (produto.pk, mes, 0) not in planos:
            continue
        valores = [planos.get((produto.pk, mes, v)) for v in versoes]
        revs = [planos.get((produto.pk, mes, v)) for v in versoes if v > 0 and (produto.pk, mes, v) in planos]
        media_rev = sum(revs) / len(revs) if revs else None
        celulas = [_celula(aderencia(real, p), 'ader') for p in valores]
        celulas.append(_celula(aderencia(real, media_rev), 'ader'))
        linhas.append({'produto': produto, 'celulas': celulas})
        soma_real += real
        for v, p in zip(versoes, valores):
            if p is not None:
                soma_plano[v] += p
        if media_rev is not None:
            soma_media_rev += media_rev
        erro_original = abs(real - planos[(produto.pk, mes, 0)])
        if revs and abs(real - revs[-1]) >= erro_original * 0.95:
            nao_ajudou.append(produto)
    total = [_celula(aderencia(soma_real, soma_plano.get(v)), 'ader') for v in versoes]
    total.append(_celula(aderencia(soma_real, soma_media_rev), 'ader'))
    cabecalho = ['S&OP' if v == 0 else f'Rev{v}' for v in versoes] + ['Média rev.']
    insights = []
    if total[-1]['texto'] != '—':
        insights.append(f'Faturado contra a média das revisões: aderência de {total[-1]["texto"]}.')
    if nao_ajudou:
        insights.append(f'{len(nao_ajudou)} de {len(linhas)} itens não ficaram mais certos depois das revisões: '
                        + ', '.join(str(p) for p in nao_ajudou[:6]) + ('…' if len(nao_ajudou) > 6 else '') + '.')
    return render(request, 'demanda/revisoes.html', {
        'linhas': linhas, 'total': total, 'cabecalho': cabecalho, 'mes': mes, 'nome_mes': _nome_mes(mes),
        'meses_disponiveis': [(f'{m:%Y-%m}', _nome_mes(m)) for m in reversed(meses_com_rev)],
        'insights': insights, 'pode_editar': _pode_editar(request),
    })


def _serie(vendas, pk, ate):
    meses = sorted(m for (p, m) in vendas if p == pk and m <= ate)
    if not meses:
        return []
    serie, mes = [], meses[0]
    while mes <= ate:
        serie.append(vendas.get((pk, mes), 0.0))
        mes = soma_meses(mes, 1)
    return serie


@setor_required(**VER)
def previsao(request):
    produtos, vendas, planos = _dados()
    if not vendas:
        return render(request, 'demanda/previsao.html', {'vazio': True, 'pode_editar': _pode_editar(request)})
    ultimo = max(m for (_p, m) in vendas)
    proximo = soma_meses(ultimo, 1)
    linhas = []
    teste_modelo, teste_plano = [], []
    for produto in produtos:
        serie = _serie(vendas, produto.pk, ultimo)
        resultado = prever(serie)
        if not resultado:
            continue
        plano = planos.get((produto.pk, proximo, 0))
        diferenca = (plano / resultado['previsao'] - 1) * 100 if plano and resultado['previsao'] else None
        linhas.append({
            'produto': produto, 'previsao': resultado['previsao'], 'metodo': resultado['nome'],
            'erro_teste': resultado['erro_teste'], 'plano': plano, 'diferenca': diferenca,
            'alerta': diferenca is not None and abs(diferenca) > 20,
            'historico': serie[-6:],
        })
        # Comparação justa: nos 3 últimos meses, quanto o modelo teria errado e quanto o plano errou.
        for k in (3, 2, 1):
            mes = soma_meses(ultimo, -k + 1)
            treino = serie[:-k]
            plano_mes = planos.get((produto.pk, mes, 0))
            if plano_mes is None or len(treino) < 4:
                continue
            estimado = prever(treino)
            if estimado:
                teste_modelo.append((serie[-k], estimado['previsao']))
                teste_plano.append((serie[-k], plano_mes))
    linhas.sort(key=lambda l: -l['previsao'])
    for linha in linhas:
        maior = max(linha['historico'] + [linha['previsao']]) or 1
        linha['barras'] = [round(v / maior * 100) for v in linha['historico']] + [round(linha['previsao'] / maior * 100)]
    return render(request, 'demanda/previsao.html', {
        'linhas': linhas, 'proximo': _nome_mes(proximo), 'ultimo': _nome_mes(ultimo),
        'wmape_modelo': wmape(teste_modelo), 'wmape_plano': wmape(teste_plano), 'meta': META_WMAPE,
        'pode_editar': _pode_editar(request),
    })


@setor_required(**EDITAR)
def importar_planilha(request):
    if request.method == 'POST':
        arquivo = request.FILES.get('arquivo')
        if not arquivo:
            messages.error(request, 'Escolha um arquivo CSV ou Excel.')
        elif arquivo.size > 10 * 1024 * 1024:
            messages.error(request, 'Arquivo maior que 10 MB.')
        else:
            try:
                resultado = importar(arquivo)
            except ErroDeImportacao as erro:
                messages.error(request, f'Planilha não importada: {erro}.')
            except Exception:  # planilha corrompida, formato que o openpyxl não lê
                messages.error(request, 'Não foi possível ler o arquivo. Salve como CSV (separado por ;) ou .xlsx.')
            else:
                messages.success(request, f'{resultado["vendas"]} vendas e {resultado["planos"]} linhas de plano importadas; '
                                          f'{resultado["produtos_novos"]} produto(s) novo(s).')
                for linha, erro in resultado['erros'][:10]:
                    messages.warning(request, f'Linha {linha}: {erro}')
                if len(resultado['erros']) > 10:
                    messages.warning(request, f'… e mais {len(resultado["erros"]) - 10} linhas com erro.')
        return redirect('demanda_importar')
    produtos = Produto.objects.all()
    return render(request, 'demanda/importar.html', {
        'produtos': produtos,
        'total_vendas': Venda.objects.count(), 'total_planos': ItemPlano.objects.count(),
        'pode_editar': True,
    })


@setor_required(**VER)
def baixar_modelo(request):
    resposta = HttpResponse(modelo_csv(), content_type='text/csv; charset=utf-8')
    resposta['Content-Disposition'] = 'attachment; filename="modelo-sop.csv"'
    return resposta


@require_POST
@setor_required(**EDITAR)
def abrir_ideia(request, produto_id):
    if 'melhoria' not in Organizacao.atual().modulos_ativos:
        raise PermissionDenied('Melhoria contínua desligada.')
    from modulos.melhoria.models import Ideia

    produto = get_object_or_404(Produto, pk=produto_id)
    texto = request.POST.get('resumo', '')[:300]
    Ideia.objects.create(
        titulo=f'Previsão fora da meta: {produto}'[:150], area='logistica', autor=get_user_morador(request.user),
        descricao=f'Aberta pelo painel de S&OP. {texto}\nInvestigar por que o plano erra (regionais, promoções, ruptura) e propor ação.',
        gravidade=4, urgencia=4, tendencia=3,
    )
    messages.success(request, f'Ideia de melhoria aberta para {produto}.')
    voltar = request.POST.get('voltar', '')
    return redirect(voltar if voltar.startswith('/demanda/') else 'demanda')
