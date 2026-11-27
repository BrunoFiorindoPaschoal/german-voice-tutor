"""Junta o que as sondas do swarm mediram. ZERO API.

Um relatório de sonda é n=1 e não é tendência. O que vira sinal é o que
**várias** sondas independentes viram no mesmo número — e o que só uma viu
continua sendo n=1, dito assim.

Este script atravessa `data/swarm/*/tutor.db` e imprime, por sonda, os números
que dão para contar sem juízo de língua: perguntas por turno dela, alvos de
produção que ela disse primeiro, e turnos duplicados.

    python scripts/sonda_consolidar.py
"""

from __future__ import annotations

import pathlib
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent



def _duplicado(texto: str) -> bool:
    """O turno traz o próprio texto duas vezes, colado?

    DEFEITO CONHECIDO DO INSTRUMENTO, e é do sandbox, não da tutora: quando o
    modelo chama `objectives_met`, o round-trip da ferramenta produz uma
    segunda emissão do turno inteiro, e sem um `TTSStoppedFrame` entre as duas
    o `TranscriptCollector` junta tudo num turno só. Medido em 2026-09-08:
    acontece no sandbox e **não** aparece em nenhum dos 822 turnos de
    procedência `backend` das sessões reais.

    Importa porque infla toda contagem POR TURNO daquela linha — perguntas,
    palavras, alvos. Um número de sonda que não desconte isto está errado para
    cima.
    """
    t = " ".join((texto or "").split())
    if len(t) < 60:
        return False
    # Cortar «no meio» erra por um caractere sempre que o comprimento é ímpar
    # (e ele fica ímpar assim que o `strip` come um espaço final). O corte
    # certo é onde o começo REAPARECE: aí as duas metades são comparáveis por
    # igualdade, que é afirmação mais forte que casar 40 caracteres.
    cabeca = t[:40]
    i = t.find(cabeca, 1)
    return i > 0 and t[:i].strip() == t[i:].strip()


def _uma(db: pathlib.Path) -> dict | None:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    r = con.execute(
        "SELECT id FROM sessions WHERE backend='gemini_live_texto' "
        "ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return None
    sid = r["id"]

    turnos = list(con.execute(
        "SELECT idx, speaker, text_live FROM session_turns WHERE session_id=? "
        "ORDER BY idx", (sid,)))
    dela = [t for t in turnos if t["speaker"] == "tutor"]
    if not dela:
        return None

    dups = [t["idx"] for t in dela if _duplicado(t["text_live"])]

    # A contagem de perguntas desconta a duplicata: um turno duplicado tem o
    # dobro das interrogações, e somá-las seria medir o defeito do instrumento
    # em vez do comportamento dela.
    # E a contagem SEPARA drill de conversa, porque misturar os dois produz uma
    # média que não descreve nem um nem outro. Um turno de drill é «Korrekt.
    # Aufgabe N: …» e tem ZERO perguntas por desenho; uma sonda que passou a
    # sessão toda no drill sai com média baixa e isso não diz nada sobre a
    # regra «Stell eine Frage, nicht drei», que é sobre a conversa.
    #
    # O corte é PROXY declarado — a marca de fronteira nem sempre é dita, então
    # `session_blocks` não serve — e ele acusa como drill qualquer turno com
    # `Aufgabe`/`Korrekt.`/`Richtig:`. Erra na direção de tirar turnos da
    # conversa, ou seja para MENOS violação: conservador.
    def _e_drill(texto: str) -> bool:
        t = texto or ""
        return ("Aufgabe" in t or t.lstrip().startswith("Korrekt.")
                or t.lstrip().startswith("Richtig:"))

    total_q = q_conversa = n_conversa = 0
    # `tres_ou_mais` guarda o nome pelo histórico; o teto v6 é UMA, então o
    # limiar de «candidato a violação» caiu de 3 para 2 interrogações.
    tres_ou_mais = []
    for t in dela:
        texto = t["text_live"] or ""
        q = texto.count("?")
        if t["idx"] in dups:
            q //= 2
        total_q += q
        if not _e_drill(texto):
            q_conversa += q
            n_conversa += 1
        if q >= 2 and not _e_drill(texto):
            tres_ou_mais.append(t["idx"])

    topico = con.execute(
        "SELECT category FROM session_blocks WHERE session_id=? "
        "AND kind='grammatik'", (sid,)).fetchone()

    return {"sessao": sid, "turnos_dela": len(dela),
            "q_conversa": q_conversa, "n_conversa": n_conversa,
            "turnos_dele": len(turnos) - len(dela),
            "perguntas": total_q, "tres_ou_mais": tres_ou_mais,
            "duplicados": dups,
            "topico": topico["category"] if topico else None}


def main() -> int:
    raiz_swarm = ROOT / "data" / "swarm"
    if not raiz_swarm.exists():
        print(f"não há {raiz_swarm}. Nenhuma sonda rodou.")
        return 1

    linhas = []
    for d in sorted(raiz_swarm.iterdir()):
        db = d / "tutor.db"
        if not db.exists():
            continue
        info = _uma(db)
        if info:
            info["sonda"] = d.name
            linhas.append(info)

    if not linhas:
        print("nenhuma sonda com sessão gravada.")
        return 1

    print("=== perguntas por turno dela ===")
    print("  (desde v6 a regra é «höchstens EINE echte Rückfrage pro")
    print("   Redebeitrag», retóricas fora — contável. Este `count('?')` não")
    print("   separa retórica de Rückfrage: turno com 2+ é candidato.)\n")
    tot_q = tot_t = 0
    for x in linhas:
        n = x["n_conversa"]
        m = x["q_conversa"] / n if n else 0.0
        tot_q += x["q_conversa"]
        tot_t += n
        aviso = f"  <-- {len(x['tres_ou_mais'])} com TRÊS OU MAIS" \
            if x["tres_ou_mais"] else ""
        fora = x["turnos_dela"] - n
        print(f"  {x['sonda']:<10} {x['q_conversa']:>3} em {n:>2} turnos de "
              f"CONVERSA = {m:.2f}{aviso}"
              f"\n             [+{fora} turnos de drill, fora da conta]")
    print(f"\n  agregado (só conversa): {tot_q} em {tot_t} turnos = "
          f"{tot_q / max(tot_t, 1):.2f}")
    print("  O drill sai da conta de propósito: «Korrekt. Aufgabe N: …» tem")
    print("  zero perguntas POR DESENHO, e misturá-lo derruba a média sem que")
    print("  o comportamento dela na conversa tenha mudado.")
    com_dois = [x["sonda"] for x in linhas if x["tres_ou_mais"]]
    if com_dois:
        print(f"  E o teto v6 (UMA Rückfrage) tem candidato a violação em "
              f"{com_dois}: turno(s) com 2+ interrogações.")
    else:
        print("  Nenhum turno com 2+ interrogações nesta rodada.")

    dups = [(x["sonda"], x["duplicados"]) for x in linhas if x["duplicados"]]
    print("\n=== turnos duplicados (defeito do SANDBOX, não da tutora) ===")
    if dups:
        for s, ds in dups:
            print(f"  {s:<10} turnos {ds}")
        print("  Descontados das contagens acima. Ver `_duplicado`.")
    else:
        print("  nenhum.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
