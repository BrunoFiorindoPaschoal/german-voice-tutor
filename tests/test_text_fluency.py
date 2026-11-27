"""F2.0.c — `self_correction_count` e `filler_ratio` a partir do verbatim.

Contra banco real com as migrations reais. O que cada teste prova é a coisa que
pode dar errado em silêncio, não o caminho feliz (C-10):

- avaliação `valid=0` não pode entrar na conta — é o JSON que o contrato
  recusou;
- Modalpartikel não pode ser contada como hesitação — é achado positivo do §7,
  e contá-la penalizaria justamente o que o projeto quer que apareça;
- `--recompute` do limiar de pausa não pode apagar as duas métricas de texto;
- sem verbatim nenhum, o ratio é NULL e nunca zero.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
import tempfile

import pytest

from tutor.config import VadSettings
from tutor.evaluator import text_fluency
from tutor.session import fluency as flu
from tutor.state.db import connect, migrate, now

MIGRATIONS = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture
def con() -> sqlite3.Connection:
    d = pathlib.Path(tempfile.mkdtemp())
    c = connect(d / "t.db")
    migrate(c, MIGRATIONS)
    return c


def _sessao(c: sqlite3.Connection) -> int:
    sid = c.execute(
        "INSERT INTO sessions (started_at, agenda, status, duration_s)"
        " VALUES (?,'{}','completed',600)", (now(),)).lastrowid
    c.execute("INSERT INTO fluency_metrics (session_id, words_per_minute,"
              " computed_from) VALUES (?, 99.5, 'silero_local')", (sid,))
    c.commit()
    return sid


def _avaliacao(c, sid, verbatim, *, self_corrections=(), valid=1):
    tid = None
    if valid:
        tid = c.execute(
            "INSERT INTO asr_transcripts (session_id, segment_idx, engine,"
            " config_label, model, text, audio_path, created_at)"
            " VALUES (?,0,'gemini','C4','m',?,'seg.wav',?)",
            (sid, verbatim, now())).lastrowid
    c.execute(
        "INSERT INTO evaluations (session_id, model, raw_json, valid, retries,"
        " transcript_id, created_at) VALUES (?,'m',?,?,0,?,?)",
        (sid, json.dumps({"transcript_verbatim": verbatim,
                          "self_corrections": list(self_corrections)},
                         ensure_ascii=False),
         valid, tid, now()))
    c.commit()


def test_conta_hesitacao_e_autocorrecao_do_verbatim(con):
    sid = _sessao(con)
    _avaliacao(con, sid, "ähm ich habe äh eine Uhr gekauft",
               self_corrections=["ich habe — ich hatte"])
    f = text_fluency.atualizar(con, sid)

    assert f.filler_count == 2               # ähm, äh
    assert f.verbatim_words == 7
    assert f.self_correction_count == 1
    assert f.filler_ratio == pytest.approx(2 / 7)

    r = con.execute("SELECT * FROM fluency_metrics WHERE session_id=?",
                    (sid,)).fetchone()
    assert r["self_correction_count"] == 1
    assert r["text_metrics_from"] == "evaluator_verbatim"
    # A proveniência do timing NÃO pode ser sobrescrita pela do texto.
    assert r["computed_from"] == "silero_local"
    assert r["words_per_minute"] == 99.5


def test_avaliacao_invalida_nao_entra_na_conta(con):
    """O JSON que o contrato recusou não vira métrica.

    Este é o modo de falha silenciosa da vez: uma tentativa inválida tem
    `raw_json` preenchido e parseável, então contá-la não levantaria erro
    nenhum — só inflaria o denominador com texto que não é veredito.
    """
    sid = _sessao(con)
    _avaliacao(con, sid, "ähm ähm ähm ähm", valid=0)
    f = text_fluency.atualizar(con, sid)

    assert f.n_avaliacoes == 0
    assert f.filler_count == 0
    assert f.verbatim_words == 0
    assert f.filler_ratio is None            # NULL, não 0.0


def test_modalpartikel_nao_conta_como_hesitacao(con):
    """`ja`, `doch`, `mal`, `halt`, `eben`, `also` são achado, não ruído.

    O §7 trata Modalpartikel como sinal positivo de C1. Uma lista de fillers que
    as engolisse transformaria progresso em métrica de disfluência.
    """
    sid = _sessao(con)
    _avaliacao(con, sid, "das ist ja doch mal halt eben also eh gut")
    f = text_fluency.atualizar(con, sid)

    assert f.filler_count == 0
    assert f.por_token == {}


def test_recompute_do_vad_nao_apaga_as_metricas_de_texto(con):
    """`tutor session fluency --recompute` mexe em `long_pause_ms`, não nisto.

    `save_fluency` faz INSERT ... ON CONFLICT DO UPDATE. Se as duas colunas de
    texto entrassem no `excluded`, recalibrar o limiar de pausa zeraria uma
    métrica que custou 38 chamadas de API — e sem emitir erro.
    """
    sid = _sessao(con)
    _avaliacao(con, sid, "ähm ich habe äh eine Uhr gekauft",
               self_corrections=["a — b"])
    text_fluency.atualizar(con, sid)

    f = flu.compute_fluency(con, sid, VadSettings())
    flu.save_fluency(con, sid, f, VadSettings())

    r = con.execute("SELECT * FROM fluency_metrics WHERE session_id=?",
                    (sid,)).fetchone()
    assert r["self_correction_count"] == 1
    assert r["filler_ratio"] is not None
    assert r["text_metrics_from"] == "evaluator_verbatim"


def test_nao_cria_linha_de_fluencia_do_nada(con):
    """Sem as métricas do VAD, não se inventa uma linha só com as de texto.

    Uma `fluency_metrics` sem `computed_from` pareceria calculada e não seria.
    """
    sid = con.execute(
        "INSERT INTO sessions (started_at, agenda, status) VALUES (?,'{}','completed')",
        (now(),)).lastrowid
    con.commit()
    _avaliacao(con, sid, "ähm ja")
    text_fluency.atualizar(con, sid)

    assert con.execute("SELECT COUNT(*) FROM fluency_metrics WHERE session_id=?",
                       (sid,)).fetchone()[0] == 0
