"""Sandbox — o aluno simulado conversa com a tutora, e nada disso encosta no Bruno.

Os dois testes que importam de verdade estão aqui, e cada um guarda um desastre
diferente:

* **`test_sessao_de_sandbox_nao_e_avaliavel`** — se uma sessão minha algum dia
  virar avaliável, `gramatica.julgar()` fecharia os vereditos pendentes das
  sessões REAIS dele contando os erros de uma conversa que nunca existiu. É o
  F6.28 (sessões 16/17) com outro gatilho.
* **`test_audio_do_usuario_NAO_e_gravado`** — o caminho concreto por onde isso
  aconteceria, medido no wheel antes de existir.
"""

from __future__ import annotations

import asyncio
import pathlib

import pytest

from tutor.config import get_settings
from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "sandbox.db")
    db.migrate(c, MIGR)
    return c


def _sessao_de_sandbox(c, sid=1, *, turnos=6):
    """Uma sessão de sandbox completa, como o backend de texto a deixa."""
    c.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status,
                                 formato, formato_versao, backend, audio_path)
           VALUES (?, '2026-09-08T10:00:00', 400, '{}', 'completed',
                   'livre', 1, 'gemini_live_texto', NULL)""", (sid,))
    for i in range(turnos):
        c.execute(
            """INSERT INTO session_turns (session_id, idx, speaker, text_live,
                                          started_ms, created_at)
               VALUES (?, ?, ?, 'Guten Tag, wie geht es dir', ?, 'x')""",
            (sid, i, "user" if i % 2 else "tutor", i * 1000))
    c.commit()          # e ZERO vad_segments, de propósito
    return sid


# ============================================ o portão: não é avaliável, e é duplo
def test_sessao_de_sandbox_nao_e_avaliavel(con):
    """DOIS portões independentes, e as duas asserções são obrigatórias.

    Afrouxar um deixa o outro de pé. Uma asserção só faria a proteção parecer
    testada quando metade dela poderia sumir sem sintoma.
    """
    from tutor.evaluator import runner as ER

    sid = _sessao_de_sandbox(con)

    # portão 1: `audio_path` NULL
    with pytest.raises(ValueError) as e1:
        ER._audio(con, sid)
    assert "áudio" in str(e1.value).lower()

    # portão 2: zero `vad_segments`
    with pytest.raises(ER.SessaoNaoAvaliavel):
        ER._exige_avaliavel(con, sid)


def test_avaliar_e_orcar_RECUSAM_a_sessao_de_sandbox(con):
    """Ponta a ponta pelas funções públicas, não só pelos privados.

    É o caminho que a GUI e a CLI oferecem, e é onde o F6.28 realmente
    aconteceu: `avaliar()` chegou ao fim sem levantar, marcou `evaluated` e
    fabricou dois vereditos sobre sessões anteriores.
    """
    from tutor.evaluator import runner as ER

    sid = _sessao_de_sandbox(con)
    settings = get_settings()
    tmp = pathlib.Path(con.execute("PRAGMA database_list").fetchone()[2]).parent
    for fn in (ER.orcar, ER.avaliar):
        with pytest.raises((ValueError, ER.SessaoNaoAvaliavel)):
            fn(con, sid, settings, tmp=tmp)

    # E o estado não foi sujo pela tentativa: continua `completed`, nunca
    # `evaluated`. Uma recusa que já tivesse escrito seria pior que nenhuma.
    assert con.execute(
        "SELECT status FROM sessions WHERE id=?", (sid,)).fetchone()[0] \
        == "completed"


# ================================================ a armadilha do buffer de áudio
def test_audio_do_usuario_NAO_e_gravado(tmp_path):
    """O `AudioBufferProcessor` FABRICA áudio de usuário, e isto prova rodando.

    `_sync_buffer_to_position` (`audio_buffer_processor.py:283-286`) preenche o
    buffer do usuário com silêncio para casar com o do bot sempre que chega
    áudio do bot e ninguém está falando. Numa sessão sem microfone, o
    `user_audio` entregue ao handler é **não vazio, de silêncio puro**.

    Gravá-lo daria um `user_raw.wav` com `bytes_written > 0` que PASSARIA no
    portão D-1 de `live_backend.py:786` e faria `evaluator/runner._audio`
    ACEITAR a sessão — o desastre das 16/17 reconstruído de propósito.

    Este teste falha no dia em que alguém "consertar" o handler para gravar os
    dois lados.
    """
    from pipecat.processors.audio.audio_buffer_processor import (
        AudioBufferProcessor,
    )

    from tutor.voice.live_backend import PIPELINE_SAMPLE_RATE

    # O alvo é o MECANISMO, não um caminho ponta a ponta. Rodar o pipeline
    # inteiro exigiria um `TaskManager` e passaria ou falharia por meia dúzia de
    # razões diferentes; aqui a afirmação do comentário de `texto_backend` é
    # exercida diretamente, e só ela.
    buf = AudioBufferProcessor(sample_rate=PIPELINE_SAMPLE_RATE, num_channels=1,
                               buffer_size=0, enable_turn_audio=False,
                               auto_start_recording=True)

    # O estado de uma sessão sem microfone: só o buffer do bot tem bytes.
    assert len(buf._user_audio_buffer) == 0
    buf._bot_audio_buffer.extend(b"\x01\x02" * 800)

    # É esta chamada que `process_frame` faz em `audio_buffer_processor.py:284`
    # sempre que chega áudio do bot e `_user_speaking` é falso — o que, sem
    # microfone, é SEMPRE.
    buf._sync_buffer_to_position(buf._user_audio_buffer,
                                 len(buf._bot_audio_buffer))

    # A ARMADILHA, medida: o usuário nunca falou e mesmo assim há bytes.
    assert len(buf._user_audio_buffer) > 0, (
        "o wheel mudou de comportamento — reveja o comentário de "
        "`texto_backend._on_track_audio_data` antes de simplificá-lo, porque "
        "ele afirma que este preenchimento acontece")
    assert set(buf._user_audio_buffer) == {0}, "deveria ser silêncio puro"
    assert len(buf._user_audio_buffer) == len(buf._bot_audio_buffer), (
        "o preenchimento casa o tamanho dos dois — é isso que faria um "
        "`user_raw.wav` do tamanho da sessão inteira, todo silêncio")

    # E a chamada de verdade está mesmo no ramo do áudio do BOT — não é um
    # método órfão que eu invoquei à mão para provar o que quisesse.
    import inspect
    fonte = inspect.getsource(AudioBufferProcessor)
    ramo = fonte[fonte.index("elif isinstance(frame, OutputAudioRawFrame):"):]
    ramo = ramo[:ramo.index("self._bot_audio_buffer.extend")]
    assert "_sync_buffer_to_position(" in ramo, (
        "o preenchimento saiu do ramo do áudio do bot — o comentário de "
        "`texto_backend._on_track_audio_data` precisa ser reescrito")
    assert "self._user_audio_buffer" in ramo


def test_o_backend_de_texto_NAO_escreve_user_raw_wav(tmp_path):
    """A consequência do teste acima, no código que importa."""
    import ast
    import inspect

    from tutor.voice import texto_backend as TB

    fonte = inspect.getsource(TB)

    # A asserção é sobre o CÓDIGO, não sobre o texto do arquivo: os comentários
    # e docstrings deste módulo CITAM `user_raw.wav` de propósito, para explicar
    # por que ele não é escrito. Procurar a string crua acusaria a explicação do
    # conserto como se fosse o defeito — o mesmo motivo de `sem_comentario`
    # existir em `test_quem_encerra.py`.
    #
    # Percorrer a AST é mais forte que tirar comentário com regex: um literal só
    # é literal se o parser disser que é.
    literais = {n.value for n in ast.walk(ast.parse(fonte))
                if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    curtos = {s for s in literais if len(s) < 80}
    assert "user_raw.wav" not in curtos, (
        "o backend de texto está escrevendo áudio do usuário — o silêncio "
        "fabricado pelo AudioBufferProcessor passaria no portão D-1")
    assert "bot_raw.wav" in curtos, "o áudio dela é evidência e tem de ser gravado"

    assert "user_audio_path=None" in fonte
    assert "vad_segments=[]" in fonte


# ================================================== a injeção do turno do aluno
class _ServicoFalso:
    """Um destino que só registra o que chegou. Sem API, sem websocket."""

    def __init__(self):
        self.frames = []


@pytest.mark.parametrize("mecanismo", ["realtime", "append"])
def test_o_injetor_emite_DOWNSTREAM_o_frame_do_mecanismo(mecanismo):
    """O injetor empurra para baixo — em direção ao serviço, não ao agregador.

    Os dois mecanismos são verificados porque trocar de um para o outro é a
    manobra prevista se o primário não disparar inferência de verdade, e uma
    troca para um caminho não testado não é fallback, é aposta.
    """
    from pipecat.frames.frames import InputTextRawFrame, LLMMessagesAppendFrame

    from tutor.voice.texto_backend import InjetorDeTurno

    inj = InjetorDeTurno(mecanismo)
    empurrados = []

    async def _push(frame, direction):
        empurrados.append((frame, direction))

    inj.push_frame = _push
    asyncio.run(inj.injetar("Ich war gestern im Büro."))

    assert len(empurrados) == 1
    frame, direction = empurrados[0]
    assert direction.name == "DOWNSTREAM"
    esperado = {"realtime": InputTextRawFrame,
                "append": LLMMessagesAppendFrame}[mecanismo]
    assert isinstance(frame, esperado)


def test_o_agregador_de_usuario_CONSOME_o_frame_do_fallback():
    """O achado do wheel que decide a POSIÇÃO do injetor, travado como teste.

    `LLMUserAggregator.process_frame` trata `LLMMessagesAppendFrame`
    (`llm_response_universal.py:799-800`) e chama `push_context_frame()`, que
    cai no ramo morto de `_handle_context` (`llm.py:953-967`) — o que só ajusta
    o contexto e **não pede inferência**. Enfileirar esse frame na cabeça do
    pipeline seria engolido em silêncio, e o turno 2 nunca aconteceria.

    Se o pipecat mudar isso, este teste quebra e o comentário de
    `texto_backend` precisa ser reescrito em vez de continuar afirmando o que
    não vale mais.
    """
    import inspect

    from pipecat.processors.aggregators import llm_response_universal as LRU

    fonte = inspect.getsource(LRU.LLMUserAggregator)
    assert "LLMMessagesAppendFrame" in fonte, (
        "o agregador de usuário não trata mais o frame do fallback — a posição "
        "do InjetorDeTurno precisa ser reavaliada")


def test_o_injetor_reencaminha_tudo_o_que_recebe():
    """Um processador que não empurra trava o pipeline. Sempre."""
    import inspect

    from tutor.voice.texto_backend import FimDeTurnoTap, InjetorDeTurno

    for cls in (InjetorDeTurno, FimDeTurnoTap):
        fonte = inspect.getsource(cls.process_frame)
        assert "await self.push_frame(frame, direction)" in fonte, (
            f"{cls.__name__} não reencaminha e travaria o pipeline")


# ========================================================== os NAO_CALIBRADO
def test_os_numeros_nao_calibrados_estao_declarados():
    from tutor.voice import texto_backend as TB

    fonte = pathlib.Path(TB.__file__).read_text(encoding="utf-8")
    i = fonte.index("QUIESCENCIA_S = ")
    assert "NAO_CALIBRADO" in fonte[max(0, i - 900):i]


def test_o_backend_nao_importa_devices():
    """Uma sessão de sandbox não pode falhar por causa de áudio que ela não usa."""
    import inspect

    from tutor.voice import texto_backend as TB

    assert "from tutor.voice import devices" not in inspect.getsource(TB)
    assert "devices.resolve" not in inspect.getsource(TB)


def test_o_backend_de_texto_e_um_ConversationBackend():
    from tutor.voice.interfaces import ConversationBackend
    from tutor.voice.texto_backend import LiveTextoBackend

    assert issubclass(LiveTextoBackend, ConversationBackend)
    # O `name` é o que `persist.create_session` grava em `sessions.backend`, e
    # é por ele que `v_experimento` (migration 0060) exclui a sessão.
    from tutor.session import experimento as X
    assert LiveTextoBackend.name != X.BACKEND_DE_VOZ


# ==================================== a CLI nunca encosta no banco do Bruno
def test_con_sandbox_LEVANTA_em_vez_de_cair_para_o_banco_do_bruno(tmp_path,
                                                                  monkeypatch):
    """O fallback silencioso é o acidente que este desenho inteiro previne.

    Se `_con()` caísse para `settings.db_path` quando a cópia não existe, uma
    sessão de sandbox escreveria `production_events('targeted')` no banco dele
    ANTES do primeiro turno (`persist.py:81-86`) e empurraria itens reais para
    fora da próxima pauta — sem erro nenhum, e sem ninguém perceber.
    """
    import typer

    from tutor.cli import sandbox as S

    monkeypatch.setenv("TUTOR_SANDBOX_DIR", str(tmp_path / "vazio"))
    with pytest.raises(typer.Exit):
        S._con()


def test_a_cli_de_sandbox_nunca_abre_o_db_path_do_bruno(tmp_path, monkeypatch):
    """Com a cópia no lugar, nenhuma conexão vai para o banco dele.

    `db.connect` é interceptado e levanta se alguém pedir `settings.db_path` —
    o que é mais forte que conferir o mtime depois: pega a INTENÇÃO, mesmo que
    a conexão fosse só de leitura.
    """
    from tutor.cli import sandbox as S
    from tutor.config import get_settings
    from tutor.state import db as DB

    raiz = tmp_path / "sandbox"
    raiz.mkdir()
    (raiz / "sessions").mkdir()
    copia = raiz / "tutor.db"
    c = DB.connect(copia)
    DB.migrate(c, MIGR)
    c.close()

    monkeypatch.setenv("TUTOR_SANDBOX_DIR", str(raiz))
    proibido = get_settings().db_path
    real = DB.connect

    def _guarda(caminho, *a, **k):
        if pathlib.Path(caminho) == proibido:
            raise AssertionError(
                f"a CLI de sandbox abriu o banco do Bruno: {caminho}")
        return real(caminho, *a, **k)

    monkeypatch.setattr(DB, "connect", _guarda)
    monkeypatch.setattr(S.db, "connect", _guarda)

    settings, con = S._con()
    assert settings.db_path == copia
    assert settings.sessions_dir == raiz / "sessions"
    # e o singleton NÃO foi mutado: o banco do Bruno continua sendo o default
    # de quem chamar `get_settings()` depois.
    assert get_settings().db_path == proibido


def test_say_com_processo_morto_NAO_escreve_pedido(tmp_path, monkeypatch):
    """Escrever um pedido que ninguém vai ler é a falha silenciosa a evitar.

    E os três estados são distinguíveis, como manda a lição do
    `_print_estado_apos_sinal` (`cli/session.py:473-514`): a mensagem antiga
    afirmava duas coisas e as duas eram falsas.
    """
    import typer

    from tutor.cli import sandbox as S
    from tutor.state import db as DB

    raiz = tmp_path / "sandbox"
    raiz.mkdir()
    sdir = raiz / "sessions" / "00001"
    sdir.mkdir(parents=True)
    c = DB.connect(raiz / "tutor.db")
    DB.migrate(c, MIGR)
    c.close()
    monkeypatch.setenv("TUTOR_SANDBOX_DIR", str(raiz))

    # estado 1: nunca iniciado (sem `sandbox.pid`)
    assert S._processo()["estado"] == "nunca_iniciado"
    with pytest.raises(typer.Exit):
        S.say("Guten Tag")
    assert not (sdir / "turno.control").exists(), (
        "escreveu um pedido sem sessão nenhuma para lê-lo")

    # estado 2: pid presente, processo morto
    (raiz / "sandbox.pid").write_text(
        '{"pid": 999999, "create_time": 1.0}', encoding="utf-8")
    assert S._processo()["estado"] == "morto"
    with pytest.raises(typer.Exit):
        S.say("Guten Tag")
    assert not (sdir / "turno.control").exists(), (
        "escreveu um pedido para um processo morto")


def test_o_teto_de_turnos_default_esta_declarado_nao_calibrado():
    from tutor.session import sandbox_runner as SB

    fonte = pathlib.Path(SB.__file__).read_text(encoding="utf-8")
    for nome in ("TIMEOUT_ABERTURA_S", "MAX_TURNOS"):
        i = fonte.index(f"{nome} = ")
        assert "NAO_CALIBRADO" in fonte[max(0, i - 1200):i], (
            f"{nome} não declara que não é calibrado")


def test_o_start_declara_o_custo_ANTES_e_exige_confirmacao():
    """O número vai dentro do botão, nunca depois do gasto."""
    import inspect

    from tutor.cli import sandbox as S

    fonte = inspect.getsource(S.start)
    i_custo = fonte.index("_CUSTO.format")
    i_popen = fonte.index("subprocess.Popen")
    assert i_custo < i_popen, "o custo é impresso DEPOIS de lançar o processo"
    assert "typer.confirm" in fonte[i_custo:i_popen], (
        "não há confirmação entre declarar o custo e gastá-lo")
    # e o texto diz de quem é a cota
    assert "MESMA cota da Live API das sessões do Bruno" in S._CUSTO
    assert "quem perde a sessão SEGUINTE é o Bruno" in S._CUSTO


def test_o_end_diz_que_a_sessao_NAO_e_avaliavel():
    """A recusa é declarada, não descoberta."""
    import inspect

    from tutor.cli import sandbox as S

    fonte = inspect.getsource(S.end)
    assert "NÃO é avaliável" in fonte
    assert "_exige_avaliavel" in fonte and "_audio" in fonte
    # e a ressalva da persona, que é o que impede alguém de ler a quota destas
    # sessões como pedagogia
    assert "não significam" in fonte or "nada como pedagogia" in fonte


def test_o_transcript_de_sandbox_e_SEMPRE_revelado():
    """A cegueira existe para o Bruno não estudar as respostas antes da sessão
    dele. Eu escrevi o alemão; não há do que proteger."""
    import inspect

    from tutor.cli import sandbox as S

    fonte = inspect.getsource(S.transcript)
    assert "reveal" not in fonte.replace("revelada", ""), (
        "o transcript de sandbox ganhou uma flag de cegueira sem motivo")


# ======================================================== F5.19, outra vez
def test_a_deteccao_de_processo_vivo_NAO_decodifica_a_saida_do_tasklist(
        tmp_path, monkeypatch):
    """O F5.19 renasceu dentro do `sandbox.py`, e este teste o mata.

    Lá: `tasklist` com `text=True` mandava decodificar a saída do console
    (codepage 850) com a locale (cp1252); o `ü` de «ausgeführt» levantava
    `UnicodeDecodeError`, o `except Exception` engolia, e o caminho seguro
    respondia «o Anki está aberto» com o Anki fechado — `tutor anki sync`
    ficou impossível por seis dias, com uma mensagem mandando fechar um
    programa que não estava aberto.

    Aqui o preço seria outro e pior: `_vivo()` respondendo «morto» sobre uma
    sessão VIVA faria `say` recusar no meio de uma conversa já paga, e o
    orçamento em turnos não devolve o que foi gasto.

    O conserto não é acertar o codepage — é **não decodificar**. A pergunta
    («este pid aparece na saída?») se responde em bytes. Por isso o teste é
    sobre o MECANISMO: a chamada não pode pedir texto.
    """
    import ast
    import inspect
    import json
    import textwrap

    from tutor.cli import sandbox as S

    # A varredura é por AST, e não por texto: o comentário que EXPLICA o
    # defeito cita `text=True` por extenso, e um teste que casasse texto cru
    # falharia sobre a própria explicação. Foi o que aconteceu na primeira
    # versão deste teste — a mesma armadilha do teste do `user_raw.wav`.
    arvore = ast.parse(textwrap.dedent(inspect.getsource(S._processo)))
    chamadas = [n for n in ast.walk(arvore)
                if isinstance(n, ast.Call)
                and "run" in ast.dump(n.func)]
    assert chamadas, "sumiu a chamada de processo em `_processo`"
    for c in chamadas:
        nomes = {k.arg for k in c.keywords}
        assert "text" not in nomes and "encoding" not in nomes, (
            "voltou a decodificação da saída do `tasklist`. Ele responde no "
            "codepage do console (850), e decodificar com a locale (cp1252) "
            "explode na linha de «nenhuma tarefa» do Windows alemão. A "
            "pergunta é «este pid aparece?», e ela se responde em bytes. "
            "Ver F5.19.")

    # E o comportamento, nas DUAS direções — porque o defeito do F5.19 só
    # errava para um lado, e foi por isso que ninguém o viu por seis dias.
    monkeypatch.setenv("TUTOR_SANDBOX_DIR", str(tmp_path))
    pid_file = tmp_path / "sandbox.pid"

    pid_file.write_text(json.dumps({"pid": 999999, "create_time": 0.0}),
                        encoding="utf-8")
    assert S._processo()["estado"] == "morto"

    import os
    pid_file.write_text(json.dumps({"pid": os.getpid(), "create_time": 0.0}),
                        encoding="utf-8")
    assert S._processo()["estado"] == "vivo", (
        "disse «morto» sobre o processo que está rodando este teste — é "
        "exatamente a direção que derruba uma sessão paga no meio")


def test_o_registrador_de_frames_e_OPT_IN_e_reencaminha_tudo(tmp_path,
                                                             monkeypatch):
    """O log de frames existe para achar a causa da duplicação — e só liga
    quando `TUTOR_SANDBOX_FRAMELOG` está setado. Uma sessão normal não escreve
    `frames.jsonl` e o processador nem entra no pipeline."""
    import inspect

    from tutor.voice import texto_backend as TB

    monkeypatch.delenv(TB.FRAMELOG_ENV, raising=False)
    assert TB._framelog_ligado() is False
    for v in ("1", "true", "sim", "x"):
        monkeypatch.setenv(TB.FRAMELOG_ENV, v)
        assert TB._framelog_ligado() is True
    for v in ("0", "false", "no", ""):
        monkeypatch.setenv(TB.FRAMELOG_ENV, v)
        assert TB._framelog_ligado() is False

    # reencaminha tudo — um processador que não empurra trava o pipeline
    assert "await self.push_frame(frame, direction)" in \
        inspect.getsource(TB.RegistradorDeFrames.process_frame)

    # e a inserção no pipeline é condicional ao env
    fonte = inspect.getsource(TB.LiveTextoBackend.converse)
    assert "if _framelog_ligado():" in fonte


def test_dizer_ESPERA_a_resposta_anterior_fechar_antes_de_injetar():
    """O gatilho medido da duplicação: injetar um turno enquanto a resposta
    anterior ainda transmite. `dizer()` tem de segurar até `fim` ser setado."""
    from tutor.voice.texto_backend import FimDeTurnoTap, LiveTextoBackend
    from tutor.voice.processors import TranscriptCollector

    async def cenario():
        be = LiveTextoBackend(api_key="x")
        be._fim = FimDeTurnoTap()
        be._transcripts = TranscriptCollector()
        injetado = []

        class _Inj:
            async def injetar(self, texto):
                injetado.append(texto)

        be._injetor = _Inj()
        be._fim.fim.clear()          # uma resposta está "aberta"

        tarefa = asyncio.create_task(be.dizer("Ich war im Buero.", timeout_s=5))
        await asyncio.sleep(0.1)
        assert injetado == [], "injetou com a resposta anterior ainda aberta"

        be._fim.fim.set()            # a resposta anterior fechou
        await asyncio.sleep(0.1)
        assert injetado == ["Ich war im Buero."], "não injetou depois do fim"

        tarefa.cancel()
        with contextlib.suppress(BaseException):
            await tarefa

    import contextlib
    asyncio.run(cenario())


def test_a_duplicacao_de_turno_esta_DECLARADA_com_a_causa_medida_e_o_leitor_a_desconta():
    """A causa foi medida no swarm de 2026-09-08 (`RegistradorDeFrames`): é a
    (b), `flush_bot` juntando dois conjuntos de fragmentos sem `TTSStoppedFrame`
    entre eles. O gatilho de injeção-no-meio está fechado em `dizer()`; o caso
    do round-trip de `objectives_met` continua **marcado, não apagado**.

    Este teste exige as duas pontas — a declaração no backend e o desconto no
    leitor. Uma sem a outra é o defeito voltando em silêncio.
    """
    import pathlib as _p

    from tutor.voice import texto_backend as TB

    fonte = _p.Path(TB.__file__).read_text(encoding="utf-8")
    assert "DUPLICACAO_APOS_FERRAMENTA" in fonte, (
        "sumiu a declaração da duplicação de turno")
    assert "marcar, não apagar" in fonte, (
        "a declaração perdeu o contrato: o resíduo (round-trip de "
        "`objectives_met`) é marcado, nunca deduplicado na gravação")
    # e a guarda de dizer() que fecha o gatilho de injeção
    assert "self._fim.fim.is_set()" in fonte and "antes de injetar" in fonte, (
        "sumiu a guarda de `dizer()` que espera a resposta anterior fechar "
        "antes de injetar o próximo turno")

    # E o leitor tem de descontar de verdade, não só saber do defeito.
    import sys
    raiz = _p.Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(raiz / "scripts"))
    from sonda_consolidar import _duplicado                # noqa: PLC0415

    texto = ("Das Tagesziel steht! Du hast gerade sehr fluessig erzaehlt, und "
             "das war wirklich schoen zu hoeren, sag mal weiter. ") * 2
    assert _duplicado(texto), "o leitor deixou passar um turno duplicado"
    assert not _duplicado(texto[:len(texto) // 2]), "acusou um turno normal"
    assert not _duplicado("Korrekt. Aufgabe 2: Ich komme morgen."), (
        "acusou um turno curto de drill")
