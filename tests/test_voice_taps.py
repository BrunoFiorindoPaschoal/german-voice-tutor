"""Os dois pontos onde a primeira sessão real falhou em silêncio.

Ambos os testes rodam frames por um pipeline de verdade (`pipecat.tests.utils`),
não por chamada direta ao método — o que falhou na sessão 1 foi exatamente o
comportamento *dentro* do pipeline.
"""

from __future__ import annotations

import asyncio

import tutor.compat  # noqa: F401  — antes do Pipecat
from pipecat.frames.frames import (
    AggregationType,
    LLMContextFrame,
    LLMRunFrame,
    TranscriptionFrame,
    TTSStoppedFrame,
    TTSTextFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
)
from pipecat.processors.frame_processor import FrameDirection
from pipecat.tests.utils import SleepFrame, run_test

from tutor.voice.processors import TranscriptCollector, UserTranscriptTap


def test_tap_captura_o_aluno_upstream_e_reencaminha():
    """O transcript do aluno volta UPSTREAM do serviço da Live."""
    asyncio.run(_aluno_upstream())


async def _aluno_upstream():
    c = TranscriptCollector()
    tap = UserTranscriptTap(c)

    _, up = await run_test(
        tap,
        frames_to_send=[
            # Injeção UPSTREAM entra pelo fim do pipeline e corre com o
            # StartFrame, que vem pelo começo. Sem a espera, o frame chega antes
            # e é descartado ("StartFrame not received yet").
            SleepFrame(sleep=0.3),
            TranscriptionFrame(user_id="bruno", text="ich habe nach Hause gegangen",
                               timestamp=""),
        ],
        frames_to_send_direction=FrameDirection.UPSTREAM,
    )

    assert [u.text for u in c.user_utterances] == ["ich habe nach Hause gegangen"]
    assert c.bot_utterances == []
    # Reencaminhar não é detalhe: um tap que engole o frame trava o pipeline.
    assert any(isinstance(f, TranscriptionFrame) for f in up)


def test_tap_captura_o_tutor_downstream():
    """A fala do tutor sai DOWNSTREAM — só visível DEPOIS do serviço.

    É por isso que existem duas instâncias com o mesmo collector: uma única,
    em qualquer das duas posições, perde metade da conversa sem erro nenhum.
    """
    asyncio.run(_tutor_downstream())


async def _tutor_downstream():
    c = TranscriptCollector()
    tap = UserTranscriptTap(c)

    down, _ = await run_test(
        tap,
        frames_to_send=[
            _frag("Ach, du BIST"),
            _frag(" nach Hause"),
            _frag(" gegangen!"),
            TTSStoppedFrame(),
        ],
    )

    assert [u.text for u in c.bot_utterances] == ["Ach, du BIST nach Hause gegangen!"]
    assert c.user_utterances == []
    assert any(isinstance(f, TTSTextFrame) for f in down)


def _frag(texto: str) -> TTSTextFrame:
    """Um pedaço de fala do tutor, como o serviço o emite de fato."""
    return TTSTextFrame(text=texto, aggregated_by=AggregationType.SENTENCE)


def test_fragmentos_do_tutor_viram_um_turno_so():
    """A transcrição de SAÍDA não é agregada por frase (`llm.py:2022-2038`).

    Na sessão 5 uma pergunta da tutora virou 20 linhas de uma a três palavras, e
    a sessão inteira 92 linhas para 4 falas. O detector de recast do F1.5 precisa
    de pares (turno meu, turno dela) — com cacos, a métrica não significa nada.
    """
    asyncio.run(_remontagem())


async def _remontagem():
    c = TranscriptCollector()
    tap = UserTranscriptTap(c)

    await run_test(
        tap,
        frames_to_send=[
            _frag("Hast du eigentlich"), _frag(" schon mal"), _frag(" gebohrt?"),
            TTSStoppedFrame(),
            _frag("Ah, die Bremsen"), _frag(" hast du repariert!"),
            TTSStoppedFrame(),
        ],
    )

    assert [u.text for u in c.bot_utterances] == [
        "Hast du eigentlich schon mal gebohrt?",
        "Ah, die Bremsen hast du repariert!",
    ]


