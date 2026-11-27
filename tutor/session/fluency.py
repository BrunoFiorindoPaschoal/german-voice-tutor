"""Métricas de fluência, determinísticas, dos segmentos do Silero VAD local.

**Nada aqui vem do LLM.** É a linha do §7 do ARCHITECTURE ("Calculada localmente
dos timestamps do VAD. NUNCA vem do LLM") e é o que D-4 tornou possível.

O que este módulo deliberadamente **não** calcula:

- `self_correction_count` — não é métrica de timing e não sai do VAD. Sai do
  transcript verbatim, decidido pelo avaliador no F1.5. Escrever aqui um regex
  para "ähm… nein, ich meine" seria heurística sem taxa de erro medida, e o
  precedente do projeto é validação de lema 0/8 e gênero por composto 9%.
- `filler_ratio` — mesma razão. Contar "ähm" exige saber o que é filler no
  transcript verbatim, não nos segmentos.

Os dois ficam NULL até o batch preenchê-los, e isso é honesto: NULL diz "ainda
não sei", zero diria "medi e não achou nenhum". Quem os preenche, desde o
F2.0.c, é `tutor/evaluator/text_fluency.py`, a partir do `transcript_verbatim` —
e com proveniência em coluna separada (`text_metrics_from`, migration 0008),
porque `computed_from='silero_local'` vale só para as quatro de timing.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass

from tutor.config import VadSettings
from tutor.state.db import now

#: Palavra = sequência de letras (inclui as alemãs). Contar palavra não é
#: análise linguística: é contagem, e a D-2 libera explicitamente o transcript
#: da Live para "words_per_minute e contagens de palavra".
_PALAVRA = re.compile(r"[^\W\d_]+", re.UNICODE)


@dataclass(frozen=True)
class Fluency:
    words_per_minute: float | None
    # SILÊNCIO ENTRE TURNOS, não hesitação. O piso destes intervalos é
    # `stop_secs` por construção (78 gaps na sessão 6, mínimo exatamente
    # 280 ms), então tudo o que é mais curto ficou dentro do segmento e nunca
    # foi medido aqui. Hesitação intra-turno é Fase 3. Renomeado no F2.6.
    mean_inter_turn_silence_ms: float | None
    inter_turn_silence_count: int | None
    mean_turn_length_words: float | None
    speech_time_s: float
    wall_time_s: float
    words_total: int
    wpm_wall_clock: float | None
    n_segments: int
    n_user_turns: int


def compute_fluency(
    con: sqlite3.Connection, session_id: int, vad: VadSettings
) -> Fluency:
    """Calcula do que está no banco, não do objeto em memória.

    De propósito: assim `tutor fluency` pode recalcular uma sessão antiga depois
    de `inter_turn_silence_ms` mudar, sem precisar da sessão viva. O limiar é
    parâmetro, nunca constante.
    """
    segs = [
        (r["t_start_ms"], r["t_end_ms"])
        for r in con.execute(
            "SELECT t_start_ms, t_end_ms FROM vad_segments "
            "WHERE session_id=? ORDER BY idx", (session_id,))
    ]
    turnos = [
        r["text_live"]
        for r in con.execute(
            "SELECT text_live FROM session_turns "
            "WHERE session_id=? AND speaker='user' ORDER BY idx", (session_id,))
    ]
    dur = con.execute(
        "SELECT duration_s FROM sessions WHERE id=?", (session_id,)).fetchone()
    wall = float(dur["duration_s"] or 0)

    speech_ms = sum(max(0, e - s) for s, e in segs)

    # Pausa é o silêncio ENTRE segmentos de fala, dentro da sessão. O silêncio
    # enquanto o tutor fala não é pausa do Bruno — mas o VAD local só ouve o
    # microfone, então segmentos só existem quando ele fala, e o intervalo entre
    # eles inclui a fala do tutor. Por isso o intervalo é cortado pelo turno do
    # tutor: gap que contenha fala do tutor não conta como hesitação.
    fala_tutor = [
        (r["started_ms"], r["ended_ms"])
        for r in con.execute(
            "SELECT started_ms, ended_ms FROM session_turns "
            "WHERE session_id=? AND speaker='tutor' ORDER BY idx", (session_id,))
        if r["ended_ms"] is not None
    ]

    def _tutor_falou(ini: int, fim: int) -> bool:
        for ts, te in fala_tutor:
            t0 = ts if ts is not None else te
            if t0 is not None and ini < t0 < fim:
                return True
        return False

    gaps = [
        segs[i + 1][0] - segs[i][1]
        for i in range(len(segs) - 1)
        if segs[i + 1][0] > segs[i][1]
        and not _tutor_falou(segs[i][1], segs[i + 1][0])
    ]

    palavras = [len(_PALAVRA.findall(t)) for t in turnos]
    total = sum(palavras)

    return Fluency(
        # WPM sobre TEMPO DE FALA. O denominador de parede vai separado: numa
        # sessão em que o tutor fala metade do tempo, o WPM de parede mede o
        # tutor, não a fluência do Bruno.
        words_per_minute=(total / (speech_ms / 60000)) if speech_ms else None,
        mean_inter_turn_silence_ms=(sum(gaps) / len(gaps)) if gaps else None,
        inter_turn_silence_count=sum(
            1 for g in gaps if g >= vad.inter_turn_silence_ms),
        mean_turn_length_words=(total / len(palavras)) if palavras else None,
        speech_time_s=speech_ms / 1000,
        wall_time_s=wall,
        words_total=total,
        wpm_wall_clock=(total / (wall / 60)) if wall else None,
        n_segments=len(segs),
        n_user_turns=len(turnos),
    )


def save_fluency(
    con: sqlite3.Connection, session_id: int, f: Fluency, vad: VadSettings
) -> None:
    """Grava, com a proveniência e os limiares vigentes.

    `vad_config` guarda os limiares usados **e o que a métrica mede**: sem isto,
    mudar `inter_turn_silence_ms` corromperia a série histórica em vez de
    permitir reprocessar, e a Fase 4 não teria como saber que a série nunca
    mediu hesitação.
    `self_correction_count` e `filler_ratio` ficam FORA do `ON CONFLICT` de
    propósito: `--recompute` do limiar de pausa não pode apagar métrica que veio
    do verbatim do batch. As duas são de `evaluator/text_fluency.py`.
    """
    with con:
        con.execute(
            """INSERT INTO fluency_metrics
               (session_id, words_per_minute, mean_inter_turn_silence_ms,
                inter_turn_silence_count,
                mean_turn_length_words, computed_from, vad_config, computed_at,
                speech_time_s, wall_time_s, words_total, wpm_wall_clock)
               VALUES (?,?,?,?,?, 'silero_local', ?, ?, ?,?,?,?)
               ON CONFLICT(session_id) DO UPDATE SET
                 words_per_minute=excluded.words_per_minute,
                 mean_inter_turn_silence_ms=excluded.mean_inter_turn_silence_ms,
                 inter_turn_silence_count=excluded.inter_turn_silence_count,
                 mean_turn_length_words=excluded.mean_turn_length_words,
                 computed_from=excluded.computed_from,
                 vad_config=excluded.vad_config,
                 computed_at=excluded.computed_at,
                 speech_time_s=excluded.speech_time_s,
                 wall_time_s=excluded.wall_time_s,
                 words_total=excluded.words_total,
                 wpm_wall_clock=excluded.wpm_wall_clock""",
            (session_id, f.words_per_minute, f.mean_inter_turn_silence_ms,
             f.inter_turn_silence_count,
             f.mean_turn_length_words,
             json.dumps({
                 "inter_turn_silence_ms": vad.inter_turn_silence_ms,
                 # Gravado AO LADO da métrica de propósito: é o piso estrutural
                 # dos intervalos, e sem ele nenhuma sessão é comparável com
                 # outra depois que a Fase 3 mexer no VAD.
                 "stop_secs": vad.stop_secs,
                 "start_secs": vad.start_secs,
                 "confidence": vad.confidence,
                 "sample_rate": vad.sample_rate,
                 # O que a métrica mede, escrito na própria linha — para a
                 # Fase 4 não plotar "hesitação" sobre isto.
                 "mede": "silencio_entre_turnos_nao_hesitacao_intra_turno",
                 "piso_estrutural_ms": int(vad.stop_secs * 1000),
             }, ensure_ascii=False),
             now(), f.speech_time_s, f.wall_time_s, f.words_total,
             f.wpm_wall_clock),
        )
