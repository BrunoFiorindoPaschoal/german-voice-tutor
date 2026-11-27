"""Bloco 10 — o dashboard. Um arquivo HTML, local, sem rede.

### A frase que governa este módulo

**A UI é a primeira coisa deste projeto que pode mentir bonito.** Uma tabela no
terminal mente com o mesmo texto que a corrige ao lado; um gráfico mente com
autoridade. Todo o desenho aqui parte disso:

- **Legenda é estrutura, não decoração.** `_cartao()` levanta `LegendaAusente`
  quando o eixo está marcado `legenda_obrigatoria` e a legenda não veio. Não é
  possível renderizar um dos seis números da §2 sem a ressalva: a tela quebra.
- **`rede_e_modelo` sai como faixa de pontos, uma faixa por rodada.** Não existe
  neste módulo função que ligue pontos de rodadas diferentes, e a ausência é
  deliberada — a variância não está caracterizada (as N rodadas na mesma
  configuração não foram autorizadas na §2).
- **A parcela NÃO MEDIDA da latência aparece nomeada**, como linha da tabela,
  vinda assim da view. Nota de rodapé é o que ninguém lê.
- **`n` fica ao lado do número** sempre que for pequeno, com a palavra `n=`.
- **Começa cego (C-F4-4).** Sem `--reveal` não há uma palavra de alemão de
  estudo na página, e a página diz que está cega em vez de parecer completa.

### Por que HTML e não uma tela de terminal

A §11 do spec pede curva, mapa de calor e fluência. Curva em terminal é ASCII
art; curva em SVG é legível e o arquivo abre offline com dois cliques. O custo
zero é respeitado por construção: **nenhuma requisição externa** — nada de CDN,
nada de fonte remota, nada de JavaScript. O SVG é gerado aqui, à mão. Há teste
que varre o HTML atrás de `http`, `<script` e `@import`.
"""

from __future__ import annotations

import datetime as dt
import html
import pathlib
import sqlite3

from tutor.ui import estilo, read


class LegendaAusente(RuntimeError):
    """C-F4-3 como exceção: um dos seis sem legenda não renderiza."""


# ------------------------------------------------------------------ desenho
#: F6.16. O desenho saiu daqui e virou `tutor/ui/estilo.py`, dono único dos
#: tokens. O nome fica: é ele que a GUI e o `escrever()` estático inlinam, e
#: mantê-lo é a diferença entre um módulo novo e uma refatoração que quebra
#: quatro chamadores para não ganhar nada.
#:
#: A folha é montada uma vez, no import, porque `montar()` roda por requisição
#: e recompor a string a cada uma seria trabalho por nada.
_CSS = estilo.css()


def _e(x) -> str:
    return html.escape(str(x))


def _f(v, fmt: str = ".0f") -> str:
    """Número formatado, ou um travessão. `None` aqui quer dizer "não medido",
    e imprimir `0` no lugar seria inventar uma medição — é a mesma distinção
    que separa "sem denominador" de "0 %" na quota."""
    return format(v, fmt) if v is not None else '<span class="den">—</span>'


def _pt(v, fmt: str = ".1f") -> str:
    """Vírgula decimal. As legendas dizem `33,5 %` e a barra dizia `33.5 %` —
    duas grafias do mesmo número na mesma tela é a diferença que faz alguém
    perguntar se são a mesma medida."""
    return format(v, fmt).replace(".", ",") if v is not None else "—"


def _mil(n: int) -> str:
    """`1 678`, com espaço fino, como o resto do repositório escreve. Não é
    estética: o denominador congelado é citado assim em toda a documentação, e
    duas grafias do mesmo número convidam a perguntar se são o mesmo."""
    return f"{n:,}".replace(",", " ")


def _n_badge(n: int, limiar: int = 5) -> str:
    """`n=1` ao lado do número, e não no rodapé. O enunciado do bloco 10 pede
    isto com estas palavras: "onde o n for pequeno, ele fica ao lado"."""
    return f'<span class="n1">n={n}</span>' if n < limiar else \
        f'<span class="den"> (n={n})</span>'


def _legenda_html(texto: str | None) -> str:
    if not texto:
        return ""
    return f'<p class="legenda"><b>LEIA ANTES DE USAR ESTE NÚMERO —</b> {_e(texto)}</p>'


def _cartao(titulo: str, corpo: str, legenda: str | None,
            obrigatoria: bool) -> str:
    """C-F4-3 como código: sem legenda, não sai tela — sai exceção.

    A alternativa seria confiar em quem escreve a tela. Este projeto já mediu o
    que acontece com o que depende de alguém lembrar.
    """
    if obrigatoria and not legenda:
        raise LegendaAusente(
            f"{titulo!r} é um dos seis números da §2 e não pode renderizar sem "
            f"legenda. A legenda vive em `metric_axes` — registre-a lá.")
    return (f'<div class="cartao"><h3>{_e(titulo)}</h3>{corpo}'
            f'{_legenda_html(legenda)}</div>')


