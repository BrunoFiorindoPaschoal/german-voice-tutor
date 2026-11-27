"""Testes da sessão. O nº 2 do critério de saída da Fase 1 mora aqui.

D-1 é o invariante sob teste: **falha ao gravar é falha da sessão, não
degradação silenciosa.** O teste não confere só que uma exceção sobe — confere
as três consequências que importam: a sessão fica `aborted`, o motivo fica
gravado, e nada de turnos/fluência é escrito. Sessão sem áudio bruto não é uma
sessão com dados parciais: é uma sessão que o avaliador nunca poderá ler, porque
o transcript da Live não substitui (D-2/R1).
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import tempfile

import pytest

from tutor.config import Settings, get_settings
from tutor.session import fluency as flu
from tutor.session import persist, runner
from tutor.state import db
from tutor.voice.interfaces import (
    ConversationBackend,
    ConversationRecord,
    RecordingFailure,
    Turn,
    VadSegment,
)


@pytest.fixture()
def con():
    path = pathlib.Path(tempfile.mkdtemp()) / "t.db"
    c = db.connect(path)
    db.migrate(c, get_settings().migrations_dir)
    yield c
    c.close()


class _BackendQueFalhaAoGravar(ConversationBackend):
    name = "fake_falha"

    async def converse(self, config):
        config.session_dir.mkdir(parents=True, exist_ok=True)
        raise RecordingFailure("disco cheio ao abrir user_raw.wav")

    async def healthy(self) -> bool:
        return True


class _BackendOk(ConversationBackend):
    name = "fake_ok"

    def __init__(self, tmp: pathlib.Path):
        self._tmp = tmp

    async def converse(self, config):
        config.session_dir.mkdir(parents=True, exist_ok=True)
        wav = config.session_dir / "user_raw.wav"
        wav.write_bytes(b"RIFF" + b"\0" * 100)
        return ConversationRecord(
            backend=self.name, model="m", started_at="2026-08-04T20:00:00",
            duration_s=660, user_audio_path=wav, audio_bytes=100,
            vad_start_secs=0.20, vad_stop_secs=0.28,
            turns=[
                Turn(idx=0, speaker="tutor", text_live="Was machst du gerade?",
                     ended_ms=2000),
                Turn(idx=1, speaker="user",
                     text_live="Ich arbeite an einem Sensor für das Labor",
                     ended_ms=9000),
                Turn(idx=2, speaker="user",
                     text_live="und das ist ziemlich kompliziert", ended_ms=20000),
            ],
            vad_segments=[
                VadSegment(started_ms=3000, ended_ms=9000),
                # 900 ms de silêncio: ABAIXO de inter_turn_silence_ms=1000 -> não conta
                VadSegment(started_ms=9900, ended_ms=14000),
                # 300 ms: abaixo do limiar -> não conta
                VadSegment(started_ms=14300, ended_ms=20000),
            ],
        )

    async def healthy(self) -> bool:
        return True


# --------------------------------------------------------------------------- #
# Critério de saída nº 2 da Fase 1.
# --------------------------------------------------------------------------- #

def test_falha_de_gravacao_aborta_alto(con, monkeypatch):
    # `sessions_dir` explícito: sem ele o default é o `data/sessions`
    # REAL, e estes três testes escreviam `live.jsonl` de mentira
    # dentro do diretório da sessão 1 do Bruno — 72 linhas de
    # «disco cheio» que nunca aconteceu, num diretório de dado real.
    settings = Settings(db_path=pathlib.Path("x"),
                        sessions_dir=pathlib.Path(tempfile.mkdtemp()))
    monkeypatch.setattr(runner, "make_backend",
                        lambda _s: _BackendQueFalhaAoGravar())

    with pytest.raises(RecordingFailure):
        asyncio.run(runner.run_session(con, settings))

    s = con.execute("SELECT * FROM sessions ORDER BY id DESC LIMIT 1").fetchone()
    assert s["status"] == "aborted"
    assert "RecordingFailure" in s["abort_reason"]
    assert "disco cheio" in s["abort_reason"]


def test_sessao_abortada_nao_tem_turnos_nem_fluencia(con, monkeypatch):
    """Não degrada em silêncio: não sobra dado parcial que pareça avaliável."""
    # `sessions_dir` explícito: sem ele o default é o `data/sessions`
    # REAL, e estes três testes escreviam `live.jsonl` de mentira
    # dentro do diretório da sessão 1 do Bruno — 72 linhas de
    # «disco cheio» que nunca aconteceu, num diretório de dado real.
    settings = Settings(db_path=pathlib.Path("x"),
                        sessions_dir=pathlib.Path(tempfile.mkdtemp()))
    monkeypatch.setattr(runner, "make_backend",
                        lambda _s: _BackendQueFalhaAoGravar())

    with pytest.raises(RecordingFailure):
        asyncio.run(runner.run_session(con, settings))

    sid = con.execute("SELECT id FROM sessions ORDER BY id DESC LIMIT 1").fetchone()[0]
    for tabela in ("session_turns", "vad_segments", "fluency_metrics"):
        n = con.execute(f"SELECT COUNT(*) FROM {tabela} WHERE session_id=?",
                        (sid,)).fetchone()[0]
        assert n == 0, f"{tabela} escreveu sobre sessão abortada"


# --------------------------------------------------------------------------- #
# F1.4 — fluência determinística, do VAD local.
# --------------------------------------------------------------------------- #

def test_sessao_ok_persiste_e_calcula_fluencia(con, monkeypatch):
    tmp = pathlib.Path(tempfile.mkdtemp())
    settings = Settings(db_path=pathlib.Path("x"), sessions_dir=tmp)
    monkeypatch.setattr(runner, "make_backend", lambda _s: _BackendOk(tmp))

    sid, f = asyncio.run(runner.run_session(con, settings))

    s = con.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
    assert s["status"] == "completed"
    # `exit_met` fica NULL: depende de produção, que só o batch conhece.
    assert s["exit_met"] is None

    assert con.execute(
        "SELECT COUNT(*) FROM session_turns WHERE session_id=?",
        (sid,)).fetchone()[0] == 3
    # A fala do TUTOR é gravada — é o insumo da métrica de recast do F1.5.
    assert con.execute(
        "SELECT COUNT(*) FROM session_turns WHERE session_id=? AND speaker='tutor'",
        (sid,)).fetchone()[0] == 1

    assert f.n_segments == 3
    # 900 ms e 300 ms; inter_turn_silence_ms = 1000, escolhido no F2.6.
    # Os dois ficam abaixo do limiar — com 700 o de 900 ms contava.
    assert f.inter_turn_silence_count == 0
    assert f.mean_inter_turn_silence_ms == pytest.approx(600.0)
    # tempo de fala = 6000 + 4100 + 5700 = 15800 ms, não os 660 s de parede
    assert f.speech_time_s == pytest.approx(15.8)
    assert f.words_total == 13
    assert f.words_per_minute == pytest.approx(13 / (15.8 / 60), rel=1e-3)
    assert f.wpm_wall_clock == pytest.approx(13 / 11.0, rel=1e-3)


def test_limiar_de_silencio_lido_de_config_nao_hardcoded(con, monkeypatch):
    """`inter_turn_silence_ms` vai mudar de novo: mudar o config tem que mudar
    o número, sem tocar em código."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    settings = Settings(db_path=pathlib.Path("x"), sessions_dir=tmp)
    monkeypatch.setattr(runner, "make_backend", lambda _s: _BackendOk(tmp))
    sid, _ = asyncio.run(runner.run_session(con, settings))

    vad = settings.vad.model_copy(update={"inter_turn_silence_ms": 200})
    assert flu.compute_fluency(con, sid, vad).inter_turn_silence_count == 2

    vad = settings.vad.model_copy(update={"inter_turn_silence_ms": 5000})
    assert flu.compute_fluency(con, sid, vad).inter_turn_silence_count == 0


