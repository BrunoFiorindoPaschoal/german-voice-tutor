"""F2.16.e — dá para restaurar `fortschreiten` com honestidade? E, de quebra:
quantas palavras por segundo de áudio cada segmento afirma ter ouvido?

Não escreve nada, não chama API, roda quantas vezes se quiser:

    .venv\\Scripts\\python scripts\\segment_forensics.py

### Por que ele existe

O F2.16.e manda reinserir a linha de `fortschreiten` **se** a evidência da 1ª
rodada ainda estiver no banco, e manda NÃO inventar caso contrário. A evidência
está: o segmento 14 da sessão 6, verbatim da C4. A pergunta vira então se ela se
sustenta — e isso pede número, não impressão.

### Os quatro eixos, todos lidos do banco

1. **`pal/s`** — palavras do verbatim divididas pela duração do WAV **do
   segmento**. É o eixo mais duro porque é físico: ninguém fala 26 palavras por
   segundo. Os segmentos com zero lemas da agenda dão a faixa de referência do
   Bruno na própria sessão.
2. **Disfluência** (`äh`, `ähm`, `hm`) como TOKEN, não substring — `ähnlich` não
   é hesitação. Fala espontânea dele é disfluente a sessão inteira; recitação de
   agenda não é.
3. **`avg_logprob` da C2** e o filtro do F2.7 (limiar −1,21).
4. **Densidade de lemas da agenda.** Um segmento curto que entrega vários alvos
   da pauta numa frase perfeita é o padrão da alucinação condicionada pela lista
   de alvos que vai no prompt do juiz.

### A armadilha que ele já pisou

`asr_transcripts.segment_idx` é o índice **fundido** (`GAP_FUSAO_MS`=600), não o
`vad_segments.idx` cru. A primeira versão casou as duas tabelas por esse número e
produziu durações absurdas. A duração aqui vem do WAV, que é o dado de fato.
"""

from __future__ import annotations

import contextlib
import pathlib
import re
import sqlite3
import wave

SESSAO = 6
LEMA = "fortschreiten"

#: `äh`/`ähm`/`hm` como TOKEN, não como substring: `ähnlich` não é hesitação.
_DISFLUENCIA = re.compile(r"\b(äh+m*|hm+|ehm)\b", re.IGNORECASE)


def _abrir() -> sqlite3.Connection:
    con = sqlite3.connect("data/tutor.db")
    con.row_factory = sqlite3.Row
    return con


def _alvos(con) -> list[str]:
    return [r["lemma_at_plan"] for r in con.execute(
        "SELECT lemma_at_plan FROM session_targets WHERE session_id=?", (SESSAO,))]


def _densidade(texto: str, alvos: list[str]) -> int:
    baixo = texto.lower()
    return sum(1 for a in alvos if a.lower()[:6] in baixo)