# ------------------------------------------------------------------- gráficos
def _svg_curva(pontos: list[tuple[str, int]], teto: int,
               larg: int = 720, alt: int = 200) -> str:
    """A curva da métrica-mestre. Escala em Y **começa em zero e vai até o
    denominador**: um eixo Y ajustado aos dados faria 13 de 1 678 parecer uma
    subida vertical, que é a mentira mais barata que este gráfico poderia
    contar."""
    if not pontos:
        return '<p class="den">sem dados</p>'
    mx, my, mb = 46, 12, 26
    w, h = larg - mx - 12, alt - my - mb
    n = max(len(pontos) - 1, 1)
    xs = [mx + w * i / n for i in range(len(pontos))]
    ys = [my + h - h * (v / teto if teto else 0) for _, v in pontos]
    caminho = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}"
                       for i, (x, y) in enumerate(zip(xs, ys)))
    marcas = "".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="currentColor"/>'
        f'<text x="{x:.1f}" y="{y - 8:.1f}" font-size="10" text-anchor="middle"'
        f' fill="currentColor">{v}</text>'
        for (x, y), (_, v) in zip(zip(xs, ys), pontos))
    rot = "".join(
        f'<text x="{x:.1f}" y="{alt - 8}" font-size="9" text-anchor="middle"'
        f' fill="currentColor" opacity=".6">{_e(d)}</text>'
        for x, (d, _) in zip(xs, pontos))
    return (
        f'<svg viewBox="0 0 {larg} {alt}" role="img">'
        f'<line x1="{mx}" y1="{my}" x2="{mx}" y2="{my + h}" stroke="currentColor"'
        f' opacity=".25"/>'
        f'<line x1="{mx}" y1="{my + h}" x2="{larg - 12}" y2="{my + h}"'
        f' stroke="currentColor" opacity=".25"/>'
        f'<text x="{mx - 6}" y="{my + 4}" font-size="9" text-anchor="end"'
        f' fill="currentColor" opacity=".6">{teto}</text>'
        f'<text x="{mx - 6}" y="{my + h}" font-size="9" text-anchor="end"'
        f' fill="currentColor" opacity=".6">0</text>'
        f'<path d="{caminho}" fill="none" stroke="currentColor" stroke-width="2"'
        f' opacity=".8"/>{marcas}{rot}</svg>')


def _svg_pontos(valores: list[int], rotulo: str, larg: int = 720) -> str:
    """Faixa de pontos: cada ciclo é um ponto, nada liga um ao outro.

    É a forma para `rede_e_modelo`. Não existe aqui `_svg_linha_entre_rodadas`,
    e não é esquecimento — ligar rodadas seria a tendência que a §2 proibiu.
    """
    if not valores:
        return f'<div class="faixa"><div class="rot">{_e(rotulo)} — sem ciclos</div></div>'
    lo, hi = min(valores), max(valores)
    span = (hi - lo) or 1
    alt = 46
    pts = "".join(
        f'<circle cx="{40 + (larg - 80) * (v - lo) / span:.1f}" cy="22" r="4"'
        f' fill="currentColor" opacity=".55"/>' for v in valores)
    return (
        f'<div class="faixa"><div class="rot">{_e(rotulo)}</div>'
        f'<svg viewBox="0 0 {larg} {alt}" role="img">'
        f'<line x1="40" y1="22" x2="{larg - 40}" y2="22" stroke="currentColor"'
        f' opacity=".18"/>{pts}'
        f'<text x="40" y="42" font-size="9" text-anchor="middle"'
        f' fill="currentColor" opacity=".6">{lo}</text>'
        f'<text x="{larg - 40}" y="42" font-size="9" text-anchor="middle"'
        f' fill="currentColor" opacity=".6">{hi}</text></svg></div>')


def _barra_quota(pct: float | None, piso: float | None, larg: int = 620) -> str:
    """A barra. `piso=None` (drill, Fase 6) desenha a barra SEM a linha do piso.

    Desenhar a linha de 60 % num bloco cujo piso não está calibrado seria
    reprovar o bloco com um traço em vez de com uma frase — e a frase pelo menos
    diz por quê.
    """
    if pct is None:
        return '<span class="den">sem denominador</span>'
    x = larg * min(pct, 100) / 100
    cor = "currentColor" if piso is None else (
        "var(--alvo)" if pct >= piso else "var(--alerta)")
    marca = ""
    if piso is not None:
        xp = larg * piso / 100
        marca = (
            f'<line x1="{xp:.1f}" y1="2" x2="{xp:.1f}" y2="24"'
            f' stroke="currentColor" stroke-width="2"/>'
            f'<text x="{xp + 5:.1f}" y="24" font-size="9" fill="currentColor"'
            f' opacity=".7">piso {piso:.0f} %</text>')
    else:
        marca = ('<text x="5" y="24" font-size="9" fill="currentColor"'
                 ' opacity=".7">piso NÃO CALIBRADO</text>')
    return (
        f'<svg viewBox="0 0 {larg} 26" role="img">'
        f'<rect x="0" y="6" width="{larg}" height="14" fill="currentColor"'
        f' opacity=".08" rx="2"/>'
        f'<rect x="0" y="6" width="{x:.1f}" height="14" fill="{cor}" rx="2"'
        f' opacity="{0.35 if piso is None else 1}"/>{marca}</svg>')


