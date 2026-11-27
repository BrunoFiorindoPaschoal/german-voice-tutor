"""Contrato do caminho de conversa. Segue o §4 do ARCHITECTURE.md.

A decisão de rodar a conversa na Live API do Gemini está registrada em
`docs/adr/0001-live-api-como-caminho-de-conversa.md`, e é **reversível por
config**: `ConversationBackend` existe para que trocar Live ↔ pipeline montado
custe uma implementação, não um refactor. Fixo → flexível é barato; o contrário
não é.

O que este módulo NÃO faz, de propósito:

- não emite veredito. O backend conversa; quem julga é o avaliador batch (D-3).
- não interpreta `text_live`. Aquilo é índice (D-2), e o nome da coluna e do
  campo carregam o `_live` justamente para que ninguém o passe adiante por
  distração.
"""

from __future__ import annotations

import abc
import pathlib
from collections.abc import Callable
from dataclasses import dataclass, field


class RecordingFailure(RuntimeError):
    """A gravação do áudio bruto do usuário falhou — a sessão está perdida.

    D-1 é explícito: falha ao gravar é **falha da sessão**, não degradação
    silenciosa. Sem áudio bruto não há avaliação (D-3), e sem avaliação a sessão
    não entra no estado — o transcript da Live API não substitui, porque não
    pode ser instruído a preservar erro (D-2/R1).

    Existe como exceção, e não como flag de retorno, porque flag de retorno se
    ignora sem querer e exceção não.
    """


@dataclass(frozen=True)
class BackendConfig:
    """Tudo que o backend precisa saber, resolvido a partir de `Settings`."""

    # Id EXATO do modelo, nunca alias. `-latest` move para o modelo mais novo sem
    # avisar, e foi exatamente isso que produziu o 75% irreprodutível do C4 no
    # baseline. Vem do `.env`, nunca hardcoded.
    model: str
    system_prompt: str
    # Diretório da sessão: é onde o áudio bruto cai. Criado antes de conectar,
    # para que a falha de disco apareça antes de a conversa começar e não no fim.
    session_dir: pathlib.Path
    language: str = "de-DE"
    voice: str = "Charon"
    # Sample rate de captura do microfone. O `USB CAMERA` captura a 48 kHz; o
    # Silero aceita só 8k/16k. Quem reamostra é o backend, com `soxr`.
    capture_sample_rate: int = 48000
    # Turno de usuário que SEMEIA o contexto para o tutor abrir a conversa.
    # Não é enfeite: um `LLMContext` vazio faz o serviço liberar a entrada de
    # áudio e **não** pedir inferência nenhuma. Ver o comentário longo em
    # `live_backend.converse`. O texto vira histórico da conversa, então é curto
    # e em alemão de propósito — o que dirige a abertura é a `system_instruction`.
    kickoff_de: str = "Fang an."
    # Fase 5, bloco 7 (C-F5-2). `None` = sem legenda ao vivo, e é o DEFAULT.
    # Ligada, ela muda o que a sessão mede — falar lendo o alemão na tela é
    # outra tarefa —, e por isso a sessão grava que teve legenda e o
    # `formato_completo` a carrega. O backend só a repassa ao coletor: nada no
    # caminho de voz muda, e o callback não pode alterar turno nenhum.
    legenda: Callable[[str, str], None] | None = None
    # Fase 6, bloco 10. O canal ao vivo. `None` = ninguém está olhando, e é o
    # DEFAULT: nove sessões rodaram sem ele e a décima terceira roda igual se
    # ninguém abrir a GUI.
    #
    # **Ele não é a legenda.** A legenda é condição experimental — o Bruno LÊ o
    # alemão e a tarefa muda —, e por isso ela entra em `formato_completo` e
    # tira a sessão do braço. O canal é observação de fora: ninguém dentro da
    # sessão o vê, ele não muda o que o Bruno ouve nem o que ele lê, e por isso
    # NÃO entra na identidade do formato. Confundir os dois faria toda sessão
    # com a GUI aberta sair do denominador, que é o oposto do que a GUI existe
    # para fazer.
    canal: Callable[..., None] | None = None
    # Fase 6, bloco 15. Pergunta ao interruptor se HÁ SPAN DE LEGENDA ABERTO
    # agora. É isto que decide se o alemão sai do processo da sessão: sem span,
    # o canal leva contagem de palavras e `cego: true`, nunca o texto.
    #
    # Existe porque cegar no navegador é cegar tarde. Até o bloco 14, o canal
    # mandava o texto de todo turno sempre, e o `?reveal=1` da GUI só decidia
    # se o JavaScript o desenhava — ou seja, uma aba aberta com reveal durante
    # a conversa JÁ ERA legenda ao vivo, com a sessão gravada
    # `legenda_ao_vivo = 0`.
    #
    # `None` = nunca legendado. É o caso seguro e o das 13 sessões existentes.
    legenda_ligada: Callable[[], bool] | None = None
    # Fase 6, bloco 15. Dado o texto de um turno da tutora, devolve os eventos
    # que ele anuncia (`marca`, `tarefa`) — `session/aovivo.py`. Injetado, e
    # não importado, porque `tutor/voice/` não depende de `tutor/session/`.
    #
    # É DICA DE TELA, nunca autoridade: quem decide fronteira é `pos.rodar()` e
    # quem decide a lista de tarefas é `v_tarefas`, depois, com o transcript
    # inteiro na mão.
    sinais: Callable[[str], list] | None = None
    # Bloco 25 + rodada r7 do swarm. Dada a lista cronológica de turnos
    # (`TranscriptCollector.turns()`), devolve se a tutora já PODE chamar
    # `objectives_met` — a marca de fim dita E >= 5 Redebeiträge livres do
    # aluno depois dela. Injetado, não importado (`tutor/voice/` não depende de
    # `tutor/session/`), mesmo idioma de `sinais`. O backend o amarra ao seu
    # coletor; `voice/ferramentas.py` chama o resultado.
    #
    # É gatilho ESTRUTURAL, nunca autoridade de veredito: quem decide se o
    # critério do dia caiu é `ExitCriterion.evaluate` sobre `production_events`,
    # depois do batch. Isto só conta marca e turnos — o que o modelo não erra —,
    # para recusar a chamada que ele faz cedo demais (3 rodadas de swarm).
    # `None` = backend sem sessão (compat): a ferramenta não recusa nada.
    portao: Callable[[list], bool] | None = None
    # v10.2 (swarm r5). Chamado com `turns()` a cada turno da tutora fechado;
    # se devolver texto, o backend o injeta como entrada (não é gravado como
    # fala do aluno) e a tutora responde a ele. Hoje: a lista das frases dele
    # na missão, para o debriefing (`session/aovivo.nota_de_debriefing`).
    nota_apos_tutora: Callable[[list], str | None] | None = None


