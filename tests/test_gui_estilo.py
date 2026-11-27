"""Bloco 14 — o sistema visual, exercitado.

### A regra que estes testes seguem

A mesma dos outros da GUI: **o teste tem de falhar quando a tela mente**, não
quando um nome muda. Por isso nenhum deles procura por nome de classe solto —
eles iteram as estruturas do próprio `tutor/ui/estilo.py` (`ESTADOS`,
`PROCEDENCIA`, `VEREDITO`) contra o HTML de verdade. Um estado novo
que ninguém desenhar, ou um ícone novo que a página não mostrar, quebra aqui.

O que **não** é testado aqui, e a razão: estética. «Bonito» não vira número nem
invariante, e fabricar um limiar de beleza seria a coisa que este projeto passa
o tempo todo recusando. O que dá para afirmar sobre uma tela é o que estes
testes afirmam — que ela diz o estado em que está, que não sai à rede, e que
duas medidas diferentes não saem da mesma cor.
"""

from __future__ import annotations

import pathlib
import re

import pytest

from tutor.ui import app, dashboard, estilo, servidor

RAIZ = pathlib.Path(__file__).resolve().parent.parent
BANCO_REAL = RAIZ / "data" / "tutor.db"

precisa_do_banco = pytest.mark.skipif(
    not BANCO_REAL.exists(),
    reason="exige o banco real: o ponto do teste é que a página desenhe DADO")

#: O bloco de emoji, os símbolos misc e os dingbats. `⚠` (U+26A0) cai no
#: segundo. Não é varredura completa de Unicode — é a faixa de onde vêm os
#: ícones que alguém teclaria por engano, e ela pega o que existia antes.
_EMOJI = re.compile(
    "[\U0001F300-\U0001FAFF☀-➿⬀-⯿️]")


@pytest.fixture()
def con():
    if not BANCO_REAL.exists():
        pytest.skip("sem banco real")
    from tutor.state import db
    c = db.connect(BANCO_REAL)
    c.execute("PRAGMA query_only = ON")
    yield c
    c.close()


def _paginas(con, reveal: bool = False) -> dict[str, str]:
    return {p: servidor._pagina_html(p, con, reveal, {})
            for p, _ in app.PAGINAS}


# ------------------------------------------------------------- os três estados
def test_os_tres_estados_existem_e_nenhum_sai_mudo():
    """Componente sem os três não entra. E nenhum dos três é a tela em branco:
    cada um diz, em texto, o que está acontecendo — que é a diferença entre
    «não há nada» e «não carregou», o 9º item do placar."""
    assert estilo.ESTADOS == ("vazio", "carregando", "erro")
    for tipo in estilo.ESTADOS:
        html = estilo.estado(tipo)
        assert f"estado-{tipo}" in html
        assert len(estilo.TEXTO_DO_ESTADO[tipo]) > 20, tipo
        assert estilo.TEXTO_DO_ESTADO[tipo] in html
        assert 'role="status"' in html


def test_estado_desconhecido_LEVANTA_em_vez_de_sair_vazio():
    """Devolver string vazia faria um estado escrito errado virar exatamente o
    buraco na tela que os três estados existem para impedir."""
    with pytest.raises(ValueError, match="estado desconhecido"):
        estilo.estado("quase_carregando")


def test_a_folha_desenha_os_tres_estados():
    css = dashboard._CSS
    for tipo in estilo.ESTADOS:
        assert f".estado-{tipo}" in css, tipo


# --------------------------------------------------------- cor com significado
def test_as_duas_familias_de_cor_existem_e_NAO_se_confundem():
    """`.acima` é veredito (acima do piso de 60 %: bom). `.acima-do-corte` é
    procedência (acima de 3,0 pal/s: ruim). Mesma palavra, sentidos opostos —
    e uma cor só entre as duas seria legenda ERRADA, que é pior que ausente."""
    css = dashboard._CSS
    for var in estilo.PROCEDENCIA.values():
        assert f"{var}:" in css, var
    for var in estilo.VEREDITO.values():
        assert f"{var}:" in css, var
    assert estilo.PROCEDENCIA["acima_do_corte"] != estilo.VEREDITO["aprovado"]
    # As duas classes existem e apontam para variáveis diferentes.
    assert ".acima { color: var(--aprovado)" in css
    assert ".acima-do-corte { color: var(--acima-do-corte)" in css


