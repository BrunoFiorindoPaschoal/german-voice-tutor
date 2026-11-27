"""Os dois `FrameProcessor` passivos do loop de voz.

Passivos no sentido literal: eles **reencaminham sempre**. Um `FrameProcessor`
que não chama `push_frame` trava o pipeline inteiro — é o erro mais fácil de
cometer aqui e o mais difícil de diagnosticar depois.

Ambos filtram por **tipo E direção**. O filtro de direção não é zelo:

- o transcript do usuário sai como `TranscriptionFrame` **UPSTREAM**
  (`gemini_live/llm.py:1902-1911`, verificado no wheel instalado);
- o transcript do **bot** é a mesma informação vindo DOWNSTREAM, como
  `LLMTextFrame` + `TTSTextFrame` (`llm.py:2032-2040`).

Sem o filtro, o avaliador pontuaria a fala do tutor como se fosse a do aluno.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

import tutor.compat  # noqa: F401  — DEVE vir antes do Pipecat. Ver o módulo.
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    TranscriptionFrame,
    TTSStoppedFrame,
    TTSTextFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from tutor.voice import bargein as bi
from tutor.voice.interfaces import Turn, VadSegment


@dataclass
class _Utterance:
    text: str
    at: float
    raw: str | None
    ended: float | None = None
    #: F3.4 (C-F3-7). Os pedaços com o relógio de áudio de cada um. Só a fala
    #: da tutora os tem: o transcript do usuário chega inteiro, de uma vez.
    fragmentos: list[bi.Fragmento] = field(default_factory=list)
    #: Preenchidos SÓ quando houve interrupção. `None` é "não interrompida", e
    #: é diferente de zero — zero seria "interrompida antes de sair som".
    interrompida: bool = False
    audio_reproduzido_ms: int | None = None
    audio_recebido_ms: int | None = None
    texto_nao_falado: str | None = None


class TranscriptCollector:
    """Onde os dois taps depositam o que ouviram.

    Existe porque as duas falas passam em **lugares diferentes do pipeline**, e
    um `FrameProcessor` só pode ocupar um lugar. O transcript do usuário volta
    UPSTREAM do serviço da Live — só é visível ANTES dele; o do tutor sai
    DOWNSTREAM — só é visível DEPOIS. Um tap só, em qualquer das duas posições,
    perde metade da conversa em silêncio.

    E a posição do tap do usuário é mais estreita do que "antes do serviço": tem
    de ser entre `aggregators.user()` e o serviço. O agregador **consome** o
    `TranscriptionFrame` sem reencaminhar (`llm_response_universal.py:791-792`),
    então qualquer tap a montante dele fica com a lista vazia — sem erro nenhum,
    como aconteceu na sessão 3.
    """

    def __init__(self, *, t0: float | None = None,
                 legenda: Callable[[str, str], None] | None = None,
                 canal: Callable[..., None] | None = None,
                 legenda_ligada: Callable[[], bool] | None = None,
                 sinais: Callable[[str], list] | None = None):
        #: Fase 5, bloco 7. Chamado com `(quem, texto)` quando um turno FECHA —
        #: nunca por fragmento. O turno da tutora chega em cacos (20 linhas para
        #: uma pergunta, medido na sessão 5), e legendar caco por caco daria uma
        #: tela piscando que é pior que nenhuma.
        #:
        #: Nasce `None`, e é o `--legenda` que o liga. Ele imprime; não decide
        #: nada, não grava nada e não pode alterar o turno — a legenda é saída
        #: da medição, jamais entrada dela.
        self._legenda = legenda
        #: Fase 6, bloco 10. O canal ao vivo, no MESMO ponto da legenda: o
        #: fechamento do turno. Ele é irmão dela em quando dispara e o oposto
        #: dela em consequência — a legenda o Bruno lê, e por isso ela muda o
        #: que a sessão mede; o canal ninguém dentro da sessão vê.
        #:
        #: Os dois são separados de propósito. Um callback só, com dois
        #: consumidores pendurados, faria ligar a GUI ligar a legenda.
        self._canal = canal
        #: Bloco 15. Pergunta ao interruptor se HÁ SPAN ABERTO agora. É o que
        #: decide se o alemão sai deste processo.
        #:
        #: Antes disto, o canal mandava o texto de todo turno **sempre**, e o
        #: `?reveal=1` da GUI só decidia se o JavaScript o desenhava. Ou seja:
        #: uma aba aberta com reveal durante a conversa **já era legenda ao
        #: vivo**, e a sessão ficava gravada `legenda_ao_vivo = 0`. Cegar no
        #: navegador é cegar tarde; a partir daqui o alemão só sai com span
        #: aberto, e o `live.jsonl` passa a ser evidência do que esteve na tela.
        #:
        #: `None` = nunca legendado, que é o caso seguro e o das 13 sessões.
        self._legenda_ligada = legenda_ligada
        #: Bloco 15. Dado o texto de um turno da tutora, devolve os eventos que
        #: ele anuncia (`marca`, `tarefa`). Injetado pelo runner
        #: (`session/aovivo.py`) porque `tutor/voice/` não importa
        #: `tutor/session/` — o caminho de voz não depende de quem persiste.
        self._sinais = sinais
        #: v10.2. Chamado (sem argumentos) depois de cada turno da tutora
        #: fechado; o backend de voz o usa para injetar a nota do debriefing.
        self.apos_tutora: Callable[[], None] | None = None
        self._t0 =t0 if t0 is not None else time.time()
        #: Quantos fragmentos da fala em curso já foram liberados pelo áudio.
        self._liberados = 0
        #: F6.18. Quanto o texto se adiantou ao som, em ms, por fragmento
        #: liberado. É medida, não estimativa: `chegou_em` é o instante em que
        #: o texto chegou e a liberação acontece quando o áudio dele tocou.
        self.adiantamentos_ms: list[int] = []
        self.user_utterances: list[_Utterance] = []
        self.bot_utterances: list[_Utterance] = []
        self._bot_aberto: _Utterance | None = None
        #: F3.4. As interrupções que de fato cortaram fala. Lista vazia é o
        #: resultado esperado numa sessão sem barge-in, e não é "não medido".
        self.barge_ins: list[bi.EventoDeBargeIn] = []

    def mark_start(self, t0: float) -> None:
        """Fixa a origem dos offsets. Chamado quando a sessão de fato começa."""
        self._t0 = t0

    def add_user(self, text: str, raw: str | None) -> None:
        agora = time.time()
        self.user_utterances.append(
            _Utterance(text=text, at=agora, raw=raw, ended=agora)
        )
        self._legendar("user", text)
        self._ao_canal("turno", quem="user", texto=text, interrompida=False,
                       n_palavras=len((text or "").split()))

    def add_bot_fragment(self, text: str, audio_recebido_ms: int = 0) -> None:
        """Acumula um pedaço da fala do tutor. Ver `flush_bot`.

        `audio_recebido_ms` é o carimbo do C-F3-7: quanto áudio da tutora já
        havia chegado quando ESTE pedaço de texto chegou. Sem ele não há como
        truncar o texto no mesmo ponto que o áudio, e a fala interrompida
        chegaria inteira ao avaliador. Zero é o default para que um chamador
        que não conte áudio (os testes antigos, o `AssembledBackend` futuro)
        continue funcionando — com o efeito honesto de que, sem contagem, nada
        é truncado.
        """
        frag = bi.Fragmento(texto=text, audio_recebido_ms=audio_recebido_ms,
                            chegou_em=time.time())
        if self._bot_aberto is None:
            self._bot_aberto = _Utterance(text=text, at=time.time(), raw=None,
                                          fragmentos=[frag])
            self._liberados = 0
        else:
            self._bot_aberto.text += text
            self._bot_aberto.fragmentos.append(frag)

    def liberar_ate(self, reproduzido_ms: int) -> None:
        """Solta na tela o texto cujo ÁUDIO já tocou (bloco 15).

        ### Por que isto existe

        O texto chega do servidor antes do som correspondente — o baseline de
        latência atribui ~1 242 ms de mediana a `rede_e_modelo`. Uma legenda
        que aparecesse na chegada do texto seria **roteiro**, não legenda: ele
        leria a frase antes de ela ser dita.

        ### Como ela amarra os dois

        Com a comparação que `bi.truncar` já faz, e com os dois números vindos
        do **mesmo** `ContagemDeAudio`: cada fragmento carrega o
        `audio_recebido_ms` de quando chegou, e `reproduzido_ms` é o que o
        `AudioReproduzidoTap` contou depois do `transport.output()`. Fragmento
        sai quando `audio_recebido_ms <= reproduzido_ms`. Nenhum relógio novo
        precisa ser ancorado, e é por isso que isto é possível — o material já
        estava lá desde o C-F3-7.

        ### O erro que sobra, e a direção dele

        «Tocado» aqui quer dizer «aceito pelo `write_audio_frame`». O buffer do
        dispositivo ainda está à frente: ~6 ms em WASAPI estéreo, ~22–29 ms em
        MME (medido no F3.2). Logo a legenda pode sair **até ~29 ms adiantada**,
        contra os ~1 200 ms que ela corrige. Direção conhecida, tamanho
        conhecido, duas ordens de grandeza menor que o efeito — e declarado
        aqui em vez de suposto.

        O texto cresce na MESMA linha, fragmento a fragmento. Foi por medo de
        piscar que a legenda esperava o turno fechar (a sessão 5 deu 20 linhas
        para uma pergunta); esperar o fecho é o que a fazia chegar depois do
        som, e a saída é a linha crescer, que é o que uma legenda faz.
        """
        u = self._bot_aberto
        if u is None:
            return
        while self._liberados < len(u.fragmentos):
            frag = u.fragmentos[self._liberados]
            if frag.audio_recebido_ms > reproduzido_ms:
                break
            self._liberados += 1
            adiantou = None
            if frag.chegou_em:
                adiantou = max(0, int((time.time() - frag.chegou_em) * 1000))
                self.adiantamentos_ms.append(adiantou)
            self._ao_canal("legenda", quem="tutor", texto=frag.texto,
                           continua=self._liberados > 1,
                           adiantou_ms=adiantou,
                           n_palavras=len((frag.texto or "").split()))

    def interromper(self, *, audio_reproduzido_ms: int,
                    audio_recebido_ms: int) -> bi.EventoDeBargeIn | None:
        """Fecha a fala em curso TRUNCADA no ponto em que o som parou (C-F3-7).

        Devolve o evento, ou `None` se não havia fala aberta — interrupção com
        a tutora calada acontece (o servidor a emite quando o Bruno começa a
        falar sobre o silêncio) e não é anomalia nenhuma.

        O texto descartado **não some**: fica em `texto_nao_falado`, vai para o
        banco e sai no `tutor session show`. Um corte sem o descartado ao lado
        seria indistinguível de um bug de transcrição.
        """
        if self._bot_aberto is None:
            return None
        u = self._bot_aberto
        corte = bi.truncar(u.fragmentos, audio_reproduzido_ms, audio_recebido_ms)
        u.text = corte.falado
        u.interrompida = True
        u.audio_reproduzido_ms = corte.audio_reproduzido_ms
        u.audio_recebido_ms = corte.audio_recebido_ms
        u.texto_nao_falado = corte.nao_falado
        self.flush_bot()
        ev = bi.EventoDeBargeIn(
            t_ms=int((u.ended - self._t0) * 1000) if u.ended else 0,
            audio_recebido_ms=corte.audio_recebido_ms,
            audio_reproduzido_ms=corte.audio_reproduzido_ms,
            palavras_nao_faladas=len(corte.nao_falado.split()),
        )
        self.barge_ins.append(ev)
        return ev

    def flush_bot(self, at: float | None = None) -> None:
        """Fecha a fala do tutor em curso. Chamado no `TTSStoppedFrame`.

        ### Por que os fragmentos são remontados aqui

        A transcrição de SAÍDA não é agregada por frase, ao contrário da de
        entrada. `_push_output_transcription_text_frames` (`llm.py:2022-2038`)
        empurra **cada pedaço que chega do servidor**, direto; a agregação por
        `match_endofsentence` que existe em `_handle_msg_input_transcription`
        (`llm.py:1938-1986`) não tem contraparte do lado do bot. O
        `aggregated_by=AggregationType.SENTENCE` no frame é rótulo, não promessa.

        Medido na sessão 5: uma pergunta da tutora virou **20 linhas** de uma a
        três palavras ("Hast du eigentlich", " schon mal", " was an", …), e a
        sessão inteira, 92 linhas para 4 falas. Sem remontar, o detector de
        recast do F1.5 receberia cacos em vez de pares (turno meu, turno dela) —
        e a métrica não teria sentido.

        Concatenar cru basta: o serviço marca `includes_inter_frame_spaces=True`
        (`llm.py:2037`), ou seja, os espaços já vêm dentro dos fragmentos.
        """
        if self._bot_aberto is None:
            return
        self._bot_aberto.ended = at if at is not None else time.time()
        self.bot_utterances.append(self._bot_aberto)
        texto, cortada = self._bot_aberto.text, self._bot_aberto.interrompida
        self._bot_aberto = None
        self._legendar("tutor", texto + (" […]" if cortada else ""))
        # O canal recebe o texto TRUNCADO pelo barge-in, como a legenda — o
        # `tutor/voice/bargein.py` existe porque o texto da tutora interrompida
        # chegava INTEIRO ao avaliador. Uma tela que mostrasse a frase inteira
        # quando ela foi cortada no meio mostraria fala que não houve.
        self._ao_canal("turno", quem="tutor", texto=texto,
                       interrompida=cortada,
                       n_palavras=len((texto or "").split()))
        # Bloco 15: `marca` e `tarefa`, que estavam na lista fechada de
        # `canal.TIPOS` desde o bloco 10 e nunca tiveram emissor. Depois do
        # `turno` de propósito — a tela lê de baixo para cima, e o anúncio
        # aparece embaixo da fala que o anunciou.
        if self._sinais is not None:
            try:
                for tipo, campos in self._sinais(texto):
                    self._ao_canal(tipo, **campos)
            except Exception:                                    # noqa: BLE001
                pass
        # O próximo turno começa com nada liberado.
        self._liberados = 0
        if self.apos_tutora is not None:
            try:
                self.apos_tutora()
            except Exception:                                    # noqa: BLE001
                pass

    def _ao_canal(self, tipo: str, **campos) -> None:
        """Como `_legendar`: nunca deixa o observador derrubar a conversa.

        A diferença é que o canal CONTA a própria falha (`Canal.n_perdidos`) e
        a mostra na tela, enquanto a legenda só perde a linha. Um `except:
        pass` aqui sem contador seria o 12º item do placar outra vez.

        ### O portão do alemão (bloco 15)

        `texto` só entra no evento **enquanto há span de legenda aberto**. Sem
        span, sai `cego: true` e a contagem de palavras — que é o que
        `tutor session show` faz há três fases.

        Isto é mais forte do que cegar no JavaScript, e é de propósito: o
        alemão **não sai deste processo** sem span, então o `live.jsonl` vira
        evidência do que esteve na tela em vez de um arquivo com tudo dentro e
        uma promessa de que o navegador não desenhou. Antes disto,
        `/sessao?reveal=1` durante a conversa já era legenda ao vivo — com a
        sessão gravada `legenda_ao_vivo = 0`.
        """
        if self._canal is None:
            return
        if "texto" in campos and not self._legendado_agora():
            campos = dict(campos)
            campos["texto"] = None
            campos["cego"] = True
        try:
            self._canal(tipo, **campos)
        except Exception:                                        # noqa: BLE001
            pass

    def _legendado_agora(self) -> bool:
        """Há span aberto? `None` (o default) é «nunca», que é o caso seguro.

        Ela engole a exceção pelo mesmo motivo que `_legendar`: o interruptor é
        observação, e um erro dentro dele não pode derrubar a conversa. Mas
        engole para o lado **cego** — se não dá para saber se a legenda está
        ligada, o alemão não sai.
        """
        if self._legenda_ligada is None:
            return False
        try:
            return bool(self._legenda_ligada())
        except Exception:                                        # noqa: BLE001
            return False

    def _legendar(self, quem: str, texto: str) -> None:
        """Nunca deixa a legenda derrubar a sessão.

        A legenda é enfeite de tela e a conversa é o produto. Um erro de
        console — terminal fechado, encoding — não pode matar a sessão que ele
        estava só narrando. O que se perde é a linha na tela; o turno já está
        na lista, e é dela que o banco é escrito.
        """
        if self._legenda is None or not (texto or "").strip():
            return
        try:
            self._legenda(quem, texto)
        except Exception:                                        # noqa: BLE001
            pass

    def close(self, at: float | None = None) -> None:
        """Fecha uma fala do tutor que ficou aberta no fim da sessão.

        Acontece de verdade: Ctrl+C no meio de uma resposta, ou interrupção sem
        `TTSStoppedFrame`. Sem isto, a última fala do tutor some — e é
        justamente a que costuma carregar o recast da última coisa que eu disse.
        """
        self.flush_bot(at=at)

    def turns(self) -> list[Turn]:
        """Turnos em ordem cronológica. ÍNDICE, nunca veredito (D-2).

        Serve para verificação de produção de lema, rastreio de tópico e
        contagem de palavras. É inútil para alinhar erro com região de áudio —
        e é por isso que o alinhamento é trabalho do batch.
        """
        marked = (
            [("user", u) for u in self.user_utterances]
            + [("tutor", u) for u in self.bot_utterances]
        )
        marked.sort(key=lambda pair: pair[1].at)
        return [
            Turn(
                idx=i,
                speaker=speaker,
                text_live=u.text,
                started_ms=int((u.at - self._t0) * 1000),
                ended_ms=int(((u.ended if u.ended is not None else u.at) - self._t0)
                             * 1000),
                raw=u.raw,
                interrompida=u.interrompida,
                audio_reproduzido_ms=u.audio_reproduzido_ms,
                audio_recebido_ms=u.audio_recebido_ms,
                texto_nao_falado=u.texto_nao_falado,
            )
            for i, (speaker, u) in enumerate(marked)
        ]


class UserTranscriptTap(FrameProcessor):
    """Captura o transcript da Live API. Índice, nunca veredito (D-2).

    O que este texto pode fazer: verificar produção de lema, rastrear tópico,
    contar palavras. O que não pode, em hipótese nenhuma: fundamentar correção,
    alimentar `error_events` ou satisfazer I-1. `AudioTranscriptionConfig()` é
    construído sem argumento nenhum e não é exposto em `GeminiLiveLLMSettings` —
    **não existe onde pedir "preserve o erro"** (R1). Um transcript que não pode
    ser instruído a ser verbatim não satisfaz I-1 por construção.

    Duas instâncias entram no pipeline, com o **mesmo** `TranscriptCollector`:
    uma antes do serviço da Live (pega o usuário, UPSTREAM) e uma depois (pega o
    tutor, DOWNSTREAM). Os filtros de tipo E direção garantem que nenhuma das
    duas conte o que é da outra.
    """

    def __init__(self, collector: TranscriptCollector,
                 contagem: bi.ContagemDeAudio | None = None, **kwargs):
        super().__init__(**kwargs)
        self._c = collector
        # F3.4. Só o tap do BOT recebe contagem — o do usuário não tem o que
        # carimbar. `None` significa "sem relógio de áudio", e nesse caso nada
        # é truncado, o que é o comportamento honesto e o das Fases 1 e 2.
        self._contagem = contagem

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)

        if isinstance(frame, TranscriptionFrame) and direction == FrameDirection.UPSTREAM:
            self._c.add_user(frame.text, raw=repr(frame.result))
        elif direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, TTSTextFrame):
                self._c.add_bot_fragment(
                    frame.text,
                    self._contagem.recebido_ms() if self._contagem else 0,
                )
            elif isinstance(frame, TTSStoppedFrame):
                # Fim da fala do tutor: é aqui que os fragmentos viram um turno.
                self._c.flush_bot()

        # Sem isto o pipeline trava. Sempre, em qualquer caminho.
        await self.push_frame(frame, direction)


class VadSegmentTap(FrameProcessor):
    """Coleta os limites de fala do Silero VAD **local** (D-4).

    Escuta `VADUserStartedSpeakingFrame` / `VADUserStoppedSpeakingFrame`, que o
    `VADProcessor` emite a partir do áudio, **independentemente do serviço LLM**
    (`processors/audio/vad_processor.py:69-83`, verificado no wheel instalado).
    É por isso que a D-4 é implementável mesmo com a Live API não emitindo frame
    de turno nenhum.

    Os dois frames são emitidos por `broadcast_frame()`, ou seja, em ambas as
    direções. Filtramos DOWNSTREAM para contar cada evento **uma vez**.

    ### A correção de `start_secs`/`stop_secs`, que não é detalhe

    O `timestamp` do frame é o instante em que o VAD **decidiu**, não o instante
    em que a fala começou ou terminou. O VAD confirma início depois de
    `start_secs` de fala e fim depois de `stop_secs` de silêncio. Sem descontar
    os dois, toda pausa medida sai deslocada por `start_secs + stop_secs`
    (~0,48 s na config atual) — o que, com `inter_turn_silence_ms = 1000`, seria a
    diferença entre contar e não contar quase toda hesitação real.
    """

    def __init__(self, *, t0: float | None = None, **kwargs):
        super().__init__(**kwargs)
        self._t0 = t0 if t0 is not None else time.time()
        self._open_start_s: float | None = None
        self.segments: list[VadSegment] = []

    def mark_start(self, t0: float) -> None:
        self._t0 = t0

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)

        if direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, VADUserStartedSpeakingFrame):
                self._open_start_s = frame.timestamp - frame.start_secs
            elif isinstance(frame, VADUserStoppedSpeakingFrame):
                if self._open_start_s is not None:
                    end_s = frame.timestamp - frame.stop_secs
                    self.segments.append(
                        VadSegment(
                            started_ms=int((self._open_start_s - self._t0) * 1000),
                            ended_ms=int((end_s - self._t0) * 1000),
                        )
                    )
                    self._open_start_s = None
                # Um "stopped" sem "started" aberto é descartado de propósito:
                # segmento sem início não tem duração, e inventar uma seria
                # fabricar dado de fluência.

        await self.push_frame(frame, direction)

    def close(self, at: float | None = None) -> None:
        """Fecha um segmento em aberto no fim da sessão.

        Sem isto, a última fala do usuário some das métricas — e a última fala é
        justamente a que tende a ser a mais longa e menos ensaiada.
        """
        if self._open_start_s is None:
            return
        end_s = at if at is not None else time.time()
        self.segments.append(
            VadSegment(
                started_ms=int((self._open_start_s - self._t0) * 1000),
                ended_ms=int((end_s - self._t0) * 1000),
            )
        )
        self._open_start_s = None


class EstadoDaVoz:
    """O estado da voz para a tela (redesign da GUI, Fase 2): `ouvindo`,
    `pensando` ou `falando`, mais `aluno` (o VAD local o ouve agora).

    Compartilhado por DUAS pontas do `VozTap`, como o `LatencyRecorder`: o
    VAD desce do `VADProcessor`, mas para chegar depois do `transport.output()`
    teria de atravessar agregador, Live e saída — e o agregador o suprime
    quando o aluno está mudo (`llm_response_universal.py`, `_maybe_mute_frame`).
    O `BotStartedSpeakingFrame` nasce no `transport.output()`
    (`base_output.py:695-705`) e desce direto para o vizinho. Cada ponta fica
    onde o seu frame é garantido.

    «pensando» é só «ele parou de falar e ela ainda não começou»: barulho que
    o Silero tomou por fala também cai aqui. A tela diz «esperando a tutora»,
    nunca que ela está raciocinando.

    Só emite na MUDANÇA, e nunca levanta (o canal já não levanta; isto é para
    o caso de `emitir` ser outra coisa num teste).
    """

    def __init__(self, emitir: Callable[..., None] | None):
        self._emitir = emitir
        self.atual: tuple[str, bool] | None = None

    def mudar(self, estado: str, aluno: bool) -> None:
        if (estado, aluno) == self.atual:
            return
        self.atual = (estado, aluno)
        if self._emitir is None:
            return
        try:
            self._emitir("voz", estado=estado, aluno=aluno)
        except Exception:  # noqa: BLE001 — a narração nunca derruba a aula
            pass


class VozTap(FrameProcessor):
    """Uma ponta do `EstadoDaVoz`. Passivo: reencaminha SEMPRE.

    `ponta="vad"` fica logo depois do `VadSegmentTap`; `ponta="saida"` logo
    depois do `transport.output()`. Só DOWNSTREAM: os dois tipos de frame são
    emitidos nas duas direções, e contar o eco de volta trocaria o estado duas
    vezes.
    """

    def __init__(self, estado: EstadoDaVoz, ponta: str, **kwargs):
        super().__init__(**kwargs)
        assert ponta in ("vad", "saida"), ponta
        self._e = estado
        self._ponta = ponta

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            e = self._e
            falando = e.atual is not None and e.atual[0] == "falando"
            if self._ponta == "vad":
                if isinstance(frame, VADUserStartedSpeakingFrame):
                    # Por cima da fala dela (barge-in ou eco): o estado dela
                    # continua, e o fim da fala dela é que decide.
                    e.mudar("falando" if falando else "ouvindo", True)
                elif isinstance(frame, VADUserStoppedSpeakingFrame):
                    e.mudar("falando" if falando else "pensando", False)
            else:
                if isinstance(frame, BotStartedSpeakingFrame):
                    e.mudar("falando", False)
                elif isinstance(frame, BotStoppedSpeakingFrame):
                    e.mudar("ouvindo", False)
        await self.push_frame(frame, direction)
