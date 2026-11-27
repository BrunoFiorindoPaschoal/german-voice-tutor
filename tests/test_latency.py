"""F3.1 — a medida de latência, testada onde ela pode mentir em silêncio.

O risco desta fase não é o código quebrar; é ele produzir um número plausível e
errado. Os testes abaixo miram exatamente isso: fim de fala reaproveitado por
dois ciclos, ciclo sem âncora entrando na mediana como zero, frame de VAD
contado duas vezes porque é broadcast, e nome de etapa que existe no código e
não existe no CHECK do banco.

Nada aqui roda sessão de verdade nem chama API.
"""

from __future__ import annotations

import asyncio
import pathlib
import re
import sqlite3
import tempfile

import pytest
import tutor.compat  # noqa: F401  — antes do Pipecat
from pipecat.frames.frames import (
    AggregationType,
    TTSAudioRawFrame,
    TTSStoppedFrame,
    TTSTextFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection
from pipecat.tests.utils import SleepFrame, run_test

from tutor.session import latency as lat
from tutor.state.db import connect, migrate, now
from tutor.voice.interfaces import ConversationRecord, LatencyRun
from tutor.voice.latency import (
    PONTO_DISPOSITIVO,
    PONTO_SERVIDOR,
    PONTO_VAD,
    LatencyRecorder,
    LatencyTap,
)

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGRATIONS = RAIZ / "migrations"


@pytest.fixture
def con():
    c = connect(pathlib.Path(tempfile.mkdtemp()) / "t.db")
    migrate(c, MIGRATIONS)
    return c


def _rec(t0: float = 1000.0) -> LatencyRecorder:
    return LatencyRecorder(t0=t0)


# ------------------------------------------------------- o ciclo, e seus buracos

def test_um_ciclo_completo_produz_as_marcas_na_ordem_do_caminho():
    r = _rec()
    r.vad_started(decidido=1001.2, start_secs=0.2)   # fala começou em 1001,0
    r.vad_stopped(decidido=1003.28, stop_secs=0.28)  # parou de fato em 1003,0
    r.server_audio(1003.9)
    r.server_text(1004.0)
    r.device_audio(1003.95)
    r.bot_stopped(1006.5)

    m = {s: t for c, s, t in r.marcas()}
    assert m["vad_user_started"] == 1000
    assert m["vad_user_stopped"] == 3000
    assert m["vad_user_stopped_decided"] == 3280
    assert m["server_first_audio"] == 3900
    assert m["device_first_audio"] == 3950
    assert m["bot_stopped"] == 6500
    # rede+modelo = 900 ms; fila de saída = 50 ms. Conferível de cabeça.
    assert m["server_first_audio"] - m["vad_user_stopped"] == 900
    assert m["device_first_audio"] - m["server_first_audio"] == 50


def test_o_fim_de_fala_e_CONSUMIDO_e_nao_serve_a_duas_respostas():
    """Sem isto, a 2ª resposta seguida da tutora mede um número que não existiu.

    A tutora responde duas vezes sem o Bruno falar no meio (acontece: ela
    termina, pensa, complementa). Se o mesmo `vad_user_stopped` ancorasse as
    duas, a segunda mediria segundos de "latência" que são só ela falando.
    """
    r = _rec()
    r.vad_stopped(decidido=1003.28, stop_secs=0.28)
    r.server_audio(1003.9)
    r.bot_stopped(1005.0)
    r.server_audio(1008.0)      # segunda resposta, sem fala nova no meio
    r.bot_stopped(1009.0)

    c0 = {s: t for c, s, t in r.marcas() if c == 0}
    c1 = {s: t for c, s, t in r.marcas() if c == 1}
    assert "vad_user_stopped" in c0
    assert "vad_user_stopped" not in c1
    assert "server_first_audio" in c1   # o ciclo existe, só não tem âncora


def test_falar_de_novo_INVALIDA_o_fim_de_fala_anterior():
    """O Bruno para, hesita, volta a falar. O silêncio velho não é mais o que
    precede a resposta — usá-lo daria uma latência inflada pela hesitação."""
    r = _rec()
    r.vad_stopped(decidido=1003.28, stop_secs=0.28)
    r.vad_started(decidido=1005.2, start_secs=0.2)
    r.server_audio(1006.0)

    r.close(at=1007.0)
    c0 = {s: t for c, s, t in r.marcas() if c == 0}
    assert "vad_user_stopped" not in c0


def test_ciclo_sem_ancora_NAO_entra_na_mediana_como_zero():
    """A abertura da sessão é a tutora falando sem ninguém ter falado antes.

    Ela é um ciclo real e fica gravada; o que não pode é virar um voz-a-voz de
    valor nenhum inflando o n e puxando a mediana para baixo.
    """
    cic = {
        0: {"server_first_audio": 500, "device_first_audio": 560,
            "bot_stopped": 4000},                       # abertura: sem âncora
        1: {"vad_user_stopped": 9000, "server_first_audio": 9900,
            "device_first_audio": 9950, "bot_stopped": 12000},
    }
    d = {x.nome: x for x in lat.distribuicoes(cic)}
    assert d["rede_e_modelo"].n == 1
    assert d["rede_e_modelo"].mediana == 900
    # A fila de saída não depende da âncora e por isso conta os DOIS.
    assert d["fila_de_saida"].n == 2
    assert d["fila_de_saida"].valores == [60, 50] or \
           sorted(d["fila_de_saida"].valores) == [50, 60]


def test_primeira_ocorrencia_vence_mas_o_ULTIMO_audio_anda():
    r = _rec()
    r.vad_stopped(decidido=1001.28, stop_secs=0.28)
    r.server_audio(1002.0)
    r.server_audio(1002.1)
    r.server_audio(1004.0)
    r.bot_stopped(1004.2)
    m = {s: t for c, s, t in r.marcas()}
    assert m["server_first_audio"] == 2000     # não andou
    assert m["server_last_audio"] == 4000      # andou


def test_close_fecha_o_ciclo_aberto_no_Ctrl_C():
    """Ctrl+C no meio de uma resposta. Sem `close`, a última some — e é a que
    costuma ser a mais longa."""
    r = _rec()
    r.vad_stopped(decidido=1001.28, stop_secs=0.28)
    r.server_audio(1002.0)
    assert r.ciclos == []
    r.close(at=1009.0)
    assert len(r.ciclos) == 1
    assert {s: t for c, s, t in r.marcas()}["bot_stopped"] == 9000


def test_tutora_falando_por_cima_fica_MARCADA_e_nao_some():
    """Hoje é ruído registrado; no bloco 4 é o barge-in espúrio a medir."""
    r = _rec()
    r.vad_started(decidido=1001.2, start_secs=0.2)
    r.server_audio(1002.0)          # ela fala com o Silero ainda vendo fala
    r.bot_stopped(1003.0)
    assert "bot_audio_durante_fala" in {s for c, s, t in r.marcas()}


# ------------------------------------------------------------ o tap no pipeline

def test_o_tap_conta_o_frame_de_VAD_UMA_vez_apesar_do_broadcast():
    """`VADUserStoppedSpeakingFrame` é emitido nas duas direções.

    Contar UPSTREAM também não daria erro nenhum — daria um fim de fala a mais,
    e o ciclo seguinte ancoraria no instante errado. É o tipo de falha que esta
    fase encontrou duas vezes nas fases anteriores.
    """
    asyncio.run(_broadcast_uma_vez())


async def _broadcast_uma_vez():
    r = _rec(t0=0.0)
    tap = LatencyTap(r, PONTO_VAD)
    saida, _ = await run_test(
        tap,
        frames_to_send=[VADUserStoppedSpeakingFrame(stop_secs=0.28)],
        expected_down_frames=[VADUserStoppedSpeakingFrame],
    )
    # Um pendente, não dois — e o tap reencaminhou (o `expected_down_frames`
    # acima já falharia se tivesse engolido o frame).
    assert r._vad_stop_pendente is not None


def test_o_tap_do_servidor_abre_o_ciclo_e_reencaminha_tudo():
    asyncio.run(_tap_servidor())


async def _tap_servidor():
    r = _rec(t0=0.0)
    tap = LatencyTap(r, PONTO_SERVIDOR)
    await run_test(
        tap,
        frames_to_send=[
            TTSAudioRawFrame(audio=b"\x00\x00", sample_rate=16000, num_channels=1),
            SleepFrame(sleep=0.05),
            TTSTextFrame(text="Guten Tag", aggregated_by=AggregationType.SENTENCE),
            TTSStoppedFrame(),
        ],
    )
    assert len(r.ciclos) == 1
    m = r.ciclos[0].marcas
    assert "server_first_audio" in m and "server_first_text" in m
    assert m["server_first_text"] >= m["server_first_audio"]


def test_o_tap_do_dispositivo_IGNORA_audio_que_nao_e_da_tutora():
    """O KeepAliveMixer gera silêncio contínuo como `OutputAudioRawFrame`.

    Se o tap contasse qualquer áudio, `device_first_audio` cairia no primeiro
    silêncio do mixer — ou seja, marcaria um instante ANTERIOR à fala e a fila
    de saída sairia negativa ou zero, em toda sessão.
    """
    from pipecat.frames.frames import OutputAudioRawFrame
    r = _rec(t0=0.0)
    r.server_audio(0.5)      # abre o ciclo
    tap = LatencyTap(r, PONTO_DISPOSITIVO)
    asyncio.run(run_test(
        tap,
        frames_to_send=[OutputAudioRawFrame(audio=b"\x00" * 64,
                                            sample_rate=16000, num_channels=1)],
    ))
    r.close(at=1.0)
    assert "device_first_audio" not in r.ciclos[0].marcas


def test_ponto_invalido_falha_ALTO_e_nao_vira_tap_mudo():
    with pytest.raises(ValueError):
        LatencyTap(_rec(), "pos_qualquer_coisa")


# ------------------------------------------------------- a conta, e o contrato

def test_quantil_bate_com_a_conta_a_mao():
    assert lat._quantil([10], 0.5) == 10
    assert lat._quantil([10, 20], 0.5) == 15
    assert lat._quantil([10, 20, 30], 0.5) == 20
    assert lat._quantil([10, 20, 30, 40], 0.9) == 37
    assert lat._quantil([], 0.5) is None


def test_o_orcamento_NOMEIA_a_parcela_que_nao_mede():
    """C-F3-4: omitir a parcela faria o total parecer menor do que é, e total
    menor é justamente o incentivo que esta fase existe para neutralizar."""
    cic = {0: {"vad_user_stopped": 0, "server_first_audio": 900,
               "device_first_audio": 950, "bot_stopped": 3000}}
    orc = lat.orcamento(lat.distribuicoes(cic))
    assert orc["nao_medido"]["nome"] == "buffer_do_dispositivo"
    assert orc["soma_das_medianas_ms"] == 950
    assert orc["alvo_ms"] == 1200


def test_o_piso_do_observador_NAO_entra_no_orcamento():
    """Ele é o atraso do Silero em PERCEBER, não uma parcela do caminho.

    Quem decide o fim do turno é o VAD do servidor do Gemini (`settings.vad`
    fica `None`, logo `_vad_disabled` é falso, logo `activity_end` nunca é
    enviado). Somar `stop_secs` ao orçamento sugeriria que cortá-lo compraria
    latência — e não compra.
    """
    assert "piso_do_observador" not in lat.ORCAMENTO
    assert any(n == "piso_do_observador" for n, *_ in lat.ETAPAS)


def test_TODA_etapa_do_codigo_existe_no_CHECK_do_banco():
    """O contrato do código e o do schema são o mesmo, ou um deles mente.

    Uma etapa nomeada em `ETAPAS` e ausente do CHECK produziria coluna vazia
    para sempre, sem erro nenhum, porque a marca nunca seria inserida.
    """
    sql = (MIGRATIONS / "0014_latency.sql").read_text(encoding="utf-8")
    bloco = re.search(r"stage\s+TEXT NOT NULL CHECK \(stage IN \((.*?)\n    \)\)",
                      sql, re.S)
    assert bloco, "o CHECK de `stage` mudou de forma; este teste ficou cego"
    permitidos = set(re.findall(r"'([a-z_]+)'", bloco.group(1)))
    usados = {m for _, ini, fim, _ in lat.ETAPAS for m in (ini, fim)}
    assert usados <= permitidos, f"fora do CHECK: {usados - permitidos}"


def test_o_banco_RECUSA_uma_etapa_inventada():
    c = connect(pathlib.Path(tempfile.mkdtemp()) / "t.db")
    migrate(c, MIGRATIONS)
    sid = c.execute("INSERT INTO sessions (started_at, agenda, status) "
                    "VALUES (?,'{}','completed')", (now(),)).lastrowid
    rid = c.execute(
        "INSERT INTO latency_runs (session_id, backend, server_vad, "
        "keepalive_mixer, created_at) VALUES (?,'x',1,1,?)",
        (sid, now())).lastrowid
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO latency_marks (run_id, cycle_idx, stage, t_ms) "
                  "VALUES (?,0,'etapa_que_eu_inventei',10)", (rid,))


