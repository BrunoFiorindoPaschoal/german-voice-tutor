"""Avaliar sem medir nada. F6.28, 2026-08-13.

### O achado

`tests/test_parada_da_sessao.py` já afirmava, por escrito, que as sessões
reconstruídas do canal **não são avaliáveis**: `vad_segments` vêm do Silero ao
vivo (D-4) e morreram com o processo, e `segments.cortar()` recorta a partir
deles. O teste estava certo, verde, e não impediu nada — porque ele descrevia o
mundo e o programa não sabia.

O que aconteceu no banco real: a avaliação rodou sobre as sessões 16 e 17,
**não levantou erro**, e chegou ao fim com o corte vazio. Chegando ao fim, ela
marcou `status='evaluated'` e chamou `gramatica.julgar()`, que conta
`error_events` da sessão julgadora para fechar os blocos pendentes. Contou
zero. Zero erros é `superado`.

Saldo: `konnektor` (bloco da sessão 15) e `lexikalische_luecke` (bloco da 16)
fechados como **`superado`** por uma sessão que não mediu uma palavra. Dois
vereditos fabricados no eixo que existe para dizer se o drill funciona.

O gatilho `trg_veredito_exige_sessao_avaliada` foi escrito exatamente contra
isso — a mensagem dele diz «zero error_events numa sessao nao avaliada
significa avaliador nao rodou, nao aluno acertou». Ele não pegou porque a
sessão **estava** `evaluated`: predicado certo sobre a evidência errada.
`status` é declaração, `evaluations` é medição, e ninguém comparava as duas.

É o 11º item do placar de novo — «devolve zero linhas sem erro, com teste
verde» —, desta vez do lado da escrita.
"""

from __future__ import annotations

import pathlib
import sqlite3
import tempfile
import wave

import pytest

from tutor.config import get_settings
from tutor.evaluator import runner
from tutor.state.db import connect, migrate, now

MIGRATIONS = pathlib.Path(__file__).resolve().parent.parent / "migrations"


def _wav(path: pathlib.Path, ms: int, rate: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(b"\x01\x00" * int(rate * ms / 1000))


@pytest.fixture
def sessao_do_canal():
    """Uma sessão como as 16 e 17 voltaram: turnos sim, `vad_segments` não."""
    d = pathlib.Path(tempfile.mkdtemp())
    audio = d / "user_raw.wav"
    _wav(audio, 20000)

    con = connect(d / "t.db")
    migrate(con, MIGRATIONS)
    sid = con.execute(
        "INSERT INTO sessions (started_at, agenda, status, audio_path, duration_s)"
        " VALUES (?,'{}','completed',?,20)", (now(), str(audio))).lastrowid
    con.executemany(
        "INSERT INTO session_turns (session_id, idx, speaker, text_live,"
        " procedencia, created_at) VALUES (?,?,?,?,'canal',?)",
        [(sid, 0, "tutor", "Wie geht es dir?", now()),
         (sid, 1, "user", "Mir geht es gut, danke.", now())])
    con.commit()
    return con, sid, d


def test_avaliar_RECUSA_sessao_sem_vad_segments(sessao_do_canal):
    """A recusa é o conserto inteiro. Sem ela o corte sai vazio e a função
    chega ao fim marcando `evaluated` sobre nada."""
    con, sid, d = sessao_do_canal
    with pytest.raises(runner.SessaoNaoAvaliavel, match="vad_segments"):
        runner.avaliar(con, sid, get_settings(), tmp=d)


def test_a_recusa_acontece_ANTES_de_a_sessao_virar_evaluated(sessao_do_canal):
    """O estado no banco tem de ser o mesmo de antes da tentativa.

    Se a marca ficasse, o preço não seria o rótulo: `julgar()` roda depois dele
    e passaria a ler esta sessão como juíza legítima.
    """
    con, sid, d = sessao_do_canal
    with pytest.raises(runner.SessaoNaoAvaliavel):
        runner.avaliar(con, sid, get_settings(), tmp=d)
    r = con.execute("SELECT status, evaluated_at FROM sessions WHERE id=?",
                    (sid,)).fetchone()
    assert r["status"] == "completed"
    assert r["evaluated_at"] is None


def test_orcar_tambem_RECUSA_em_vez_de_dizer_ZERO_chamadas(sessao_do_canal):
    """Um orçamento de «0 chamadas» lê como barato e quer dizer «nada será
    medido». É esse zero que a GUI punha dentro do botão de avaliar."""
    con, sid, d = sessao_do_canal
    with pytest.raises(runner.SessaoNaoAvaliavel):
        runner.orcar(con, sid, get_settings(), tmp=d)


def test_com_vad_segments_a_recusa_NAO_dispara(sessao_do_canal):
    """O guarda tem de ser estreito: ele recusa a ausência de medição, e não
    sessões pequenas, curtas ou pobres."""
    con, sid, _ = sessao_do_canal
    con.execute("INSERT INTO vad_segments (session_id, idx, t_start_ms, t_end_ms)"
                " VALUES (?,0,2000,6000)", (sid,))
    con.commit()
    runner._exige_avaliavel(con, sid)          # não levanta


# ----------------------------------------------------- contra o banco real
BANCO_REAL = pathlib.Path(__file__).resolve().parent.parent / "data" / "tutor.db"
precisa_do_banco = pytest.mark.skipif(
    not BANCO_REAL.exists(), reason="exige o banco real")


@pytest.fixture()
def real():
    con = sqlite3.connect(BANCO_REAL)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = ON")
    yield con
    con.close()


@precisa_do_banco
def test_nenhuma_sessao_real_esta_evaluated_sem_ter_sido_avaliada(real):
    """O estado que o script de reversão desfez, congelado como invariante.

    `status` é declaração e `evaluations` é medição. Enquanto as duas
    concordarem, nenhum veredito pode nascer de zero não medido.
    """
    ruins = [s["id"] for s in real.execute(
        "SELECT id FROM sessions WHERE status='evaluated'")
        if not real.execute("SELECT count(*) FROM evaluations WHERE session_id=?",
                            (s["id"],)).fetchone()[0]]
    assert ruins == [], (
        f"sessão(ões) {ruins} dizem `evaluated` e não têm avaliação nenhuma. "
        f"Rode scripts/desfazer_avaliacao_sem_medida.py.")


@precisa_do_banco
def test_nenhum_veredito_real_foi_fechado_por_sessao_que_nao_mediu(real):
    """A consequência, verificada por si mesma e não por dedução do teste acima.

    São duas afirmações porque são dois estragos: um é o rótulo da sessão, o
    outro é o que o rótulo autorizou a escrever no eixo de gramática. Reverter
    o primeiro sem reverter o segundo deixaria `superado` de pé.
    """
    for b in real.execute(
            "SELECT id, session_id, category, verdict, verdict_session "
            "  FROM grammar_blocks WHERE verdict IS NOT NULL"):
        n = real.execute("SELECT count(*) FROM evaluations WHERE session_id=?",
                         (b["verdict_session"],)).fetchone()[0]
        assert n > 0, (
            f"o bloco {b['id']} (sessão {b['session_id']}, {b['category']}) "
            f"está {b['verdict']!r}, fechado pela sessão {b['verdict_session']}, "
            f"que tem ZERO linhas em `evaluations`. Zero `error_events` numa "
            f"sessão não medida quer dizer que o avaliador não rodou — nunca "
            f"que o Bruno acertou.")
