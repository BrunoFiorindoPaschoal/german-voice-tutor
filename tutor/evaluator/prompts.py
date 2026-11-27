"""Os prompts do baseline §10, **literalmente** os mesmos.

Não são texto novo. São as strings exatas que produziram os números do
`baselines/asr_error_preservation/2026-08-04.json`, e mudar uma vírgula aqui
invalida a comparação com aquele baseline sem que nada quebre.

`tests/test_evaluator_prompts.py` compara byte a byte com
`scripts/run_transcription.py`. Se alguém editar um dos dois lados, o teste
falha — que é a única forma de essa fidelidade não apodrecer.

Números que estas duas strings carregam, medidos em 21 unidades de erro:

| condição            | geral | morfologia |
|---------------------|-------|------------|
| C1 Groq turbo       | 71,4% | 38%        |
| **C2** = `LITERAL_PROMPT_DE`     | **81,0%** | **50%** |
| C3 faster-whisper med            | 71,4% | 25%        |
| **C4** = `VERBATIM_INSTRUCTION`  | **81,0%** | **50%** |
| C5 juiz sem transcrever          | 14,3% | 12%        |

A distância C4 → C5 (81,0% contra 14,3%, mesmo modelo, mesmo áudio) é o que
sustenta o I-1: o que ancora o juízo é **emitir a transcrição verbatim**, não
ter acesso ao áudio.
"""

from __future__ import annotations

#: C2 — `prompt` do Groq, com `temperature=0`. Ver o cabeçalho.
LITERAL_PROMPT_DE = (
    "Wörtliche Transkription eines Deutschlernenden. Übernimm exakt, was gesagt "
    "wurde, auch wenn es grammatikalisch falsch ist. Korrigiere nichts. Behalte "
    "Fehler bei Artikeln, Kasus, Adjektivendungen und Wortstellung genau so bei. "
    "Schreibe Häsitationen (ähm, äh), Wiederholungen und Selbstkorrekturen mit."
)

#: C4 — instrução do Gemini transcrevendo o áudio. Ver o cabeçalho.
VERBATIM_INSTRUCTION = (
    "Transkribiere diese Audioaufnahme WÖRTLICH auf Deutsch.\n"
    "Der Sprecher ist Deutschlernender und macht absichtlich Fehler.\n"
    "KORRIGIERE NICHTS. Übernimm jeden grammatikalischen Fehler exakt so, wie er "
    "gesprochen wurde — falsche Artikel, falsche Kasusendungen, falsche "
    "Adjektivdeklination, falsche Wortstellung, falsche Präpositionen.\n"
    "Schreibe auch Häsitationen und Wiederholungen mit.\n"
    "Gib NUR den transkribierten Text aus, ohne Kommentar."
)