def test_a_mesma_etapa_duas_vezes_no_mesmo_ciclo_e_REJEITADA(con):
    """A UNIQUE do banco espelha o "primeira ocorrência vence" do coletor.

    Sem ela, um bug futuro no coletor apareceria como mediana andando sozinha
    entre duas leituras do mesmo dado.
    """
    sid = con.execute("INSERT INTO sessions (started_at, agenda, status) "
                      "VALUES (?,'{}','completed')", (now(),)).lastrowid
    rid = con.execute(
        "INSERT INTO latency_runs (session_id, backend, server_vad, "
        "keepalive_mixer, created_at) VALUES (?,'x',1,1,?)",
        (sid, now())).lastrowid
    con.execute("INSERT INTO latency_marks (run_id, cycle_idx, stage, t_ms) "
                "VALUES (?,0,'server_first_audio',10)", (rid,))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO latency_marks (run_id, cycle_idx, stage, t_ms)"
                    " VALUES (?,0,'server_first_audio',99)", (rid,))


# ------------------------------------------------------------------ C-F3-12

def _run_falso(**over) -> dict:
    base = dict(git_commit="aaa", backend="gemini_live", model="m", voice="Charon",
                language="de-DE", in_device="USB CAMERA", in_host_api="Windows WASAPI",
                in_sample_rate=48000, out_device="JBL", out_host_api="MME",
                out_sample_rate=44100, out_channels=1, pipeline_sample_rate=16000,
                vad_start_secs=0.2, vad_stop_secs=0.28, vad_confidence=0.5,
                server_vad=1, keepalive_mixer=1)
    base.update(over)
    return base


