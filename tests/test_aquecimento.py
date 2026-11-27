"""Fase 5, bloco 6 — o aquecimento é bloco, e por isso conta.

O teste que este arquivo NÃO toca é o mais importante dele:
`test_einstieg_nao_contem_lema_algum`, em `tests/test_echo.py`. O bloco 6
acrescenta duração e anúncio à abertura, e nada de vocabulário — se ele
tivesse acrescentado, aquele teste quebraria, e a §D o proíbe de ser contornado.
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.planner import prompt as P
from tutor.session import fronteira as F
from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def _sessao_v3(c, sid=10):
    c.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status,
                                 formato, formato_versao)
           VALUES (?, '2026-08-08T10:00:00', 900, '{}', 'completed',
                   'dois_blocos', 3)""", (sid,))
    for kind, ini, fim, cat in (("aquecimento", 0, 240000, None),
                                ("grammatik", 240001, 840001, "kollokation"),
                                ("gespraech", 840002, None, None)):
        c.execute(
            """INSERT INTO session_blocks (session_id, kind, t_start_ms,
                   t_end_ms, category, created_at) VALUES (?,?,?,?,?,'x')""",
            (sid, kind, ini, fim, cat))
    c.commit()


def _turno(c, sid, idx, quem, texto, ms):
    c.execute(
        """INSERT INTO session_turns (session_id, idx, speaker, text_live,
               started_ms, ended_ms, created_at) VALUES (?,?,?,?,?,?,'x')""",
        (sid, idx, quem, texto, ms, ms + 1000))
    c.commit()


# ======================================================= o bloco existe mesmo
def test_o_kind_aquecimento_e_aceito_e_o_gruss_continua_sem_uso(con):
    """`gruss` estava no CHECK desde a 0022 e nunca foi escrito. Ele continua
    válido e continua sem uso: o nome mente sobre o bloco, porque a primeira
    coisa que o `_einstieg_de` proíbe é cumprimentar."""
    _sessao_v3(con)
    kinds = [r[0] for r in con.execute(
        "SELECT kind FROM session_blocks WHERE session_id=10")]
    assert set(kinds) == {"aquecimento", "grammatik", "gespraech"}


def test_kind_invalido_continua_sendo_recusado(con):
    _sessao_v3(con)
    with pytest.raises(Exception):
        con.execute(
            "INSERT INTO session_blocks (session_id, kind, t_start_ms, "
            "created_at) VALUES (10, 'warmup', 0, 'x')")


def test_a_reconstrucao_preservou_gatilho_indice_e_colunas_da_fase_5(con):
    """A tabela foi refeita para trocar um CHECK. O que se perde numa
    reconstrução mal feita são justamente estas três coisas."""
    cols = {d[1] for d in con.execute("PRAGMA table_info(session_blocks)")}
    assert {"fronteira", "marca_turn_idx", "tarefas_alvo"} <= cols
    objs = {r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE tbl_name='session_blocks' "
        "AND type IN ('trigger','index')")}
    assert "trg_bloco_exige_formato" in objs
    assert "idx_sblocks_sess" in objs


def test_sessao_livre_continua_sem_poder_ter_bloco(con):
    """O gatilho da 0022 é o que faz o controle do experimento existir. Ele
    sobreviveu à reconstrução — e é isto que prova."""
    con.execute(
        """INSERT INTO sessions (id, started_at, agenda, status, formato)
           VALUES (11, '2026-08-08T11:00:00', '{}', 'completed', 'livre')""")
    con.commit()
    with pytest.raises(Exception, match="livre"):
        con.execute("INSERT INTO session_blocks (session_id, kind, t_start_ms,"
                    " created_at) VALUES (11, 'aquecimento', 0, 'x')")


def test_o_ultimo_bloco_de_uma_sessao_dois_blocos_nao_pode_ser_apagado(con):
    _sessao_v3(con)
    con.execute("DELETE FROM session_blocks WHERE kind IN "
                "('grammatik','gespraech')")
    con.commit()
    with pytest.raises(Exception, match="ultimo bloco"):
        con.execute("DELETE FROM session_blocks WHERE session_id=10")


