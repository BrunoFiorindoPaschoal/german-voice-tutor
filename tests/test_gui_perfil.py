"""Bloco 8 — o perfil, e os dois campos mortos que ele achou.

O teste central deste arquivo é
`test_a_lista_de_chaves_lidas_bate_com_o_CODIGO_do_prompt`. A lista das sete
chaves que o prompt lê está escrita em dois lugares — `v_profile` (SQL) e
`profile.CHAVES_LIDAS` (Python) — e nenhum dos dois é a fonte: a fonte é
`prompt._perfil_de()`. Sem este teste, a oitava chave apareceria num lugar só,
e a tela passaria a dizer «ignorada» sobre um campo que o tutor lê, ou o
contrário. Legenda errada faz decidir.
"""

from __future__ import annotations

import json
import pathlib
import threading
import urllib.parse
import urllib.request

import pytest

from tutor.planner import prompt as P
from tutor.state import db, profile
from tutor.ui import read, servidor

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGR = RAIZ / "migrations"
BANCO_REAL = RAIZ / "data" / "tutor.db"

precisa_do_banco = pytest.mark.skipif(
    not BANCO_REAL.exists(),
    reason="exige o banco real: o ponto do teste é que a tela mostre os nove "
           "campos que existem, não um perfil de mentira com dois")


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


# ---------------------------------------------- a lista não pode divergir
def _chega_ao_prompt(con, chave: str) -> bool:
    """O valor desta chave aparece no prompt montado?

    **Comportamental de propósito.** A primeira versão deste teste varria o
    código-fonte por `vals.get("x")` e errou na hora: três das sete chaves são
    lidas por compreensão, num `for k in (...)`, e o regex não as via. Um teste
    de contrato que depende do estilo com que o contrato foi escrito é um teste
    que dá falso negativo na primeira refatoração — e este daria falso
    *positivo* no sentido pior, dizendo «morta» sobre chave viva.

    Sentinela em vez de valor plausível porque o prompt tem prosa alemã fixa e
    um valor curto poderia casar por acaso com ela.
    """
    sentinela = "ZZQQXX-" + chave.upper() + "-SENTINELA"
    profile.definir(con, chave, sentinela)
    return sentinela in P._perfil_de(con)


def test_a_lista_de_chaves_lidas_bate_com_o_COMPORTAMENTO_do_prompt(con):
    """A fonte é `_perfil_de`; `CHAVES_LIDAS` e `v_profile` são cópias.

    Sem este teste a oitava chave apareceria num lugar só, e a tela passaria a
    dizer «ignorada» sobre um campo que o tutor lê — ou o contrário.
    """
    for chave in profile.CHAVES_LIDAS:
        assert _chega_ao_prompt(con, chave), (
            f"`{chave}` está em CHAVES_LIDAS e não chega ao prompt")


def test_as_DUAS_chaves_mortas_do_F6_10_chegam_ao_prompt(con):
    """Bloco 25 — a dívida do F6.10, paga. Este teste era o oposto dele.

    Ele afirmava que `lingua_materna` e `objetivo_nivel` **não** chegavam ao
    prompt, e essa era a asserção certa sobre o comportamento de então: as duas
    estavam gravadas, o prompt dizia a mesma coisa em prosa hardcoded três
    linhas acima de onde as leria, e editá-las não mudava uma palavra do que o
    tutor recebia. O conserto subia `formato_versao`, e por isso esperou.

    O bump veio pelo fim da sessão (bloco 25), e o diário do projeto marcava estes dois
    campos para «o próximo bump, seja ele qual for». Agora elas são lidas, e o
    que este teste guarda é o outro lado da mesma pergunta.
    """
    for chave in ("lingua_materna", "objetivo_nivel"):
        assert chave in profile.CHAVES_LIDAS
        assert _chega_ao_prompt(con, chave), (
            f"`{chave}` está marcada como lida e o prompt NÃO a lê: legenda "
            f"errada é pior que legenda ausente")

    # E a prosa hardcoded sumiu junto: se ela ficasse, o valor editado
    # apareceria no prompt ao lado da frase fixa que o contradiz.
    montado = P._perfil_de(con)
    assert "Muttersprache Portugiesisch (Brasilien). Niveau B2, Ziel C1." \
        not in montado