# --------------------------------------------------------------------- seções
def _duracao(segundos: int) -> str:
    """`1 h 23 min` / `7 min` / `45 s`. Arredonda para baixo: não inventa
    minuto (e abaixo de 1 min diz os segundos, não «0 min»)."""
    if segundos < 60:
        return f"{int(segundos)} s"
    m = segundos // 60
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def _ha_quantos_dias(iso: str | None, hoje: dt.date | None = None) -> str:
    if not iso:
        return "—"
    hoje = hoje or dt.date.today()
    d = (hoje - dt.date.fromisoformat(iso[:10])).days
    return "hoje" if d <= 0 else "ontem" if d == 1 else f"há {d} dias"


def _sec_topo(con) -> str:
    """A primeira dobra (redesign 2026-10-25): quatro números, cada um com a
    linha que o explica. Aula abortada não conta como aula, mas é dita."""
    sess = read.sessoes(con)
    feitas = [x for x in sess if x["status"] != "aborted"]
    avaliadas = [x for x in sess if x["status"] == "evaluated"]
    n_abort = len(sess) - len(feitas)
    ultima = feitas[-1] if feitas else None
    total_s = sum(x["duration_s"] or 0 for x in feitas)

    def _kpi(rotulo, valor, sub) -> str:
        return (f'<div class="cartao kpi"><h3>{_e(rotulo)}</h3>'
                f'<div class="num">{valor}</div>'
                f'<div class="den">{sub}</div></div>')

    if avaliadas:
        media = sum(x["n_erros"] for x in avaliadas) / len(avaliadas)
        erros = _kpi("erros por aula avaliada", _pt(media),
                     f'contagem do avaliador em {len(avaliadas)} aula(s)'
                     f'{_n_badge(len(avaliadas))} — mede também a duração '
                     f'da aula')
    else:
        erros = _kpi("erros por aula avaliada", "—",
                     "nenhuma aula avaliada ainda (<code>tutor eval run</code>)")

    kpis = "".join([
        _kpi("aulas", len(feitas),
             f'{len(avaliadas)} avaliadas'
             + (f' · {n_abort} abortada(s) fora da conta' if n_abort else '')
             if sess else "a primeira ainda não aconteceu"),
        _kpi("tempo de conversa", _duracao(total_s) if feitas else "—",
             "soma da duração gravada das aulas"),
        _kpi("última aula", _ha_quantos_dias(ultima["started_at"]) if ultima
             else "—",
             (f'#{ultima["id"]} · {_e((ultima["started_at"] or "")[:10])} · '
              f'{_e(ultima["formato"])}') if ultima else "nenhuma aula"),
        erros,
    ])
    return f'<div class="grade">{kpis}</div>'


def _sec_latencia(con) -> str:
    partes = []
    for run in read.runs_de_latencia(con):
        linhas = []
        legenda = None
        for d in read.latencia(con, run):
            legenda = legenda or d.legenda
            if not d.medido:
                linhas.append(
                    f'<tr><td>{_e(d.nome)}</td>'
                    f'<td class="na" colspan="4">NÃO MEDIDA — não há tap para '
                    f'ela; ~22 ms em MME e ~6 ms em WASAPI estéreo, de ouvido '
                    f'noutra medição</td></tr>')
                continue
            linhas.append(
                f'<tr><td>{_e(d.nome)}</td>'
                f'<td class="mono">{_f(d.mediana)}</td>'
                f'<td class="mono">{_f(d.p90)}</td>'
                f'<td class="mono">{d.minimo}–{d.maximo}</td>'
                f'<td class="mono">{d.n}</td></tr>')
        partes.append(
            f'<h3>rodada {run}</h3><table><tr><th>etapa</th><th>mediana ms</th>'
            f'<th>p90</th><th>min–max</th><th>n</th></tr>'
            f'{"".join(linhas)}</table>')
        partes.append(
            '<p class="den">A soma das medianas acima <b>não</b> é a mediana do '
            'total: cada etapa tem o seu p50 e eles não caem no mesmo ciclo. '
            'Os dois números estão na tabela lado a lado de propósito.</p>')
    if not partes:
        partes = ['<p class="den">nenhuma rodada instrumentada</p>']
    return _cartao("latência por etapa", "".join(partes),
                   read._legenda(con, "latencia_por_etapa"), True)


def _sec_rede(con) -> str:
    faixas = []
    for run in read.runs_de_latencia(con):
        d = read.rede_e_modelo(con, run)
        esp = f" — espalhamento {_pt(d.espalhamento)}×" if d.espalhamento else ""
        faixas.append(_svg_pontos(
            d.valores, f"rodada {run}: n={d.n}, {d.minimo}–{d.maximo} ms{esp}"))
    corpo = ("".join(faixas) or '<p class="den">sem ciclos</p>')
    corpo += ('<p class="den">Uma faixa por rodada, e <b>nada liga uma faixa à '
              'outra</b>. Não há linha de tendência nesta página porque a '
              'variância não foi caracterizada — isso exigiria N rodadas na '
              'mesma configuração, que não foram autorizadas.</p>')
    return _cartao("rede e modelo, ciclo a ciclo", corpo,
                   read._legenda(con, "rede_e_modelo"), True)