# ============================================================== as duas marcas
def test_as_duas_fronteiras_sao_movidas_de_forma_independente(con):
    _sessao_v3(con)
    _turno(con, 10, 0, "tutor", "Woran hast du heute gearbeitet?", 1000)
    _turno(con, 10, 1, "user", "An einem Bericht.", 6000)
    _turno(con, 10, 2, "tutor",
           f"Interessant. {F.MARCA_AQUECIMENTO_DE} Aufgabe 1: Frage", 60000)
    _turno(con, 10, 3, "user", "stellen", 70000)
    _turno(con, 10, 4, "tutor",
           f"Korrekt. {F.MARCA_DE} Und was machst du am Wochenende?", 90000)

    marca = F.aplicar(con, 10)
    assert marca is not None and marca.turn_idx == 4

    b = {r["kind"]: r for r in con.execute(
        "SELECT * FROM session_blocks WHERE session_id=10")}
    assert b["aquecimento"]["fronteira"] == "marca"
    assert b["aquecimento"]["t_end_ms"] == 61000
    assert b["grammatik"]["t_start_ms"] == 61001
    assert b["grammatik"]["t_end_ms"] == 91000
    assert b["gespraech"]["t_start_ms"] == 91001


def test_achar_so_a_marca_do_aquecimento_move_so_uma_fronteira(con):
    """Medir metade é o resultado honesto quando metade foi dita. A gramática
    continua `alvo`, e a quota dela continua NULL — nunca costurada."""
    _sessao_v3(con)
    _turno(con, 10, 0, "tutor", f"{F.MARCA_AQUECIMENTO_DE} Aufgabe 1: Frage",
           60000)
    assert F.aplicar(con, 10) is None
    b = {r["kind"]: r for r in con.execute(
        "SELECT * FROM session_blocks WHERE session_id=10")}
    # O aquecimento tem os dois lados medidos: começa com a sessão e acaba na
    # marca. A gramática tem só o esquerdo, e por isso continua `alvo` — dizer
    # `marca` ali daria à quota do drill uma janela medida de um lado e chutada
    # do outro, que é a sessão 9 pela metade.
    assert b["aquecimento"]["fronteira"] == "marca"
    assert b["grammatik"]["fronteira"] == "alvo"
    assert b["gespraech"]["fronteira"] == "alvo"
    q = {r["kind"]: r for r in con.execute(
        "SELECT * FROM v_quota_fala WHERE session_id=10")}
    assert q["grammatik"]["pct"] is None
    assert q["grammatik"]["motivo_sem_pct"] == "fronteira_nao_medida"


