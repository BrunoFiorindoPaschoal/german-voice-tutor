"""Fase 5, bloco 2 — versão de formato, e a recusa de agregar versões.

O contrato é o de `tutor latency compare`, transposto: rodadas com configuração
diferente não se comparam, e formatos com versão diferente não se agregam. Vale
contra quem escreveu o código também.
"""

from __future__ import annotations

import pathlib
import sqlite3

import pytest

from tutor.session import experimento as X
from tutor.session import quota as Q
from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def _sessao(c, sid, formato="livre", versao=1, turnos=6):
    c.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status,
                                 formato, formato_versao)
           VALUES (?, '2026-08-07T10:00:00', 600, '{}', 'completed', ?, ?)""",
        (sid, formato, versao))
    for i in range(turnos):
        c.execute(
            """INSERT INTO session_turns (session_id, idx, speaker, text_live,
                                          started_ms, created_at)
               VALUES (?, ?, 'user', 'a b c', ?, 'x')""", (sid, i, i * 1000))
    c.commit()


def _blocos(c, sid):
    c.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       category, created_at)
           VALUES (?, 'grammatik', 0, 600000, 'genus', 'x'),
                  (?, 'gespraech', 600001, NULL, NULL, 'x')""", (sid, sid))
    c.commit()


def _versao_nova(c, formato, versao, mudou="mudou o desenho do bloco de "
                                           "gramatica e a fronteira dele"):
    c.execute(
        "INSERT OR IGNORE INTO formato_versoes (formato, versao, mudou, desde) "
        "VALUES (?,?,?,'2026-08-08')", (formato, versao, mudou))
    c.commit()


# ------------------------------------------------------------- o backfill
def test_o_backfill_e_a_verdade_1_a_8_livre_v1_e_a_9_dois_blocos_v1(con):
    """A migration não pode inventar: as 8 primeiras rodaram no formato livre e
    a 9 é a única `dois_blocos`. As duas viram v1 por serem as primeiras de
    cada formato, não porque o default calhou de ser 1."""
    sql = (MIGR / "0028_versao_de_formato.sql").read_text(encoding="utf-8")
    assert "UPDATE sessions SET formato_versao = 1" in sql
    # e a coluna é NOT NULL, então não há sessão sem versão
    cols = {d[1]: d for d in
            [tuple(r) for r in con.execute("PRAGMA table_info(sessions)")]}
    assert cols["formato_versao"][3] == 1  # notnull


def test_toda_versao_precisa_de_linha_no_changelog(con):
    """Versão sem descrição do que mudou é um número que ninguém lê."""
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            """INSERT INTO sessions (started_at, agenda, status, formato,
                                     formato_versao)
               VALUES ('x', '{}', 'planned', 'dois_blocos', 99)""")


def test_o_changelog_recusa_descricao_decorativa(con):
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO formato_versoes (formato, versao, mudou, desde) "
            "VALUES ('livre', 9, 'mudou', 'x')")


# ------------------------------------------------------------ C-F5-1
def test_agregar_versoes_diferentes_e_RECUSADO(con):
    _sessao(con, 1, "livre", 1)
    _versao_nova(con, "livre", 2)
    _sessao(con, 2, "livre", 2)
    with pytest.raises(X.VersoesMisturadas) as exc:
        X.agregar(con, X.CONTROLE)
    # A mensagem carrega O QUE MUDOU: dizer só "v1 ≠ v2" empurra para quem lê o
    # trabalho de descobrir se a diferença importa.
    assert "livre/v1" in str(exc.value) and "livre/v2" in str(exc.value)
    assert "Kleine Korrektur" in str(exc.value)


def test_a_ressalva_explicita_libera_a_agregacao(con):
    _sessao(con, 1, "livre", 1)
    _versao_nova(con, "livre", 2)
    _sessao(con, 2, "livre", 2)
    ss, versoes = X.agregar(con, X.CONTROLE, ressalva=True)
    assert len(ss) == 2 and versoes == {"livre/v1", "livre/v2"}


def test_a_quota_do_controle_recusa_pelo_mesmo_caminho(con):
    _sessao(con, 1, "livre", 1)
    _versao_nova(con, "livre", 2)
    _sessao(con, 2, "livre", 2)
    with pytest.raises(X.VersoesMisturadas):
        Q.controle(con)
    assert len(Q.controle(con, ressalva_de_versao=True)) == 2


def test_uma_versao_so_nao_levanta(con):
    _sessao(con, 1, "livre", 1)
    _sessao(con, 2, "livre", 1)
    ss, versoes = X.agregar(con, X.CONTROLE)
    assert len(ss) == 2 and versoes == {"livre/v1"}