def test_fluencia_grava_proveniencia_e_deixa_batch_pendente(con, monkeypatch):
    tmp = pathlib.Path(tempfile.mkdtemp())
    settings = Settings(db_path=pathlib.Path("x"), sessions_dir=tmp)
    monkeypatch.setattr(runner, "make_backend", lambda _s: _BackendOk(tmp))
    sid, _ = asyncio.run(runner.run_session(con, settings))

    r = con.execute("SELECT * FROM fluency_metrics WHERE session_id=?",
                    (sid,)).fetchone()
    assert r["computed_from"] == "silero_local"
    # F2.6: `stop_secs` gravado AO LADO da métrica, senão nenhuma sessão é
    # comparável com outra depois que a Fase 3 mexer no VAD.
    assert "inter_turn_silence_ms" in r["vad_config"]
    assert "stop_secs" in r["vad_config"]
    # E a linha declara o que mede, para a Fase 4 não plotar hesitação aqui.
    assert "nao_hesitacao" in json.loads(r["vad_config"])["mede"]
    # Os dois campos do batch ficam NULL: NULL diz "ainda não sei",
    # zero diria "medi e não achou nenhum".
    assert r["self_correction_count"] is None
    assert r["filler_ratio"] is None


def test_segmentos_gravam_os_descontos_aplicados(con, monkeypatch):
    tmp = pathlib.Path(tempfile.mkdtemp())
    settings = Settings(db_path=pathlib.Path("x"), sessions_dir=tmp)
    monkeypatch.setattr(runner, "make_backend", lambda _s: _BackendOk(tmp))
    sid, _ = asyncio.run(runner.run_session(con, settings))

    r = con.execute("SELECT * FROM vad_segments WHERE session_id=? AND idx=0",
                    (sid,)).fetchone()
    assert r["start_secs"] == pytest.approx(0.20)
    assert r["stop_secs"] == pytest.approx(0.28)