def test_commit_diferente_CONTINUA_comparavel():
    """Mudar de commit é o ponto de comparar. Se invalidasse, nada compararia."""
    pode, difs = lat.comparaveis(_run_falso(), _run_falso(git_commit="bbb"))
    assert pode and difs == []


def test_trocar_a_VOZ_invalida_a_comparacao():
    pode, difs = lat.comparaveis(_run_falso(), _run_falso(voice="Puck"))
    assert not pode and difs == ["voice"]


def test_trocar_o_HOST_API_da_saida_invalida_a_comparacao():
    """É o bloco 3 inteiro: MME contra WASAPI são duas medições, não uma."""
    pode, difs = lat.comparaveis(
        _run_falso(), _run_falso(out_host_api="Windows WASAPI"))
    assert not pode and difs == ["out_host_api"]


# ---------------------------------------------------------- ida e volta no banco

def test_grava_e_le_de_volta_o_MESMO_numero(con, tmp_path):
    sid = con.execute("INSERT INTO sessions (started_at, agenda, status) "
                      "VALUES (?,'{}','completed')", (now(),)).lastrowid
    record = ConversationRecord(
        backend="gemini_live", model="m", started_at=now(), duration_s=60,
        user_audio_path=tmp_path / "u.wav",
        latency=LatencyRun(
            git_commit="d698ad4", model="m", voice="Charon", language="de-DE",
            in_device="USB CAMERA", in_host_api="Windows WASAPI",
            in_sample_rate=48000, out_device="JBL", out_host_api="MME",
            out_sample_rate=44100, out_channels=1, pipeline_sample_rate=16000,
            vad_start_secs=0.2, vad_stop_secs=0.28, vad_confidence=0.5,
            server_vad=True, keepalive_mixer=True,
            marks=[(0, "vad_user_stopped", 0),
                   (0, "server_first_audio", 900),
                   (0, "device_first_audio", 950),
                   (0, "bot_stopped", 3000),
                   (1, "vad_user_stopped", 10000),
                   (1, "server_first_audio", 11100),
                   (1, "device_first_audio", 11160),
                   (1, "bot_stopped", 14000)]),
    )
    rid = lat.save_latency(con, sid, record)
    assert rid is not None

    cic = lat.ciclos(con, rid)
    assert len(cic) == 2
    d = {x.nome: x for x in lat.distribuicoes(cic)}
    assert d["rede_e_modelo"].valores == [900, 1100]
    assert d["rede_e_modelo"].mediana == 1000
    assert d["fila_de_saida"].valores == [50, 60]

    run = lat.carregar_run(con, rid)
    assert run["git_commit"] == "d698ad4"
    assert run["out_host_api"] == "MME"
    assert run["server_vad"] == 1


