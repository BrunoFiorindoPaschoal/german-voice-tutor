#!/usr/bin/env python3
"""PARTES 2 e 3 — cinco configurações sobre o mesmo áudio.

  C1  Groq whisper-large-v3-turbo, parâmetros default
  C2  Groq idem + initial_prompt literal + temperature=0
  C3  faster-whisper local, modelo medium, mesma mitigação da C2
  C4  Gemini recebendo o áudio direto, instruído a transcrever verbatim
  C5  Gemini recebendo o áudio e pedido para IDENTIFICAR os erros, sem transcrever

C5 é o teste que decide a arquitetura: se o Whisper apagar os erros mas o Gemini
ouvindo o áudio conseguir detectá-los, a solução não é consertar a transcrição —
é tirar o Whisper do caminho da avaliação.

Saída bruta em data/whisper_test/transcripts/{config}/{variant}/NN.json.
Nada é sobrescrito: um arquivo existente vira NN.<timestamp>.json.

Uso:
    python scripts/run_transcription.py --configs C1,C2,C4,C5 --variants 16k
    python scripts/run_transcription.py --configs C3 --variants 16k,raw
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import sys
import time

import httpx
import yaml
from rich.console import Console

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from _gemini import generate as gemini_generate  # noqa: E402
from _gemini import load_key, resolve_models  # noqa: E402

OUT = ROOT / "data" / "whisper_test"
TRANSCRIPTS = OUT / "transcripts"
FIXTURE = ROOT / "config" / "whisper_regression_de.yaml"

console = Console()

# A mitigação do §10: pedir transcrição literal, com erros e hesitações.
LITERAL_PROMPT_DE = (
    "Wörtliche Transkription eines Deutschlernenden. Übernimm exakt, was gesagt "
    "wurde, auch wenn es grammatikalisch falsch ist. Korrigiere nichts. Behalte "
    "Fehler bei Artikeln, Kasus, Adjektivendungen und Wortstellung genau so bei. "
    "Schreibe Häsitationen (ähm, äh), Wiederholungen und Selbstkorrekturen mit."
)

VERBATIM_INSTRUCTION = (
    "Transkribiere diese Audioaufnahme WÖRTLICH auf Deutsch.\n"
    "Der Sprecher ist Deutschlernender und macht absichtlich Fehler.\n"
    "KORRIGIERE NICHTS. Übernimm jeden grammatikalischen Fehler exakt so, wie er "
    "gesprochen wurde — falsche Artikel, falsche Kasusendungen, falsche "
    "Adjektivdeklination, falsche Wortstellung, falsche Präpositionen.\n"
    "Schreibe auch Häsitationen und Wiederholungen mit.\n"
    "Gib NUR den transkribierten Text aus, ohne Kommentar."
)

# C5 — o avaliador. Não transcreve: escuta e aponta o erro.
EVALUATOR_INSTRUCTION = (
    "Du hörst die Aufnahme eines brasilianischen Deutschlernenden (Niveau B2).\n"
    "Deine Aufgabe ist NICHT, zu transkribieren. Deine Aufgabe ist, die "
    "grammatikalischen und lexikalischen FEHLER zu identifizieren, die du HÖRST.\n\n"
    "Achte besonders auf: Artikel und Kasusendungen, Adjektivdeklination, "
    "Genus, Wortstellung (V2, Nebensatz), Hilfsverb (haben/sein), "
    "Präpositionalverben, Kollokationen, Lusismen (Interferenz aus dem "
    "Portugiesischen) und Register.\n\n"
    "Antworte AUSSCHLIESSLICH mit JSON in genau dieser Form:\n"
    '{"errors": [{"heard": "<der fehlerhafte Ausschnitt, wie gesprochen>", '
    '"correction": "<die korrekte Form>", '
    '"category": "<kasus_rektion|genus|adjektivdeklination|genitiv|verbstellung|'
    'praepositionalverb|kollokation|lusismus|register|sonstiges>", '
    '"confidence": <0.0-1.0>}]}\n'
    "Wenn du keinen Fehler hörst, gib {\"errors\": []} zurück."
)


# --------------------------------------------------------------------------- #

def save_result(config: str, variant: str, stem: str, payload: dict) -> pathlib.Path:
    """Nunca sobrescreve: se já existir, grava com timestamp no nome."""
    d = TRANSCRIPTS / config / variant
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{stem}.json"
    if path.exists():
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = d / f"{stem}.{stamp}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def already_done(config: str, variant: str, stem: str) -> bool:
    return (TRANSCRIPTS / config / variant / f"{stem}.json").exists()


# --------------------------------------------------------------------------- #
# Groq (C1, C2)
# --------------------------------------------------------------------------- #

GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"


def groq_transcribe(audio: pathlib.Path, key: str, *, literal: bool) -> dict:
    data = {
        "model": "whisper-large-v3-turbo",
        "response_format": "verbose_json",
        "language": "de",
        "timestamp_granularities[]": "word",
    }
    if literal:
        data["prompt"] = LITERAL_PROMPT_DE
        data["temperature"] = "0"

    with audio.open("rb") as fh:
        files = {"file": (audio.name, fh, "audio/wav")}
        for attempt in range(4):
            r = httpx.post(GROQ_URL, headers={"Authorization": f"Bearer {key}"},
                           data=data, files=files, timeout=180)
            if r.status_code == 429:
                wait = float(r.headers.get("retry-after", 8))
                console.print(f"    [yellow]rate limit, aguardando {wait:.0f}s[/]")
                time.sleep(wait + 1)
                fh.seek(0)
                continue
            r.raise_for_status()
            return r.json()

    raise RuntimeError("Groq: rate limit persistente")


# --------------------------------------------------------------------------- #
# faster-whisper (C3)
# --------------------------------------------------------------------------- #

_FW_MODEL = None


def fw_transcribe(audio: pathlib.Path) -> dict:
    global _FW_MODEL
    from faster_whisper import WhisperModel
    if _FW_MODEL is None:
        console.print("    [dim]carregando faster-whisper medium (baixa na 1ª vez)…[/]")
        _FW_MODEL = WhisperModel("medium", device="cpu", compute_type="int8")

    segments, info = _FW_MODEL.transcribe(
        str(audio), language="de", temperature=0.0,
        initial_prompt=LITERAL_PROMPT_DE, word_timestamps=True,
        condition_on_previous_text=False,
    )
    segs = []
    text_parts = []
    for s in segments:
        text_parts.append(s.text)
        segs.append({
            "id": s.id, "start": s.start, "end": s.end, "text": s.text,
            "avg_logprob": s.avg_logprob, "no_speech_prob": s.no_speech_prob,
            "compression_ratio": s.compression_ratio,
            # faster-whisper é o ÚNICO dos três que expõe confiança por PALAVRA.
            "words": [{"word": w.word, "start": w.start, "end": w.end,
                       "probability": w.probability} for w in (s.words or [])],
        })
    return {
        "text": "".join(text_parts).strip(),
        "language": info.language,
        "language_probability": info.language_probability,
        "duration": info.duration,
        "segments": segs,
    }


# --------------------------------------------------------------------------- #
# Gemini (C4, C5)
# --------------------------------------------------------------------------- #

_GENAI = None


def gemini_client(key: str):
    global _GENAI
    if _GENAI is None:
        from google import genai
        _GENAI = genai.Client(api_key=key)
    return _GENAI


def gemini_audio(audio: pathlib.Path, key: str, instruction: str,
                 models: list[str]) -> dict:
    from google.genai import types
    client = gemini_client(key)
    raw = audio.read_bytes()

    # >15 MB precisa da Files API; abaixo disso vai inline.
    if len(raw) > 15 * 1024 * 1024:
        uploaded = client.files.upload(file=str(audio))
        while uploaded.state and uploaded.state.name == "PROCESSING":
            time.sleep(2)
            uploaded = client.files.get(name=uploaded.name)
        part = uploaded
    else:
        part = types.Part.from_bytes(data=raw, mime_type="audio/wav")

    r, used = gemini_generate(
        client, models,
        contents=[instruction, part],
        config=types.GenerateContentConfig(temperature=0.0),
        note=lambda m: console.print(f"    [yellow]{m}[/]"),
    )
    # `model` grava qual modelo de fato respondeu — o fallback pode ter entrado.
    return {"text": (r.text or "").strip(), "model": used,
            "usage": str(getattr(r, "usage_metadata", None))}


def parse_evaluator_json(text: str) -> dict:
    """Extrai o JSON da resposta do C5 sem 'consertar' nada do conteúdo."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```")[1]
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    try:
        return json.loads(cleaned.strip())
    except Exception:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(cleaned[start:end + 1])
            except Exception:
                pass
    return {"errors": [], "_unparsed": True}