def _sec_fluencia(con) -> str:
    linhas = read.fluencia(con)
    if not linhas:
        corpo = '<p class="den">sem métrica de fluência</p>'
        leg = read._legenda(con, "mean_inter_turn_silence_ms")
    else:
        leg = linhas[0]["legenda"]
        corpo = ('<table><tr><th>sessão</th><th>silêncio entre turnos (ms)</th>'
                 '<th>n</th><th>filler_ratio</th><th>pal/min</th></tr>' +
                 "".join(
                     f'<tr><td>{l["session_id"]}</td>'
                     f'<td class="mono">{_f(l["mean_inter_turn_silence_ms"])}</td>'
                     f'<td class="mono">{l["inter_turn_silence_count"]}</td>'
                     f'<td class="mono">{_f(l["filler_ratio"], ".3f")}</td>'
                     f'<td class="mono">{_f(l["words_per_minute"], ".1f")}</td></tr>'
                     for l in linhas) + '</table>')
    return _cartao("fluência", corpo, leg, True)


def _sec_hesitacao(con) -> str:
    linhas = read.hesitacao(con)
    leg = linhas[0]["legenda"] if linhas else read._legenda(
        con, "hesitation_por_minuto")
    corpo = ('<table><tr><th>sessão</th><th>pausas</th><th>mediana ms</th>'
             '<th>p90</th><th>por minuto de fala</th></tr>' + "".join(
                 f'<tr><td>{l["session_id"]}</td><td class="mono">{l["n_pausas"]}</td>'
                 f'<td class="mono">{l["mediana_ms"]}</td>'
                 f'<td class="mono">{l["p90_ms"]}</td>'
                 f'<td class="mono">{_f(l["por_minuto_de_fala"], ".2f")}</td></tr>'
                 for l in linhas) + '</table>') if linhas else \
        '<p class="den">sem medição de hesitação</p>'

    # Fase 7, bloco 2.4. Por bloco (aquecimento/drill/conversa), NÃO
    # CALIBRADO: sem piso, sem veredito, sem loop de ajuste automático — só o
    # número, ao lado do de sessão. `read.hesitacao_por_bloco` já filtra
    # `kind != 'sessao'`.
    por_bloco = read.hesitacao_por_bloco(con)
    if por_bloco:
        corpo += (
            '<p class="den">POR BLOCO — NÃO CALIBRADO, sem piso, sem '
            'veredito.</p>'
            '<table><tr><th>sessão</th><th>bloco</th><th>pausas</th>'
            '<th>mediana ms</th><th>por minuto de fala</th></tr>' + "".join(
                f'<tr><td>{l["session_id"]}</td><td>{l["kind"]}</td>'
                f'<td class="mono">{l["n_pausas"]}</td>'
                f'<td class="mono">{l["mediana_ms"]}</td>'
                f'<td class="mono">{_f(l["por_minuto_de_fala"], ".2f")}</td></tr>'
                for l in por_bloco) + '</table>')
    return _cartao("hesitação intra-turno", corpo, leg, True)


#: A taxonomia do avaliador (CHECK de `error_events`, 0004), em português.
_CATEGORIA_PT = {
    "adjektivdeklination": "declinação do adjetivo", "genus": "gênero",
    "kasus_rektion": "caso / regência",
    "wechselpraeposition": "preposição de duas vias",
    "praepositionalverb": "verbo com preposição",
    "verbstellung": "posição do verbo", "konjunktiv": "Konjunktiv",
    "genitiv": "genitivo", "kollokation": "colocação",
    "modalpartikel": "partícula modal", "konnektor": "conectivo",
    "register": "registro", "nominalstil": "estilo nominal",
    "wortstellung_information": "ordem da informação",
    "lexikalische_luecke": "lacuna lexical", "umschreibung": "paráfrase",
    "lusismus": "lusismo",
}


def _svg_barras(valores: list[tuple[str, int]], topo: int,
                rotulo: str = "erros por sessão") -> str:
    """Uma barra por sessão, lado a lado. Barras e não curva: nada liga uma
    sessão à outra, pela mesma razão da faixa de `rede_e_modelo`."""
    larg, alt, base = 40 * len(valores) + 10, 62, 46
    partes = []
    for k, (rot, n) in enumerate(valores):
        x = 10 + 40 * k
        h = 36 * n / topo if topo else 0
        partes.append(
            f'<rect x="{x}" y="{base - h:.1f}" width="26" height="{h:.1f}" '
            f'rx="3" fill="currentColor" opacity="{0.9 if n else 0}"/>'
            f'<rect x="{x}" y="{base}" width="26" height="1.5" '
            f'fill="currentColor" opacity=".25"/>'
            + (f'<text x="{x + 13}" y="{base - h - 3:.1f}" font-size="9" '
               f'text-anchor="middle">{n}</text>' if n else "")
            + f'<text x="{x + 13}" y="{alt - 4}" font-size="9" '
              f'text-anchor="middle">{_e(rot)}</text>')
    return (f'<svg viewBox="0 0 {larg} {alt}" style="width:{larg}px;'
            f'height:{alt}px" role="img" aria-label="{rotulo}">'
            f'{"".join(partes)}</svg>')


