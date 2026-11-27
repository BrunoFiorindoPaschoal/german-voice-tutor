"""Fase 7, bloco 6 — a missão (TBLT) no lugar do drill de gramática.

Molde: `tests/test_aquecimento.py` (schema/fronteira) e
`tests/test_pos_sessao.py` (extração zero-API).
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.planner import missao as M
from tutor.planner import prompt as P
from tutor.session import fronteira as F
from tutor.session import pos as POS
from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def _sessao(c, sid=1, formato="dois_blocos", versao=4):
    c.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status,
                                 formato, formato_versao)
           VALUES (?, '2026-08-16T10:00:00', 900, '{}', 'completed', ?, ?)""",
        (sid, formato, versao))
    c.commit()


def _turno(c, sid, idx, quem, texto, ms):
    c.execute(
        """INSERT INTO session_turns (session_id, idx, speaker, text_live,
               started_ms, ended_ms, created_at) VALUES (?,?,?,?,?,?,'x')""",
        (sid, idx, quem, texto, ms, ms + 1000))
    c.commit()


# ============================================================== schema/trigger
def test_mission_scenarios_nasce_com_os_seis_do_seed(con):
    n = con.execute("SELECT count(*) FROM mission_scenarios").fetchone()[0]
    assert n == 6


def test_kind_mission_e_aceito_e_exige_scenario_id(con):
    _sessao(con)
    with pytest.raises(Exception, match="mission_scenario_id"):
        con.execute(
            "INSERT INTO session_blocks (session_id, kind, t_start_ms, "
            "created_at) VALUES (1, 'mission', 0, 'x')")
    con.execute(
        "INSERT INTO session_blocks (session_id, kind, t_start_ms, "
        "mission_scenario_id, created_at) VALUES (1, 'mission', 0, 1, 'x')")
    con.commit()


def test_grammatik_e_mission_sao_mutuamente_exclusivos(con):
    _sessao(con)
    con.execute(
        "INSERT INTO session_blocks (session_id, kind, t_start_ms, "
        "category, created_at) VALUES (1, 'grammatik', 0, 'genus', 'x')")
    con.commit()
    with pytest.raises(Exception, match="OUTRO tipo"):
        con.execute(
            "INSERT INTO session_blocks (session_id, kind, t_start_ms, "
            "mission_scenario_id, created_at) "
            "VALUES (1, 'mission', 1000, 1, 'x')")


# =================================================================== a escolha
def test_escolher_devolve_o_primeiro_cumprivel_por_padrao(con):
    cenario, avisos = M.escolher(con)
    assert cenario is not None
    assert avisos == []


def test_escolher_recusa_cenario_sem_classe_suficiente(con):
    """`wohnungssuche` (id 1) exige 3 nomen. Sem nenhum na agenda, ele é
    pulado e o próximo cumprível (sem exigência) é escolhido."""
    cenario, avisos = M.escolher(con, classes_da_agenda={"nomen": 0})
    assert cenario is not None
    assert cenario.nome != "wohnungssuche"
    assert any("`wohnungssuche` RECUSADO" in a for a in avisos)


def test_a_recusa_e_parseavel_pela_mesma_maquina_da_S1(con):
    """Bloco 1.3 reaproveitado: `gramatica.recusas_de_avisos` já sabe casar
    este formato de aviso, sem mudança nenhuma."""
    from tutor.planner import gramatica as G

    _, avisos = M.escolher(con, classes_da_agenda={"nomen": 0})
    estruturadas = G.recusas_de_avisos(avisos)
    assert any(r["categoria"] == "wohnungssuche" for r in estruturadas)


def test_escolher_favorece_o_cenario_menos_usado(con):
    """Sem uso nenhum, a ordem é por `id`. Depois de um bloco `mission` do
    cenário 1, ele deixa de ser o primeiro."""
    cenario1, _ = M.escolher(con)
    assert cenario1.id == 1

    _sessao(con)
    con.execute(
        "INSERT INTO session_blocks (session_id, kind, t_start_ms, "
        "mission_scenario_id, created_at) "
        "VALUES (1, 'mission', 0, ?, '2026-08-16T10:00:00')", (cenario1.id,))
    con.commit()

    cenario2, _ = M.escolher(con)
    assert cenario2.id != cenario1.id


# ==================================================================== o prompt
def test_mission_de_traz_papel_problema_e_marcos():
    cenario, _ = None, None
    c = M.Cenario(id=1, nome="wohnungssuche", papel_de="Du bist Mieter.",
                  problema_de="Es gibt Mängel.",
                  milestones_de=["a", "b", "c"],
                  foco_categoria="adjektivdeklination",
                  exigencia_classe="nomen", exigencia_quantidade=3)
    texto = P._mission_de(c)
    assert "Du bist Mieter." in texto
    assert "Es gibt Mängel." in texto
    assert F.MARCA_MISSAO_DE in texto
    assert "Meilenstein" in texto