@dataclass
class Turn:
    """Um turno da conversa, do jeito que a Live API o entrega.

    `text_live` é o transcript da Live API. É ÍNDICE (D-2): serve para
    verificação de produção de lema, rastreio de tópico e contagem de palavras.
    **Nunca** alimenta correção, `error_events` nem satisfação de I-1.
    """

    idx: int
    speaker: str  # 'user' | 'tutor'
    text_live: str
    started_ms: int | None = None
    ended_ms: int | None = None
    raw: str | None = None

    #: F3.4 / C-F3-7. Este turno da tutora foi cortado por barge-in?
    interrompida: bool = False
    #: Quanto áudio saiu no dispositivo e quanto tinha chegado do servidor. Os
    #: dois, porque a diferença entre eles É o que a interrupção descartou.
    audio_reproduzido_ms: int | None = None
    audio_recebido_ms: int | None = None
    #: O texto que o servidor mandou e o Bruno NUNCA ouviu. Guardado, e não
    #: apagado: sem ele, um corte é indistinguível de uma falha de transcrição.
    #: Não é `text_live` e não entra no avaliador — esse é o ponto inteiro.
    texto_nao_falado: str | None = None


@dataclass(frozen=True)
class VadSegment:
    """Uma janela de fala detectada pelo Silero VAD **local** (D-4).

    Vem de `VADUserStartedSpeakingFrame`/`VADUserStoppedSpeakingFrame`, que o
    `VADProcessor` emite a partir do áudio — independentemente do serviço LLM.
    É a única fonte válida de `fluency_metrics`: a Live API não emite frame de
    turno nenhum, e o transcript dela não traz timing por palavra (R3).
    """

    started_ms: int
    ended_ms: int


