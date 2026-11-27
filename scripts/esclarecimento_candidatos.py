"""Fase 7, bloco 4.2 (extensão) — candidatos a `esclarecimento` por heurística
de texto, ZERO API, sobre todas as sessões `evaluated`.

A amostra aleatória de 20 pares (`feedback_fixture.py`) não pegou nenhum
`esclarecimento` — o movimento é raro. Este script não substitui a amostra
aleatória: ele busca, por palavra-chave, pares onde a tutora plausivelmente
NÃO entendeu o aluno e perguntou (o padrão do exemplo da INSTRUCAO —
"Entschuldigung, was genau hast du..."), para o Bruno CONFERIR DE OLHO antes
de qualquer chamada de API nova. Zero custo: só lê `session_turns` e
imprime.

    .venv\\Scripts\\python scripts\\esclarecimento_candidatos.py
"""

from __future__ import annotations

import pathlib
import re
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings          # noqa: E402
from tutor.evaluator import recasts            # noqa: E402
from tutor.state import db                     # noqa: E402

#: Sinais de "não entendi, pergunto de volta" — não de "não ouvi, repita"
#: (isso já sabemos que a tutora responde com paráfrase completa, não
#: pergunta pontual — ver os pares 'nenhum' da fixture já rotulada).
#:
#: `dois_blocos` v8 acrescenta a marca literal obrigatória
#: «Verständnisfrage: …» (RÜCKFRAGE STATT FÜLLEN, `tutor/planner/prompt.py`).
#: O regex dela entra ADITIVO à lista — a tutora pode continuar fugindo da
#: marca e usando formulação livre, e aí é a heurística velha que pega.
SINAIS = [
    r"was meinst du damit",
    r"was genau meinst du",
    r"wie meinst du das",
    r"was wolltest du (damit )?sagen",
    r"was möchtest du damit sagen",
    r"meinst du,? dass",
    r"entschuldigung,? was",
    r"verstehe (ich )?nicht ganz",
    r"bin mir nicht sicher,? was du meinst",
    r"was genau (hast|meinst|willst)",
    r"verständnisfrage:",
]
_RE_SINAL = re.compile("|".join(SINAIS), re.IGNORECASE)

#: Marca de drill — exclui, já sabemos que isto é feedback explícito, não
#: pergunta de esclarecimento (ver o ajuste de INSTRUCAO em recasts.py).
_RE_DRILL = re.compile(r"\b(Aufgabe \d+|Richtig:|Korrekt\.)", re.IGNORECASE)

#: Sinal de "não ouvi, repita" do ALUNO — não é o que procuramos (é o aluno
#: pedindo esclarecimento à tutora, não o contrário).
_RE_PEDIDO_DO_ALUNO = re.compile(
    r"(noch mal (sagen|wiederholen)|wiederholen,? bitte)", re.IGNORECASE)


def _turnos(con, session_id: int) -> list[tuple[int, str, str]]:
    return [
        (r["idx"], r["speaker"], r["text_live"])
        for r in con.execute(
            "SELECT idx, speaker, text_live FROM session_turns "
            "WHERE session_id=? ORDER BY idx", (session_id,))
    ]


def main() -> int:
    settings = get_settings()
    con = db.connect(settings.db_path)

    sessoes = [r["id"] for r in con.execute(
        "SELECT id FROM sessions WHERE status='evaluated' ORDER BY id")]

    candidatos = []
    total_pares = 0
    for sid in sessoes:
        pares = recasts.montar_pares(_turnos(con, sid))
        for p in pares:
            if not (p.aluno.strip() and p.tutor.strip()):
                continue
            total_pares += 1
            if _RE_DRILL.search(p.tutor):
                continue
            if _RE_SINAL.search(p.tutor):
                candidatos.append((sid, p))

    print(f"{total_pares} pares elegíveis (aluno+tutor não vazios) em "
          f"{len(sessoes)} sessões evaluated.")
    print(f"{len(candidatos)} candidato(s) pela heurística de palavra-chave "
          f"(zero API).\n")

    if not candidatos:
        print("NENHUM candidato encontrado. Duas leituras possíveis:")
        print("  1. a heurística é estreita demais (só cobre as frases-")
        print("     molde do exemplo da INSTRUCAO, e a tutora pode pedir")
        print("     esclarecimento com outras palavras);")
        print("  2. o movimento é de fato raríssimo/inexistente nas sessões")
        print("     gravadas — o que bateria com a lembrança do Bruno.")
        print("Rodar detectar() numa amostra enviesada não tem sentido sem")
        print("candidato nenhum pra enviesar a amostra.")
        return 0

    for sid, p in candidatos:
        print(f"--- sessão {sid} · par {p.idx} ---")
        print(f"  Aluno:  {p.aluno}")
        print(f"  Tutora: {p.tutor}")
        print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
