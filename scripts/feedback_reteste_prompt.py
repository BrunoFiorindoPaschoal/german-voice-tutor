"""Fase 7, bloco 4.2 (reteste) — roda `recasts.detectar()` com a INSTRUCAO
ajustada (drill explícito != recast implícito) sobre os MESMOS 20 pares já
rotulados pelo Bruno, e compara contra o rótulo humano gravado.

Não é uma amostra nova, não toca `sessions` nem `error_events`, e NÃO
sobrescreve `baselines/feedback_movements/fixture.yaml` — o rótulo humano
ali é o dado; isto só mede se o ajuste do prompt muda o veredito do modelo
sobre os mesmos pares. ~1-2 chamadas Gemini (lote=12, 20 pares).

    .venv\\Scripts\\python scripts\\feedback_reteste_prompt.py
"""

from __future__ import annotations

import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import yaml                                     # noqa: E402

from tutor.config import get_settings           # noqa: E402
from tutor.evaluator import recasts             # noqa: E402

FIXTURE = RAIZ / "baselines" / "feedback_movements" / "fixture.yaml"


def main() -> int:
    doc = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    segs = doc["segmentos"]
    pendentes = [s for s in segs if s.get("rotulo_humano_kind") is None]
    if pendentes:
        print(f"{len(pendentes)} pares ainda sem rótulo humano — rotule "
              "antes de retestar.")
        return 1

    pares = [
        recasts.Par(idx=s["pair_idx"], aluno=s["aluno_de"], tutor=s["tutor_de"])
        for s in segs
    ]

    settings = get_settings()
    gemini_key = settings.gemini_api_key.get_secret_value()
    models = [settings.gemini_model_primary]
    if settings.gemini_model_fallback:
        models.append(settings.gemini_model_fallback)

    resultado = recasts.detectar(pares, gemini_key, models=models)
    print(f"detectar() com prompt ajustado: {resultado.chamadas} chamada(s), "
          f"{len(resultado.detectados)} movimento(s) detectado(s).\n")

    novo_por_idx = {d.idx: d for d in resultado.detectados}

    tp = fp = fn = tn = 0
    mudancas = []
    for s in segs:
        humano = s["rotulo_humano_kind"]
        antigo = s.get("_modelo_kind") or "nenhum"
        novo_d = novo_por_idx.get(s["pair_idx"])
        novo = novo_d.kind if novo_d else "nenhum"

        if humano != "nenhum" and novo == humano:
            tp += 1
        elif humano == "nenhum" and novo == "nenhum":
            tn += 1
        elif humano == "nenhum" and novo != "nenhum":
            fp += 1
        elif humano != "nenhum" and novo != humano:
            fn += 1

        if novo != antigo:
            mudancas.append((s["session_id"], s["pair_idx"], antigo, novo,
                              humano))

    n = len(segs)
    precisao = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None

    print("ANTES (prompt original, gravado na fixture): precisão 62% · "
          "recall 100% · tp=5 · fp=3 · fn=0 · tn=12\n")
    print("DEPOIS (prompt ajustado, reteste):")
    print(f"n={n} · tp={tp} · fp={fp} · fn={fn} · tn={tn}")
    print(f"precisão: {precisao:.0%}" if precisao is not None else
          "precisão: sem denominador")
    print(f"recall:   {recall:.0%}" if recall is not None else
          "recall:   sem denominador")

    if mudancas:
        print(f"\n{len(mudancas)} par(es) mudaram de veredito:")
        for sid, pidx, antigo, novo, humano in mudancas:
            print(f"  sessao {sid} par {pidx}: {antigo} -> {novo} "
                  f"(humano: {humano})")
    else:
        print("\nnenhum par mudou de veredito.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