def test_fala_do_tutor_em_aberto_nao_some_no_ctrl_c():
    """Ctrl+C no meio da resposta, ou interrupção sem `TTSStoppedFrame`.

    É a fala que costuma carregar o recast da última coisa que eu disse.
    """
    asyncio.run(_aberto_no_fim())


async def _aberto_no_fim():
    c = TranscriptCollector()
    tap = UserTranscriptTap(c)

    await run_test(tap, frames_to_send=[_frag("Ah, das war"), _frag(" klug!")])

    assert c.bot_utterances == [], "não deveria fechar sozinho sem TTSStoppedFrame"
    c.close()
    assert [u.text for u in c.bot_utterances] == ["Ah, das war klug!"]


def test_llm_run_frame_produz_context_frame():
    """O portão que estava fechado na sessão 1.

    `GeminiLiveLLMService` descarta TODO áudio enquanto não recebe um
    `LLMContextFrame` — é ele que dispara `_create_initial_response` e libera
    `_ready_for_realtime_input`. Sem agregador no pipeline esse frame nunca
    nasce: microfone, VAD e gravação funcionam, e nada chega ao Gemini.

    Este teste prova a corrente inteira menos o serviço: `LLMRunFrame` entra,
    `LLMContextFrame` sai — que é o que o `llm` precisa receber.
    """
    asyncio.run(_run_frame_abre_o_portao())


async def _run_frame_abre_o_portao():
    aggregators = LLMContextAggregatorPair(LLMContext())

    down, _ = await run_test(
        Pipeline([aggregators.user()]),
        frames_to_send=[LLMRunFrame()],
    )

    assert any(isinstance(f, LLMContextFrame) for f in down)


def test_agregador_consome_o_transcript_do_aluno():
    """Por que `user_tap` fica DEPOIS de `aggregators.user()`.

    `LLMUserAggregator` trata `TranscriptionFrame` e não o reencaminha
    (`llm_response_universal.py:791-792`). Um tap a montante dele fica vazio em
    silêncio — foi o que fechou a sessão 3 com 0 turnos apesar de o serviço ter
    logado `[Transcription:user] [Hallo.]`.
    """
    asyncio.run(_agregador_consome())


async def _agregador_consome():
    aggregators = LLMContextAggregatorPair(LLMContext())

    _, up = await run_test(
        Pipeline([aggregators.user()]),
        frames_to_send=[
            SleepFrame(sleep=0.3),
            TranscriptionFrame(user_id="", text="Hallo.", timestamp=""),
        ],
        frames_to_send_direction=FrameDirection.UPSTREAM,
    )

    assert not any(isinstance(f, TranscriptionFrame) for f in up), (
        "o agregador passou a reencaminhar o TranscriptionFrame; se isso mudou, "
        "a posição de `user_tap` no pipeline pode voltar a ser livre"
    )


def test_contexto_semeado_pede_inferencia_nos_dois_calculos():
    """Por que o `LLMContext` do backend não nasce vazio.

    `GeminiLiveLLMService` calcula as mensagens duas vezes: com
    `system_instruction` em `_handle_context` (`llm.py:909-911`) e SEM ele em
    `_create_initial_response` (`llm.py:1612-1613`). Com contexto vazio os dois
    discordam — o segundo devolve `[]`, cai no atalho "No messages to seed convo
    with" e libera a entrada de áudio **sem** pedir resposta nenhuma. É por isso
    que a tutora não abria a boca na sessão 3.

    O invariante que o backend precisa: com o turno de `kickoff_de` semeado, os
    dois cálculos devolvem mensagem.
    """
    from pipecat.adapters.services.gemini_live_adapter import GeminiLiveLLMAdapter

    from tutor.voice.interfaces import BackendConfig

    adapter = GeminiLiveLLMAdapter()
    kickoff = BackendConfig.__dataclass_fields__["kickoff_de"].default

    vazio = LLMContext()
    assert adapter.get_llm_invocation_params(vazio)["messages"] == [], (
        "contexto vazio deixou de devolver [] — reavaliar se o semeio ainda é "
        "necessário antes de removê-lo"
    )

    semeado = LLMContext(messages=[{"role": "user", "content": kickoff}])
    assert adapter.get_llm_invocation_params(semeado)["messages"]
    assert adapter.get_llm_invocation_params(semeado, system_instruction="x")["messages"]