def _sec_erros(con) -> str:
    linhas = read.erros(con, so_julgadas=True)
    if not linhas:
        return _cartao("erros por categoria, aula a aula",
                       '<p class="den">nenhuma sessão avaliada</p>', None, False)
    sess = sorted({l["session_id"] for l in linhas})
    val = {(l["session_id"], l["category"]): l["n"] for l in linhas}
    total = {c: sum(val.get((x, c), 0) for x in sess)
             for c in {l["category"] for l in linhas}}
    com_erro = sorted((c for c in total if total[c]), key=lambda c: (-total[c], c))
    topo = max(val.values()) or 1
    linhas_html = "".join(
        f'<div class="rot">{_e(_CATEGORIA_PT.get(c, c))}'
        f'<small>{_e(c)} · {total[c]} no total</small></div>'
        + _svg_barras([(f"s{x}", val.get((x, c), 0)) for x in sess], topo)
        for c in com_erro)
    zeradas = len(total) - len(com_erro)
    corpo = (f'<div class="barras">{linhas_html}</div>'
             f'<p class="den">{len(sess)} aula(s) avaliada(s){_n_badge(len(sess))}'
             f' · as outras {zeradas} categorias da taxonomia não apareceram. '
             'Só sessões com <code>status = evaluated</code>: uma aula não '
             'avaliada tem zero erros por ninguém ter julgado. Contagem bruta '
             'também mede duração — compare com o tempo de cada aula. Barras '
             'por aula, sem linha entre elas: com poucas aulas, uma curva '
             'seria inventada.</p>')
    return _cartao("erros por categoria, aula a aula", corpo,
                   linhas[0]["legenda"], False)


def _quota_n_minimo() -> int:
    """O mesmo limiar do módulo, importado e não copiado: 40 é o turno mediano
    da tutora, e um número desses duplicado em dois arquivos diverge."""
    from tutor.session.quota import N_MINIMO_PALAVRAS
    return N_MINIMO_PALAVRAS


def _sec_quota(con) -> str:
    linhas = read.quota(con)
    if not linhas:
        return _cartao("quota de fala", '<p class="den">sem sessão</p>', None, False)
    # As sessões 1–4 têm ZERO turnos de usuário gravados e a 5 tem 3 para 92
    # linhas da tutora: a instrumentação daquele dia estava incompleta. Mostrar
    # "0,0 % — falha do bloco" para elas seria ler como formato o que é falha de
    # gravação. É o mesmo corte que `quota.controle()` já faz, e ele precisa
    # aparecer na tela, senão a tela contradiz o módulo.
    poucos = {s["id"] for s in read.sessoes(con) if s["n_turnos_bruno"] < 5}
    partes = []
    for l in linhas:
        pct = l["pct"]
        # Fase 6, decisão 2: o piso é DO BLOCO, e NULL significa não calibrado.
        # Não há mais «o piso da quota» — a variável única de antes reprovaria
        # o drill por um critério que mede a definição de drill.
        piso = l["piso_pct"]
        rot = f's{l["session_id"]} · {l["kind"]}'
        if l["category"]:
            rot += f' · {l["category"]}'
        if l["session_id"] in poucos:
            v = ('<span class="den">instrumentação incompleta '
                 '(&lt; 5 turnos do Bruno gravados) — não é medida de '
                 'formato</span>')
        elif l["motivo_sem_pct"] == "fronteira_nao_medida":
            # Fase 5, bloco 1.2. A view devolve `pct` NULL aqui de propósito, e
            # a tela diz por quê com o número cru ao lado, nomeado pelo que ele
            # é. Renderizar a janela declarada como se fosse a quota do bloco
            # foi o que fez a sessão 9 aparecer com 23,8 % onde o drill deu
            # 13,1 % — a tela mentindo sem nenhum mecanismo disparar.
            v = ('<span class="abaixo">quota de bloco NÃO MEDIDA</span> '
                 '<span class="den">— a fronteira é o alvo de desenho, não uma '
                 'marca: o bloco declarado pode conter conversa livre. Na '
                 'sessão 9 continha 534 s dela. Janela declarada: '
                 f'{_pt(l["pct_janela_declarada"])} %, que não é a quota do '
                 'bloco.</span>')
        elif pct is None:
            v = ('<span class="den">sem fala no bloco — sem denominador, '
                 'não é 0 %</span>')
        elif piso is None:
            from tutor.session.quota import RAZAO_PISO_NAO_CALIBRADO
            v = (f'<span class="mono">{_pt(pct)} %</span> '
                 f'<span class="den">— SEM VEREDITO. '
                 f'{_e(RAZAO_PISO_NAO_CALIBRADO)}</span>')
        elif pct >= piso:
            v = f'<span class="acima">{_pt(pct)} %</span>'
        else:
            v = (f'<span class="abaixo">{_pt(pct)} % — ABAIXO do piso: '
                 f'falha do bloco, não do aluno</span>')
        partes.append(
            f'<div class="faixa"><div class="rot">{_e(rot)} — {v} '
            f'<span class="den">({l["palavras_bruno"]} de {l["total"]} '
            f'palavras)</span>{_n_badge(l["total"], _quota_n_minimo())}</div>'
            f'{_barra_quota(pct, piso)}</div>')
    return _cartao("quota de fala por bloco", "".join(partes),
                   linhas[0]["legenda"], False)


