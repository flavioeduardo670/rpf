/* Gráficos do sistema em SVG puro (sem bibliotecas): colunas agrupadas, linha e barras com capacidade.
   Marcas finas, cantos de 4px na ponta, grade de 1px discreta, dica (tooltip) ao passar o mouse ou tocar.
   Cores pelas variáveis --serie-1 e --serie-2 do contêiner .rpf-grafico. */
(function () {
    'use strict';
    var NS = 'http://www.w3.org/2000/svg';
    var fmt = {
        dinheiro: new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL', maximumFractionDigits: 0 }),
        dinheiroCurto: new Intl.NumberFormat('pt-BR', { notation: 'compact', maximumFractionDigits: 1 }),
        inteiro: new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 })
    };
    function formatar(valor, tipo) { return tipo === 'dinheiro' ? fmt.dinheiro.format(valor) : fmt.inteiro.format(valor); }
    function formatarEixo(valor, tipo) {
        if (tipo === 'dinheiro') return Math.abs(valor) >= 10000 ? 'R$ ' + fmt.dinheiroCurto.format(valor) : 'R$ ' + fmt.inteiro.format(valor);
        return Math.abs(valor) >= 10000 ? fmt.dinheiroCurto.format(valor) : fmt.inteiro.format(valor);
    }
    // Nomes de lotes e eventos são digitados por pessoas: viram texto, nunca HTML.
    function esc(valor) {
        if (Array.isArray(valor)) valor = valor.join(' ');
        return String(valor == null ? '' : valor).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }
    function el(nome, attrs, pai) {
        var n = document.createElementNS(NS, nome);
        for (var k in attrs) if (attrs[k] !== undefined) n.setAttribute(k, attrs[k]);
        if (pai) pai.appendChild(n);
        return n;
    }
    function texto(pai, x, y, conteudo, attrs) {
        var t = el('text', Object.assign({ x: x, y: y }, attrs || {}), pai);
        t.textContent = conteudo;
        return t;
    }
    // Escala "bonita": 0 até um teto redondo, com 4-5 marcas.
    function escala(maximo) {
        if (!(maximo > 0)) return { teto: 1, passo: 1 };
        var bruto = maximo / 4, mag = Math.pow(10, Math.floor(Math.log10(bruto))), n = bruto / mag;
        var passo = (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * mag;
        return { teto: Math.ceil(maximo / passo) * passo, passo: passo };
    }
    // Retângulo com a ponta arredondada (4px) e a base reta.
    function coluna(x, y, w, h, r) {
        r = Math.min(r, w / 2, h);
        return 'M' + x + ',' + (y + h) + 'V' + (y + r) + 'Q' + x + ',' + y + ' ' + (x + r) + ',' + y +
            'H' + (x + w - r) + 'Q' + (x + w) + ',' + y + ' ' + (x + w) + ',' + (y + r) + 'V' + (y + h) + 'Z';
    }
    function barraDeitada(x, y, w, h, r) {
        r = Math.min(r, h / 2, w);
        return 'M' + x + ',' + y + 'H' + (x + w - r) + 'Q' + (x + w) + ',' + y + ' ' + (x + w) + ',' + (y + r) +
            'V' + (y + h - r) + 'Q' + (x + w) + ',' + (y + h) + ' ' + (x + w - r) + ',' + (y + h) + 'H' + x + 'Z';
    }

    function preparar(container) {
        container.innerHTML = '';
        container.style.position = 'relative';
        var dica = document.createElement('div');
        dica.className = 'rpf-grafico__dica';
        dica.setAttribute('role', 'status');
        dica.hidden = true;
        container.appendChild(dica);
        return dica;
    }
    function mostrarDica(container, dica, html, x, y) {
        dica.innerHTML = html;
        dica.hidden = false;
        var largura = container.clientWidth, w = dica.offsetWidth;
        var esquerda = Math.max(4, Math.min(x - w / 2, largura - w - 4));
        dica.style.left = esquerda + 'px';
        dica.style.top = Math.max(0, y - dica.offsetHeight - 10) + 'px';
    }
    function legenda(container, series) {
        if (series.length < 2) return;
        var ul = document.createElement('ul');
        ul.className = 'rpf-grafico__legenda';
        series.forEach(function (s, i) {
            var li = document.createElement('li');
            li.innerHTML = '<span class="rpf-grafico__marca" style="background:var(--serie-' + (i + 1) + ')"></span>' + esc(s.nome);
            ul.appendChild(li);
        });
        container.insertBefore(ul, container.firstChild);
    }
    function linhaDica(cor, rotulo, valor) {
        return '<div class="rpf-grafico__dica-linha"><span class="rpf-grafico__marca" style="background:' + esc(cor) + '"></span>' +
            esc(rotulo) + '<strong>' + esc(valor) + '</strong></div>';
    }
    function eixoY(svg, m, largura, altura, s, tipo) {
        var g = el('g', { class: 'rpf-grafico__eixo' }, svg);
        for (var v = 0; v <= s.teto + 1e-9; v += s.passo) {
            var y = m.t + altura - (v / s.teto) * altura;
            el('line', { x1: m.l, x2: m.l + largura, y1: y, y2: y, class: v === 0 ? 'rpf-grafico__base' : 'rpf-grafico__grade' }, g);
            texto(g, m.l - 8, y + 4, formatarEixo(v, tipo), { 'text-anchor': 'end' });
        }
    }
    function rotulosX(svg, m, altura, posicoes, rotulos, banda) {
        var g = el('g', { class: 'rpf-grafico__eixo' }, svg);
        var cabe = banda >= 56, pular = Math.ceil(46 / Math.max(banda, 1));
        rotulos.forEach(function (r, i) {
            if (!cabe && i % pular !== 0 && i !== rotulos.length - 1) return;
            var linhas = Array.isArray(r) ? r : [r];
            linhas.forEach(function (parte, j) {
                var max = Math.max(4, Math.floor((cabe ? banda : 46 * pular) / 6.5));
                // Só a 1ª linha (o nome) é encurtada; a data cabe sempre.
                var curto = j === 0 && parte.length > max ? parte.slice(0, max - 1) + '…' : parte;
                texto(g, posicoes[i], m.t + altura + 16 + j * 14, curto, { 'text-anchor': 'middle' });
            });
        });
    }

    /* Colunas agrupadas: {categorias:[rótulo ou [linha1, linha2]], series:[{nome, valores}], tipo, titulos:[título da dica]} */
    function colunas(container, cfg) {
        var dica = preparar(container);
        legenda(container, cfg.series);
        var largura = container.clientWidth || 600, alturaTotal = cfg.altura || 280;
        var m = { t: 12, r: 8, b: 38, l: cfg.tipo === 'dinheiro' ? 72 : 44 };
        var w = largura - m.l - m.r, h = alturaTotal - m.t - m.b;
        var svg = el('svg', { width: largura, height: alturaTotal, viewBox: '0 0 ' + largura + ' ' + alturaTotal, role: 'img', 'aria-label': cfg.descricao || '' }, container);
        var maximo = 0;
        cfg.series.forEach(function (s) { s.valores.forEach(function (v) { maximo = Math.max(maximo, v); }); });
        var s = escala(maximo);
        eixoY(svg, m, w, h, s, cfg.tipo);
        var n = cfg.categorias.length, banda = w / Math.max(n, 1), nSeries = cfg.series.length;
        var barra = Math.max(4, Math.min(24, (banda * 0.7 - (nSeries - 1) * 2) / nSeries));
        var grupo = nSeries * barra + (nSeries - 1) * 2;
        var centros = [];
        var marcas = el('g', {}, svg);
        cfg.categorias.forEach(function (_, i) {
            var centro = m.l + banda * i + banda / 2;
            centros.push(centro);
            cfg.series.forEach(function (serie, j) {
                var v = serie.valores[i], alt = (v / s.teto) * h;
                if (alt <= 0) return;
                var x = centro - grupo / 2 + j * (barra + 2);
                el('path', { d: coluna(x, m.t + h - alt, barra, alt, 4), fill: 'var(--serie-' + (j + 1) + ')', class: 'rpf-grafico__marca-dado', 'data-i': i }, marcas);
            });
        });
        rotulosX(svg, m, h, centros, cfg.categorias, banda);
        // Áreas de toque maiores que as colunas (a banda inteira).
        var alvos = el('g', {}, svg);
        cfg.categorias.forEach(function (cat, i) {
            var alvo = el('rect', { x: m.l + banda * i, y: m.t, width: banda, height: h, fill: 'transparent', tabindex: 0, class: 'rpf-grafico__alvo' }, alvos);
            function abrir() {
                marcas.querySelectorAll('path').forEach(function (p) { p.style.opacity = p.getAttribute('data-i') == i ? 1 : 0.35; });
                var html = '<div class="rpf-grafico__dica-titulo">' + esc(cfg.titulos ? cfg.titulos[i] : cat) + '</div>';
                cfg.series.forEach(function (serie, j) { html += linhaDica('var(--serie-' + (j + 1) + ')', serie.nome, formatar(serie.valores[i], cfg.tipo)); });
                if (cfg.extra) html += cfg.extra(i);
                mostrarDica(container, dica, html, centros[i], m.t + h - (Math.max.apply(null, cfg.series.map(function (x) { return x.valores[i]; })) / s.teto) * h + (container.querySelector('.rpf-grafico__legenda') ? container.querySelector('.rpf-grafico__legenda').offsetHeight : 0));
            }
            function fechar() { marcas.querySelectorAll('path').forEach(function (p) { p.style.opacity = 1; }); dica.hidden = true; }
            alvo.addEventListener('mouseenter', abrir); alvo.addEventListener('focus', abrir);
            alvo.addEventListener('mouseleave', fechar); alvo.addEventListener('blur', fechar);
            alvo.addEventListener('click', function () { if (cfg.aoClicar) cfg.aoClicar(i); });
            if (cfg.aoClicar) alvo.style.cursor = 'pointer';
        });
    }

    /* Linha com área suave: {rotulos, valores, tipo, referencia:{valor, rotulo}, nome} */
    function linha(container, cfg) {
        var dica = preparar(container);
        var largura = container.clientWidth || 600, alturaTotal = cfg.altura || 260;
        var m = { t: 16, r: cfg.referencia ? 84 : 56, b: 30, l: 44 };
        var w = largura - m.l - m.r, h = alturaTotal - m.t - m.b;
        var svg = el('svg', { width: largura, height: alturaTotal, viewBox: '0 0 ' + largura + ' ' + alturaTotal, role: 'img', 'aria-label': cfg.descricao || '' }, container);
        var maximo = Math.max.apply(null, cfg.valores.concat([cfg.referencia ? cfg.referencia.valor : 0]));
        var s = escala(maximo);
        eixoY(svg, m, w, h, s, cfg.tipo);
        var n = cfg.valores.length, passoX = n > 1 ? w / (n - 1) : 0;
        var xs = cfg.valores.map(function (_, i) { return m.l + (n > 1 ? i * passoX : w / 2); });
        var ys = cfg.valores.map(function (v) { return m.t + h - (v / s.teto) * h; });
        if (cfg.referencia && cfg.referencia.valor > 0) {
            var yr = m.t + h - (cfg.referencia.valor / s.teto) * h;
            el('line', { x1: m.l, x2: m.l + w, y1: yr, y2: yr, class: 'rpf-grafico__referencia' }, svg);
            texto(svg, m.l + w + 6, yr + 4, cfg.referencia.rotulo, { class: 'rpf-grafico__rotulo-ref' });
        }
        var caminho = xs.map(function (x, i) { return (i ? 'L' : 'M') + x + ',' + ys[i]; }).join('');
        el('path', { d: caminho + 'L' + xs[n - 1] + ',' + (m.t + h) + 'L' + xs[0] + ',' + (m.t + h) + 'Z', fill: 'var(--serie-1)', 'fill-opacity': 0.1 }, svg);
        el('path', { d: caminho, fill: 'none', stroke: 'var(--serie-1)', 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, svg);
        // Rótulo só no fim da linha.
        el('circle', { cx: xs[n - 1], cy: ys[n - 1], r: 4, fill: 'var(--serie-1)', stroke: 'var(--superficie)', 'stroke-width': 2 }, svg);
        texto(svg, xs[n - 1] + 8, ys[n - 1] + 4, formatar(cfg.valores[n - 1], cfg.tipo), { class: 'rpf-grafico__rotulo-fim' });
        var pular = Math.ceil(60 / Math.max(passoX, 1));
        var eixo = el('g', { class: 'rpf-grafico__eixo' }, svg);
        cfg.rotulos.forEach(function (r, i) {
            if (i % pular === 0 || i === n - 1) {
                if (i !== n - 1 && n - 1 - i < pular) return;
                texto(eixo, xs[i], m.t + h + 18, r, { 'text-anchor': 'middle' });
            }
        });
        var guia = el('line', { y1: m.t, y2: m.t + h, class: 'rpf-grafico__guia', visibility: 'hidden' }, svg);
        var ponto = el('circle', { r: 5, fill: 'var(--serie-1)', stroke: 'var(--superficie)', 'stroke-width': 2, visibility: 'hidden' }, svg);
        var area = el('rect', { x: m.l - 10, y: m.t, width: w + 20, height: h, fill: 'transparent', tabindex: 0, class: 'rpf-grafico__alvo' }, svg);
        var atual = n - 1;
        function mostrar(i) {
            atual = i;
            guia.setAttribute('x1', xs[i]); guia.setAttribute('x2', xs[i]); guia.setAttribute('visibility', 'visible');
            ponto.setAttribute('cx', xs[i]); ponto.setAttribute('cy', ys[i]); ponto.setAttribute('visibility', 'visible');
            var html = '<div class="rpf-grafico__dica-titulo">' + esc(cfg.rotulos[i]) + '</div>' + linhaDica('var(--serie-1)', cfg.nome || '', formatar(cfg.valores[i], cfg.tipo));
            if (cfg.extra) html += cfg.extra(i);
            mostrarDica(container, dica, html, xs[i], ys[i]);
        }
        function esconder() { guia.setAttribute('visibility', 'hidden'); ponto.setAttribute('visibility', 'hidden'); dica.hidden = true; }
        area.addEventListener('mousemove', function (ev) {
            var caixa = svg.getBoundingClientRect(), x = ev.clientX - caixa.left;
            mostrar(Math.max(0, Math.min(n - 1, Math.round(n > 1 ? (x - m.l) / passoX : 0))));
        });
        area.addEventListener('mouseleave', esconder); area.addEventListener('blur', esconder);
        area.addEventListener('focus', function () { mostrar(atual); });
        area.addEventListener('keydown', function (ev) {
            if (ev.key === 'ArrowLeft') { mostrar(Math.max(0, atual - 1)); ev.preventDefault(); }
            if (ev.key === 'ArrowRight') { mostrar(Math.min(n - 1, atual + 1)); ev.preventDefault(); }
        });
    }

    /* Barras deitadas com a capacidade ao fundo: {itens:[{rotulo, valor, total, fatia, cor}], tipo} */
    function barras(container, cfg) {
        var dica = preparar(container);
        var largura = container.clientWidth || 600, alturaBarra = 18, folga = 20;
        var rotuloL = Math.min(160, Math.max(80, largura * 0.28)), valorL = 110;
        var alturaTotal = cfg.itens.length * (alturaBarra + folga) + 4;
        var w = largura - rotuloL - valorL - 12;
        var svg = el('svg', { width: largura, height: alturaTotal, viewBox: '0 0 ' + largura + ' ' + alturaTotal, role: 'img', 'aria-label': cfg.descricao || '' }, container);
        var maximo = Math.max.apply(null, cfg.itens.map(function (i) { return Math.max(i.total || 0, i.valor); }).concat([1]));
        cfg.itens.forEach(function (item, i) {
            var y = 4 + i * (alturaBarra + folga);
            var nome = item.rotulo.length > rotuloL / 7 ? item.rotulo.slice(0, Math.floor(rotuloL / 7) - 1) + '…' : item.rotulo;
            texto(svg, rotuloL - 10, y + alturaBarra / 2 + 4, nome, { 'text-anchor': 'end', class: 'rpf-grafico__rotulo' });
            if (item.total) el('path', { d: barraDeitada(rotuloL, y, (item.total / maximo) * w, alturaBarra, 4), class: 'rpf-grafico__trilho' }, svg);
            if (item.valor > 0) el('path', { d: barraDeitada(rotuloL, y, (item.valor / maximo) * w, alturaBarra, 4), fill: item.cor || 'var(--serie-1)' }, svg);
            // item.fatia: % do todo, mostrado sem trilho (ex.: fatia de cada tipo no faturamento).
            var pct = item.total ? ' (' + Math.round(item.valor * 100 / item.total) + '%)'
                : (item.fatia != null ? ' (' + Math.round(item.fatia) + '%)' : '');
            texto(svg, rotuloL + Math.max((item.total || 0), item.valor) / maximo * w + 8, y + alturaBarra / 2 + 4,
                formatar(item.valor, cfg.tipo) + (item.total ? ' de ' + formatar(item.total, cfg.tipo) : '') + pct, { class: 'rpf-grafico__rotulo-fim' });
            var alvo = el('rect', { x: 0, y: y - folga / 2, width: largura, height: alturaBarra + folga, fill: 'transparent', tabindex: 0, class: 'rpf-grafico__alvo' }, svg);
            function abrir() {
                var html = '<div class="rpf-grafico__dica-titulo">' + esc(item.rotulo) + '</div>' + linhaDica(item.cor || 'var(--serie-1)', cfg.nome || 'Vendidos', formatar(item.valor, cfg.tipo));
                if (item.total) html += linhaDica('var(--trilho)', 'Capacidade', formatar(item.total, cfg.tipo));
                mostrarDica(container, dica, html, rotuloL + (item.valor / maximo) * w, y);
            }
            alvo.addEventListener('mouseenter', abrir); alvo.addEventListener('focus', abrir);
            alvo.addEventListener('mouseleave', function () { dica.hidden = true; }); alvo.addEventListener('blur', function () { dica.hidden = true; });
        });
    }

    /* Colunas empilhadas: {categorias, titulos, series:[{nome, valores}], tipo}. 2px de folga entre as partes;
       só o topo da pilha tem a ponta arredondada. */
    function pilhas(container, cfg) {
        var dica = preparar(container);
        legenda(container, cfg.series);
        var largura = container.clientWidth || 600, alturaTotal = cfg.altura || 280;
        var m = { t: 12, r: 8, b: 26, l: cfg.tipo === 'dinheiro' ? 72 : 44 };
        var w = largura - m.l - m.r, h = alturaTotal - m.t - m.b;
        var svg = el('svg', { width: largura, height: alturaTotal, viewBox: '0 0 ' + largura + ' ' + alturaTotal, role: 'img', 'aria-label': cfg.descricao || '' }, container);
        var totais = cfg.categorias.map(function (_, i) { return cfg.series.reduce(function (a, s) { return a + (s.valores[i] || 0); }, 0); });
        var s = escala(Math.max.apply(null, totais.concat([0])));
        eixoY(svg, m, w, h, s, cfg.tipo);
        var n = cfg.categorias.length, banda = w / Math.max(n, 1), barra = Math.max(6, Math.min(32, banda * 0.62));
        var centros = [], marcas = el('g', {}, svg);
        cfg.categorias.forEach(function (_, i) {
            var centro = m.l + banda * i + banda / 2, base = m.t + h, ultima = -1;
            centros.push(centro);
            cfg.series.forEach(function (serie, j) { if (serie.valores[i] > 0) ultima = j; });
            cfg.series.forEach(function (serie, j) {
                var v = serie.valores[i] || 0;
                if (v <= 0) return;
                var alt = (v / s.teto) * h, folga = j === ultima ? 0 : 2;
                var y = base - alt, x = centro - barra / 2;
                var d = j === ultima ? coluna(x, y, barra, Math.max(alt, 1), 4) : 'M' + x + ',' + (y + folga) + 'H' + (x + barra) + 'V' + base + 'H' + x + 'Z';
                el('path', { d: d, fill: 'var(--serie-' + (j + 1) + ')', class: 'rpf-grafico__marca-dado', 'data-i': i }, marcas);
                base = y;
            });
        });
        rotulosX(svg, m, h, centros, cfg.categorias, banda);
        var alvos = el('g', {}, svg);
        cfg.categorias.forEach(function (cat, i) {
            var alvo = el('rect', { x: m.l + banda * i, y: m.t, width: banda, height: h, fill: 'transparent', tabindex: 0, class: 'rpf-grafico__alvo' }, alvos);
            function abrir() {
                marcas.querySelectorAll('path').forEach(function (p) { p.style.opacity = p.getAttribute('data-i') == i ? 1 : 0.35; });
                var html = '<div class="rpf-grafico__dica-titulo">' + esc(cfg.titulos ? cfg.titulos[i] : cat) + '</div>';
                cfg.series.forEach(function (serie, j) { if (serie.valores[i]) html += linhaDica('var(--serie-' + (j + 1) + ')', serie.nome, formatar(serie.valores[i], cfg.tipo)); });
                html += '<div class="rpf-grafico__dica-linha" style="border-top:1px solid #e1e1e1;margin-top:4px;padding-top:4px;">Total<strong>' + formatar(totais[i], cfg.tipo) + '</strong></div>';
                var desloc = container.querySelector('.rpf-grafico__legenda') ? container.querySelector('.rpf-grafico__legenda').offsetHeight + 8 : 0;
                mostrarDica(container, dica, html, centros[i], m.t + h - (totais[i] / s.teto) * h + desloc);
            }
            function fechar() { marcas.querySelectorAll('path').forEach(function (p) { p.style.opacity = 1; }); dica.hidden = true; }
            alvo.addEventListener('mouseenter', abrir); alvo.addEventListener('focus', abrir);
            alvo.addEventListener('mouseleave', fechar); alvo.addEventListener('blur', fechar);
            alvo.addEventListener('click', function () { if (cfg.aoClicar) cfg.aoClicar(i); });
            if (cfg.aoClicar) alvo.style.cursor = 'pointer';
        });
    }

    var tipos = { colunas: colunas, linha: linha, barras: barras, pilhas: pilhas };
    // Desenha e redesenha quando a largura muda (celular girando, menu abrindo).
    window.RpfGraficos = {
        desenhar: function (container, tipo, cfg) {
            var largura = 0;
            function render() {
                if (container.clientWidth === largura) return;
                largura = container.clientWidth;
                tipos[tipo](container, cfg);
            }
            render();
            if ('ResizeObserver' in window) new ResizeObserver(render).observe(container);
        },
        formatar: formatar
    };
})();