def test_o_estado_IGNORADA_continua_existindo_mesmo_vazio(con):
    """A tupla esvaziou; o estado fica. É a forma do F6.1.

    Sem `ignorada`, a próxima chave morta cairia em `desconhecida`, que é o
    balde do erro de digitação — e as duas coisas são diferentes: uma é decisão
    de quem escreveu o prompt, a outra é dedo trocado. Um estado hoje vazio não
    é um estado que sobra.
    """
    assert profile.CHAVES_IGNORADAS == ()
    estados = {r["uso_no_prompt"] for r in con.execute(
        "SELECT uso_no_prompt FROM v_profile")}
    assert "ignorada" not in estados, "hoje nenhuma chave é ignorada"
    # O CASE da view ainda sabe produzir os três; o que mudou foi a contagem.
    sql = con.execute(
        "SELECT sql FROM sqlite_master WHERE name='v_profile'").fetchone()[0]
    assert "ignorada" in sql


def test_a_view_separa_a_chave_lida_do_erro_de_digitacao(con):
    """Bloco 25: `lingua_materna` mudou de lado — era `ignorada`, é `lida`.

    A distinção que a 0044 existe para fazer continua: uma chave que o prompt
    lê e um erro de digitação não podem sair iguais.
    """
    for k in ("formacao", "lingua_materna", "objetivo_nivel", "formacaoo"):
        profile.definir(con, k, "x")
    uso = {r["key"]: r["uso_no_prompt"]
           for r in con.execute("SELECT key, uso_no_prompt FROM v_profile")}
    assert uso["formacao"] == "lida"
    assert uso["lingua_materna"] == "lida"
    assert uso["objetivo_nivel"] == "lida"
    assert uso["formacaoo"] == "desconhecida"


def test_definir_devolve_o_uso_para_o_chamador_poder_avisar(con):
    assert profile.definir(con, "registro", "x") == "lida"
    # Bloco 25: era `ignorada` e virou `lida` junto com `lingua_materna`.
    assert profile.definir(con, "objetivo_nivel", "x") == "lida"
    assert profile.definir(con, "xpto", "x") == "desconhecida"
    with pytest.raises(ValueError):
        profile.definir(con, "  ", "x")


# ------------------------------------------------- nada é validado, e diz isso
def test_nada_e_validado_e_a_legenda_diz_isso(con):
    """§3: se não há validação, não invente uma — declare.

    Qualquer chave, qualquer string, inclusive vazia. O teste existe para que
    alguém que resolva "melhorar" isso com um esquema de chaves tenha de
    apagar um teste que explica por que ele não existe.
    """
    profile.definir(con, "chave_inventada_agora", "")
    profile.definir(con, "outra", "x" * 5000)
    linhas = read.perfil(con, reveal=True)
    assert len(linhas) == 2
    assert any(l["n_caracteres"] == 5000 for l in linhas)
    assert "Nenhum campo do perfil tem validacao" in linhas[0]["legenda"]


def test_o_perfil_nasce_CEGO(con):
    profile.definir(con, "objetivo_carreira", "Bewerbungsgespräch")
    assert read.perfil(con)[0]["value"] == read.OCULTO
    assert read.perfil(con, reveal=True)[0]["value"] == "Bewerbungsgespräch"


def test_a_ordem_poe_o_campo_morto_na_frente(con):
    """O campo que ninguém lê é o que ninguém olha. Ele vai primeiro.

    Bloco 25: `lingua_materna` saiu de `ignorada` e a ordem não mudou de
    regra — o que mudou foi em que balde ela cai.
    """
    for k in ("registro", "lingua_materna", "typo_qualquer"):
        profile.definir(con, k, "x")
    ordem = [l["uso_no_prompt"] for l in read.perfil(con)]
    assert ordem == ["desconhecida", "lida", "lida"]