def _sec_gramatica(con) -> str:
    m = read.gramatica_cobertura(con)
    topicos = read.gramatica_topicos(con)
    corpo = ""
    if m:
        corpo += (f'<div class="num">{m.valor} <span class="den">de {m.n}</span>'
                  f'</div><div class="den">{_e(m.denominador)}</div>'
                  f'{_legenda_html(m.legenda)}')
    dados = sorted(topicos, key=lambda t: (-(t["n_erros"] or 0), t["category"]))
    corpo += ('<table><tr><th>tópico</th><th>erros observados</th>'
              '<th>blocos dados</th><th>último desfecho</th></tr>' + "".join(
                  f'<tr><td>{_e(t["category"])}</td>'
                  f'<td class="mono">{t["n_erros"]}</td>'
                  f'<td class="mono">{t["n_taught"]}</td>'
                  f'<td>{_e(t["last_outcome"] or "—")}</td></tr>'
                  for t in dados) + '</table>')
    cal = read.gramatica_calibracao(con)
    if cal:
        corpo += (f'<p class="den">autoavaliação × veredito: '
                  f'{cal["superconfianca"]} superconfiança, {cal["subestima"]} '
                  f'subestima, {cal["calibrado"]} calibrado — denominador '
                  f'{_e(cal["denominador"])}.</p>')
    corpo += _tabela_orcamento(con)
    return _cartao("eixo de gramática", corpo, None, False)


def _tabela_orcamento(con) -> str:
    """F5.5 — tarefas emitidas contra o orçamento do bloco.

    A coluna que importa é `sem fechamento`: ela é falha de RITMO do bloco, não
    do aluno, e é a única coisa desta tabela que acusa o desenho. E `de N` fica
    vazio nos blocos anteriores à 0031 porque eles não tinham orçamento — é a
    mesma distinção de sempre, ausência de denominador contra zero.
    """
    linhas = read.orcamento_de_tarefas(con)
    if not linhas:
        return ('<p class="den">nenhum bloco de gramática gravado. As tarefas '
                'da sessão 9 foram lidas à mão no transcript: a instrumentação '
                'vale da sessão 10 em diante.</p>')
    corpo = ('<table><tr><th>sessão</th><th>tópico</th><th>emitidas</th>'
             '<th>orçamento</th><th>sem fechamento</th><th>sem resposta</th>'
             '<th>erradas</th><th>fronteira</th></tr>' + "".join(
                 f'<tr><td class="mono">{l["session_id"]}</td>'
                 f'<td>{_e(l["category"])}</td>'
                 f'<td class="mono">{l["n_emitidas"]}</td>'
                 f'<td class="mono">{l["tarefas_alvo"] or "—"}</td>'
                 f'<td class="mono">{l["n_sem_fechamento"]}</td>'
                 f'<td class="mono">{l["n_sem_resposta"]}</td>'
                 f'<td class="mono">{l["n_erradas"]}</td>'
                 f'<td>{_e(l["fronteira"])}</td></tr>'
                 for l in linhas) + '</table>')
    return corpo + _legenda_html(linhas[0]["legenda"])


def _sec_memoria(con, reveal: bool) -> str:
    """Dossiê + as 3 últimas sessões resumidas — o que a próxima sessão recebe."""
    ctx = read.memoria(con, reveal=reveal)
    if not ctx["dossie"] and not ctx["sessoes"]:
        return _cartao("memória sobre o Bruno",
                       '<p class="den">nenhuma sessão resumida ainda</p>', None, False)
    corpo = (f'<h3>dossiê</h3><p style="white-space:pre-wrap">{_e(ctx["dossie"])}</p>'
             + "".join(
                 f'<h3>{t} ({_e(x["quando"])})</h3>'
                 f'<p style="white-space:pre-wrap">{_e(x["texto"])}</p>'
                 for t, x in zip(("última sessão", "penúltima", "antepenúltima"),
                                 ctx["sessoes"])))
    return _cartao("memória sobre o Bruno", corpo, None, False)


