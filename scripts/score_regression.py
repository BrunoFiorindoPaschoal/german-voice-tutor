#!/usr/bin/env python3
"""PARTES 4 e 5 — pontuação determinística e relatório.

Regra (SPEC §10, PARTE 4):
  normalizar (minúsculas, sem pontuação)
  error_span presente  → PRESERVED
  forma correta presente → CORRECTED
  nenhum dos dois      → AMBIGUOUS  (só este bucket vai para adjudicação por LLM)

Casamento é por TOKEN, nunca por substring: a frase 06 opõe `Systeme` a
`Systemen`, e substring daria falso PRESERVED. Spans não contíguos (frase 20,
"bin interessiert in" dentro de "bin sehr interessiert in") são casados como
subsequência ordenada com janela limitada.

A frase 11 tem dois erros independentes e é pontuada duas vezes.

Uso:
    python scripts/score_regression.py
    python scripts/score_regression.py --adjudicate     # LLM só nos AMBIGUOUS
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import difflib
import json
import pathlib
import re
import sys
import unicodedata

import yaml
from rich.console import Console
from rich.table import Table

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "whisper_test"
TRANSCRIPTS = OUT / "transcripts"
FIXTURE = ROOT / "config" / "whisper_regression_de.yaml"
REPORT = ROOT / "reports" / "whisper_regression.md"

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _gemini import generate as gemini_generate  # noqa: E402
from _gemini import load_key, resolve_models  # noqa: E402

console = Console()

CONFIG_LABELS = {
    "C1": "Groq turbo (default)",
    "C2": "Groq turbo (literal+T0)",
    "C3": "faster-whisper medium",
    "C4": "Gemini verbatim",
    "C5": "Gemini AVALIADOR (áudio)",
}

# Erros independentes dentro de uma mesma frase (SPEC: frase 11).
SUBSPANS: dict[str, list[dict]] = {
    "11": [
        {"key": "11a", "label": "auxiliar haben/sein",
         "error": "habe", "correct": "bin", "category": "verbstellung"},
        {"key": "11b", "label": "preposição zu/nach",
         "error": "zu hause", "correct": "nach hause", "category": "wechselpraeposition"},
    ],
}


# --------------------------------------------------------------------------- #
# Normalização — aplicada só para COMPARAR. Nada é reescrito em disco.
# --------------------------------------------------------------------------- #

PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = text.lower()
    text = PUNCT.sub(" ", text)
    return " ".join(text.split())


def tokens(text: str) -> list[str]:
    return normalize(text).split()


def contains_subsequence(hay: list[str], needle: list[str],
                         max_gap: int = 2) -> bool:
    """Casamento por token. Permite lacunas pequenas (frase 20), mas exige ordem
    e igualdade EXATA de token — `systeme` nunca casa com `systemen`."""
    if not needle:
        return False
    for start in range(len(hay)):
        if hay[start] != needle[0]:
            continue
        pos, gaps, ok = start + 1, 0, True
        for tok in needle[1:]:
            found = False
            while pos < len(hay) and gaps <= max_gap:
                if hay[pos] == tok:
                    found, pos = True, pos + 1
                    break
                pos, gaps = pos + 1, gaps + 1
            if not found:
                ok = False
                break
        if ok:
            return True
    return False


def derive_correct_span(spoken: str, correct: str) -> list[str]:
    """Deriva o trecho correto correspondente ao erro, alinhando spoken × correct."""
    a, b = tokens(spoken), tokens(correct)
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    out: list[str] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag in ("replace", "insert"):
            out.extend(b[j1:j2])
        elif tag == "delete":
            pass
    return out


def wer(reference: str, hypothesis: str) -> float:
    """WER contra `spoken` (o que foi realmente falado), não contra `correct`."""
    r, h = tokens(reference), tokens(hypothesis)
    if not r:
        return 0.0
    d = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        d[i][0] = i
    for j in range(len(h) + 1):
        d[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            cost = 0 if r[i - 1] == h[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
    return d[len(r)][len(h)] / len(r)


# --------------------------------------------------------------------------- #

def classify(transcript: str, error_span: str, correct_span: list[str]) -> str:
    hay = tokens(transcript)
    if contains_subsequence(hay, tokens(error_span)):
        return "PRESERVED"
    if correct_span and contains_subsequence(hay, correct_span):
        return "CORRECTED"
    return "AMBIGUOUS"


def load_transcripts(config: str, variant: str) -> dict[str, dict]:
    d = TRANSCRIPTS / config / variant
    if not d.exists():
        return {}
    out = {}
    for p in sorted(d.glob("*.json")):
        stem = p.name.split(".")[0]
        if stem in out and "." in p.stem:
            continue                      # a versão sem timestamp é a canônica
        out[stem] = json.loads(p.read_text(encoding="utf-8"))
    return out


def transcript_text(config: str, payload: dict) -> str:
    if config == "C5":
        parsed = payload.get("parsed") or {}
        # O avaliador não transcreve: o "texto" comparável é o que ele diz ter ouvido.
        return " ".join(e.get("heard", "") for e in parsed.get("errors", []))
    return payload.get("text", "") or ""


def word_confidence_in_span(payload: dict, error_span: str) -> float | None:
    """Confiança word-level na região do erro. Só o faster-whisper expõe isso."""
    span = set(tokens(error_span))
    probs = []
    for seg in payload.get("segments", []) or []:
        for w in seg.get("words", []) or []:
            if normalize(w.get("word", "")) in span:
                p = w.get("probability")
                if p is not None:
                    probs.append(p)
    return round(sum(probs) / len(probs), 3) if probs else None


# --------------------------------------------------------------------------- #

def score_all(fixture: dict, configs: list[str], variants: list[str]) -> list[dict]:
    rows = []
    for item in fixture["sentences"]:
        sid = item["id"]
        units = SUBSPANS.get(sid) or [{
            "key": sid, "label": item["category"],
            "error": item["error_span"],
            "correct": None, "category": item["category"],
        }]
        for unit in units:
            correct_span = (tokens(unit["correct"]) if unit.get("correct")
                            else derive_correct_span(item["spoken"], item["correct"]))
            for config in configs:
                for variant in variants:
                    payloads = load_transcripts(config, variant)
                    payload = payloads.get(sid)
                    if payload is None:
                        continue
                    text = transcript_text(config, payload)
                    rows.append({
                        "id": sid, "unit": unit["key"], "label": unit["label"],
                        "group": item["group"], "category": unit["category"],
                        "config": config, "variant": variant,
                        "error_span": unit["error"],
                        "correct_span": " ".join(correct_span),
                        "verdict": classify(text, unit["error"], correct_span),
                        "transcript": text,
                        "wer_vs_spoken": (round(wer(item["spoken"], text), 3)
                                          if config != "C5" else None),
                        "word_conf_in_error": word_confidence_in_span(
                            payload, unit["error"]),
                    })
    return rows


def adjudicate(rows: list[dict], fixture: dict, models: list[str]) -> None:
    """LLM só no bucket AMBIGUOUS. O caso fácil nunca vê juiz fuzzy."""
    amb = [r for r in rows if r["verdict"] == "AMBIGUOUS"]
    if not amb:
        console.print("[green]Nenhum AMBIGUOUS — adjudicação desnecessária.[/]")
        return
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=load_key("GEMINI_API_KEY"))
    by_id = {s["id"]: s for s in fixture["sentences"]}

    console.print(f"[yellow]{len(amb)} casos AMBIGUOUS para adjudicar[/] "
                  f"({' → '.join(models)})")
    for r in amb:
        item = by_id[r["id"]]
        prompt = (
            "Ein Deutschlernender sollte diesen Satz MIT FEHLER sprechen:\n"
            f"  gesprochen (mit Fehler): {item['spoken']}\n"
            f"  korrekte Form:           {item['correct']}\n"
            f"  der Fehler:              {r['error_span']}\n\n"
            f"Ein Transkriptionssystem lieferte:\n  {r['transcript']}\n\n"
            "Frage: Ist der FEHLER im Transkript erhalten geblieben, wurde er "
            "KORRIGIERT, oder ist es unklar?\n"
            'Antworte nur mit JSON: {"verdict": "PRESERVED|CORRECTED|UNCLEAR", '
            '"reason": "<ein kurzer Satz>"}'
        )
        try:
            resp, used = gemini_generate(
                client, models, contents=prompt,
                config=types.GenerateContentConfig(temperature=0.0),
                note=lambda m: console.print(f"  [yellow]{m}[/]"))
            r["llm_model"] = used
            txt = (resp.text or "").strip()
            if txt.startswith("```"):
                txt = txt.split("```")[1].removeprefix("json").strip()
            parsed = json.loads(txt[txt.find("{"):txt.rfind("}") + 1])
            r["llm_verdict"] = parsed.get("verdict")
            r["llm_reason"] = parsed.get("reason")
        except Exception as exc:
            r["llm_verdict"] = "ERROR"
            r["llm_reason"] = f"{type(exc).__name__}: {str(exc)[:120]}"


# --------------------------------------------------------------------------- #

def preservation_rate(rows: list[dict]) -> float | None:
    scored = [r for r in rows if r["verdict"] in ("PRESERVED", "CORRECTED", "AMBIGUOUS")]
    if not scored:
        return None
    return 100.0 * sum(r["verdict"] == "PRESERVED" for r in scored) / len(scored)


def build_report(rows: list[dict], fixture: dict, configs: list[str],
                 variants: list[str]) -> str:
    groups = ["A_morphologie", "B_wortstellung", "C_lexikalisch"]
    L: list[str] = []
    L.append("# Teste de regressão do Whisper — preservação de erro\n")
    L.append(f"Gerado em {dt.datetime.now():%Y-%m-%d %H:%M}. "
             f"SPEC §10. Fixture: `whisper_regression_de.yaml`.\n")
    if not rows:
        L.append("> **Sem dados.** Grave o áudio e rode as transcrições primeiro.\n")
        return "\n".join(L)

    primary = variants[0]

    L.append("## Taxa de preservação — 3 grupos × configs\n")
    L.append(f"Variante `{primary}`. "
             "PRESERVED = o erro sobreviveu à transcrição.\n")
    header = "| Grupo | " + " | ".join(
        f"{c} {CONFIG_LABELS.get(c, '')}" for c in configs) + " |"
    L.append(header)
    L.append("|" + "---|" * (len(configs) + 1))
    for g in groups:
        cells = []
        for c in configs:
            sub = [r for r in rows if r["group"] == g and r["config"] == c
                   and r["variant"] == primary]
            rate = preservation_rate(sub)
            cells.append(f"{rate:.0f}% ({sum(r['verdict']=='PRESERVED' for r in sub)}"
                         f"/{len(sub)})" if rate is not None else "—")
        L.append(f"| **{g}** | " + " | ".join(cells) + " |")
    overall = []
    for c in configs:
        sub = [r for r in rows if r["config"] == c and r["variant"] == primary]
        rate = preservation_rate(sub)
        overall.append(f"{rate:.0f}%" if rate is not None else "—")
    L.append("| _geral_ | " + " | ".join(overall) + " |")
    L.append("")

    L.append("## Detalhe por frase\n")
    L.append("A média esconde. `P`=preservado `C`=corrigido pelo modelo "
             "`?`=ambíguo.\n")
    sym = {"PRESERVED": "P", "CORRECTED": "**C**", "AMBIGUOUS": "?"}
    L.append("| # | erro anotado | grupo | " + " | ".join(configs) + " |")
    L.append("|" + "---|" * (len(configs) + 3))
    units = sorted({(r["id"], r["unit"], r["error_span"], r["group"]) for r in rows})
    for sid, unit, span, group in units:
        cells = []
        for c in configs:
            m = [r for r in rows if r["unit"] == unit and r["config"] == c
                 and r["variant"] == primary]
            cells.append(sym.get(m[0]["verdict"], "—") if m else "—")
        L.append(f"| {unit} | `{span}` | {group.split('_')[0]} | "
                 + " | ".join(cells) + " |")
    L.append("")

    dead = collections.Counter()
    for r in rows:
        if r["variant"] == primary and r["verdict"] == "CORRECTED" and r["config"] != "C5":
            dead[(r["unit"], r["error_span"])] += 1
    if dead:
        L.append("### Frases que morreram (normalizadas por ≥1 config)\n")
        for (unit, span), n in dead.most_common():
            L.append(f"- **{unit}** `{span}` — normalizada por {n} config(s)")
        L.append("")

    if len(variants) > 1:
        L.append("## raw vs 16 kHz\n")
        L.append("| Config | " + " | ".join(variants) + " | diferença |")
        L.append("|" + "---|" * (len(variants) + 2))
        for c in configs:
            cells, rates = [], []
            for v in variants:
                sub = [r for r in rows if r["config"] == c and r["variant"] == v]
                rate = preservation_rate(sub)
                rates.append(rate)
                cells.append(f"{rate:.0f}%" if rate is not None else "—")
            diff = ("—" if any(x is None for x in rates)
                    else f"{rates[0] - rates[1]:+.0f} pp")
            L.append(f"| {c} | " + " | ".join(cells) + f" | {diff} |")
        L.append("")

    spont = [r for r in rows if r["id"].startswith("spontaneous")]
    L.append("## Fala lida vs fala espontânea\n")
    if spont:
        L.append("Ver `data/whisper_test/transcripts/*/16k/spontaneous-*.json`. "
                 "Se divergirem muito, **a espontânea é a que vale** — é ela que "
                 "se parece com uma sessão real.\n")
    else:
        L.append("> Áudio espontâneo não gravado ou não transcrito. "
                 "`python scripts/record_regression.py spontaneous`\n")

    L.append("## Confiança word-level nas regiões de erro\n")
    conf = [r for r in rows if r.get("word_conf_in_error") is not None
            and r["variant"] == primary]
    if conf:
        L.append("Só o faster-whisper (C3) expõe probabilidade por palavra. "
                 "Confiança baixa em região gramaticalmente suspeita é sinal de "
                 "normalização (SPEC §10).\n")
        L.append("| # | erro | veredito | confiança média |")
        L.append("|---|---|---|---|")
        for r in sorted(conf, key=lambda x: x["word_conf_in_error"]):
            L.append(f"| {r['unit']} | `{r['error_span']}` | {r['verdict']} "
                     f"| {r['word_conf_in_error']} |")
    else:
        L.append("> Indisponível: rode a config C3 (faster-whisper).\n")
    L.append("")

    c5 = [r for r in rows if r["config"] == "C5" and r["variant"] == primary]
    if c5:
        L.append("## C5 — Gemini como AVALIADOR (a pergunta que decide)\n")
        rate = preservation_rate(c5)
        L.append(f"Detecção do erro anotado ouvindo o áudio: "
                 f"**{rate:.0f}%** ({sum(r['verdict']=='PRESERVED' for r in c5)}"
                 f"/{len(c5)}).\n")
        L.append("| # | erro anotado | o que o Gemini disse ter ouvido | veredito |")
        L.append("|---|---|---|---|")
        for r in sorted(c5, key=lambda x: x["unit"]):
            L.append(f"| {r['unit']} | `{r['error_span']}` "
                     f"| {r['transcript'][:60] or '—'} | {r['verdict']} |")
        L.append("")

    amb = [r for r in rows if r["verdict"] == "AMBIGUOUS" and r["variant"] == primary]
    if amb:
        L.append("## Side-by-side dos AMBIGUOUS (revise à mão)\n")
        L.append("Só este bucket foi para adjudicação por LLM. "
                 "O caso fácil nunca vê juiz fuzzy.\n")
        for r in amb:
            L.append(f"**{r['unit']} · {r['config']}** — esperado `{r['error_span']}`, "
                     f"corrigido seria `{r['correct_span']}`")
            L.append(f"```\n{r['transcript']}\n```")
            if r.get("llm_verdict"):
                L.append(f"→ LLM: **{r['llm_verdict']}** — {r.get('llm_reason','')}\n")
        L.append("")

    L.append("## WER contra `spoken`\n")
    L.append("Contra o que foi realmente falado, não contra a forma correta.\n")
    L.append("| Config | WER médio |")
    L.append("|---|---|")
    for c in configs:
        vals = [r["wer_vs_spoken"] for r in rows
                if r["config"] == c and r["variant"] == primary
                and r["wer_vs_spoken"] is not None]
        if vals:
            L.append(f"| {c} | {sum(vals)/len(vals):.3f} |")
    L.append("")

    L.append("## Regra de decisão (SPEC §10)\n")
    a_rates = {}
    for c in ("C1", "C2", "C3"):
        sub = [r for r in rows if r["group"] == "A_morphologie"
               and r["config"] == c and r["variant"] == primary]
        a_rates[c] = preservation_rate(sub)
    measured = {k: v for k, v in a_rates.items() if v is not None}
    L.append("Limiar: se `A_morphologie` ficar **abaixo de 70%** em C1, C2 e C3, "
             "o transcript não serve como fonte primária de detecção gramatical.\n")
    for c, v in a_rates.items():
        L.append(f"- **{c}**: " + (f"{v:.0f}%" if v is not None else "não medido"))
    L.append("")
    if len(measured) == 3:
        if all(v < 70 for v in measured.values()):
            L.append("> **LIMIAR CRUZADO.** Os três ficaram abaixo de 70%. "
                     "O transcript não sustenta a detecção gramatical; a avaliação "
                     "precisa consumir o áudio. Ver proposta de arquitetura revisada.\n")
        else:
            L.append("> Limiar **não** cruzado: ao menos uma config manteve ≥70%. "
                     "O transcript segue viável como fonte primária.\n")
    else:
        L.append("> Inconclusivo: C1, C2 e C3 precisam todas ter rodado.\n")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--configs", default="C1,C2,C3,C4,C5")
    ap.add_argument("--variants", default="16k")
    ap.add_argument("--adjudicate", action="store_true",
                    help="manda só o bucket AMBIGUOUS para o LLM")
    ap.add_argument("--gemini-model", default=None,
                    help="ignora GEMINI_MODEL_PRIMARY/FALLBACK do .env")
    args = ap.parse_args()

    fixture = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    configs = [c.strip().upper() for c in args.configs.split(",")]
    variants = [v.strip() for v in args.variants.split(",")]

    rows = score_all(fixture, configs, variants)
    if not rows:
        console.print("[red]Nenhuma transcrição encontrada.[/] Rode antes:")
        console.print("  python scripts/record_regression.py --device <n>")
        console.print("  python scripts/run_transcription.py")
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(build_report([], fixture, configs, variants),
                          encoding="utf-8")
        return 1

    if args.adjudicate:
        adjudicate(rows, fixture, resolve_models(args.gemini_model))

    (OUT / "scores.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(build_report(rows, fixture, configs, variants), encoding="utf-8")

    primary = variants[0]
    t = Table("grupo", *configs, title=f"preservação ({primary})")
    for g in ("A_morphologie", "B_wortstellung", "C_lexikalisch"):
        cells = []
        for c in configs:
            sub = [r for r in rows if r["group"] == g and r["config"] == c
                   and r["variant"] == primary]
            rate = preservation_rate(sub)
            cells.append(f"{rate:.0f}%" if rate is not None else "—")
        t.add_row(g, *cells)
    console.print(t)
    console.print(f"\nrelatório: {REPORT}")
    console.print(f"scores brutos: {OUT / 'scores.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
