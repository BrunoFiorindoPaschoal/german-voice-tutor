"""F2.0.b — a distribuição real dos silêncios entre turnos.

O limiar está marcado NÃO CALIBRADO desde o ARCHITECTURE §7.2/D-4, e até a
sessão 6 não havia material: 700 ms era um chute defensável, não uma medição.

Este script **não escolhe** o limiar. Ele mostra a distribuição e quantas pausas
longas cada candidato produz — que é a forma que o Bruno pede para toda proposta
de limiar (C-12): o número de itens no dado real, não só a definição.

Reusa a MESMA regra de gap de `session/fluency.py`, de propósito: um gap que
contenha fala do tutor não é hesitação do aluno, é a vez dele. Reimplementar a
regra aqui produziria um histograma que não corresponde ao
`inter_turn_silence_count` gravado.

O F2.6 fechou o limiar em 1000 ms e renomeou a métrica: o piso destes gaps é
`stop_secs` por construção, logo isto é silêncio ENTRE TURNOS, não hesitação.

Uso:
    .venv\\Scripts\\python scripts\\pause_distribution.py --session 6
"""

from __future__ import annotations

import argparse
import pathlib
import statistics

from tutor.config import get_settings
from tutor.state.db import connect

#: Candidatos. 1000 é o vigente desde o F2.6; 1500 é o que o SPEC §6 escreve
#: entre parênteses em `long_pause_count (>1.5s)` e nunca foi confrontado com dado.
CANDIDATOS = (400, 500, 600, 700, 800, 1000, 1200, 1500, 2000)


def gaps(con, session_id: int) -> list[int]:
    """Silêncios entre segmentos de fala, descontando os turnos do tutor."""
    segs = [(r["t_start_ms"], r["t_end_ms"]) for r in con.execute(
        "SELECT t_start_ms, t_end_ms FROM vad_segments "
        "WHERE session_id=? ORDER BY idx", (session_id,))]
    fala_tutor = [(r["started_ms"], r["ended_ms"]) for r in con.execute(
        "SELECT started_ms, ended_ms FROM session_turns "
        "WHERE session_id=? AND speaker='tutor' ORDER BY idx", (session_id,))
        if r["ended_ms"] is not None]

    def tutor_falou(ini: int, fim: int) -> bool:
        for ts, te in fala_tutor:
            t0 = ts if ts is not None else te
            if t0 is not None and ini < t0 < fim:
                return True
        return False

    return [segs[i + 1][0] - segs[i][1]
            for i in range(len(segs) - 1)
            if segs[i + 1][0] > segs[i][1]
            and not tutor_falou(segs[i][1], segs[i + 1][0])]


def relatorio(session_id: int, g: list[int], vigente: int) -> str:
    if not g:
        return f"# Pausas — sessão {session_id}\n\nNenhum gap medível.\n"

    g = sorted(g)
    linhas = [
        f"# Distribuição de pausas — sessão {session_id}",
        "",
        "> Gap = silêncio entre dois segmentos do Silero VAD, **descontados os",
        "> turnos do tutor**. Um gap que contenha fala do tutor é a vez dele, não",
        "> hesitação do aluno — mesma regra de `session/fluency.py`.",
        "",
        f"**{len(g)} gaps.** min {g[0]} ms · máx {g[-1]} ms · "
        f"média {statistics.mean(g):.0f} ms · mediana {statistics.median(g):.0f} ms",
        "",
        "| percentil | ms |",
        "|---|---:|",
    ]
    for p in (10, 25, 50, 75, 90, 95):
        idx = min(len(g) - 1, int(round(p / 100 * (len(g) - 1))))
        linhas.append(f"| p{p} | {g[idx]} |")

    linhas += [
        "",
        "| limiar candidato | pausas longas | % dos gaps | |",
        "|---:|---:|---:|---|",
    ]
    for c in CANDIDATOS:
        n = sum(1 for x in g if x >= c)
        marca = " **← vigente**" if c == vigente else ""
        linhas.append(f"| {c} ms | {n} | {100 * n / len(g):.0f}% |{marca} |")

    linhas += ["", "## Os gaps, um a um (ms)", "",
               ", ".join(str(x) for x in g), ""]
    return "\n".join(linhas)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", type=int, required=True)
    ap.add_argument("--out", type=pathlib.Path, default=None)
    args = ap.parse_args()

    settings = get_settings()
    con = connect(settings.db_path)
    g = gaps(con, args.session)
    texto = relatorio(args.session, g, settings.vad.inter_turn_silence_ms)

    destino = args.out or (settings.sessions_dir / f"{args.session:05d}" / "pausas.md")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto, encoding="utf-8")
    print(texto)
    print(f"\n-> {destino}")


if __name__ == "__main__":
    main()