def _sec_sessoes(con, reveal: bool) -> str:
    """O índice de tudo. `topic` é texto livre da sessão e pode ser alemão, por
    isso ele também só sai com `--reveal`: C-F4-4 é sobre não ver a resposta
    antes de produzi-la, e o tópico da conversa é parte da resposta."""
    linhas = read.sessoes(con)
    if not linhas:
        return _cartao("sessões", '<p class="den">nenhuma sessão</p>', None, False)
    corpo = ('<table><tr><th>#</th><th>quando</th><th>formato</th>'
             '<th>status</th><th>dur. s</th><th>turnos Bruno</th>'
             '<th>turnos tutora</th><th>erros</th><th>tópico</th></tr>' + "".join(
                 f'<tr><td>{s["id"]}</td><td>{_e(s["started_at"])}</td>'
                 f'<td>{_e(s["formato"])}</td><td>{_e(s["status"])}</td>'
                 f'<td class="mono">{_e(s["duration_s"])}</td>'
                 f'<td class="mono">{s["n_turnos_bruno"]}</td>'
                 f'<td class="mono">{s["n_turnos_tutora"]}</td>'
                 f'<td class="mono">{s["n_erros"] if s["status"] == "evaluated" else "—"}</td>'
                 f'<td>{_e(s["topic"]) if reveal and s["topic"] else read.OCULTO}</td>'
                 f'</tr>' for s in linhas) + '</table>'
             '<p class="den">A coluna de erros é um travessão quando a sessão '
             'não foi avaliada: zero ali significaria que ninguém julgou, e o '
             'travessão diz isso sem parecer um acerto.</p>')
    return _cartao("sessões", corpo, None, False)


def _sec_ancoragem(con) -> str:
    """F6.1 — as duas leituras lado a lado, e nunca uma sozinha.

    A seção é uma só de propósito. Duas seções separadas no menu deixariam
    alguém ler a limpa sem a cheia, que é a meia verdade que a decisão 1 existe
    para impedir; e a tabela põe `desconhecida` numa coluna própria porque
    somá-la a qualquer lado seria decidir por omissão o que ninguém mediu.
    """
    linhas = read.erros_ancorados(con)
    partes = []

    if linhas:
        t = {c: 0 for c in ("n_total", "n_ancorado", "n_acima", "n_desconhecida")}
        por_sessao: dict[int, dict] = {}
        for l in linhas:
            d = por_sessao.setdefault(l["session_id"], dict.fromkeys(t, 0))
            for c in t:
                d[c] += l[c] or 0
                t[c] += l[c] or 0
        corpo = "".join(
            f'<tr><td>s{s}</td><td class="mono">{d["n_total"]}</td>'
            f'<td class="mono acima">{d["n_ancorado"]}</td>'
            f'<td class="mono abaixo">{d["n_acima"]}</td>'
            f'<td class="mono na">{d["n_desconhecida"]}</td></tr>'
            for s, d in sorted(por_sessao.items()))
        partes.append(
            '<h3>erros, nas duas procedências</h3>'
            '<table><tr><th>sessão</th><th>erros (eixo cheio)</th>'
            '<th>ancorados</th><th>acima do corte</th><th>desconhecida</th></tr>'
            f'{corpo}'
            f'<tr><td><b>total</b></td><td class="mono"><b>{t["n_total"]}</b></td>'
            f'<td class="mono acima"><b>{t["n_ancorado"]}</b></td>'
            f'<td class="mono abaixo"><b>{t["n_acima"]}</b></td>'
            f'<td class="mono na"><b>{t["n_desconhecida"]}</b></td></tr></table>')
    if not partes:
        partes.append('<p class="den">ancoragem ainda não calculada — rode '
                      '<code>python scripts/ancoragem_pal_s.py --escrever</code></p>')

    # F6.11 (bloco 9). O §4 pede os números ESCRITOS, e não subentendidos —
    # mas escritos a partir do banco, nunca copiados para dentro da tela. O
    # enunciado desta rodada trazia o par de números da manhã de 2026-08-11, e
    # a sessão 12, avaliada na mesma noite, já o tinha mudado. Um número
    # copiado para dentro do HTML teria envelhecido antes de o bloco fechar,
    # que é exatamente como legenda se separa do que descreve. Há teste que
    # varre esta função atrás de par literal.
    #
    # O recall de 44 % é a única constante literal aqui, e é literal porque é
    # medida congelada: a fixture do V-3, corte em 3,0, precisão 100 %, zero
    # falsos positivos. Ela não anda com o banco.
    if linhas:
        partes.append(
            f'<p class="legenda"><b>{t["n_acima"]} dos {t["n_total"]} '
            f'<code>error_events</code> estão ancorados em segmento cujo '
            f'verbatim passa de 3,0 pal/s</b> — o corte do gate de card, que '
            '<b>nunca foi aplicado</b> a <code>error_events</code>, a '
            '<code>production_events</code> nem ao veredito. E o gate é '
            '<b>PISO, não garantia</b>: o recall dele é de <b>44 %</b> com '
            'precisão de 100 % e zero falsos positivos (fixture do V-3), '
            'então <b>mais da metade da contaminação passa por baixo deste '
            'número</b>. Quem protege a coleção continua sendo o C-3.</p>')

    partes.append(
        '<p class="den">Nada foi filtrado (C-9) e nada foi recalculado para '
        'baixo (C-15): a coluna «eixo cheio» é a métrica de sempre, com as '
        'mesmas linhas. O que a tabela acrescenta é <b>em que áudio cada linha '
        'se apoia</b>.</p>')
    return _cartao("ancoragem em pal/s — as duas leituras", "".join(partes),
                   read._legenda(con, "erros_ancorados"), True)


