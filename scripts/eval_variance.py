"""F2.12.b — a variância do avaliador entre execuções idênticas.

A pergunta: se `error_events` oscilar 13→9 entre duas rodadas do MESMO áudio
com o MESMO código, todo número reavaliado deste projeto é ruído, e é melhor
saber agora do que na Fase 4 com o dashboard plotando a curva.

`temperature=0` está setado em todo caminho de chamada, mas isso **não é
garantia de determinismo** numa API hospedada: batching, roteamento e troca de
build do modelo mudam a saída sem aviso.

Este script tira uma fotografia das seis tabelas, roda o avaliador, e grava o
delta num arquivo. **Custa 75 chamadas por execução** — não o rode por engano.

Uso:
    .venv\\Scripts\\python scripts\\eval_variance.py --session 6 --dry-run
    .venv\\Scripts\\python scripts\\eval_variance.py --session 6 --apply
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import subprocess
import tempfile

from tutor.config import get_settings
from tutor.evaluator import runner
from tutor.state.db import connect

TABELAS = ("evaluations", "asr_transcripts", "asr_divergences",
           "error_events", "lexical_gaps", "production_events")


def _foto(con, sid: int) -> dict:
    d = {t: con.execute(f"SELECT count(*) FROM {t} WHERE session_id=?",
                        (sid,)).fetchone()[0] for t in TABELAS}
    # `production_events` é destaque: é a tabela que alimenta a métrica-mestre.
    d["production_events_produced"] = con.execute(
        "SELECT count(*) FROM production_events WHERE session_id=?"
        " AND event_type='produced'", (sid,)).fetchone()[0]
    d["error_events_por_categoria"] = {
        r[0]: r[1] for r in con.execute(
            "SELECT category, count(*) FROM error_events WHERE session_id=?"
            " GROUP BY 1 ORDER BY 1", (sid,))}
    return d


def _git_head() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()[:12]
    except Exception:  # noqa: BLE001
        return "desconhecido"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--session", type=int, required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--out", type=pathlib.Path,
                    default=pathlib.Path("baselines/eval_variance.json"))
    args = ap.parse_args()

    s = get_settings()
    con = connect(s.db_path)
    antes = _foto(con, args.session)
    print("antes:", json.dumps(antes, ensure_ascii=False, indent=2))

    if not args.apply:
        o = runner.orcar(con, args.session, s,
                         tmp=pathlib.Path(tempfile.mkdtemp()))
        print(f"\n--dry-run: custaria {o.chamadas_gemini} Gemini + "
              f"{o.chamadas_groq} Groq = "
              f"{o.chamadas_gemini + o.chamadas_groq} chamadas.")
        return

    res = runner.avaliar(con, args.session, s,
                         tmp=pathlib.Path(tempfile.mkdtemp()))
    depois = _foto(con, args.session)
    print("\ndepois:", json.dumps(depois, ensure_ascii=False, indent=2))

    delta = {k: (antes[k], depois[k]) for k in TABELAS if antes[k] != depois[k]}
    print("\n=== DELTA POR TABELA ===")
    for t in TABELAS:
        marca = "  <<<" if antes[t] != depois[t] else ""
        print(f"  {t:<22} {antes[t]:>4} -> {depois[t]:>4}{marca}")
    print(f"\n  produced (métrica-mestre) "
          f"{antes['production_events_produced']} -> "
          f"{depois['production_events_produced']}"
          + ("  <<< A TABELA QUE ALIMENTA A MÉTRICA-MESTRE SE MOVEU"
             if antes["production_events_produced"]
             != depois["production_events_produced"] else ""))

    registro = {
        "medido_em": dt.datetime.now().isoformat(timespec="seconds"),
        "session_id": args.session,
        "git_head": _git_head(),
        "chamadas": {"gemini": res.chamadas_gemini, "groq": res.chamadas_groq},
        "antes": antes, "depois": depois, "delta": delta,
        "nota": ("`temperature=0` não é garantia de determinismo numa API "
                 "hospedada. Uma rodada só não estabelece variância: ela "
                 "estabelece a FOTOGRAFIA sob este commit. O delta só é "
                 "legítimo entre duas rodadas com o MESMO código."),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    historico = []
    if args.out.exists():
        historico = json.loads(args.out.read_text(encoding="utf-8"))
    historico.append(registro)
    args.out.write_text(json.dumps(historico, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    print(f"\ngravado em {args.out} ({len(historico)} rodadas registradas)")


if __name__ == "__main__":
    main()