# ------------------------------------------- sessão sem áudio do aluno (sandbox)
def test_finish_session_sem_audio_do_aluno_grava_audio_path_NULL(tmp_path):
    """`audio_path` NULL é o PORTÃO, não uma lacuna.

    O backend de texto (sandbox) devolve `user_audio_path=None` porque o aluno é
    o aluno simulado e digita em vez de falar. NULL aqui é o que faz
    `evaluator/runner._audio` (:186-191) recusar a sessão — e recusar é o
    objetivo. Gravar um WAV de silêncio para "cumprir" D-1 passaria no portão e
    faria o avaliador aceitar uma sessão sem medida nenhuma.
    """
    from tutor.session import persist
    from tutor.voice.interfaces import ConversationRecord

    con = db.connect(tmp_path / "t.db")
    db.migrate(con, get_settings().migrations_dir)
    sdir = tmp_path / "00001"
    sdir.mkdir()

    con.execute(
        """INSERT INTO sessions (id, started_at, agenda, status, formato,
                                 formato_versao, backend)
           VALUES (1, 'x', '{}', 'running', 'livre', 1, 'gemini_live_texto')""")
    con.commit()

    persist.finish_session(con, 1, ConversationRecord(
        backend="gemini_live_texto", model="m", started_at="x", duration_s=300,
        user_audio_path=None, session_dir=sdir))

    r = con.execute(
        "SELECT status, audio_path, transcript_path FROM sessions WHERE id=1"
    ).fetchone()
    assert r["status"] == "completed"
    assert r["audio_path"] is None
    # O transcript ainda existe, e vem do `session_dir` — não de derivar o
    # diretório do caminho do WAV, que é o que se fazia antes e não funciona
    # quando não há WAV.
    assert r["transcript_path"] == str(sdir / "turns.json")


def test_finish_session_com_audio_continua_igual(tmp_path):
    """O alargamento do tipo não pode mudar o caminho de voz."""
    from tutor.session import persist
    from tutor.voice.interfaces import ConversationRecord

    con = db.connect(tmp_path / "t.db")
    db.migrate(con, get_settings().migrations_dir)
    sdir = tmp_path / "00001"
    sdir.mkdir()
    wav = sdir / "user_raw.wav"
    wav.write_bytes(b"RIFF" + b"\0" * 100)

    con.execute(
        """INSERT INTO sessions (id, started_at, agenda, status, formato,
                                 formato_versao, backend)
           VALUES (1, 'x', '{}', 'running', 'livre', 1, 'gemini_live')""")
    con.commit()

    persist.finish_session(con, 1, ConversationRecord(
        backend="gemini_live", model="m", started_at="x", duration_s=300,
        user_audio_path=wav, session_dir=sdir))

    r = con.execute(
        "SELECT audio_path, transcript_path FROM sessions WHERE id=1").fetchone()
    assert r["audio_path"] == str(wav)
    assert r["transcript_path"] == str(sdir / "turns.json")


def test_sem_session_dir_o_transcript_ainda_sai_do_wav(tmp_path):
    """Compatibilidade: um record que não preencha `session_dir` mas tenha áudio
    continua derivando pelo `.parent`, como sempre fez. O campo novo é a via
    correta, não uma quebra para quem ainda não a usa."""
    from tutor.session import persist
    from tutor.voice.interfaces import ConversationRecord

    con = db.connect(tmp_path / "t.db")
    db.migrate(con, get_settings().migrations_dir)
    sdir = tmp_path / "00001"
    sdir.mkdir()
    wav = sdir / "user_raw.wav"
    wav.write_bytes(b"RIFF")

    con.execute(
        """INSERT INTO sessions (id, started_at, agenda, status, formato,
                                 formato_versao, backend)
           VALUES (1, 'x', '{}', 'running', 'livre', 1, 'gemini_live')""")
    con.commit()

    persist.finish_session(con, 1, ConversationRecord(
        backend="gemini_live", model="m", started_at="x", duration_s=1,
        user_audio_path=wav))          # sem session_dir

    assert con.execute(
        "SELECT transcript_path FROM sessions WHERE id=1").fetchone()[0] \
        == str(sdir / "turns.json")