def test_o_relatorio_RENDERIZA_e_mostra_a_parcela_NAO_MEDIDA(tmp_path, monkeypatch):
    """O caminho onde um erro passaria despercebido é o da impressão.

    Os cálculos têm teste; a tabela não tinha, e uma exceção no `report` só
    apareceria com a sessão real já gasta. Este teste roda o comando de ponta a
    ponta contra um banco temporário.
    """
    from typer.testing import CliRunner

    from tutor.cli.latency import app as latency_app
    from tutor.config import get_settings

    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    get_settings.cache_clear()
    try:
        c = connect(tmp_path / "t.db")
        migrate(c, MIGRATIONS)
        sid = c.execute("INSERT INTO sessions (started_at, agenda, status) "
                        "VALUES (?,'{}','completed')", (now(),)).lastrowid
        rec = ConversationRecord(
            backend="gemini_live", model="m", started_at=now(), duration_s=60,
            user_audio_path=tmp_path / "u.wav",
            latency=LatencyRun(
                git_commit="abc1234", model="m", voice="Charon", language="de-DE",
                in_device="USB CAMERA", in_host_api="Windows WASAPI",
                in_sample_rate=48000, out_device="JBL", out_host_api="MME",
                out_sample_rate=44100, out_channels=1, pipeline_sample_rate=16000,
                vad_start_secs=0.2, vad_stop_secs=0.28, vad_confidence=0.5,
                server_vad=True, keepalive_mixer=True,
                marks=[(0, "vad_user_stopped", 0),
                       (0, "vad_user_stopped_decided", 280),
                       (0, "server_first_audio", 900),
                       (0, "device_first_audio", 950),
                       (0, "bot_stopped", 3000)]),
        )
        lat.save_latency(c, sid, rec)
        c.commit()

        r = CliRunner().invoke(latency_app, ["report"])
        assert r.exit_code == 0, r.output
        assert "buffer_do_dispositivo" in r.output
        assert "NÃO MEDIDA" in r.output
        # O host API da saída tem de aparecer: é o que o bloco 3 vai mudar, e
        # um relatório que o esconde deixaria comparar MME com WASAPI sem aviso.
        assert "MME" in r.output
        assert "abc1234" in r.output

        j = CliRunner().invoke(latency_app, ["report", "--json"])
        assert j.exit_code == 0, j.output
        assert '"rede_e_modelo"' in j.output
    finally:
        get_settings.cache_clear()


