"""As duas engines de transcrição do F1.5, por segmento.

**Engine 1** — Groq `whisper-large-v3-turbo` na config **C2**: `initial_prompt`
literal mais `temperature=0`. Medido no §10: geral 71,4% → 81,0%, morfologia
38% → 50%, grupo C 83% → 100%.

**Engine 2** — Gemini transcrevendo verbatim (config **C4**), primário
`gemini-3.5-flash-lite` com degradação para `gemini-3.1-flash-lite` ao bater na
cota. Mesmos 81,0%.

**Fallback** — `faster-whisper` local (C3). É fallback de **disponibilidade,
não de qualidade**: 25% em morfologia contra os 50% da C2. Toda linha que sair
dele vai para o banco com `is_fallback=1`, e o avaliador nunca pode achar que
leu C2 tendo lido C3.

### O que este módulo não faz

Não julga. Devolve texto e proveniência; quem monta veredito é `contract.py`,
sob I-1. E nenhuma função aqui imprime, loga ou inclui em mensagem de erro o
valor de chave nenhuma — a chave circula como `str` e some.
"""

from __future__ import annotations

import pathlib
import time
from dataclasses import dataclass

import httpx

# `VERBATIM_INSTRUCTION` deixou de ser importada aqui quando `gemini_c4` foi
# removida (Fase 6, decisão 5). Ela continua em `prompts.py` e NÃO ficou órfã:
# `tests/test_evaluator_prompts.py` a compara byte a byte com a constante de
# `scripts/run_transcription.py`, que é quem produz as rodadas de baseline. O
# juiz não a usa — ele tem instrução própria (`judge.INSTRUCAO_BASE`), que
# manda transcrever e julgar no mesmo turno, que é o ponto do I-1.
from tutor.evaluator.prompts import LITERAL_PROMPT_DE

GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

#: Sintomas de cota estourada, iguais aos do `live_backend`. É condição
#: **esperada** com free tier, não crash.
_SINAIS_DE_COTA = ("resource_exhausted", "quota", "429", "rate limit",
                   "resource has been exhausted")


class EngineIndisponivel(RuntimeError):
    """A engine não respondeu. Quem chama decide se cai no fallback."""


@dataclass(frozen=True)
class Transcricao:
    engine: str          # 'groq' | 'gemini' | 'faster_whisper'
    config_label: str    # 'C2' | 'C4' | 'C3'
    model: str           # id EXATO, nunca alias
    text: str
    raw: str | None
    is_fallback: bool
    # Confiança que a engine reportou (F2.7). `None` = a engine não reporta —
    # o Gemini não reporta. `None` NÃO significa "confiança boa".
    avg_logprob: float | None = None
    no_speech_prob: float | None = None
    compression_ratio: float | None = None


def _confianca(payload: dict) -> tuple[float | None, float | None, float | None]:
    """Reduz o array `segments` do `verbose_json` a três números.

    Um recorte nosso quase sempre volta com UM segmento do Whisper, mas não é
    garantido. A redução é deliberadamente pessimista, porque o uso é decidir
    se dá para CONFIAR na transcrição inteira: `avg_logprob` pela média
    ponderada por duração, e o pior caso para os outros dois.
    """
    segs = payload.get("segments") or []
    if not segs:
        return None, None, None
    pesos = [max(float(s.get("end", 0)) - float(s.get("start", 0)), 1e-6)
             for s in segs]
    total = sum(pesos)
    logp = sum(float(s.get("avg_logprob", 0.0)) * p
               for s, p in zip(segs, pesos)) / total
    return (
        logp,
        max((float(s.get("no_speech_prob", 0.0)) for s in segs), default=None),
        max((float(s.get("compression_ratio", 0.0)) for s in segs), default=None),
    )


def e_cota(exc: BaseException) -> bool:
    texto = f"{type(exc).__name__} {exc}".lower()
    return any(s in texto for s in _SINAIS_DE_COTA)


# --------------------------------------------------------------------------- #
# Engine 1 — Groq, config C2
# --------------------------------------------------------------------------- #