def test_a_sessao_de_dois_blocos_antiga_continua_funcionando(con):
    """Nada nesta migration reescreve a sessão 9: ela tem dois blocos, e o par
    dela continua sendo movido."""
    con.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status,
               formato, formato_versao) VALUES (9, 'x', 686, '{}', 'evaluated',
               'dois_blocos', 1)""")
    for kind, ini, fim, cat in (("grammatik", 0, 600000, "kollokation"),
                                ("gespraech", 600001, None, None)):
        con.execute(
            """INSERT INTO session_blocks (session_id, kind, t_start_ms,
                   t_end_ms, category, created_at) VALUES (9,?,?,?,?,'x')""",
            (kind, ini, fim, cat))
    con.commit()
    _turno(con, 9, 0, "tutor", f"Gut. {F.MARCA_DE} Weiter geht's.", 66000)
    marca = F.aplicar(con, 9)
    assert marca is not None
    b = {r["kind"]: r["fronteira"] for r in con.execute(
        "SELECT kind, fronteira FROM session_blocks WHERE session_id=9")}
    assert b == {"grammatik": "marca", "gespraech": "marca"}


# ================================================== a quota conta o aquecimento
def test_a_fala_do_aquecimento_sai_do_denominador_do_drill(con):
    """O número que motivou o bloco: na sessão 9 a conversa de aquecimento caía
    dentro do bloco de gramática, e é nela que o Bruno mais fala."""
    _sessao_v3(con)
    _turno(con, 10, 0, "tutor", "Woran hast du gearbeitet?", 1000)
    _turno(con, 10, 1, "user",
           "Ich habe den ganzen Tag an einem langen Bericht gearbeitet und "
           "das war ziemlich anstrengend", 6000)
    _turno(con, 10, 2, "tutor", "Aufgabe 1: Frage", 300000)
    _turno(con, 10, 3, "user", "stellen", 310000)

    linhas = {r["kind"]: r for r in con.execute(
        "SELECT * FROM v_quota_fala WHERE session_id=10")}
    assert linhas["aquecimento"]["palavras_bruno"] == 15
    assert linhas["grammatik"]["palavras_bruno"] == 1
    # E o aquecimento é bloco de verdade: tem linha, com denominador próprio.
    assert linhas["aquecimento"]["total"] == 19


# ========================================================= o prompt e o F2.13
def test_o_prompt_do_aquecimento_traz_a_marca_literal():
    texto = P._aquecimento_de("kollokation")
    assert F.MARCA_AQUECIMENTO_DE in texto
    assert "eigener Block" in texto


def test_sem_bloco_de_gramatica_nao_ha_secao_de_aquecimento():
    """Marca sem par não move nada, e uma seção que promete um bloco que não
    existe é pior que a ausência dela."""
    assert P._aquecimento_de(None) == ""


# ================================================ F6.6: fallback, não teto
def test_a_janela_do_aquecimento_se_chama_FALLBACK_e_o_nome_velho_sumiu():
    """O nome era `AQUECIMENTO_MS`, e sugeria uma janela que a sessão respeita.
    Ele não vai ao prompt, a tutora nunca o vê e a marca o sobrescreve. Nome
    que promete o que a coisa não faz é a legenda errada em forma de símbolo."""
    from tutor.session import runner as R
    assert R.AQUECIMENTO_FALLBACK_MS == 4 * 60 * 1000
    assert not hasattr(R, "AQUECIMENTO_MS"), (
        "o nome antigo voltou — e com ele a promessa de teto que não existe")


def test_o_fallback_do_aquecimento_NAO_entra_no_prompt():
    """Se ele entrasse, deixaria de ser fallback e viraria teto — o que é
    mudança de FORMATO, e a decisão 5 recusou fazê-la agora. O argumento não é
    só de processo: o aquecimento é o bloco com a MELHOR quota já medida
    (36,2 % na sessão 11 contra 27,2 % do drill), e pôr teto nele limitaria
    justamente a parte que está funcionando."""
    from tutor.session import runner as R
    texto = P._aquecimento_de("kollokation")
    minutos = R.AQUECIMENTO_FALLBACK_MS // 60_000
    for forma in (str(R.AQUECIMENTO_FALLBACK_MS), f"{minutos} Minuten",
                  f"{minutos} min"):
        assert forma not in texto, f"o fallback vazou para o prompt: {forma}"


def test_o_fallback_continua_NAO_CALIBRADO_com_os_tres_pontos_declarados():
    """Três medições, e a terceira DISCORDA das duas primeiras: 408,9 s na
    sessão 10, 526,1 s na 11 e 217,5 s na 12, contra os 240 s declarados.
    Enquanto os dois primeiros apontavam para o mesmo lado dava para dizer «o
    número está baixo»; com o terceiro nem isso. O que impede a frase de
    envelhecer sozinha é ela viver ao lado da constante — e este teste exige
    que os TRÊS pontos estejam lá, não só os dois que confirmavam a leitura
    antiga."""
    import pathlib
    raiz = pathlib.Path(__file__).resolve().parent.parent
    fonte = (raiz / "tutor" / "session" / "runner.py").read_text(encoding="utf-8")
    assert "NAO_CALIBRADO" in fonte
    assert "408 904" in fonte and "526 100" in fonte and "217 462" in fonte
    assert "calibram menos que duas quando discordam" in fonte


def test_o_aquecimento_NAO_acrescenta_vocabulario_nenhum():
    """O F2.13.a esvaziou a abertura de lemas depois de a tutora dizer
    `Tätigkeit` no turno 0 da sessão 6. O bloco 6 acrescenta duração e anúncio;
    se acrescentasse palavra, seria o F2.13.a de novo."""
    texto = P._aquecimento_de("kollokation")
    assert "Zielwort" not in texto
    for proibido in ("Wort:", "Wörter:", "Lemma"):
        assert proibido not in texto