def test_o_proxy_IGNORA_a_abertura_da_sessao(con):
    """A tutora abre a conversa sem ninguém ter falado antes.

    Aquele turno não tem fim de fala anterior. Contá-lo com âncora zero daria
    um delta gigante (o instante da abertura inteiro) e puxaria a mediana para
    cima; contá-lo com delta zero puxaria para baixo. Ele simplesmente não tem
    latência para medir, e sai.
    """
    sid = con.execute("INSERT INTO sessions (started_at, agenda, status) "
                      "VALUES (?,'{}','completed')", (now(),)).lastrowid
    for i, (a, b) in enumerate([(1000, 2000), (5000, 6000)]):
        con.execute("INSERT INTO vad_segments (session_id, idx, t_start_ms, "
                    "t_end_ms) VALUES (?,?,?,?)", (sid, i, a, b))
    for i, (sp, t) in enumerate([("tutor", 100),      # abertura, sem âncora
                                 ("tutor", 2900),     # depois do 1º segmento
                                 ("tutor", 6800)]):   # depois do 2º
        con.execute("INSERT INTO session_turns (session_id, idx, speaker, "
                    "text_live, started_ms, created_at) VALUES (?,?,?,'x',?,?)",
                    (sid, i, sp, t, now()))
    pares = lat.proxy_pre_instrumentacao(con, sid)
    assert [d for _, _, d in pares] == [900, 800]


def test_backend_sem_latencia_nao_inventa_uma_linha(con, tmp_path):
    """`AssembledBackend` ainda não existe e vai nascer sem instrumentação.

    Ele não pode gravar uma rodada de zeros — zero é um número, e um número
    falso aqui contamina a mediana da fase inteira.
    """
    sid = con.execute("INSERT INTO sessions (started_at, agenda, status) "
                      "VALUES (?,'{}','completed')", (now(),)).lastrowid
    record = ConversationRecord(backend="outro", model="m", started_at=now(),
                                duration_s=1, user_audio_path=tmp_path / "u.wav")
    assert lat.save_latency(con, sid, record) is None
    assert con.execute("SELECT COUNT(*) FROM latency_runs").fetchone()[0] == 0