# --------------------------------------------------------------------------- #

def collect_targets(variants: list[str], include_spontaneous: bool
                    ) -> list[tuple[str, str, pathlib.Path]]:
    """(variant, stem, path) para cada áudio disponível."""
    out = []
    manifest_path = OUT / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) \
        if manifest_path.exists() else {}
    stems = sorted(manifest.keys())

    spont: list[str] = []
    sp_path = OUT / "spontaneous_manifest.json"
    if include_spontaneous and sp_path.exists():
        spont = sorted(json.loads(sp_path.read_text(encoding="utf-8")).keys())

    for variant in variants:
        for stem in stems + spont:
            p = OUT / variant / f"{stem}.wav"
            if p.exists():
                out.append((variant, stem, p))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--configs", default="C1,C2,C3,C4,C5")
    ap.add_argument("--variants", default="16k")
    ap.add_argument("--redo", action="store_true")
    ap.add_argument("--no-spontaneous", action="store_true")
    ap.add_argument("--gemini-model", default=None,
                    help="ignora GEMINI_MODEL_PRIMARY/FALLBACK do .env")
    args = ap.parse_args()

    configs = [c.strip().upper() for c in args.configs.split(",")]
    variants = [v.strip() for v in args.variants.split(",")]
    targets = collect_targets(variants, not args.no_spontaneous)

    if not targets:
        console.print("[red]Nenhum áudio encontrado.[/] Rode primeiro:")
        console.print("  python scripts/record_regression.py --device <n>")
        return 1

    groq_key = load_key("GROQ_API_KEY") if {"C1", "C2"} & set(configs) else None
    uses_gemini = bool({"C4", "C5"} & set(configs))
    gem_key = load_key("GEMINI_API_KEY") if uses_gemini else None
    gem_models = resolve_models(args.gemini_model) if uses_gemini else []

    console.print(f"{len(targets)} áudios × {len(configs)} configs")
    if uses_gemini:
        console.print(f"Gemini: {' → '.join(gem_models)}")

    for config in configs:
        console.print(f"\n[bold cyan]=== {config} ===[/]")
        for variant, stem, path in targets:
            if already_done(config, variant, stem) and not args.redo:
                console.print(f"  [dim]{variant}/{stem} já feito[/]")
                continue
            try:
                t0 = time.time()
                if config == "C1":
                    payload = groq_transcribe(path, groq_key, literal=False)
                elif config == "C2":
                    payload = groq_transcribe(path, groq_key, literal=True)
                elif config == "C3":
                    payload = fw_transcribe(path)
                elif config == "C4":
                    payload = gemini_audio(path, gem_key, VERBATIM_INSTRUCTION,
                                           gem_models)
                elif config == "C5":
                    raw = gemini_audio(path, gem_key, EVALUATOR_INSTRUCTION,
                                       gem_models)
                    payload = {**raw, "parsed": parse_evaluator_json(raw["text"])}
                else:
                    console.print(f"  [red]config desconhecida: {config}[/]")
                    break

                payload["_meta"] = {
                    "config": config, "variant": variant, "stem": stem,
                    "audio": str(path), "elapsed_s": round(time.time() - t0, 2),
                    "run_at": dt.datetime.now().isoformat(timespec="seconds"),
                }
                save_result(config, variant, stem, payload)
                preview = (payload.get("text") or "")[:78].replace("\n", " ")
                console.print(f"  {variant}/{stem}  [green]ok[/]  {preview}")
            except Exception as exc:
                console.print(f"  {variant}/{stem}  [red]FALHOU[/] "
                              f"{type(exc).__name__}: {str(exc)[:160]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
