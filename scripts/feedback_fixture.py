"""Fase 7, bloco 4.2 — gera a fixture de `feedback_movements` para rotulagem
humana (molde do V-3: `asr_hallucination_fixture.py` → `v3_label.py` →
`v3_score.py`).

### Por que isto gasta API, e por que é pouco

`recasts.py` nunca persistiu o que o detector decidiu — só o `.md` com a
tabela agregada. Para medir a PRECISÃO do detector (não só a contagem) é
preciso o rótulo do modelo, par a par, ao lado do rótulo humano. Como as
sessões já avaliadas nunca gravaram isso, a única forma honesta de obter os
dois lados é rodar `recasts.detectar()` de novo sobre os mesmos pares — não
inventar o rótulo do modelo a partir do `.md` agregado.

**Restrito a pares de sessões JÁ avaliadas** (a instrução do Bruno): nenhuma
sessão nova roda, nenhum áudio novo é cortado, e o número de chamadas é
pequeno — ~20 pares cabem em 1-2 lotes de `detectar()` (lote=12).

### Por que os rótulos do modelo NÃO aparecem no arquivo de rotulagem

Mesma disciplina do V-3: "os números aparecem DEPOIS, nunca antes". Se
`feedback_label.py` mostrasse o `kind` do modelo antes do rótulo humano, a
rotulagem viraria uma concordância com o detector, e a precisão medida em
cima disso seria circular. O rótulo do modelo fica em `_modelo_*`, em
`baselines/feedback_movements/fixture.yaml` (versionado, mesmo padrão de
`baselines/asr_hallucination/`) — `feedback_label.py` não os lê nem mostra;
só `feedback_score.py` os usa, depois do rótulo humano estar completo.

Zero API adicional além da chamada de `detectar()` sobre os pares
amostrados.

    .venv\\Scripts\\python scripts\\feedback_fixture.py --n 20
"""

from __future__ import annotations

import argparse
import pathlib
import random
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import yaml                                            # noqa: E402

from tutor.config import get_settings                  # noqa: E402
from tutor.evaluator import recasts                     # noqa: E402
from tutor.state import db                              # noqa: E402

FIXTURE = RAIZ / "baselines" / "feedback_movements" / "fixture.yaml"


def _turnos(con, session_id: int) -> list[tuple[int, str, str]]:
    return [
        (r["idx"], r["speaker"], r["text_live"])
        for r in con.execute(
            "SELECT idx, speaker, text_live FROM session_turns "
            "WHERE session_id=? ORDER BY idx", (session_id,))
    ]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()

    settings = get_settings()
    con = db.connect(settings.db_path)

    sessoes = [r["id"] for r in con.execute(
        "SELECT id FROM sessions WHERE status='evaluated' ORDER BY id")]
    if not sessoes:
        print("nenhuma sessão evaluated: nada a amostrar.")
        return 1

    todos_pares = []
    for sid in sessoes:
        pares = recasts.montar_pares(_turnos(con, sid))
        for p in pares:
            if p.aluno.strip() and p.tutor.strip():
                todos_pares.append((sid, p))

    if len(todos_pares) < args.n:
        print(f"só {len(todos_pares)} pares elegíveis (pedido: {args.n}).")
        args.n = len(todos_pares)

    rng = random.Random(args.seed)
    amostra = rng.sample(todos_pares, args.n)
    amostra.sort(key=lambda t: (t[0], t[1].idx))

    gemini_key = settings.gemini_api_key.get_secret_value()
    models = [settings.gemini_model_primary]
    if settings.gemini_model_fallback:
        models.append(settings.gemini_model_fallback)

    por_pair = [p for _, p in amostra]
    resultado = recasts.detectar(por_pair, gemini_key, models=models)
    print(f"detectar(): {resultado.chamadas} chamada(s) Gemini, "
          f"{resultado.n_pares} pares, {len(resultado.detectados)} "
          f"movimento(s) detectado(s).")

    modelo_por_idx = {d.idx: d for d in resultado.detectados}

    segmentos = []
    for sid, p in amostra:
        modelo = modelo_por_idx.get(p.idx)
        segmentos.append({
            "session_id": sid,
            "pair_idx": p.idx,
            "aluno_de": p.aluno,
            "tutor_de": p.tutor,
            "rotulo_humano_kind": None,   # recast | esclarecimento | nenhum
            "rotulo_humano_category": None,
            "duvida": False,
            "nota": "",
            # Do modelo — NÃO mostrado durante a rotulagem (ver cabeçalho).
            "_modelo_kind": modelo.kind if modelo else None,
            "_modelo_category": modelo.category if modelo else None,
            "_modelo_ambiguous": bool(modelo.ambiguous) if modelo else False,
        })

    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    cabecalho = (
        "# Fixture de feedback_movements (Fase 7, bloco 4.2)\n"
        "#\n"
        "# Rotule com scripts/feedback_label.py — NÃO edite _modelo_* à mão,\n"
        "# e não leia esses campos antes de rotular (circularidade, ver o\n"
        "# cabeçalho de scripts/feedback_fixture.py).\n"
        "#\n"
        "# rotulo_humano_kind: recast | esclarecimento | nenhum\n"
        "# rotulo_humano_category: só quando kind=recast; uma das 17 do "
        "contrato\n\n"
    )
    with FIXTURE.open("w", encoding="utf-8") as f:
        f.write(cabecalho)
        yaml.safe_dump({"segmentos": segmentos}, f, allow_unicode=True,
                        sort_keys=False, default_flow_style=False)

    print(f"\n{len(segmentos)} pares escritos em {FIXTURE}")
    print("Rotule com: .venv\\Scripts\\python scripts\\feedback_label.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
