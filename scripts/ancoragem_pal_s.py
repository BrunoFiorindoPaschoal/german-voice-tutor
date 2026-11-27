"""F5.30 — quanto do que o avaliador gravou está ancorado em verbatim rápido.

### O que este script mede, e por que ele existe

O §10 mediu que ancorar o juízo na **emissão da transcrição verbatim** leva a
qualidade de 14,3 % para 81,0 %. I-1 é isso. O que o §10 não mediu é o caso em
que o modelo emite a transcrição verbatim **e ela é inventada** — e a Fase 3 já
tinha o instrumento para detectar: `scripts/segment_forensics.py`, palavras por
segundo. Fala real do Bruno vai de 0,2 a 2,5 pal/s. O corte de 3,0 é o do
`anki/gate.py`, medido contra a fixture do V-3 com precisão 100 % e zero falsos
positivos.

O gate de 3,0 existe **só no caminho do card**. Ele nunca foi aplicado a
`error_events` nem a `production_events`, e isso está declarado no diário do projeto
como «PISO, não garantia». Este script mostra o tamanho do que passa.

**Ele não apaga nada e não filtra nada** (C-9). `produced` é append-only por
C-15, e mesmo que não fosse, remover linha com base num proxy mecânico seria
trocar um erro conhecido por um desconhecido. O que ele faz é dizer quanto de
cada eixo está apoiado em texto que o áudio não comporta.

**Desde a Fase 6 a conta não mora mais aqui.** Ela foi para
`tutor/evaluator/ancoragem.py`, junto com a materialização em
`segment_anchoring` e `event_anchor` que alimenta o eixo paralelo (decisão 1).
Este script continua sendo a leitura de terminal, e continua sendo o mesmo
número — importar é o que impede duas definições de contaminação.

Uso:

    .venv\\Scripts\\python scripts\\ancoragem_pal_s.py
    .venv\\Scripts\\python scripts\\ancoragem_pal_s.py --sessao 11 --listar
    .venv\\Scripts\\python scripts\\ancoragem_pal_s.py --escrever
"""

from __future__ import annotations

import argparse
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings                       # noqa: E402
from tutor.evaluator.ancoragem import (                     # noqa: E402
    CORTE_PAL_S, pal_s_por_segmento, recalcular)
from tutor.state import db                                  # noqa: E402


def _erros(con, session_id: int):
    return list(con.execute(
        "SELECT e.id, e.category, e.engines_agree, e.evidence_de, a.segment_idx "
        "  FROM error_events e "
        "  JOIN evaluations v ON v.id = e.evaluation_id "
        "  JOIN asr_transcripts a ON a.id = v.transcript_id "
        " WHERE e.session_id = ? ORDER BY a.segment_idx", (session_id,)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessao", type=int)
    ap.add_argument("--listar", action="store_true")
    ap.add_argument("--escrever", action="store_true",
                    help="refaz segment_anchoring e event_anchor (derivadas)")
    args = ap.parse_args()

    con = db.connect(get_settings().db_path)
    if args.escrever:
        print(recalcular(con, args.sessao), "\n")
    sessoes = ([args.sessao] if args.sessao else
               [r[0] for r in con.execute(
                   "SELECT DISTINCT session_id FROM asr_transcripts ORDER BY 1")])

    print(f"corte: {CORTE_PAL_S} pal/s (o mesmo do gate de card)\n")
    print(f"{'sessão':>7} {'segs':>5} {'acima':>6} {'%':>6} {'máx':>7} "
          f"{'erros':>6} {'ancorados acima':>16}")
    for sid in sessoes:
        pals = pal_s_por_segmento(con, sid)
        if not pals:
            continue
        acima = {i for i, p in pals.items() if p > CORTE_PAL_S}
        erros = _erros(con, sid)
        n_alto = sum(1 for e in erros if e["segment_idx"] in acima)
        pct = 100.0 * len(acima) / len(pals)
        print(f"{sid:>7} {len(pals):>5} {len(acima):>6} {pct:>5.0f}% "
              f"{max(pals.values()):>6.1f} {len(erros):>6} "
              f"{f'{n_alto} de {len(erros)}':>16}")

        if args.listar:
            for e in erros:
                p = pals.get(e["segment_idx"])
                if p and p > CORTE_PAL_S:
                    print(f"         #{e['id']:>4} seg{e['segment_idx']:<3} "
                          f"{p:5.1f} pal/s ag={e['engines_agree']} "
                          f"{e['category']:<24} «{e['evidence_de'][:38]}»")

    linha = con.execute(
        "SELECT sum(n_total) t, sum(n_ancorado) a, sum(n_acima) ac, "
        "sum(n_desconhecida) d FROM v_eixo_erros_ancorado").fetchone()
    if linha and linha["t"]:
        print(f"\neixo paralelo (materializado): {linha['a']} ancorado(s), "
              f"{linha['ac']} acima do corte, {linha['d']} sem âncora, "
              f"de {linha['t']} error_events. `tutor axes` declara os dois.")

    print("\nNada foi apagado nem filtrado (C-9), e `produced` é append-only "
          "(C-15).\nO número não diz que a linha está errada — diz que o áudio "
          "não comporta\no texto em que ela se apoia, e que quem quiser usá-la "
          "precisa ouvir.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
