"""Fase 5, bloco 7 — o transcript primeiro, a legenda depois e desligada.

A ordem do enunciado é a tese: o que o Bruno quer («o que foi mesmo que ela
disse?») tem resposta que não custa nada à medida, e ela vem antes da que
custa.
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.session import experimento, persist
from tutor.state import db
from tutor.ui import read
from tutor.voice import processors as PR

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def _sessao(c, sid=10, legenda=0):
    c.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status,
               formato, formato_versao, legenda_ao_vivo)
           VALUES (?, '2026-08-08T10:00:00', 700, '{}', 'completed',
                   'livre', 1, ?)""", (sid, legenda))
    if legenda:
        # F6.18. A identidade da condição passou a vir de `legenda_estado`,
        # derivado dos spans — «o que aconteceu durante» —, e não do booleano
        # «o que foi declarado no início». Uma sessão declarada com legenda e
        # sem span nenhum é a incoerência que `v_legenda_incoerente` acusa, e
        # não é o que estes testes querem montar: eles querem uma sessão que
        # foi legendada, e uma sessão legendada tem span.
        c.execute(
            """INSERT INTO session_legend_spans (session_id, t_start_ms,
                   t_end_ms, origem, fechado_por, created_at)
               VALUES (?, 0, 700000, 'cli', 'fim_da_sessao', 'x')""", (sid,))
    c.commit()


def _turno(c, sid, idx, quem, texto, ms, **kw):
    c.execute(
        """INSERT INTO session_turns (session_id, idx, speaker, text_live,
               started_ms, ended_ms, interrompida, texto_nao_falado,
               created_at)
           VALUES (?,?,?,?,?,?,?,?,'x')""",
        (sid, idx, quem, texto, ms, ms + 1000,
         kw.get("interrompida", 0), kw.get("texto_nao_falado")))
    c.commit()


# ================================================================ o transcript
def test_o_transcript_nasce_cego(con):
    _sessao(con)
    _turno(con, 10, 0, "tutor", "Woran hast du heute gearbeitet?", 1000)
    linhas = read.transcript(con, 10)
    assert linhas[0]["text_live"] == read.OCULTO
    assert linhas[0]["n_palavras"] == 5      # a contagem sai mesmo cega
    assert read.transcript(con, 10, reveal=True)[0]["text_live"].startswith("Woran")


def test_o_turno_truncado_carrega_o_que_ela_ia_dizer(con):
    """Corte sem o descartado ao lado é indistinguível de bug de transcrição —
    é o argumento do C-F3-7, e o transcript é onde ele aparece."""
    _sessao(con)
    _turno(con, 10, 0, "tutor", "Und was hältst du", 1000,
           interrompida=1, texto_nao_falado="von dieser Idee?")
    l = read.transcript(con, 10, reveal=True)[0]
    assert l["interrompida"] == 1
    assert l["texto_nao_falado"] == "von dieser Idee?"
    assert l["n_palavras_nao_faladas"] == 3


def test_o_texto_nao_falado_tambem_e_cego(con):
    """Ele é alemão do mesmo jeito. Vazar por aqui seria vazar pela porta dos
    fundos do mesmo C-F4-4."""
    _sessao(con)
    _turno(con, 10, 0, "tutor", "Und was hältst du", 1000,
           interrompida=1, texto_nao_falado="von dieser Idee?")
    l = read.transcript(con, 10)[0]
    assert l["texto_nao_falado"] == read.OCULTO


def test_o_transcript_diz_em_que_bloco_cada_turno_caiu(con):
    con.execute("UPDATE sessions SET formato='dois_blocos' WHERE id IS NULL")
    con.execute(
        """INSERT INTO sessions (id, started_at, agenda, status, formato,
               formato_versao) VALUES (11, 'x', '{}', 'completed',
               'dois_blocos', 3)""")
    for kind, ini, fim, cat in (("aquecimento", 0, 240000, None),
                                ("grammatik", 240001, 840001, "kollokation")):
        con.execute(
            """INSERT INTO session_blocks (session_id, kind, t_start_ms,
                   t_end_ms, category, created_at) VALUES (11,?,?,?,?,'x')""",
            (kind, ini, fim, cat))
    con.commit()
    _turno(con, 11, 0, "user", "Ich habe gearbeitet", 5000)
    _turno(con, 11, 1, "user", "stellen", 300000)
    linhas = read.transcript(con, 11)
    assert [l["bloco"] for l in linhas] == ["aquecimento", "grammatik"]