def _sec_eixos(con) -> str:
    corpo = ('<table><tr><th>eixo</th><th>denominador</th><th>congelado</th>'
             '<th>monotônico</th><th>legenda obrigatória</th></tr>' + "".join(
                 f'<tr><td>{_e(e["axis"])}</td><td>{_e(e["denominador"])}</td>'
                 f'<td>{"sim" if e["denominador_congelado"] else "não"}</td>'
                 f'<td>{"sim" if e["monotonico"] else "não"}</td>'
                 f'<td>{"SIM" if e["legenda_obrigatoria"] else "não"}</td></tr>'
                 for e in read.eixos(con)) + '</table>'
             '<p class="den">Eixo sem declaração não entra em view (C-F4-2), e '
             'há teste que varre o banco para garanti-lo. Monotônico sem '
             'denominador congelado é proibido por CHECK: é a combinação que '
             'engana mais.</p>')
    return _cartao("registro de eixos", corpo, None, False)


# ----------------------------------------------------------------- montagem
#: As seções que recebem `reveal`. Estar nesta lista é o que faz o alemão
#: passar; qualquer seção fora dela é cega por construção, não por disciplina.
COM_REVEAL = {"_sec_memoria", "_sec_sessoes"}

#: Quantas seções ficam ABERTAS. O resto vai atrás de um clique — bloco 16.
#: Três (redesign 2026-10-25): a dobra, os erros e as sessões. A memória tem
#: página própria na GUI; aqui ela fica atrás de um clique, como as métricas.
_ABERTAS = 3

SECOES: tuple[tuple[str, str], ...] = (
    ("De relance", "_sec_topo"),
    ("Erros por categoria", "_sec_erros"),
    ("Sessões", "_sec_sessoes"),
    ("Memória", "_sec_memoria"),
    ("Gramática", "_sec_gramatica"),
    ("Quota de fala", "_sec_quota"),
    ("Fluência", "_sec_fluencia"),
    ("Hesitação", "_sec_hesitacao"),
    ("Latência", "_sec_latencia"),
    ("Rede e modelo", "_sec_rede"),
    ("Ancoragem em pal/s", "_sec_ancoragem"),
    ("Registro de eixos", "_sec_eixos"),
)


def montar(con: sqlite3.Connection, reveal: bool = False,
           progresso=None, nav: str = "", apos_topo: str = "") -> str:
    """O HTML inteiro. `progresso(titulo)` é chamado antes de cada seção.

    C-F4-9: mesmo que hoje isto leve menos de um segundo, o gancho de progresso
    existe e é usado. O nono item do placar de falha silenciosa é uma tela em
    branco durante 13 minutos de backup — a lição não é "avise quando for
    lento", é "não construa caminho mudo".

    `nav` é HTML solto que a GUI (bloco 9) injeta no cabeçalho para ligar as
    três páginas. Ele existe **para não haver uma segunda renderização**: a
    alternativa era a GUI montar a própria página com as mesmas dezesseis
    seções, e no dia em que uma delas mudasse só uma das duas telas mudaria. O
    caminho estático passa `""` e sai byte a byte igual ao de antes — há teste.
    """
    corpo = []
    for i, (titulo, fn) in enumerate(SECOES):
        if progresso:
            progresso(titulo)
        f = globals()[fn]
        html = f(con, reveal) if fn in COM_REVEAL else f(con)
        # Bloco 16: detalhe atrás de um clique. O `<h2>` continua sendo o `<h2>`
        # — o teste que compara a GUI com o arquivo estático lê a lista de
        # seções por ele, e escondê-lo dentro do `<summary>` faria as duas
        # telas divergirem por uma mudança de layout.
        corpo.append(f'<h2>{_e(titulo)}</h2>')
        if i < _ABERTAS:
            corpo.append(html)
            # A GUI injeta o lançador de aulas logo abaixo da dobra. Sem `<h2>`:
            # a lista de seções tem de sair igual nos dois caminhos.
            if i == 0 and apos_topo:
                corpo.append(apos_topo)
        else:
            corpo.append(
                f'<details><summary class="den">abrir — denominador, série e '
                f'legenda de «{_e(titulo.lower())}»</summary>{html}</details>')

    estado = ('<span class="cego">revelado — alemão à vista</span>' if reveal
              else '<span class="cego">CEGO — o alemão de estudo está oculto; '
                   'use --reveal para vê-lo</span>')
    agora = dt.datetime.now().isoformat(timespec="seconds")
    return (
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Tutor de alemão — dashboard</title>'
        f'<style>{_CSS}</style></head><body>'
        '<h1>Tutor de alemão</h1>'
        f'<p class="sub">gerado em {_e(agora)} · {estado}</p>'
        + nav + "".join(corpo) +
        '<footer>Página estática, sem rede e sem JavaScript. Todo número aqui '
        'sai de view declarada em <code>metric_axes</code> (C-F4-1); os seis '
        'números que mentem sem ressalva não renderizam sem legenda (C-F4-3), '
        'e isso é uma exceção no código, não uma regra de estilo.'
        '</footer></body></html>')


def escrever(con: sqlite3.Connection, destino: pathlib.Path,
             reveal: bool = False, progresso=None) -> pathlib.Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(montar(con, reveal=reveal, progresso=progresso),
                       encoding="utf-8")
    return destino
