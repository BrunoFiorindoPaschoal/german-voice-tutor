"""F2.0.d — gera o esqueleto da fixture de recast para o Bruno anotar.

O detector de recast **não foi medido**. Sessão 6: 4 recasts em 12 pares, com 2
a 4 ambíguos dependendo da rodada, e `kollokation` deu 100%/100% com n=2 — o que
não significa nada. O rótulo de MÉTRICA APROXIMADA fica no topo do relatório até
existir verdade de campo, e este script é o primeiro passo para ela existir.

O que ele faz: extrai os pares (fala do aluno, resposta imediata da tutora) da
sessão e escreve um YAML com os campos de anotação **em branco**. Ele não
pré-preenche com o palpite do detector de propósito — anotar por cima da
resposta do modelo produziria concordância, não verdade de campo. É o mesmo
motivo pelo qual o §10 anotou o erro esperado ANTES de rodar qualquer engine.

Depois de anotado, a fixture vira o denominador honesto de precisão e recall, e
aí o rótulo de aproximada pode cair — não antes.

Uso:
    .venv\\Scripts\\python scripts\\recast_fixture.py --session 6
"""

from __future__ import annotations

import argparse
import pathlib

from tutor.config import get_settings
from tutor.evaluator import recasts
from tutor.state.db import connect

CABECALHO = """\
# Fixture de recast — sessão {sid}, {n} pares
#
# PREENCHA À MÃO, ouvindo/lendo. Os campos estão em branco de propósito: anotar
# por cima do palpite do detector mede concordância, não verdade de campo.
#
# Para cada par:
#   recast:    true | false   — a tutora corrigiu algo, ou só continuou a
#                               conversa? Repetir sem mudar NÃO é recast.
#   category:  uma da taxonomia do §7, ou vazio se recast: false
#              adjektivdeklination genus kasus_rektion wechselpraeposition
#              praepositionalverb verbstellung konjunktiv genitiv
#              kollokation modalpartikel konnektor register nominalstil
#              wortstellung_information lexikalische_luecke umschreibung lusismus
#   ambiguous: true  — quando VOCÊ ficaria em dúvida. Não é vergonha: é o
#                      denominador que impede a precisão de parecer melhor do
#                      que é. Ambíguo anotado vale mais que um chute.
#   nota:      texto livre, opcional
#
# Um par cujo `ambiguous` for true fica FORA do numerador e do denominador da
# precisão, e é reportado ao lado — mesma regra do relatório.

sessao: {sid}
pares:
"""


def gerar(con, session_id: int) -> str:
    turnos = [(r["idx"], r["speaker"], r["text_live"]) for r in con.execute(
        "SELECT idx, speaker, text_live FROM session_turns "
        "WHERE session_id=? ORDER BY idx", (session_id,))]
    pares = recasts.montar_pares(turnos)

    linhas = [CABECALHO.format(sid=session_id, n=len(pares))]
    for p in pares:
        linhas.append(f"  - idx: {p.idx}")
        linhas.append(f"    aluno: {_yaml(p.aluno)}")
        linhas.append(f"    tutor: {_yaml(p.tutor)}")
        linhas.append("    recast:      # true | false")
        linhas.append("    category:    #")
        linhas.append("    ambiguous:   # true | false")
        linhas.append("    nota:        #")
        linhas.append("")
    return "\n".join(linhas)


def _yaml(texto: str) -> str:
    """Escapa para YAML sem depender de dumper — o texto é fala, tem `:` e aspas."""
    return '"' + (texto or "").replace("\\", "\\\\").replace('"', '\\"') + '"'


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", type=int, required=True)
    ap.add_argument("--out", type=pathlib.Path, default=None)
    args = ap.parse_args()

    settings = get_settings()
    con = connect(settings.db_path)
    texto = gerar(con, args.session)

    destino = args.out or (
        settings.sessions_dir / f"{args.session:05d}" / "recast_fixture.yaml")
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        # Nunca sobrescrever anotação feita à mão. Custou tempo humano.
        raise SystemExit(f"{destino} já existe — mova ou renomeie antes de gerar.")
    destino.write_text(texto, encoding="utf-8")
    print(f"{texto.count('  - idx:')} pares -> {destino}")


if __name__ == "__main__":
    main()
