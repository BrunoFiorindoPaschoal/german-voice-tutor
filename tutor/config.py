"""Configuração central. Todo provider e todo limiar sai daqui — nunca hardcoded.

Segredos vêm do `.env` e NUNCA são impressos. `SecretStr` do pydantic garante que
um `print`, um traceback ou um `repr` acidental mostrem `**********`.
"""

from __future__ import annotations

import functools
import pathlib

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = pathlib.Path(__file__).resolve().parent.parent


# --- caminho de arquivo gravado no banco ---------------------------------
#
# `data/tutor.db` é versionado e roda em mais de uma máquina (o repo mora em
# `C:\Users\bhfpa\...` numa e `C:\Users\Bruno\...` na outra). Caminho ABSOLUTO
# no banco quebrava `tutor eval` a cada pull vindo da outra máquina — e o
# conserto era reescrever o prefixo à mão, nos dois sentidos, para sempre.
#
# Regra: o que mora dentro de ROOT é gravado RELATIVO a ROOT, com `/`
# (portável). O que mora fora (o `tmp_path` dos testes) continua absoluto,
# como sempre foi. Quem LÊ passa por `caminho_do_banco`, que aceita as duas
# formas — linha antiga absoluta continua legível.

def caminho_para_banco(p: pathlib.Path | str | None) -> str | None:
    """Forma a gravar no banco: relativa a ROOT quando possível."""
    if p is None or str(p) == "":
        return None
    p = pathlib.Path(p)
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def caminho_do_banco(s: str | None) -> pathlib.Path | None:
    """Inverso de `caminho_para_banco`. `None` quando não há caminho gravado."""
    if not s:
        return None
    p = pathlib.Path(s)
    return p if p.is_absolute() else ROOT / p


class VadSettings(BaseSettings):
    """Calibrado para ambiente silencioso com fone (Fase 1). Em config, não no código.

    Os quatro primeiros campos casam 1:1 com o `VADParams` do Pipecat.
    `sample_rate` e `inter_turn_silence_ms` são nossos — ver D6 e
    ARCHITECTURE §7.2 D-4. O segundo chamava-se `long_pause_ms` até o F2.6.
    """

    confidence: float = 0.6          # mais sensível: ambiente limpo
    start_secs: float = 0.20
    stop_secs: float = 0.28          # FIM DE TURNO (~280 ms), não pausa
    min_volume: float = 0.5

    # O SileroVADAnalyzer aceita SÓ 8000 ou 16000 Hz. O microfone
    # (`Mikrofon (USB CAMERA)`) captura a 48 kHz — é o que o manifest.json do
    # teste §10 registra nas 20 gravações. Reamostrar com `soxr` ANTES do VAD,
    # como `_adapt_for_device()` já faz na saída.
    sample_rate: int = 16000

    # Limiar de SILÊNCIO ENTRE TURNOS, deliberadamente separado de `stop_secs`.
    #
    # O nome mudou no F2.6 (2026-08-05) porque o antigo (`long_pause_ms`)
    # prometia hesitação e media outra coisa. O piso dos 78 intervalos da
    # sessão 6 é exatamente 280 ms = `stop_secs`: o VAD só fecha um segmento
    # depois de 280 ms de silêncio, então hesitação mais curta que isso fica
    # DENTRO do segmento e nunca vira intervalo. O que este limiar corta é
    # silêncio entre turnos, e é isso que ele declara medir.
    #
    # Valor ESCOLHIDO pelo Bruno em 2026-08-05: 1000 ms.
    #
    # Hesitação intra-turno de verdade exige olhar dentro do segmento e é
    # FASE 3. Não a meça com este campo.
    inter_turn_silence_ms: int = 1000

    # -------------------------------------------------------------------- #
    # VAD do SERVIDOR do Gemini — quem decide fim de turno de verdade.
    #
    # Medido no wheel (`gemini_live/llm.py`): `settings.vad` fica `None` por
    # default, e é o VAD do servidor, não o Silero local acima, quem fecha o
    # turno. Os campos abaixo eram implícitos (Gemini decidindo com a própria
    # sensibilidade default) até o Bruno relatar sentir que precisa falar sem
    # NENHUMA pausa, porque qualquer hesitação já fecha o turno e corta o
    # resto da frase.
    #
    # `server_end_sensitivity` ∈ {"low", "high", "padrao"}: "low" pede MAIS
    # silêncio antes de considerar que o turno acabou — é o que segura a
    # pausa. "padrao" deixa o campo de fora da chamada e usa o default do
    # Gemini (o que tínhamos até aqui).
    #
    # NAO_CALIBRADO: escolhido para reduzir corte de fala, sem medição própria
    # ainda — a sessão seguinte é quem prova.
    server_end_sensitivity: str = "low"

    # Silêncio mínimo, em ms, antes do servidor fechar o turno. `None` deixa o
    # default do Gemini. NAO_CALIBRADO pelo mesmo motivo do campo acima.
    # 2026-10-17: 1200 → 3000 a pedido do Bruno (sessão 1: ainda sentia
    # pressão para falar sem micro-pausa). Custa ~1,8 s a mais por turno.
    server_silence_duration_ms: int | None = 3000