def test_mission_de_de_none_e_vazio():
    assert P._mission_de(None) == ""


def test_build_system_prompt_recusa_topico_e_cenario_juntos(con):
    c = M.Cenario(id=1, nome="x", papel_de="a", problema_de="b",
                  milestones_de=["c"], foco_categoria="genus",
                  exigencia_classe=None, exigencia_quantidade=0)
    with pytest.raises(AssertionError, match="mutuamente exclusivos"):
        P.build_system_prompt(con, topico_gramatica="genus",
                              cenario_missao=c)


# ============================================================= fronteira
def test_a_marca_de_missao_e_diferente_da_marca_de_gramatica():
    assert F.MARCA_MISSAO_DE != F.MARCA_DE
    assert F.MARCA_AQUECIMENTO_MISSAO_DE != F.MARCA_AQUECIMENTO_DE


def test_aplicar_move_a_fronteira_de_uma_sessao_de_missao(con):
    _sessao(con)
    con.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       created_at)
           VALUES (1, 'aquecimento', 0, 240000, 'x')""")
    con.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       mission_scenario_id, created_at)
           VALUES (1, 'mission', 240001, 840001, 1, 'x')""")
    con.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       created_at)
           VALUES (1, 'gespraech', 840002, NULL, 'x')""")
    con.commit()

    _turno(con, 1, 0, "tutor", "Wie war deine Wohnungsbesichtigung?", 1000)
    _turno(con, 1, 1, "user", "Anstrengend.", 6000)
    _turno(con, 1, 2, "tutor",
           f"Verstehe. {F.MARCA_AQUECIMENTO_MISSAO_DE} Also, ich bin die "
           f"Vermieterin.", 60000)
    _turno(con, 1, 3, "user", "Es gibt drei Probleme.", 70000)
    _turno(con, 1, 4, "tutor",
           f"Meilenstein 1: Mängel benannt. {F.MARCA_MISSAO_DE} Weiter im "
           f"Gespräch.", 90000)

    marca = F.aplicar(con, 1)
    assert marca is not None and marca.turn_idx == 4

    b = {r["kind"]: r for r in con.execute(
        "SELECT * FROM session_blocks WHERE session_id=1")}
    assert b["aquecimento"]["fronteira"] == "marca"
    assert b["mission"]["fronteira"] == "marca"
    assert b["gespraech"]["fronteira"] == "marca"


# ================================================================ extração
def test_extrair_marcos_acha_a_marca_literal():
    turnos = [
        {"idx": 0, "speaker": "tutor",
         "text_live": "Meilenstein 1: Mängel benannt."},
        {"idx": 1, "speaker": "user", "text_live": "OK"},
        {"idx": 2, "speaker": "tutor",
         "text_live": "Gut. Meilenstein 2: Frist vorgeschlagen."},
    ]
    marcos = POS.extrair_marcos(
        [dict(zip(("idx", "speaker", "text_live"), (t["idx"], t["speaker"],
                                                     t["text_live"])))
         for t in turnos])
    assert [m["idx"] for m in marcos] == [1, 2]
    assert marcos[0]["texto_de"] == "Mängel benannt"


def test_rodar_grava_session_missions_quando_ha_bloco_mission(con):
    _sessao(con)
    con.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       mission_scenario_id, created_at)
           VALUES (1, 'mission', 0, 600000, 1, 'x')""")
    con.commit()
    _turno(con, 1, 0, "tutor", "Meilenstein 1: Mängel benannt.", 1000)
    _turno(con, 1, 1, "user", "OK", 6000)

    res = POS.rodar(con, 1)
    assert res.n_marcos == 1
    linha = con.execute(
        "SELECT scenario_id, texto_de FROM session_missions "
        "WHERE session_id=1").fetchone()
    assert linha["scenario_id"] == 1
    assert linha["texto_de"] == "Mängel benannt"


def test_rodar_sem_bloco_mission_nao_toca_session_missions(con):
    _sessao(con, formato="livre", versao=1)
    _turno(con, 1, 0, "tutor", "Wie geht's?", 1000)
    _turno(con, 1, 1, "user", "Gut.", 6000)

    res = POS.rodar(con, 1)
    assert res.n_marcos == 0
    n = con.execute(
        "SELECT count(*) FROM session_missions WHERE session_id=1"
    ).fetchone()[0]
    assert n == 0
