"""F2.11 — reaplica `engines_agree`/`confidence_tier` sob a definição nova.

Os transcripts das duas engines já estão em `asr_transcripts`. Recomputar a
concordância a partir deles é **determinístico e não gasta cota**: reavaliar a
sessão inteira custaria 75 chamadas e ainda mediria outra coisa, porque o
veredito do modelo não é reprodutível.

Só toca `error_events.engines_agree` e `.confidence_tier`. Nunca apaga linha, e
não encosta em `asr_transcripts`, `asr_divergences` (I-3, C-14) nem em
`production_events`.

`--dry-run` é o default.

Uso:
    .venv\\Scripts\\python scripts\\recompute_engines_agree.py --session 6
    .venv\\Scripts\\python scripts\\recompute_engines_agree.py --session 6 --apply
"""

from __future__ import annotations

import argparse

from tutor.config import get_settings
from tutor.evaluator.contract import MORFOLOGIA
from tutor.evaluator.divergence import concordam, similaridade
from tutor.state.db import connect


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--session", type=int, required=True)
    ap.add_argument("--apply", action="store_true",
                    help="grava. Sem isto, só mostra o que mudaria.")
    args = ap.parse_args()

    s = get_settings()
    con = connect(s.db_path)
    limiar = s.evaluator.agreement_min_ratio
    sid = args.session

    rows = con.execute(
        """SELECT e.id, e.category, e.evidence_de, e.confidence_tier,
                  e.engines_agree, e.agreement_basis, t.segment_idx, t.text AS gem
           FROM error_events e
           JOIN evaluations ev ON ev.id = e.evaluation_id
           JOIN asr_transcripts t ON t.id = ev.transcript_id
           WHERE e.session_id = ? ORDER BY t.segment_idx, e.id""", (sid,)).fetchall()

    print(f"sessão {sid} · limiar de acordo = {limiar} · "
          f"limiar avg_logprob = {s.evaluator.asr_avg_logprob_min} · "
          f"{len(rows)} erros\n")
    print(f"{'err':>4} {'seg':>4} {'categoria':<22} {'morf':<5} {'sim':>5} "
          f"{'agree':>11} {'tier':>15}  motivo")
    mudancas = []
    n_alta = 0
    for r in rows:
        acordo, base, sim = _avaliar(con, sid, r, limiar)
        morf = r["category"] in MORFOLOGIA
        tier = "alta" if (acordo or not morf) else "baixa"
        n_alta += tier == "alta"
        a0, t0 = r["engines_agree"], r["confidence_tier"]
        seta_a = f"{a0}→{int(acordo)}" if a0 != int(acordo) else f"   {a0}"
        seta_t = f"{t0}→{tier}" if t0 != tier else f"    {t0}"
        print(f"{r['id']:>4} {r['segment_idx']:>4} {r['category']:<22} "
              f"{'sim' if morf else '-':<5} {sim:>5.2f} {seta_a:>11} "
              f"{seta_t:>15}  {base}")
        if (a0, t0, r["agreement_basis"]) != (int(acordo), tier, base):
            mudancas.append((r["id"], int(acordo), tier, base))

    print(f"\ndepois: tier alta {n_alta} · baixa {len(rows) - n_alta}")
    print(f"linhas que mudam: {len(mudancas)}")

    if not args.apply:
        print("\n--dry-run (default): nada foi gravado. Use --apply.")
        return
    with con:
        for eid, acordo, tier, base in mudancas:
            con.execute(
                "UPDATE error_events SET engines_agree=?, confidence_tier=?,"
                " agreement_basis=? WHERE id=?", (acordo, tier, base, eid))
    print(f"\ngravado: {len(mudancas)} linhas. Nenhuma linha de ASR tocada.")


def _avaliar(con, sid, r, limiar) -> tuple[bool, str, float]:
    """Mesma ordem de decisão do `runner.avaliar`, sobre dado já gravado."""
    g = con.execute(
        """SELECT text, excluded_reason FROM asr_transcripts WHERE session_id=?
           AND segment_idx=? AND engine <> 'gemini'""",
        (sid, r["segment_idx"])).fetchone()
    if g is None:
        return False, "sem_segunda_engine", 0.0
    sim = similaridade(g["text"], r["gem"])
    if g["excluded_reason"]:
        return False, "c2_desqualificada", sim
    acordo = concordam(g["text"], r["gem"], limiar=limiar)
    return acordo, "acordo" if acordo else "discordancia", sim


if __name__ == "__main__":
    main()
