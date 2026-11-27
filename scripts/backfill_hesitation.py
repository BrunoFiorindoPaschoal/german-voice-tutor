"""Fase 7, bloco 2.2 — as sessões que nunca tiveram hesitação medida.

### O que este script conserta

`hesitation_metrics` só ganhava linha quando alguém digitava
`tutor session hesitation <id>` à mão. Desde o bloco 2.1 da Fase 7,
`avaliar()` chama `hesitation.medir()` sozinho no fim de toda avaliação nova
— mas as sessões já avaliadas antes disso ficaram para trás, do mesmo jeito
que `scripts/backfill_memoria.py` (bloco 25) resolveu para os fatos.

### O que ele NÃO faz

**Zero API.** `hesitation.medir()` roda o Silero LOCAL sobre `user_raw.wav` —
o mesmo modelo que já correu ao vivo para gerar os `vad_segments`, só que
numa segunda passada offline com `stop_secs` mais fino. Não toca em
`error_events`, não recorta segmento de avaliação, não gasta cota de
nenhuma API.

    .venv\\Scripts\\python scripts\\backfill_hesitation.py
    .venv\\Scripts\\python scripts\\backfill_hesitation.py --escrever
    .venv\\Scripts\\python scripts\\backfill_hesitation.py --sessao 15 --escrever
"""

from __future__ import annotations

import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import caminho_do_banco, get_settings  # noqa: E402
from tutor.session import hesitation as hz                  # noqa: E402
from tutor.state import db                                  # noqa: E402


def _pendentes(con) -> list[int]:
    """Sessões com `audio_path` gravado e sem linha em `hesitation_metrics`.

    Não basta `status='evaluated'`: sessões reconstruídas do canal (16, 17)
    são `completed` e não têm `vad_segments`, mas o áudio bruto existe — e
    hesitação é medida direto do WAV, não de `vad_segments`. O filtro certo é
    ter áudio, não ter avaliação.
    """
    return [r[0] for r in con.execute(
        """SELECT s.id FROM sessions s
            WHERE s.audio_path IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM hesitation_metrics h
                               WHERE h.session_id = s.id)
            ORDER BY s.id""")]


def main() -> int:
    escrever = "--escrever" in sys.argv
    alvo = None
    if "--sessao" in sys.argv:
        alvo = int(sys.argv[sys.argv.index("--sessao") + 1])

    settings = get_settings()
    con = db.connect(settings.db_path)
    db.migrate(con, settings.migrations_dir)

    sessoes = [alvo] if alvo is not None else _pendentes(con)
    print(f"sessões sem hesitação medida: {sessoes or '—'}\n")
    if not sessoes:
        print("nada a fazer.")
        return 0

    from pipecat.audio.vad.silero import SileroVADAnalyzer

    analyzer = SileroVADAnalyzer(sample_rate=settings.vad.sample_rate)
    analyzer.set_sample_rate(settings.vad.sample_rate)

    medidos = 0
    for sid in sessoes:
        r = con.execute("SELECT audio_path FROM sessions WHERE id=?",
                        (sid,)).fetchone()
        wav = caminho_do_banco(r["audio_path"]) if r else None
        if not wav or not wav.exists():
            print(f"  sessão {sid}: sem áudio no disco, pulando.")
            continue
        try:
            hs = hz.medir_por_blocos(
                con, wav, analyzer, session_id=sid,
                confidence=settings.vad.confidence,
                start_secs=settings.vad.start_secs,
                stop_secs=settings.vad.stop_secs,
            )
        except (ValueError, OSError) as exc:
            print(f"  sessão {sid}: FALHOU — {type(exc).__name__}: {exc}")
            continue
        print(f"  sessão {sid}:")
        for h in hs:
            linha = (f"    [{h.kind}] {h.n} pausa(s), {h.n_falas} fala(s), "
                     f"mediana {h.mediana_ms:.0f} ms" if h.mediana_ms is not None
                     else f"    [{h.kind}] {h.n} pausa(s), {h.n_falas} fala(s)")
            print(linha)
        if escrever:
            hz.salvar_todos(con, hs)
            medidos += len(hs)

    if not escrever:
        print("\n--dry-run (default). Nada foi escrito. Rode com --escrever.")
        return 0

    print(f"\n{medidos} sessão(ões) gravada(s) em hesitation_metrics.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