@dataclass(frozen=True)
class LatencyRun:
    """A latência de uma sessão, com a configuração que a torna comparável.

    A configuração viaja junto com as marcas, e não separada, porque o C-F3-12
    diz que trocar modelo, voz, taxa ou provider invalida o baseline: um número
    de latência sem a config ao lado é um número que vai ser comparado com
    outro que não devia. `marks` é `(cycle_idx, stage, t_ms)`, instante bruto —
    o delta é derivado na leitura (ver a migration 0014).

    `server_vad=True` é o estado de hoje e não é detalhe: quem decide o fim do
    turno é o VAD do servidor do Gemini, não o Silero local. O Silero é o
    observador que dá o t=0 da medição. Ver `tutor/voice/latency.py`.
    """

    git_commit: str | None
    model: str | None
    voice: str | None
    language: str | None
    in_device: str | None
    in_host_api: str | None
    in_sample_rate: int | None
    out_device: str | None
    out_host_api: str | None
    out_sample_rate: int | None
    #: F3.3. Entra na config comparável porque WASAPI mono e WASAPI estéreo são
    #: duas medições diferentes — +25,6 dB e −72,2 dB de THD+N — e o chunk da
    #: fila de saída dobra com o segundo canal (`base_output.py:134`).
    out_channels: int | None
    pipeline_sample_rate: int
    vad_start_secs: float | None
    vad_stop_secs: float | None
    vad_confidence: float | None
    server_vad: bool
    keepalive_mixer: bool
    marks: list[tuple[int, str, int]] = field(default_factory=list)
    nota: str | None = None