def main() -> None:
    con = _abrir()
    alvos = _alvos(con)

    # A duração vem do WAV do SEGMENTO, não de `vad_segments`. Esta é a
    # armadilha documentada no diário do projeto: `asr_transcripts.segment_idx` é o
    # índice **fundido** (`GAP_FUSAO_MS`=600), não o `vad_segments.idx` cru.
    # Casar as duas tabelas por esse número dá durações erradas e absurdas — a
    # primeira versão deste script fez exatamente isso e produziu "16 palavras
    # em 0,7 s" para segmentos que eram fala normal.
    dur = {}
    for r in con.execute(
            "SELECT segment_idx, audio_path FROM asr_transcripts "
            "WHERE session_id=? AND engine='gemini'", (SESSAO,)):
        p = pathlib.Path(r["audio_path"] or "")
        if not p.exists():
            continue
        with contextlib.closing(wave.open(str(p), "rb")) as w:
            dur[r["segment_idx"]] = w.getnframes() / w.getframerate()
    groq = {r["segment_idx"]: r for r in con.execute(
        "SELECT * FROM asr_transcripts WHERE session_id=? AND engine='groq'", (SESSAO,))}

    sustentam = {r[0] for r in con.execute(
        """SELECT DISTINCT t.segment_idx
             FROM production_events pe
             JOIN evaluations e   ON e.session_id = pe.session_id
             JOIN asr_transcripts t ON t.id = e.transcript_id
            WHERE pe.session_id=? AND pe.event_type='produced'
              AND instr(e.raw_json, pe.evidence_de) > 0""", (SESSAO,))}

    print(f"{'seg':>4} {'s':>5} {'pal':>4} {'pal/s':>6} {'disf':>4} {'alvos':>5} "
          f"{'logprob C2':>10} {'marcado':>8}  papel")
    print("-" * 100)
    for r in con.execute(
            "SELECT segment_idx, text FROM asr_transcripts WHERE session_id=? "
            "AND engine='gemini' ORDER BY segment_idx", (SESSAO,)):
        s = r["segment_idx"]
        g = groq.get(s)
        lp = None if g is None else g["avg_logprob"]
        papel = []
        if s in sustentam:
            papel.append("SUSTENTA produced")
        if LEMA[:8] in r["text"].lower():
            papel.append(f"única menção a `{LEMA}`")
        d = dur.get(s)
        pal = len(r["text"].split())
        print(f"{s:>4} {('' if d is None else format(d, '5.1f')):>5} {pal:>4} "
              f"{('' if not d else format(pal / d, '6.1f')):>6} "
              f"{len(_DISFLUENCIA.findall(r['text'])):>4} "
              f"{_densidade(r['text'], alvos):>5} "
              f"{('' if lp is None else format(lp, '10.3f')):>10} "
              f"{('SIM' if (g and g['excluded_reason']) else ''):>8}  "
              f"{' · '.join(papel)}")

    print("\nLegenda: `pal/s` = palavras por segundo de ÁUDIO DO SEGMENTO; fala "
          "corrida de B2\nfica em 2–3. `disf` = marcas de hesitação no verbatim "
          "da C4; `alvos` = quantos lemas\nda agenda cabem no segmento; "
          "`marcado` = o filtro de `avg_logprob` do F2.7 desqualificou a C2.")

    _resumo(con, dur, groq, alvos)


def _resumo(con, dur, groq, alvos) -> None:
    """Os dois filtros, lado a lado. **Proposta, não implementação.**

    Nada aqui marca linha nenhuma no banco. O `pal/s` é candidato a filtro de
    alucinação e o número abaixo é o que se sabe dele hoje; o veredito sobre
    quais segmentos são de fato alucinação depende da fixture do V-3, que só o
    Bruno pode rotular. Sem esse rótulo, "precisão" seria a minha impressão
    vestida de métrica — C-9.
    """
    taxa: dict[int, float] = {}
    for r in con.execute(
            "SELECT segment_idx, text FROM asr_transcripts WHERE session_id=? "
            "AND engine='gemini'", (SESSAO,)):
        d = dur.get(r["segment_idx"])
        if d:
            taxa[r["segment_idx"]] = len(r["text"].split()) / d

    #: Faixa de referência: os segmentos SEM nenhum lema da agenda são os que o
    #: juiz não tinha como fabricar a partir da lista de alvos.
    limpos = [t for s, t in taxa.items() if not _densidade(
        con.execute("SELECT text FROM asr_transcripts WHERE session_id=? AND "
                    "engine='gemini' AND segment_idx=?", (SESSAO, s)
                    ).fetchone()["text"], alvos)]

    por_logprob = {s for s, g in groq.items() if g["excluded_reason"]}
    for limiar in (3.0, 4.0, 5.0):
        por_taxa = {s for s, t in taxa.items() if t >= limiar}
        print(f"\n>= {limiar:.1f} pal/s: {len(por_taxa)} segmentos "
              f"{sorted(por_taxa)}"
              f"\n   também marcados por avg_logprob: "
              f"{sorted(por_taxa & por_logprob)}"
              f"\n   SÓ por pal/s: {sorted(por_taxa - por_logprob)}"
              f"\n   SÓ por avg_logprob: {sorted(por_logprob - por_taxa)}")

    if limpos:
        limpos.sort()
        print(f"\nFaixa de referência — os {len(limpos)} segmentos sem NENHUM lema "
              f"da agenda:\n   min {min(limpos):.1f} · mediana "
              f"{limpos[len(limpos) // 2]:.1f} · max {max(limpos):.1f} pal/s")
    print("\nOs dois filtros NÃO são o mesmo filtro. Qual deles acerta é pergunta "
          "para a\nfixture do V-3, rotulada pelo Bruno. Até lá isto é proposta, "
          "e nada aqui marca\nnem apaga linha nenhuma (C-9, C-14).")


if __name__ == "__main__":
    main()
