"""F2.7.b — preenche `avg_logprob` & cia. nos transcripts que já existem.

A C2 de produção pedia só `timestamp_granularities[]=word`, e com `word`
sozinho o array `segments` volta vazio — então a confiança não está no `raw` já
gravado e **precisa** de uma rechamada. 37 chamadas para a sessão 6.

**Não sobrescreve `text`.** Sobrescrever invalidaria a âncora de todo
`error_event` que aponta para aquele transcript (I-1), e o veredito não é
reprodutível. Só as três colunas de confiança e `excluded_reason` (C-14: a
linha fica, o motivo entra nela).

De brinde, mede a variância do ASR: reporta em quantos segmentos o texto voltou
diferente. Isso é dado para o F2.12 e não custou chamada extra.

Uso:
    .venv\\Scripts\\python scripts\\backfill_asr_confidence.py --session 6
    .venv\\Scripts\\python scripts\\backfill_asr_confidence.py --session 6 --apply
"""

from __future__ import annotations

import argparse
import pathlib

from tutor.config import caminho_do_banco, get_settings
from tutor.evaluator import engines
from tutor.evaluator.divergence import similaridade
from tutor.state.db import connect


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--session", type=int, required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    s = get_settings()
    con = connect(s.db_path)
    if s.groq_api_key is None:
        raise SystemExit("GROQ_API_KEY ausente no .env")
    key = s.groq_api_key.get_secret_value()
    limiar = s.evaluator.asr_avg_logprob_min

    linhas = con.execute(
        """SELECT id, segment_idx, audio_path, text FROM asr_transcripts
           WHERE session_id = ? AND engine <> 'gemini'
           ORDER BY segment_idx""", (args.session,)).fetchall()
    print(f"sessão {args.session}: {len(linhas)} transcripts da engine 1 · "
          f"limiar avg_logprob = {limiar}")
    if not args.apply:
        print(f"--dry-run (default): custaria {len(linhas)} chamadas Groq. "
              "Use --apply.")
        return

    n_dif = n_marc = 0
    for r in linhas:
        clip = caminho_do_banco(r["audio_path"])
        if not clip.exists():
            print(f"  seg{r['segment_idx']:>3}  SEM ÁUDIO: {clip}")
            continue
        t = engines.groq_c2(clip, key, model=s.groq_stt_model)
        motivo = ("avg_logprob" if t.avg_logprob is not None
                  and t.avg_logprob < limiar else None)
        n_marc += motivo is not None
        sim = similaridade(t.text, r["text"])
        igual = sim == 1.0
        n_dif += not igual
        with con:
            con.execute(
                """UPDATE asr_transcripts SET avg_logprob=?, no_speech_prob=?,
                   compression_ratio=?, excluded_reason=? WHERE id=?""",
                (t.avg_logprob, t.no_speech_prob, t.compression_ratio,
                 motivo, r["id"]))
        print(f"  seg{r['segment_idx']:>3}  logp={t.avg_logprob:>8.3f}  "
              f"nsp={t.no_speech_prob:>5.3f}  cr={t.compression_ratio:>5.2f}  "
              f"{'MARCADO' if motivo else '       '}  "
              f"texto {'igual' if igual else f'DIFERE (sim={sim:.2f})'}")

    print(f"\nmarcados por avg_logprob: {n_marc}/{len(linhas)}")
    print(f"texto diferente da 1ª rodada: {n_dif}/{len(linhas)}  "
          "(variância do ASR, medida de brinde)")
    print("nenhuma linha apagada — C-14/I-3.")


if __name__ == "__main__":
    main()
