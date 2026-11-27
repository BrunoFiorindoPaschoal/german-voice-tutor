"""F5.30 — quanto dos eixos se apoia em verbatim que o áudio não comporta.

O diário do projeto declara desde a Fase 2 que «o verbatim da C4 declara mais fala do
que o áudio comporta», com dois exemplos da sessão 6 (17,8 e 26,1 pal/s). O que
nunca tinha sido medido é **o tamanho disso nos eixos** — o gate de 3,0 pal/s
existe só no caminho do card (`anki/gate.py`), e `error_events` e
`production_events` nunca passaram por ele.

Medido em 2026-08-09, depois da sessão 11: **56 dos 77 `error_events` de toda a
história** estão ancorados em segmento acima de 3,0 pal/s, e o pior segmento
chega a 67,0 pal/s (sessão 9).

Isto NÃO é um item novo do placar de falha silenciosa: o fenômeno já estava
declarado. O que é novo é o número, e a consequência que ele torna visível — o
primeiro veredito de gramática da história (`adjektivdeklination` da sessão 10,
`reincidiu`) se apoia em 4 erros, e os 4 estão acima do corte.

Este arquivo trava o instrumento, não o número: o número anda a cada sessão, e
travá-lo faria a suíte quebrar por progresso.
"""

from __future__ import annotations

import importlib.util
import pathlib

import pytest

RAIZ = pathlib.Path(__file__).resolve().parent.parent


def _modulo():
    spec = importlib.util.spec_from_file_location(
        "ancoragem_pal_s", RAIZ / "scripts" / "ancoragem_pal_s.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def anc():
    return _modulo()


def test_o_corte_e_o_MESMO_do_gate_de_card(anc):
    """Dois cortes diferentes para a mesma pergunta seriam duas definições de
    contaminação, e a segunda envelheceria em silêncio."""
    assert anc.CORTE_PAL_S == 3.0


def test_o_calculo_de_pal_s_bate_com_o_caso_conhecido(anc, tmp_path):
    """Um segmento de 1,64 s com 16 palavras dá 9,8 pal/s. É o seg 31 da sessão
    11 («Ich finde, dass man muss eine gute Heimatort finden, wenn man ein
    ausgeglichen Leben haben will.»), e ele produziu quatro `error_events`."""
    from tutor.state import db
    con = db.connect(tmp_path / "t.db")
    db.migrate(con, RAIZ / "migrations")
    con.execute("INSERT INTO sessions (id, started_at, agenda, status) "
                "VALUES (11, '2026-08-09T19:28:30', '{}', 'evaluated')")
    con.execute("INSERT INTO vad_segments (session_id, idx, t_start_ms, t_end_ms)"
                " VALUES (11, 0, 861063, 862704)")
    con.execute(
        "INSERT INTO asr_transcripts (session_id, segment_idx, engine,"
        " config_label, model, text, audio_path, created_at) VALUES"
        " (11, 0, 'gemini', 'C4', 'm', ?, 'seg000.wav', ?)",
        ("Ich finde, dass man muss eine gute Heimatort finden, wenn man ein "
         "ausgeglichen Leben haben will.", db.now()))
    con.commit()

    pals = anc.pal_s_por_segmento(con, 11)
    assert 9.0 < pals[0] < 10.5, pals
    assert pals[0] > anc.CORTE_PAL_S


def test_fala_real_do_bruno_fica_ABAIXO_do_corte(anc, tmp_path):
    """A fronteira que impede o instrumento de acusar tudo. Fala real vai de
    0,2 a 2,5 pal/s — se o corte pegasse isso, o número não distinguiria
    nada."""
    from tutor.state import db
    con = db.connect(tmp_path / "t.db")
    db.migrate(con, RAIZ / "migrations")
    con.execute("INSERT INTO sessions (id, started_at, agenda, status) "
                "VALUES (11, '2026-08-09T19:28:30', '{}', 'evaluated')")
    con.execute("INSERT INTO vad_segments (session_id, idx, t_start_ms, t_end_ms)"
                " VALUES (11, 0, 0, 6300)")
    con.execute(
        "INSERT INTO asr_transcripts (session_id, segment_idx, engine,"
        " config_label, model, text, audio_path, created_at) VALUES"
        " (11, 0, 'gemini', 'C4', 'm', ?, 'seg000.wav', ?)",
        ("ja äh wir arbeiten gerade mit der Optimierung ein", db.now()))
    con.commit()
    assert anc.pal_s_por_segmento(con, 11)[0] < anc.CORTE_PAL_S