def groq_c2(audio: pathlib.Path, key: str, *, model: str,
            tentativas: int = 4) -> Transcricao:
    """C2 literalmente: `prompt` do §10 e `temperature=0`. Ver `prompts.py`.

    As DUAS granularidades são pedidas. `segment` é o que traz `avg_logprob` e
    companhia; `word` é o que já se pedia. Verificado na API real em
    2026-08-05: pedir as duas na mesma chamada devolve HTTP 200 com `words` e
    `segments` preenchidos — não foi preciso largar `word` para ganhar a
    confiança (F2.7.a).
    """
    data = {
        "model": model,
        "response_format": "verbose_json",
        "language": "de",
        "timestamp_granularities[]": ["word", "segment"],
        "prompt": LITERAL_PROMPT_DE,
        "temperature": "0",
    }

    ultimo: BaseException | None = None
    for _ in range(tentativas):
        try:
            with audio.open("rb") as fh:
                r = httpx.post(
                    GROQ_URL,
                    headers={"Authorization": f"Bearer {key}"},
                    data=data,
                    files={"file": (audio.name, fh, "audio/wav")},
                    timeout=180,
                )
            if r.status_code == 429:
                # `retry-after` é o que a API manda esperar. Não inventamos
                # rate limit: perguntamos.
                time.sleep(float(r.headers.get("retry-after", 8)) + 1)
                continue
            r.raise_for_status()
            payload = r.json()
        except BaseException as exc:  # noqa: BLE001
            ultimo = exc
            if e_cota(exc):
                time.sleep(8)
                continue
            raise EngineIndisponivel(f"Groq: {type(exc).__name__}") from exc
        else:
            logp, nsp, cr = _confianca(payload)
            return Transcricao(
                engine="groq", config_label="C2", model=model,
                text=(payload.get("text") or "").strip(),
                raw=_json(payload), is_fallback=False,
                avg_logprob=logp, no_speech_prob=nsp, compression_ratio=cr,
            )

    raise EngineIndisponivel("Groq: limite persistente") from ultimo


# --------------------------------------------------------------------------- #
# Engine 2 — Gemini verbatim, config C4: REMOVIDA na Fase 6 (decisão 5)
# --------------------------------------------------------------------------- #
#
# `gemini_c4()` transcrevia verbatim numa chamada SEPARADA do juízo. Ela nunca
# teve chamador no avaliador, e não por descuido: o I-1 exige que transcrever e
# julgar aconteçam no MESMO turno, porque separar produz a C5 — 14,3 % contra
# 81,0 %, mesmo modelo e mesmo áudio. O `runner.py` monta o `Transcricao` da C4
# direto a partir do `transcript_verbatim` que o juiz emitiu.
#
# A função era morta E perigosa de ressuscitar: quem a encontrasse por busca
# teria em mãos exatamente a peça que reintroduz a C5, com um nome que diz C4.
# Foi por isso que ela estava declarada em `MORTAS_DE_PROPOSITO` como candidata
# a remoção — e a decisão 5 do Bruno removeu.
#
# **O baseline NÃO foi tocado**, inclusive a condição `C4@2026-08-03`: os
# números do §10 (81,0 % contra 14,3 %) são a fundação do I-1 e continuam
# citáveis em `baselines/asr_error_preservation/2026-08-04.json`. E quem
# precisar de transcrição solta para um baseline novo usa
# `scripts/run_transcription.py`, que é fora do caminho do avaliador e tem a
# sua própria implementação — nada aqui desabilita aquilo.
#
# `VERBATIM_INSTRUCTION` continua em `prompts.py`, comparada byte a byte com o
# script do baseline por `tests/test_evaluator_prompts.py`. A instrução é o que
# ancora o número; a função era só um jeito de chamá-la fora do mesmo turno.


# --------------------------------------------------------------------------- #
# Fallback de disponibilidade — faster-whisper local, C3
# --------------------------------------------------------------------------- #

_FW = None


def faster_whisper_c3(audio: pathlib.Path, *, model_size: str = "medium"
                      ) -> Transcricao:
    """Só quando a Groq não responde. **Marca `is_fallback=True`.**

    A diferença não é cosmética: 25% em morfologia contra os 50% da C2. Um
    veredito de morfologia ancorado nisto tem outro valor, e o banco precisa
    saber disso para o relatório não misturar as duas coisas.
    """
    global _FW
    if _FW is None:
        from faster_whisper import WhisperModel
        _FW = WhisperModel(model_size, device="cpu", compute_type="int8")

    segmentos, _ = _FW.transcribe(
        str(audio), language="de", temperature=0.0,
        initial_prompt=LITERAL_PROMPT_DE, word_timestamps=True,
    )
    partes = list(segmentos)
    # A C3 reporta os mesmos três campos que a C2, com os mesmos nomes — o
    # filtro do F2.7 vale para ela também, e a redução é a mesma.
    logp, nsp, cr = _confianca({"segments": [
        {"start": p.start, "end": p.end, "avg_logprob": p.avg_logprob,
         "no_speech_prob": p.no_speech_prob,
         "compression_ratio": p.compression_ratio} for p in partes]})
    return Transcricao(
        engine="faster_whisper", config_label="C3",
        model=f"faster-whisper-{model_size}",
        text=" ".join(p.text.strip() for p in partes).strip(),
        raw=None, is_fallback=True,
        avg_logprob=logp, no_speech_prob=nsp, compression_ratio=cr,
    )


def _json(payload: object) -> str:
    import json
    return json.dumps(payload, ensure_ascii=False)