# ---------------------------------------------------- a GUI edita de verdade
@pytest.fixture()
def gui(tmp_path):
    caminho = tmp_path / "t.db"
    c = db.connect(caminho)
    db.migrate(c, MIGR)
    c.close()
    srv = servidor.montar_servidor(caminho, porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://{servidor.HOST}:{srv.server_address[1]}", caminho
    finally:
        srv.shutdown()
        srv.server_close()


def _post(base: str, dados: dict) -> tuple[int, str]:
    req = urllib.request.Request(
        base + "/perfil", data=urllib.parse.urlencode(dados).encode(),
        method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status, r.geturl()


def test_a_gui_grava_pela_MESMA_funcao_e_o_dado_chega_no_banco(gui):
    base, caminho = gui
    codigo, url_final = _post(base, {"chave": "registro", "valor": "formell"})
    assert codigo == 200          # depois do 303 seguido pelo urllib
    assert "gravou=registro%3Alida" in url_final or "registro:lida" in url_final

    c = db.connect(caminho)
    assert c.execute("SELECT value FROM profile WHERE key='registro'"
                     ).fetchone()[0] == "formell"
    c.close()


def test_gravar_campo_morto_avisa_NA_HORA(gui):
    """Gravar em silêncio uma chave que o prompt não lê é o erro que só
    apareceria na sessão seguinte, quando ninguém liga uma coisa à outra."""
    base, _ = gui
    _post(base, {"chave": "lingua_materna", "valor": "x"})
    with urllib.request.urlopen(
            base + "/perfil?gravou=lingua_materna:ignorada", timeout=20) as r:
        corpo = r.read().decode("utf-8")
    assert "doesn't use this field" in corpo


def test_a_rota_de_perfil_traz_a_legenda_e_as_tres_contagens(gui):
    base, _ = gui
    _post(base, {"chave": "formacao", "valor": "x"})
    _post(base, {"chave": "typo", "valor": "x"})
    with urllib.request.urlopen(base + "/api/perfil", timeout=20) as r:
        d = json.loads(r.read().decode("utf-8"))
    assert d["n_lidas"] == 1 and d["n_desconhecidas"] == 1
    assert d["legenda"] and "validacao" in d["legenda"]
    # 2026-10-25: a GUI nasce revelada; `?reveal=0` esconde.
    assert d["campos"][0]["value"] != read.OCULTO
    with urllib.request.urlopen(base + "/api/perfil?reveal=0", timeout=20) as r:
        cego = json.loads(r.read().decode("utf-8"))
    assert cego["campos"][0]["value"] == read.OCULTO


def test_POST_em_outra_rota_nao_escreve_nada(gui):
    """A GUI escreve perfil, e só. Um POST em `/` não pode virar caminho."""
    base, caminho = gui
    req = urllib.request.Request(base + "/", data=b"chave=x&valor=y",
                                 method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=20)
    assert e.value.code == 404
    c = db.connect(caminho)
    assert c.execute("SELECT count(*) FROM profile").fetchone()[0] == 0
    c.close()


# ------------------------------------------------ o CLI continua funcionando
def test_o_tutor_profile_continua_funcionando_e_perdeu_o_SQL_proprio():
    """§E: perguntar antes de quebrar código entregue.

    O comando continua; o que ele perdeu foi o `INSERT` escrito nele. Duas
    escritas do mesmo dado em lugares diferentes é como se ganha um segundo
    comportamento sem perceber.
    """
    import inspect

    from tutor.cli.main import profile_cmd

    fonte = inspect.getsource(profile_cmd)
    assert "perfil.definir(" in fonte
    assert "ON CONFLICT" not in fonte


# ============================================ nenhuma página mostra uma chave
@pytest.mark.skipif(not BANCO_REAL.exists(), reason="exige o banco real")
def test_nenhuma_pagina_imprime_o_valor_de_uma_chave():
    """`SecretStr` existe para que um `repr` acidental mostre asteriscos.
    (A tela /comecar, que listava as chaves, saiu em 2026-10-25.)"""
    from tutor.config import get_settings
    from tutor.ui import app

    s = get_settings()
    con = db.connect(BANCO_REAL)
    con.execute("PRAGMA query_only = ON")
    try:
        paginas = [servidor._pagina_html(c, con, r, {})
                   for c, _ in app.PAGINAS for r in (False, True)]
    finally:
        con.close()
    for chave in (s.gemini_api_key, s.groq_api_key):
        valor = chave.get_secret_value() if chave else ""
        if not valor:
            continue
        for html in paginas:
            assert valor[:12] not in html


# ------------------------------------------------- os campos, com nome de gente
@precisa_do_banco
def test_cada_campo_lido_tem_formulario_e_nome_em_ingles(gui_com_banco_real):
    from tutor.state import profile
    from tutor.ui import app

    html = gui_com_banco_real
    for chave in profile.CHAVES_LIDAS:
        assert f'name="chave" value="{chave}"' in html, chave
        assert f"<h3>{app.ROTULO_DO_CAMPO[chave]}</h3>" in html, chave


@precisa_do_banco
def test_os_dois_campos_que_eram_MORTOS_saem_como_lidos(gui_com_banco_real):
    """§2.2 do enunciado, fechado no bloco 25: língua materna e nível-alvo
    entram no prompt. Dizer «não é usado» faria o Bruno achar que editar não
    tem efeito, e teria."""
    html = gui_com_banco_real
    for chave in ("lingua_materna", "objetivo_nivel"):
        form = html.split(f'value="{chave}"')[0].rsplit("<form", 1)[1]
        assert "Not used by the tutor" not in form, chave


@pytest.fixture()
def gui_com_banco_real():
    if not BANCO_REAL.exists():
        pytest.skip("sem banco real")
    con = db.connect(BANCO_REAL)
    con.execute("PRAGMA query_only = ON")
    try:
        return servidor._pagina_html("/perfil", con, False, {})
    finally:
        con.close()
