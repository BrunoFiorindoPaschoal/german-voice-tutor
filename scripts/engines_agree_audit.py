"""F2.11 — por que `engines_agree` sai 0 em 13 de 13 erros da sessão 6.

Este script **mede, não conserta**. Ele põe lado a lado, para cada `error_event`,
o trecho que o Gemini emitiu (`evidence_de`), o transcript inteiro das duas
engines para aquele segmento, e o primeiro token do trecho que `concordam()` não
achou do lado da Groq. É o dado que faltava para decidir se 100% de discordância
é ASR ruim ou critério errado.

A saída vai para `reports/`, que é gitignored: contém fala do Bruno.

Uso:
    .venv\\Scripts\\python scripts\\engines_agree_audit.py --session 6
"""

from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import re

from tutor.config import get_settings
from tutor.evaluator.contract import MORFOLOGIA
from tutor.evaluator.divergence import (
    ancorado, concordam, similaridade, tokenizar,
)
from tutor.evaluator.prompts import LITERAL_PROMPT_DE
from tutor.state.db import connect

_T = re.compile(r"[^\W\d_]+", re.UNICODE)
#: Mesma heurística provisória do `asr_confidence_probe.py`: um transcript curto
#: feito quase só de palavras do próprio `initial_prompt` é vazamento, não fala.
#: É rótulo meu, não do Bruno — não vira filtro sem fixture rotulada (C-9).
_PROMPT_TOKENS = {t.casefold() for t in _T.findall(LITERAL_PROMPT_DE)}


def _cheira_a_vazamento(texto: str) -> bool:
    toks = [t.casefold() for t in _T.findall(texto)]
    if not toks or len(toks) > 6:
        return False
    return sum(t in _PROMPT_TOKENS for t in toks) / len(toks) >= 0.5


def _primeiro_token_ausente(trecho: str, texto: str) -> str | None:
    """Onde a definição ANTIGA de `concordam()` quebrava — mantido como
    diagnóstico: é o que mostra se o acordo morria no erro ou num vizinho."""
    it = iter(t.casefold() for t in tokenizar(texto))
    for esperado in (t.casefold() for t in tokenizar(trecho)):
        if not any(t == esperado for t in it):
            return esperado
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--session", type=int, required=True)
    ap.add_argument("--out", type=pathlib.Path, default=None)
    args = ap.parse_args()

    s = get_settings()
    con = connect(s.db_path)
    limiar = s.evaluator.agreement_min_ratio
    sid = args.session
    rows = con.execute(
        """SELECT e.id, e.category, e.evidence_de, e.correction_de,
                  e.confidence_tier, e.engines_agree, t.segment_idx, t.text AS gem
           FROM error_events e
           JOIN evaluations ev ON ev.id = e.evaluation_id
           JOIN asr_transcripts t ON t.id = ev.transcript_id
           WHERE e.session_id = ? ORDER BY t.segment_idx, e.id""", (sid,)).fetchall()

    L: list[str] = [
        f"# F2.11 — auditoria de `engines_agree`, sessão {sid}", "",
        f"Gerado em {dt.datetime.now().isoformat(timespec='seconds')} por "
        "`scripts/engines_agree_audit.py`. Contém fala do Bruno: fora do git.", "",
        f"{len(rows)} `error_events`.", "",
    ]

    n_vaz = n_art = n_acordo = 0
    for r in rows:
        g = con.execute(
            """SELECT text, engine, is_fallback FROM asr_transcripts
               WHERE session_id=? AND segment_idx=? AND engine <> 'gemini'""",
            (sid, r["segment_idx"])).fetchone()
        groq = g["text"] if g else ""
        ev = r["evidence_de"]
        vaz = _cheira_a_vazamento(groq)
        acordo = concordam(groq, r["gem"], limiar=limiar)
        n_vaz += vaz
        n_acordo += acordo
        n_art += (not acordo) and (not vaz)
        L += [
            f"## err {r['id']} · seg {r['segment_idx']} · `{r['category']}`"
            f"{' (MORFOLOGIA)' if r['category'] in MORFOLOGIA else ''}", "",
            f"- `tier` **{r['confidence_tier']}** · `engines_agree` "
            f"**{r['engines_agree']}**",
            f"- `evidence_de`: `{ev}`",
            f"- correção proposta: `{r['correction_de']}`",
            f"- **Gemini (C4)**: {r['gem']}",
            f"- **Groq ({g['engine'] if g else '--'})**: {groq}",
            f"- `ancorado()` = {ancorado(r['gem'], ev)} · similaridade do "
            f"segmento = **{similaridade(groq, r['gem']):.2f}** · "
            f"`concordam(limiar={limiar})` = **{acordo}**",
            f"- 1º token do trecho ausente na Groq (critério ANTIGO): "
            f"`{_primeiro_token_ausente(ev, groq)}`",
            f"- Groq cheira a vazamento do `initial_prompt`: "
            f"**{'sim' if vaz else 'não'}** — rótulo AUTOMÁTICO e provisório; "
            "a olho são 5 dos 13, e esse 5 é rótulo manual, **não medição** "
            "(C-9: só vira filtro com fixture rotulada pelo Bruno)", "",
        ]

    L += [
        "## Resumo", "",
        f"- erros: {len(rows)} · com acordo: {n_acordo}",
        f"- discordância com a Groq vazando o prompt: {n_vaz}",
        f"- discordância sem vazamento (as duas ouviram fala): {n_art}",
    ]
    out = args.out or (pathlib.Path("reports") /
                       f"engines_agree_audit_s{sid}.md")
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(L), encoding="utf-8")
    print(f"escrito: {out}  ({len(rows)} erros, {n_vaz} com vazamento)")


if __name__ == "__main__":
    main()