class EvaluatorSettings(BaseSettings):
    """Limiares do avaliador. Em config, não literais dentro da query."""

    # --- I-2: quando duas engines "concordam" (F2.11, 2026-08-05) ----------
    # ESCOLHIDO pelo Bruno em 2026-08-05, com os 13 erros da sessão 6 na mesa.
    #
    # A definição anterior exigia o `evidence_de` INTEIRO como subsequência
    # ordenada nas duas transcrições, e produzia acordo em 0 de 13. Auditados um
    # a um (`scripts/engines_agree_audit.py`), o zero se explicava assim:
    #
    #   | grupo                                    | erros | exemplo             |
    #   |------------------------------------------|-------|---------------------|
    #   | a C2 não estava ouvindo (alucinação)     |     5 | 23, 27, 28, 29, 30  |
    #   | discordância genuína entre as engines    |     2 | 20, 21              |
    #   | artefato: token VIZINHO ao erro          |     4 | 22, 24, 31, 32      |
    #   | artefato: o token DO PRÓPRIO erro        |     2 | 25, 26              |
    #
    # O err 32 fecha o argumento: as duas engines transcreveram `in der Suche`
    # — o erro de regência está confirmado pelas duas — e o acordo morria em
    # `eine`/`einer`, que não é o erro. E exigir acordo sobre `feschtenden`
    # (err 25) é exigir que as duas engines errem IGUAL, o que inverte a
    # intenção do invariante.
    #
    # I-2 quer saber se a segunda engine ouviu o MESMO ÁUDIO, não se ela grafou
    # a frase igual. Daí a similaridade ser entre os dois transcripts do
    # segmento inteiro, e não sobre o trecho.
    #
    # Efeito medido nos 13 (limiar 0,50): acordo 7, `tier` alta 10 / baixa 3.
    #
    # O QUE ISTO CUSTA, registrado de propósito: sob a definição antiga, err 20
    # (`keine Arbeitslos` × `keinen Abschluss`) era discordância; sob esta, as
    # duas frases têm similaridade 0,56 e passam a "concordar". Trocamos
    # proteção contra confusão morfológica por proteção contra artefato do
    # critério. Foi decisão consciente — reabrir exige dado novo.
    #
    # >>> 0,50 NÃO É CALIBRADO. <<< É o valor que separou os grupos acima com
    # 13 casos. Não o cite como medido.
    agreement_min_ratio: float = 0.50

    # --- F2.7: quando a C2 não estava ouvindo (2026-08-05) -----------------
    # ESCOLHIDO pelo Bruno em 2026-08-05. Um transcript da C2 com `avg_logprob`
    # abaixo disto não conta como segunda escuta para `engines_agree` — mas a
    # LINHA FICA (C-14, I-3), e a razão fica gravada em
    # `asr_transcripts.excluded_reason`.
    #
    # >>> TETO CONHECIDO, documentado de propósito: <<< o filtro não pega tudo.
    # O `seg13` da sessão 6 devolve `"Korscheidung."` — alucinação pura — com
    # `avg_logprob = -0,236`, mais alto que quase todo segmento de fala real.
    # Nenhum limiar razoável o pega sem levar fala junto. Isso é o V-3, e o V-3
    # não entra sem fixture rotulada pelo Bruno (C-9).
    #
    # >>> -1,21 NÃO É CALIBRADO. <<< Sai de uma sonda sobre a sessão 6, não de
    # uma fixture rotulada. Não o cite como medido.
    asr_avg_logprob_min: float = -1.21


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # `.env` é versionado (chaves + o que vale nas duas máquinas);
        # `.env.local` é gitignored e sobrepõe (mic, perfil do Anki — o que é
        # desta máquina). Arquivo ausente é ignorado; o último vence.
        env_file=(ROOT / ".env", ROOT / ".env.local"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- segredos ---------------------------------------------------------
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None

    # --- providers (trocáveis por env var, §12) ---------------------------
    stt_provider: str = "groq"
    stt_fallback: str = "faster_whisper"
    llm_provider: str = "gemini"
    llm_evaluator: str = "groq"
    tts_provider: str = "edge"
    tts_fallback: str = "piper"

    # Modelo do Gemini vem do .env. Alias `-latest` foi o que estourou a cota na
    # 1ª rodada do teste §10: a cota gratuita é por modelo. Ao bater no limite do
    # primário, degrade para o fallback — nunca quebre a sessão (§3).
    gemini_model_primary: str = "gemini-flash-latest"
    gemini_model_fallback: str | None = None
    groq_stt_model: str = "whisper-large-v3-turbo"
    groq_eval_model: str = "llama-3.3-70b-versatile"

    # --- caminho de conversa (Fase 1, ADR 0001) ---------------------------
    # A decisão de conversar pela Live API é REVERSÍVEL POR CONFIG. Este campo
    # é o que a torna reversível: `ConversationBackend` tem duas implementações
    # previstas, e trocar de uma para a outra não pode custar um refactor.
    conversation_backend: str = "gemini_live"
    # Id EXATO do modelo da Live, sem alias — mesmo motivo dos outros dois.
    # SEM DEFAULT de propósito: escolher o modelo da Live é decisão do Bruno,
    # não do código. Vazio faz o `tutor session run` falhar com mensagem clara,
    # o que é melhor do que rodar contra um modelo que ninguém escolheu.
    gemini_model_live: str = ""
    # Thinking da Live (MINIMAL/LOW/MEDIUM/HIGH); `GEMINI_LIVE_THINKING=` vazio
    # volta ao default do modelo. LOW por decisão do Bruno (2026-10-16): no A/B
    # zerou a correção falsa; a latência a mais foi aceita de propósito.
    gemini_live_thinking: str = "LOW"

    # --- áudio (Fase 1) ---------------------------------------------------
    # SEMPRE por nome, nunca por índice: conectar/desconectar o Bluetooth
    # renumera todos os dispositivos do PortAudio, e um índice fixo aponta
    # para outro aparelho na sessão seguinte.
    audio_input_device: str = "USB CAMERA"
    audio_output_device: str = "JBL"

    # --- saída estéreo (Fase 3, F3.3 — PP-2 aprovado em 2026-08-06) --------
    # 2 é o padrão porque foi o MEDIDO como melhor: WASAPI estéreo dá −72,2 dB
    # de THD+N capturado de volta no endpoint, contra −64,7 do MME mono, e o
    # buffer até o endpoint cai de ~22 ms para ~6 ms. Ver `tutor harness audio`.
    #
    # 1 volta ao caminho das Fases 1 e 2, e SÓ é seguro junto com
    # `audio_output_host_api="MME"`: WASAPI em mono foi medido em +25,6 dB,
    # inaudível. `devices.checar_saida()` recusa essa combinação antes de a
    # sessão começar, porque o PortAudio não a recusa.
    audio_output_channels: int = 2

    # Vazio = usa `PREFERENCIA_HOST_API_OUT`. Preenchido, EXIGE aquele host API
    # e falha se ele não existir. É o que o C-F3-6 chama de "MME continua
    # selecionável por config" mesmo depois de o WASAPI passar no harness.
    audio_output_host_api: str = ""

    # --- caminhos ---------------------------------------------------------
    db_path: pathlib.Path = ROOT / "data" / "tutor.db"
    lt_mapping_path: pathlib.Path = ROOT / "config" / "languagetool_mapping.yaml"

    # --- LanguageTool (Fase 3, F3.6) --------------------------------------
    # SELF-HOSTED, como o §9 do spec exige. `localhost` não é default
    # preguiçoso: mandar a fala do Bruno para `api.languagetool.org` seria
    # publicá-la num serviço de terceiro, e o spec diz self-hosted justamente
    # por isso. Custo zero está preservado — o LT é LGPL e roda local.
    #
    # Servidor fora do ar é condição ESPERADA (§3): o avaliador segue sem ele,
    # e a sessão fica marcada como NÃO verificada pelo LT — nunca como
    # verificada e limpa.
    languagetool_url: str = "http://localhost:8081"
    languagetool_language: str = "de-DE"
    migrations_dir: pathlib.Path = ROOT / "migrations"
    sessions_dir: pathlib.Path = ROOT / "data" / "sessions"

    vad: VadSettings = Field(default_factory=VadSettings)
    evaluator: EvaluatorSettings = Field(default_factory=EvaluatorSettings)


@functools.lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
