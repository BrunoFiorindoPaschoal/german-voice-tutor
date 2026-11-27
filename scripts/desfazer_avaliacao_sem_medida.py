"""Desfaz uma avaliação que marcou `evaluated` sem ter medido nada. F6.28.

### O que aconteceu, medido em 2026-08-13

Depois de as sessões 16 e 17 voltarem do canal (F6.27), a avaliação foi rodada
sobre elas. Ela **não levantou erro**: `segments.cortar()` recorta o áudio a
partir de `vad_segments`, que essas duas não têm — vêm do Silero ao vivo (D-4)
e morreram com o processo —, então o corte saiu vazio, o laço não rodou uma vez
sequer, e a função chegou ao fim.

Chegando ao fim, ela fez as duas coisas que faz sempre:

1. `UPDATE sessions SET status='evaluated'`;
2. `gramatica.julgar()`, que conta `error_events` **desta** sessão para fechar
   os blocos pendentes das anteriores. Contou **zero**, e zero erros quer dizer
   `superado`.

Resultado no banco: `konnektor` (bloco da sessão 15) e `lexikalische_luecke`
(bloco da 16) fechados como **`superado`**, julgados por uma sessão que não
mediu absolutamente nada. Dois vereditos fabricados no eixo de calibração de
gramática — o eixo que existe para dizer se o drill funciona.

O gatilho `trg_veredito_exige_sessao_avaliada` existe justamente contra isso, e
a mensagem dele diz por extenso «zero error_events numa sessao nao avaliada
significa avaliador nao rodou, nao aluno acertou». Ele não pegou porque a
sessão **estava** `evaluated`: o predicado certo, sobre a evidência errada.
`status` é declaração; `evaluations` é o que foi medido.

### O que este script faz

Procura sessões `evaluated` com **zero linhas em `evaluations`** e desfaz as
duas escritas: o status volta para `completed` e os vereditos que ela fechou
voltam para `NULL` (pendente), que é o estado honesto — «ainda não medido».

Não apaga nada mais e não inventa nada: `production_events` do tipo `targeted`
ficam onde estão (são da agenda, escritos no início da sessão, e C-15 vale),
e o motivo da reversão é **anexado** a `abort_reason`, nunca sobrescrito.

`--dry-run` é o default.
"""

from __future__ import annotations

import argparse
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings          # noqa: E402
from tutor.state import db                     # noqa: E402
from tutor.state.db import now                 # noqa: E402


def achar(con) -> list[dict]:
    """Sessões `evaluated` que não têm uma única linha de `evaluations`.

    O critério é `evaluations`, e não `vad_segments`, de propósito: aqui a
    pergunta não é «dava para avaliar?» — é «foi avaliada?». Uma sessão pode
    ficar sem segmento por outro motivo qualquer no futuro, e a reversão
    continua sendo a mesma.
    """
    achadas = []
    for s in con.execute(
            "SELECT id, status, evaluated_at FROM sessions "
            " WHERE status='evaluated' ORDER BY id"):
        n_eval = con.execute(
            "SELECT count(*) FROM evaluations WHERE session_id=?",
            (s["id"],)).fetchone()[0]
        if n_eval:
            continue
        n_seg = con.execute(
            "SELECT count(*) FROM vad_segments WHERE session_id=?",
            (s["id"],)).fetchone()[0]
        n_turnos = con.execute(
            "SELECT count(*) FROM session_turns WHERE session_id=?",
            (s["id"],)).fetchone()[0]
        vereditos = [dict(r) for r in con.execute(
            "SELECT id, session_id, category, verdict, n_erros_depois "
            "  FROM grammar_blocks WHERE verdict_session=? ORDER BY id",
            (s["id"],))]
        achadas.append({
            "id": s["id"], "evaluated_at": s["evaluated_at"],
            "n_vad": n_seg, "n_turnos": n_turnos, "vereditos": vereditos,
        })
    return achadas


def desfazer(con, alvo: dict, agora: str) -> None:
    """Reabre os vereditos primeiro, e só então rebaixa o status.

    Nesta ordem porque o gatilho só olha `NEW.verdict IS NOT NULL`: apagar o
    veredito passa nos dois estados, mas fazer o contrário deixaria uma janela
    em que existe veredito fechado por sessão não avaliada — o estado exato que
    o gatilho foi escrito para tornar impossível.
    """
    with con:
        for v in alvo["vereditos"]:
            con.execute(
                "UPDATE grammar_blocks SET verdict=NULL, verdict_at=NULL, "
                "       verdict_session=NULL, n_erros_depois=NULL "
                " WHERE id=?", (v["id"],))
            # `julgar()` também carimba o resultado no tópico. Só se desfaz a
            # linha que ESTE bloco escreveu — casada por categoria E pela
            # sessão que ensinou —, senão a reversão apagaria o resultado de um
            # veredito legítimo que por acaso é da mesma categoria.
            con.execute(
                "UPDATE grammar_topics SET last_outcome=NULL "
                " WHERE category=? AND last_taught_session=?",
                (v["category"], v["session_id"]))
        motivo = (
            f"== AVALIACAO DESFEITA em {agora} (F6.28) ==  Esta sessao foi "
            f"marcada `evaluated` em {alvo['evaluated_at']} por uma execucao "
            f"que nao mediu nada: {alvo['n_vad']} vad_segments, logo corte "
            f"vazio, logo zero linhas em `evaluations`. Como `julgar()` roda "
            f"depois do UPDATE de status e conta error_events desta sessao, os "
            f"{len(alvo['vereditos'])} veredito(s) que ela fechou eram zero "
            f"medido lido como `superado`. Status de volta para completed e os "
            f"vereditos reabertos. Ver scripts/desfazer_avaliacao_sem_medida.py.")
        con.execute(
            "UPDATE sessions SET status='completed', evaluated_at=NULL, "
            "       abort_reason = COALESCE(abort_reason || '  ', '') || ? "
            " WHERE id=?", (motivo, alvo["id"]))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--escrever", action="store_true",
                    help="grava de verdade (o default é dry-run)")
    args = ap.parse_args()

    settings = get_settings()
    con = db.connect(settings.db_path)
    db.migrate(con, settings.migrations_dir)

    achadas = achar(con)
    if not achadas:
        print("nenhuma sessao `evaluated` sem linhas em `evaluations`.")
        return 0

    for a in achadas:
        print(f"\nsessao {a['id']}  evaluated_at={a['evaluated_at']}")
        print(f"  {a['n_turnos']} turno(s), {a['n_vad']} vad_segment(s), "
              f"0 evaluations -> nada foi medido")
        if a["vereditos"]:
            for v in a["vereditos"]:
                print(f"  veredito FABRICADO: bloco da sessao "
                      f"{v['session_id']}, {v['category']} = {v['verdict']} "
                      f"({v['n_erros_depois']} erro(s) depois) -> volta a pendente")
        else:
            print("  nenhum veredito fechado por ela")

    if not args.escrever:
        print(f"\n[dry-run] {len(achadas)} sessao(oes) seriam revertidas. "
              f"Use --escrever.")
        return 0

    agora = now()
    for a in achadas:
        desfazer(con, a, agora)
    print(f"\n{len(achadas)} sessao(oes) revertidas para `completed`, "
          f"{sum(len(a['vereditos']) for a in achadas)} veredito(s) reabertos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