def test_a_view_do_transcript_devolve_linha_com_n_maior_que_zero(con):
    _sessao(con)
    _turno(con, 10, 0, "user", "ja", 1000)
    assert con.execute(
        "SELECT count(*) FROM v_transcript").fetchone()[0] == 1


# ============================================================== C-F5-2
def test_a_legenda_e_gravada_na_sessao_e_nao_inferida(con):
    sid = persist.create_session(con, backend="live", model="m",
                                 legenda_ao_vivo=True)
    assert con.execute("SELECT legenda_ao_vivo FROM sessions WHERE id=?",
                       (sid,)).fetchone()[0] == 1


def test_a_legenda_entra_na_versao_de_formato(con):
    _sessao(con, sid=10, legenda=0)
    _sessao(con, sid=11, legenda=1)
    for sid in (10, 11):
        for i in range(5):
            _turno(con, sid, i, "user", "ja", 1000 * i)
    completos = {s.session_id: s.formato_completo
                 for s in experimento.sessoes(con)}
    assert completos[10] == "livre/v1"
    assert completos[11] == "livre/v1+legenda"


def test_misturar_com_e_sem_legenda_e_RECUSADO(con):
    """Mesma regra do `latency compare`: configuração diferente, número
    incomparável. Sem isto a legenda seria uma variável escondida na média."""
    _sessao(con, sid=10, legenda=0)
    _sessao(con, sid=11, legenda=1)
    for sid in (10, 11):
        for i in range(5):
            _turno(con, sid, i, "user", "ja", 1000 * i)
    sessoes = experimento.sessoes(con, braco="controle")
    with pytest.raises(experimento.VersoesMisturadas):
        experimento.exigir_versao_unica(con, sessoes)


def test_a_legenda_e_imutavel_depois_de_gravada(con):
    _sessao(con, sid=10, legenda=0)
    with pytest.raises(Exception, match="condicao em que a sessao foi medida"):
        con.execute("UPDATE sessions SET legenda_ao_vivo=1 WHERE id=10")


def test_as_nove_sessoes_existentes_sao_sem_legenda(con):
    """Não é suposição: a legenda nasce nesta migration, e uma sessão anterior
    a ela não pode ter tido."""
    _sessao(con, sid=1)
    assert con.execute(
        "SELECT count(*) FROM sessions WHERE legenda_ao_vivo=1").fetchone()[0] == 0


# ============================================== a legenda não toca na medida
def test_a_legenda_e_chamada_por_TURNO_e_nao_por_fragmento():
    """A fala da tutora chega em cacos — 20 linhas para uma pergunta, medido na
    sessão 5. Legendar caco a caco daria uma tela piscando."""
    vistos: list[tuple[str, str]] = []
    c = PR.TranscriptCollector(legenda=lambda q, t: vistos.append((q, t)))
    c.add_bot_fragment("Und was")
    c.add_bot_fragment(" hältst du davon?")
    assert vistos == []
    c.flush_bot()
    assert vistos == [("tutor", "Und was hältst du davon?")]


def test_a_legenda_que_explode_NAO_derruba_a_sessao():
    """A conversa é o produto; a legenda é a narração dela. Um terminal fechado
    não pode matar a sessão que ele estava só narrando."""
    def quebrada(quem, texto):
        raise RuntimeError("terminal fechado")

    c = PR.TranscriptCollector(legenda=quebrada)
    c.add_user("Ich habe gearbeitet", raw=None)
    c.add_bot_fragment("Schön.")
    c.flush_bot()
    assert [t.text_live for t in c.turns()] == ["Ich habe gearbeitet", "Schön."]


def test_sem_legenda_o_coletor_se_comporta_como_nas_nove_sessoes():
    c = PR.TranscriptCollector()
    c.add_user("ja", raw=None)
    c.flush_bot()
    assert len(c.turns()) == 1
