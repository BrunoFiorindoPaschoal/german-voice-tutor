"""Fase 7, bloco 4.2 — precisão/recall do detector `recasts.detectar()` contra
o rótulo humano (molde do `v3_score.py`).

Só roda depois de `feedback_label.py` ter rotulado a fixture inteira — antes
disso os números não existem, e este script recusa.

Zero API. Não escreve nada.

    .venv\\Scripts\\python scripts\\feedback_score.py
"""

from __future__ import annotations

import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "baselines" / "feedback_movements" / "fixture.yaml"


def main() -> int:
    if not FIXTURE.exists():
        print(f"{FIXTURE} não existe. Gere com scripts/feedback_fixture.py.")
        return 1

    doc = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    segs = doc["segmentos"]

    pendentes = [s for s in segs if s.get("rotulo_humano_kind") is None]
    if pendentes:
        print(f"{len(pendentes)} de {len(segs)} pares SEM rótulo humano. "
              "Rode scripts/feedback_label.py até terminar — "
              "precisão parcial seria número fabricado (C-9).")
        print("TETO DECLARADO: a precisão de recasts.detectar() não está "
              "medida.")
        return 1

    # kind ∈ {recast, esclarecimento, nenhum}; 'nenhum' no humano = modelo
    # não deveria ter detectado nada.
    tp = fp = fn = tn = 0
    ambiguos_humano = 0
    for s in segs:
        humano = s["rotulo_humano_kind"]
        modelo = s.get("_modelo_kind") or "nenhum"
        if s.get("duvida"):
            ambiguos_humano += 1
        if humano != "nenhum" and modelo == humano:
            tp += 1
        elif humano == "nenhum" and modelo == "nenhum":
            tn += 1
        elif humano == "nenhum" and modelo != "nenhum":
            fp += 1
        elif humano != "nenhum" and modelo != humano:
            fn += 1

    n = len(segs)
    precisao = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None

    print("PRECISÃO/RECALL — recasts.detectar() × rótulo humano\n")
    print(f"n={n} · tp={tp} · fp={fp} · fn={fn} · tn={tn} · "
          f"dúvida do Bruno em {ambiguos_humano} par(es)")
    print(f"precisão: {precisao:.0%}" if precisao is not None else
          "precisão: sem denominador (nenhum positivo do modelo)")
    print(f"recall:   {recall:.0%}" if recall is not None else
          "recall:   sem denominador (nenhum positivo no rótulo humano)")
    print("\nn=20 é PISO de amostra, não é uma taxa de erro estável — leia "
          "como ordem de grandeza, não como precisão de produção.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