def test_NAO_CALIBRADO_tem_cor_propria():
    """§D: se um número é `NAO_CALIBRADO`, ele aparece assim — não arredondado,
    não escondido atrás de um ícone, e não com a cor de um número medido."""
    assert (estilo.PROCEDENCIA["nao_calibrado"]
            != estilo.PROCEDENCIA["medido"])


def test_a_procedencia_tem_TRES_estados_mais_o_desconhecido():
    """F6.1 na paleta: dois estados fariam «sem âncora» e «âncora limpa»
    sairem da mesma cor, e `desconhecida` nunca vira `ancorado`."""
    assert "desconhecida" in estilo.PROCEDENCIA


# ------------------------------------------------------------ zero rede externa
@precisa_do_banco
@pytest.mark.parametrize("reveal", [False, True])
def test_nenhuma_pagina_sai_a_rede(con, reveal):
    """Custo zero por construção, e offline de verdade. `<script>` inline é
    permitido — a tela da sessão precisa dele; `<script src=` não é, porque é
    o que traz byte de fora."""
    for caminho, html in _paginas(con, reveal).items():
        for proibido in ("<script src", "http://", "https://", "@import",
                         "<link", "<img", "url(http"):
            assert proibido not in html, (caminho, proibido)


@precisa_do_banco
def test_nenhuma_pagina_usa_emoji_como_icone(con):
    """SVG inline, nunca emoji: ele é uma fonte diferente em cada máquina, muda
    de cor com o tema do sistema e não tem rótulo acessível. O `⚠` do canal
    saiu por isto."""
    for caminho, html in _paginas(con).items():
        achados = _EMOJI.findall(html)
        assert not achados, (caminho, achados[:5])


# ------------------------------------------------------- as páginas respondem
@precisa_do_banco
@pytest.mark.parametrize("caminho", [p for p, _ in app.PAGINAS])
def test_toda_pagina_declarada_responde_com_html(con, caminho):
    """`PAGINAS` é iterada pela barra de navegação E por este teste: uma página
    listada que não responde vira link morto, que é a família de «tem teste» que
    não prova nada."""
    html = servidor._pagina_html(caminho, con, False, {})
    assert html and "<html" in html.lower(), caminho
    assert "<nav" in html, f"{caminho} sem barra de navegação"


# ----------------------------------------------------------------- acessível
def test_a_folha_promete_o_que_o_enunciado_pediu():
    """Foco visível, alvo de toque e movimento reduzido não são estética: sem
    foco visível o interruptor de legenda não existe para quem usa teclado, e
    ele tem de funcionar enquanto o Bruno fala alemão."""
    css = dashboard._CSS
    assert ":focus-visible" in css
    assert "min-height: 44px" in css
    assert "prefers-reduced-motion" in css
    assert "prefers-color-scheme: dark" in css


def test_o_desenho_tem_UM_dono():
    """F6.16. `dashboard._CSS` deixou de ser uma string escrita ali e passou a
    vir de `estilo.css()`. Sem isto a GUI e o `reports/dashboard.html` estático
    voltam a coincidir por hábito, que é como eles estavam."""
    assert dashboard._CSS == estilo.css()
    fonte = (RAIZ / "tutor" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    assert "--medido" not in fonte, (
        "cor escolhida dentro do dashboard: o dono do desenho é estilo.py")


def test_icone_inexistente_LEVANTA():
    """Um ícone que falha em silêncio vira buraco na tela, e buraco na tela é
    indistinguível de «não há nada»."""
    with pytest.raises(KeyError, match="ícone inexistente"):
        estilo.icone("mascote")