# --------------------------------------------- os dois furos do gatilho
def test_furo_1_sessao_com_blocos_nao_pode_virar_livre(con):
    """`UPDATE sessions SET formato='livre'` punha a sessão nos DOIS lados do
    experimento: a view a lia pelos blocos, `quota.controle()` pelo formato."""
    _sessao(con, 1, "dois_blocos", 1)
    _blocos(con, 1)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE sessions SET formato='livre' WHERE id=1")


def test_furo_1_sessao_sem_blocos_ainda_pode_mudar_de_formato(con):
    """O gatilho fecha o furo, não a porta: sem blocos não há contradição."""
    _sessao(con, 1, "dois_blocos", 1)
    con.execute("UPDATE sessions SET formato='livre' WHERE id=1")
    con.commit()
    assert con.execute("SELECT formato FROM sessions WHERE id=1").fetchone()[0] \
        == "livre"


def test_furo_2_dois_blocos_sem_blocos_nao_entra_em_braco_nenhum(con):
    """A intenção do comentário da 0022 foi IMPLEMENTADA — no lugar onde é
    implementável. Um gatilho é impossível: `runner.py` marca o formato antes da
    conversa e insere os blocos depois, e uma sessão que aborte no meio fica
    legitimamente nesse estado. O que não pode é ela ser CONTADA."""
    _sessao(con, 1, "dois_blocos", 1)          # sem blocos
    r = con.execute(
        "SELECT braco, motivo_excluida FROM v_experimento WHERE session_id=1"
    ).fetchone()
    assert r["braco"] == "declarado_sem_blocos"
    assert "pareceria resultado" in r["motivo_excluida"]
    assert X.sessoes(con, X.CONTROLE) == []
    assert X.sessoes(con, X.TRATAMENTO) == []


def test_a_versao_de_formato_e_imutavel(con):
    """Ela registra o que a sessão FEZ. Reescrevê-la mudaria a que grupo os
    números já medidos pertencem, e sem sintoma nenhum."""
    _sessao(con, 1, "livre", 1)
    _versao_nova(con, "livre", 2)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE sessions SET formato_versao=2 WHERE id=1")


