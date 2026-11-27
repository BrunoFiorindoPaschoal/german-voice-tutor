"""F6.1 — a ancoragem de cada eixo em `pal/s`, materializada.

### O que este módulo existe para permitir, e o que ele recusa fazer

O F5.30 mediu que **56 dos 77 `error_events`** se apoiam em segmento cujo
verbatim da C4 passa de 3,0 pal/s — o corte do gate de card, que nunca foi
aplicado a erro, produção nem veredito. A decisão do Bruno (Fase 6, decisão 1)
foi **eixo paralelo, nada apagado**: as duas leituras existem lado a lado, cada
uma com legenda.

Este módulo é a metade que o SQL não alcança. `pal/s` precisa da **duração do
segmento fundido**, e a fusão (`segments.fundir`) é um fold sobre `vad_segments`
que não tem tradução honesta em SQL — reescrevê-la em SQL seria uma segunda
definição de segmento, e a Fase 5 já pagou o preço de duas definições da mesma
coisa mais de uma vez. Então a conta acontece aqui, em Python, com a MESMA
função que o `scripts/ancoragem_pal_s.py` sempre usou, e o resultado é
**materializado** em `segment_anchoring` e `event_anchor`, que são derivadas e
refeitas do zero a cada `recalcular()`.

### As três regras que governam o que entra em `event_anchor`

1. **Nada é apagado e nada é filtrado** (C-9). `error_events`,
   `production_events`, `lexical_gaps` e o veredito continuam inteiros, e
   `produced` continua append-only (C-15). Este módulo só *diz onde cada linha
   se apoia*.

2. **Âncora ausente NUNCA vira âncora limpa.** Um evento sem linha em
   `event_anchor` sai das views como `procedencia = 'desconhecida'`, jamais
   dentro do eixo ancorado. É a mesma disciplina do F5.12: âncora chutada seria
   a I-1 afirmando procedência falsa.

3. **Âncora ambígua é âncora ausente.** `production_events` e `lexical_gaps`
   não guardam de qual avaliação vieram — só `error_events` tem a FK. Para os
   dois primeiros a âncora é **reconstruída** lendo o `raw_json` das avaliações
   válidas e casando o par de campos exato que os originou (`lemma` +
   `evidence_de`; `umschreibung_de` + `gemeint_de`). Quando mais de um segmento
   casa, a linha fica **sem** âncora, com `metodo = 'ambiguo'` registrado.
   Medido: a única linha de `lexical_gaps` casa em três segmentos por busca de
   substring (15, 22 e 23) e em um só por par de campos — foi por isso que a
   busca por substring foi recusada.

`event_anchor` é derivada de `asr_transcripts` e por isso está declarada em
`congelados.py`: reavaliar a invalida inteira, e `recalcular()` roda no fim de
`avaliar()` para que ela não sobreviva defasada. Uma tabela derivada que
envelhece em silêncio é a legenda errada outra vez.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass

from tutor.evaluator import runner, segments
from tutor.state.db import now

#: O mesmo de `anki/gate.py`. Não é limiar novo: dois cortes diferentes para a
#: mesma pergunta seriam duas definições de contaminação.
CORTE_PAL_S = 3.0

#: Os tipos de evento que têm âncora reconstruída. Cada um com o seu método —
#: e o método faz parte do dado, não do comentário.
TIPOS = ("error", "production", "lexical_gap")


@dataclass(frozen=True)
class Resultado:
    segmentos: int = 0
    ancorados: int = 0
    sem_ancora: int = 0
    ambiguos: int = 0

    def __str__(self) -> str:  # pragma: no cover - formatação
        return (f"{self.segmentos} segmento(s), {self.ancorados} evento(s) "
                f"ancorado(s), {self.sem_ancora} sem âncora "
                f"({self.ambiguos} por ambiguidade)")


# --------------------------------------------------------------------- pal/s
def pal_s_por_segmento(con: sqlite3.Connection, session_id: int) -> dict[int, float]:
    """`{segment_idx: palavras/segundo}` da transcrição C4 daquele segmento.

    A duração é a do segmento FUNDIDO, que é o que virou arquivo de áudio —
    `segments.cortar` enumera sobre `fundir()` e mantém o índice mesmo quando
    descarta o curto, então o mapa fecha com `asr_transcripts.segment_idx`.
    """
    fund = segments.fundir(runner._limites(con, session_id))
    dur = {i: (b - a) / 1000 for i, (a, b, _) in enumerate(fund)}
    saida: dict[int, float] = {}
    for r in con.execute(
            "SELECT segment_idx, text FROM asr_transcripts "
            "WHERE session_id=? AND config_label='C4'", (session_id,)):
        s = dur.get(r["segment_idx"])
        if s:
            saida[r["segment_idx"]] = len(re.findall(r"\w+", r["text"] or "")) / s
    return saida


def _duracoes(con: sqlite3.Connection, session_id: int) -> dict[int, int]:
    fund = segments.fundir(runner._limites(con, session_id))
    return {i: (b - a) for i, (a, b, _) in enumerate(fund)}


# ----------------------------------------------------------- reconstrução
def _avaliacoes(con: sqlite3.Connection, session_id: int) -> list[tuple[int, dict]]:
    """`(segment_idx, veredito)` das avaliações VÁLIDAS, uma por segmento.

    Só das válidas, pelo mesmo motivo de `production._evidencias`: uma avaliação
    com `valid=0` não tem veredito, e usar o JSON dela seria usar exatamente o
    que o contrato recusou.
    """
    saida = []
    for r in con.execute(
        """SELECT t.segment_idx AS seg, e.raw_json AS j
             FROM evaluations e JOIN asr_transcripts t ON t.id = e.transcript_id
            WHERE e.session_id = ? AND e.valid = 1 ORDER BY e.id""",
        (session_id,)
    ):
        try:
            saida.append((r["seg"], json.loads(r["j"])))
        except (json.JSONDecodeError, TypeError):
            continue
    return saida


def _unico(segs: list[int]) -> tuple[int | None, str]:
    """Um segmento só, ou nenhum. Ambiguidade não é resolvida por desempate."""
    distintos = sorted(set(segs))
    if len(distintos) == 1:
        return distintos[0], "raw_json"
    if len(distintos) > 1:
        return None, "ambiguo"
    return None, "sem_correspondencia"


def _ancoras_de_producao(con, session_id: int) -> list[tuple[int, int | None, str]]:
    """`(production_event_id, segment_idx|None, metodo)`.

    Casa pelo par (`lemma`, `evidence_de`) do `produced_targets`, que é
    exatamente o par que `production._evidencias` leu para escrever a linha.
    Busca por substring no `raw_json` **não** serve: além de ambígua, ela erra
    por escape de JSON — `Ägypten` vira `\\u00c4gypten` e o `instr` não casa.
    """
    por_par: dict[tuple[str, str], list[int]] = {}
    for seg, j in _avaliacoes(con, session_id):
        for alvo in (j.get("produced_targets") or []):
            lema = (alvo or {}).get("lemma")
            trecho = (alvo or {}).get("evidence_de")
            if lema and trecho:
                por_par.setdefault((lema, trecho), []).append(seg)

    saida = []
    for r in con.execute(
        """SELECT p.id, p.evidence_de, t.lemma_at_plan AS lema
             FROM production_events p
             LEFT JOIN session_targets t
                    ON t.session_id = p.session_id AND t.note_id = p.note_id
            WHERE p.session_id = ? AND p.event_type = 'produced'""",
        (session_id,)
    ):
        segs = por_par.get((r["lema"], r["evidence_de"]), [])
        if not segs:
            # O lema do plano pode ter mudado entre rodadas; o trecho, não —
            # ele é o que a CHECK exige e o que o juiz emitiu. Segunda tentativa
            # só pelo trecho, e ainda exigindo unicidade.
            segs = [s for (_, tr), ss in por_par.items() if tr == r["evidence_de"]
                    for s in ss]
        seg, metodo = _unico(segs)
        saida.append((r["id"], seg, metodo))
    return saida


def _ancoras_de_lacuna(con, session_id: int) -> list[tuple[int, int | None, str]]:
    por_par: dict[tuple[str, str], list[int]] = {}
    for seg, j in _avaliacoes(con, session_id):
        for lac in (j.get("lexical_gaps") or []):
            u = (lac or {}).get("umschreibung_de")
            g = (lac or {}).get("gemeint_de")
            if u and g:
                por_par.setdefault((u, g), []).append(seg)

    saida = []
    for r in con.execute(
        "SELECT id, attempted_utterance_de AS u, target_word_de AS g, "
        "evaluation_id FROM lexical_gaps WHERE session_id = ?", (session_id,)
    ):
        if r["evaluation_id"] is not None:
            linha = con.execute(
                "SELECT t.segment_idx FROM evaluations e "
                "JOIN asr_transcripts t ON t.id=e.transcript_id WHERE e.id=?",
                (r["evaluation_id"],)).fetchone()
            if linha is not None:
                saida.append((r["id"], linha[0], "fk"))
                continue
        seg, metodo = _unico(por_par.get((r["u"], r["g"]), []))
        saida.append((r["id"], seg, metodo))
    return saida


def _ancoras_de_erro(con, session_id: int) -> list[tuple[int, int | None, str]]:
    """A única das três com FK de verdade: `evaluations.transcript_id`."""
    return [
        (r["id"], r["seg"], "fk" if r["seg"] is not None else "sem_correspondencia")
        for r in con.execute(
            """SELECT e.id, t.segment_idx AS seg
                 FROM error_events e
                 LEFT JOIN evaluations v ON v.id = e.evaluation_id
                 LEFT JOIN asr_transcripts t ON t.id = v.transcript_id
                WHERE e.session_id = ?""", (session_id,))
    ]


# ------------------------------------------------------------------ escrita
def recalcular(con: sqlite3.Connection,
               session_id: int | None = None) -> Resultado:
    """Refaz `segment_anchoring` e `event_anchor`. Derivadas: apaga e reescreve.

    Sem `session_id`, refaz tudo. Apagar antes é o comportamento certo para uma
    tabela derivada — o que sobrevive de uma rodada anterior aponta para uma
    segmentação que pode não existir mais, e é assim que `lt_matches` defasou.
    """
    sessoes = ([session_id] if session_id is not None else
               [r[0] for r in con.execute(
                   "SELECT DISTINCT session_id FROM asr_transcripts ORDER BY 1")])
    carimbo = now()
    res = Resultado()
    n_seg = n_anc = n_sem = n_amb = 0

    for sid in sessoes:
        pals = pal_s_por_segmento(con, sid)
        durs = _duracoes(con, sid)
        with con:
            con.execute("DELETE FROM segment_anchoring WHERE session_id=?", (sid,))
            for idx, p in sorted(pals.items()):
                con.execute(
                    "INSERT INTO segment_anchoring (session_id, segment_idx, "
                    "dur_ms, n_palavras, pal_s, computed_at) VALUES (?,?,?,?,?,?)",
                    (sid, idx, durs.get(idx),
                     round(p * (durs.get(idx, 0) / 1000)), p, carimbo))
                n_seg += 1

            con.execute("DELETE FROM event_anchor WHERE session_id=?", (sid,))
            for kind, linhas in (("error", _ancoras_de_erro(con, sid)),
                                 ("production", _ancoras_de_producao(con, sid)),
                                 ("lexical_gap", _ancoras_de_lacuna(con, sid))):
                for ev_id, seg, metodo in linhas:
                    con.execute(
                        "INSERT INTO event_anchor (kind, event_id, session_id, "
                        "segment_idx, metodo, computed_at) VALUES (?,?,?,?,?,?)",
                        (kind, ev_id, sid, seg, metodo, carimbo))
                    if seg is None:
                        n_sem += 1
                        n_amb += metodo == "ambiguo"
                    else:
                        n_anc += 1

    return Resultado(segmentos=n_seg, ancorados=n_anc, sem_ancora=n_sem,
                     ambiguos=n_amb)