@dataclass
class ConversationRecord:
    """O que uma sessão de conversa produz. Insumo do F1.4 e do avaliador."""

    backend: str
    model: str
    started_at: str
    duration_s: int
    # D-1: obrigatório PARA QUEM CAPTA FALA. Um record de voz só é devolvido com
    # áudio bruto em disco — se não houver, o backend levantou `RecordingFailure`
    # e não chegou aqui, e `LiveApiBackend` continua exatamente assim.
    #
    # `None` é o caso do backend de TEXTO (sandbox): o aluno é o aluno simulado, digita
    # em vez de falar, e **não existe fala dele para gravar**. D-1 não está sendo
    # afrouxado — ele diz que sem áudio bruto a sessão não é avaliável, e é
    # precisamente isso que se quer aqui: `sessions.audio_path` sai NULL e
    # `evaluator/runner._audio` (:186-191) recusa a sessão. A alternativa —
    # gravar um WAV de silêncio para "cumprir" D-1 — passaria no portão e faria
    # o avaliador aceitar uma sessão sem medida nenhuma, que é o desastre das
    # sessões 16/17 fabricado de propósito.
    #
    # **Continua sem default**, e isso é deliberado: o tipo alargou, a obrigação
    # de declarar não. Um backend tem de dizer o que fez com o áudio do aluno —
    # um default `None` deixaria um backend de VOZ esquecer de preenchê-lo e
    # produzir, em silêncio, uma sessão inavaliável que devia ter falhado alto.
    user_audio_path: pathlib.Path | None
    bot_audio_path: pathlib.Path | None = None
    #: O diretório da sessão. Existe porque `persist.finish_session` derivava
    #: `transcript_path` de `user_audio_path.parent` — o que só funciona porque
    #: os dois são colocalizados, e não funciona de todo quando não há áudio.
    #: Este campo **remove um acoplamento acidental**, não acrescenta um.
    session_dir: pathlib.Path | None = None
    turns: list[Turn] = field(default_factory=list)
    vad_segments: list[VadSegment] = field(default_factory=list)
    audio_sample_rate: int = 16000
    audio_bytes: int = 0
    #: Os descontos que já foram aplicados a `vad_segments`. Viajam com o
    #: record para serem gravados por segmento: sem eles, recalibrar o VAD
    #: depois invalidaria as sessões antigas em silêncio em vez de permitir
    #: reprocessá-las.
    vad_start_secs: float | None = None
    vad_stop_secs: float | None = None
    #: Por que a sessão terminou. `interrupt` = Ctrl+C ou o botão da GUI (é o
    #: mesmo sinal); `error` = uma exceção escapou de `converse()`;
    #: `pipeline_end` = o pipeline terminou sozinho (ErrorFrame fatal, EndFrame
    #: ou StopFrame chegando ao sink).
    #:
    #: F5.3.1: o quarto valor existe porque o default `"interrupt"` **mentia
    #: por omissão** — as saídas D e E do diagnóstico eram indistinguíveis de
    #: Ctrl+C de dentro do processo, e as três deixam o banco idêntico. Quem o
    #: escreve é o handler `on_pipeline_finished`, e ele só ganha de `interrupt`
    #: se o Ctrl+C não tiver acontecido.
    #:
    #: **`end_session` é HISTÓRICO** (bloco 25). Ele foi o valor das sessões 11,
    #: 12 e 15, e significava «o modelo decidiu que acabou» — a 15 morreu assim
    #: aos 706 s, no meio de uma conversa. A ferramenta perdeu o poder de
    #: encerrar e virou `objectives_met`, que só relata. O valor continua no
    #: CHECK do banco porque as três sessões existem e o passado não se
    #: reescreve; **nenhuma sessão nova pode sair com ele**, e há teste.
    ended_by: str = "interrupt"
    #: O resumo em alemão. Vinha de `end_session` e morria com ela quando a
    #: sessão acabava por outro caminho — a 13 tem `summary_de` NULL por isso.
    #: Agora vem de `objectives_met`, que acontece no meio da sessão e não no
    #: fim, então ele chega mesmo quando o fim é `interrupt`.
    summary_de: str | None = None
    #: F5.3.2, item 12 do placar. Erro de pipeline contado, e o não fatal
    #: separado — é o não fatal que vira `logger.warning` e deixa o loop
    #: rodando com o websocket morto. `None` = backend que não instrumenta.
    n_erros_pipeline: int | None = None
    n_erros_pipeline_fatais: int | None = None
    primeiro_erro_nao_fatal: str | None = None
    #: F5.3.3. `vistos` são os `InterruptionFrame` que chegaram ao tap;
    #: `efetivos` são os que acharam fala da tutora aberta e cortaram. A
    #: DIFERENÇA entre os dois é o que distingue "não houve barge-in" de "o
    #: corte não disparou" — indistinguíveis nas 9 primeiras sessões.
    barge_in_vistos: int | None = None
    barge_in_efetivos: int | None = None
    #: F3.1. `None` só se o backend não instrumentar — o que hoje não acontece.
    #: Não é opcional por gosto: é para que um backend futuro
    #: (`AssembledBackend`) possa nascer sem latência e não mentir dizendo zero.
    latency: LatencyRun | None = None


class ConversationBackend(abc.ABC):
    """Como o tutor conversa. Duas implementações previstas, uma escrita.

    - `LiveApiBackend` — Live API do Gemini (ADR 0001, a única que existe hoje).
    - `AssembledBackend` — pipeline STT→LLM→TTS montado (prevista).

    O contrato que as duas cumprem, e que é o motivo da interface existir:

    1. gravam o áudio bruto do usuário **sempre** (D-1) e levantam
       `RecordingFailure` se não conseguirem;
    2. devolvem timestamps de VAD **local** (D-4), não do servidor;
    3. **não** emitem veredito (D-3) — nada aqui escreve em `error_events`.
    """

    #: nome curto, gravado em `sessions.backend`. Sem isto, uma troca de backend
    #: torna as sessões antigas incomparáveis com as novas e ninguém sabe por quê.
    name: str

    @abc.abstractmethod
    async def converse(self, config: BackendConfig) -> ConversationRecord:
        """Roda a sessão até o usuário encerrar. Devolve o que foi capturado.

        Raises:
            RecordingFailure: se o áudio bruto do usuário não foi para o disco.
        """

    @abc.abstractmethod
    async def healthy(self) -> bool:
        """Governa o degrade elegante do §3. Nunca quebra a sessão por si só."""