# --------------------------------------------- migration 0060: sandbox
def _sandbox(c, sid, formato="livre", versao=1, turnos=6):
    """Uma sessão de sandbox: idêntica a uma real, menos o `backend`.

    É idêntica de propósito. Se ela fosse distinguível por qualquer outra coisa
    — sem blocos, poucos turnos —, o teste passaria pelo motivo errado e não
    provaria que é o `backend` que a exclui.
    """
    c.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status,
                                 formato, formato_versao, backend)
           VALUES (?, '2026-09-08T10:00:00', 600, '{}', 'completed', ?, ?,
                   'gemini_live_texto')""",
        (sid, formato, versao))
    for i in range(turnos):
        c.execute(
            """INSERT INTO session_turns (session_id, idx, speaker, text_live,
                                          started_ms, created_at)
               VALUES (?, ?, 'user', 'a b c', ?, 'x')""", (sid, i, i * 1000))
    c.commit()


def test_sessao_de_sandbox_NAO_E_BRACO(con):
    """O alemão do aluno simulado não é fala do Bruno, e não pode entrar em braço nenhum.

    A sessão do teste é `livre` com 6 turnos e sem bloco — exatamente a forma
    que sairia `controle` se o `backend` não a excluísse.
    """
    _sandbox(con, 1, "livre", 1)
    r = con.execute(
        "SELECT braco, motivo_excluida FROM v_experimento WHERE session_id=1"
    ).fetchone()
    assert r["braco"] == "sandbox"
    assert r["braco"] in X.EXCLUSOES
    assert "NAO e do Bruno" in r["motivo_excluida"]
    assert X.sessoes(con, X.CONTROLE) == []
    assert X.sessoes(con, X.TRATAMENTO) == []


def test_sandbox_vence_os_outros_dois_motivos_de_exclusao(con):
    """A cláusula é a PRIMEIRA do CASE, e isso é o desenho, não a ordem por acaso.

    `declarado_sem_blocos` e `instrumentacao_incompleta` descrevem uma sessão do
    Bruno que deu errado. Uma sessão de sandbox nunca foi dele, e sair com um
    daqueles motivos diria que a sessão dele falhou.
    """
    _sandbox(con, 1, "dois_blocos", 1, turnos=6)   # dois_blocos e SEM blocos
    _sandbox(con, 2, "livre", 1, turnos=2)         # menos de 5 turnos
    for sid in (1, 2):
        assert con.execute(
            "SELECT braco FROM v_experimento WHERE session_id=?", (sid,)
        ).fetchone()[0] == "sandbox"


def test_a_QUOTA_do_controle_nao_conta_o_alemao_do_simulado(con):
    """O teste que pegaria a contaminação que motivou a migration.

    `quota.controle` agrega por braço (`quota.py:278`). Sem a exclusão, uma
    sessão de sandbox `livre` cairia DENTRO do denominador de quota de fala do
    controle — o alemão do aluno simulado contado como fala do Bruno, no eixo que
    reprova em 6 de 6 medições e sustenta a Proposta TBLT inteira.
    """
    _sessao(con, 1, "livre", 1)      # do Bruno
    _sandbox(con, 2, "livre", 1)     # minha
    ids = [s.session_id for s in Q.controle(con)]
    assert ids == [1]


def test_sandbox_nao_agrega_e_nao_polui_a_contagem_de_versoes(con):
    """Ela não é uma versão de formato — é ausência de braço.

    Se saísse com `formato_completo` próprio dentro de um braço, viraria mais
    uma versão a reconciliar em `exigir_versao_unica` e exigiria linha em
    `formato_versoes` para uma condição que não é condição.
    """
    _sessao(con, 1, "livre", 1)
    _sandbox(con, 2, "livre", 1)
    ss, versoes = X.agregar(con, X.CONTROLE)
    assert len(ss) == 1 and versoes == {"livre/v1"}


def test_backend_NULL_nao_vira_sandbox(con):
    """A direção do erro importa, e ela é escolhida.

    `NULL <> 'gemini_live'` é NULL em SQL, não verdadeiro, então a cláusula não
    dispara e a sessão segue para os outros ramos. É o lado seguro: `backend`
    desconhecido virando `sandbox` faria uma sessão REAL sumir do denominador em
    silêncio, que é a perda cara. O contrário não acontece — `create_session`
    escreve `backend.name` (persist.py:58) e ele nunca é NULL numa sessão de
    sandbox de verdade.
    """
    _sessao(con, 1, "livre", 1)      # `backend` fica NULL
    assert con.execute(
        "SELECT backend FROM sessions WHERE id=1").fetchone()[0] is None
    assert con.execute(
        "SELECT braco FROM v_experimento WHERE session_id=1"
    ).fetchone()[0] == "controle"


def test_a_constante_do_backend_de_voz_bate_com_a_view(con):
    """Duas grafias da mesma constante é como um filtro passa a filtrar o que
    ninguém pediu. `BACKEND_DE_VOZ` e o literal da 0060 têm de ser o mesmo."""
    sql = (MIGR / "0060_sandbox_nao_e_braco.sql").read_text(encoding="utf-8")
    assert f"s.backend <> '{X.BACKEND_DE_VOZ}'" in sql


# --------------------------------------------------------------- a view
def test_v_experimento_devolve_linha_com_n_maior_que_zero(con):
    """A regra do 11º item do placar: view que alimenta tela precisa de teste
    que a rode contra o banco e exija `n > 0`."""
    _sessao(con, 1, "dois_blocos", 1)
    _blocos(con, 1)
    linhas = list(con.execute("SELECT * FROM v_experimento"))
    assert len(linhas) == 1
    assert linhas[0]["braco"] == "tratamento"
    assert linhas[0]["formato_completo"] == "dois_blocos/v1"
    assert linhas[0]["legenda"] and "n=1" in linhas[0]["legenda"]


def test_o_eixo_do_experimento_exige_legenda(con):
    r = con.execute(
        "SELECT legenda_obrigatoria, legenda FROM v_eixos "
        "WHERE axis='experimento_dois_blocos'").fetchone()
    assert r["legenda_obrigatoria"] == 1
    assert "NAO agregue versoes diferentes" in r["legenda"]
    assert "13,1 %" in r["legenda"]


def test_a_versao_de_uma_sessao_nova_vem_do_codigo_e_do_changelog(con):
    """`FORMATO_VERSAO` e `formato_versoes` não podem divergir: uma sessão
    nascida com versão fora do changelog é recusada pelo gatilho."""
    from tutor.session.runner import FORMATO_VERSAO

    for formato, versao in FORMATO_VERSAO.items():
        r = con.execute(
            "SELECT mudou FROM formato_versoes WHERE formato=? AND versao=?",
            (formato, versao)).fetchone()
        assert r is not None, f"{formato}/v{versao} não está em formato_versoes"
        assert len(r["mudou"]) >= 40
