"""Escrita da sessão no estado. F1.3/F1.4.

Regra que atravessa o módulo: **nada aqui escreve `production_events` nem
`error_events`.** Produção e erro são vereditos, e veredito vem do avaliador
batch sobre o áudio bruto (D-3). O que este módulo grava é o que de fato
aconteceu — turnos, segmentos de VAD, caminho do áudio, status — que é
observação, não juízo.

`session_turns.text_live` guarda o transcript da Live API, que é ÍNDICE (D-2).
O `_live` no nome da coluna é a defesa contra alguém passá-lo adiante por
distração.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3

from tutor.config import caminho_para_banco
from tutor.state.db import now
from tutor.voice.interfaces import ConversationRecord


def create_session(
    con: sqlite3.Connection,
    *,
    backend: str,
    model: str,
    audio_path: pathlib.Path | None = None,
    formato: str = "livre",
    formato_versao: int = 1,
    legenda_ao_vivo: bool = False,
) -> int:
    """Cria a sessão. Status inicial `planned`.

    A pauta é gravada **antes** da conversa, não depois: se a sessão abortar,
    ainda se sabe o que ela pretendia fazer. Uma pauta gravada no fim seria uma
    pauta que só existe quando deu certo.

    `formato` e `formato_versao` entram no INSERT, e não num UPDATE depois: a
    versão é **imutável** por gatilho desde o bloco 2 da Fase 5, porque ela
    registra o que a sessão FEZ — reescrevê-la mudaria a que grupo os números
    já medidos pertencem. Uma sessão nasce sabendo o formato dela.

    `legenda_ao_vivo` é da mesma família e por isso está aqui, e não num flag
    de ambiente: ela muda o que a sessão MEDE — falar lendo o alemão na tela é
    outra tarefa que falar de ouvido — e por isso entra em `formato_completo`
    (C-F5-2). Também é imutável por gatilho.
    """
    with con:
        session_id = con.execute(
            """INSERT INTO sessions
               (started_at, agenda, exit_criterion, status, backend,
                backend_model, audio_path, formato, formato_versao,
                legenda_ao_vivo)
               VALUES (?,?,?,'planned',?,?,?,?,?,?)""",
            # `agenda` é NOT NULL desde a 0004; sem Anki (2026-10-16) ela é vazia.
            (now(), '{}', None,
             backend, model, caminho_para_banco(audio_path),
             formato, formato_versao, 1 if legenda_ao_vivo else 0),
        ).lastrowid

    return session_id


def mark_running(con: sqlite3.Connection, session_id: int) -> None:
    with con:
        con.execute("UPDATE sessions SET status='running' WHERE id=?", (session_id,))


def abort_session(con: sqlite3.Connection, session_id: int, reason: str) -> None:
    """D-1: falha ao gravar é falha da sessão, e ela fica marcada como tal.

    `status='aborted'` é o que impede o avaliador de rodar sobre ela depois. Uma
    sessão sem áudio bruto não é uma sessão degradada — é uma sessão que não
    pode ser avaliada, porque o transcript da Live não substitui (D-2/R1).
    """
    with con:
        con.execute(
            "UPDATE sessions SET status='aborted', abort_reason=? WHERE id=?",
            (reason[:2000], session_id),
        )


def save_turns_and_segments(
    con: sqlite3.Connection, session_id: int, record: ConversationRecord
) -> None:
    """Grava turnos (usuário E tutor) e segmentos de VAD.

    A fala do **tutor** é gravada de propósito, não por simetria: ela é o insumo
    da métrica de recast do F1.5 — sem os turnos do tutor não há como comparar o
    que ele corrigiu ao vivo contra o que o batch achou.
    """
    with con:
        con.executemany(
            """INSERT INTO session_turns
               (session_id, idx, speaker, text_live, started_ms, ended_ms, raw,
                interrompida, audio_reproduzido_ms, audio_recebido_ms,
                texto_nao_falado, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            # F3.4 / C-F3-7: `text_live` já chega aqui TRUNCADO no ponto em que
            # o som parou. O que foi cortado vai na coluna ao lado, não some.
            [(session_id, t.idx, t.speaker, t.text_live, t.started_ms,
              t.ended_ms, t.raw, int(t.interrompida), t.audio_reproduzido_ms,
              t.audio_recebido_ms, t.texto_nao_falado, now())
             for t in record.turns],
        )
        con.executemany(
            """INSERT INTO vad_segments
               (session_id, idx, t_start_ms, t_end_ms, start_secs, stop_secs)
               VALUES (?,?,?,?,?,?)""",
            [(session_id, i, max(0, s.started_ms), max(0, s.ended_ms),
              record.vad_start_secs, record.vad_stop_secs)
             for i, s in enumerate(record.vad_segments)],
        )


def save_legend_spans(con: sqlite3.Connection, session_id: int,
                      spans) -> int:
    """Grava os spans de legenda. **O processo da sessão é o único chamador.**

    Bloco 15. A GUI não escreve isto e não pode: a conexão dela leva
    `PRAGMA query_only = ON`, e um span gravado pelo navegador seria o relógio
    do browser dentro da medição da sessão. O que a GUI escreve é o arquivo de
    controle; quem traduz pedido em linha é `session/legenda.py`, aqui.

    Span aberto é gravado **aberto** (`t_end_ms IS NULL`). Fechá-lo por conta
    própria na hora de persistir seria inventar um instante — e a GUI ter
    morrido com a legenda ligada é um fato sobre a sessão, não um buraco.
    """
    if not spans:
        return 0
    with con:
        con.executemany(
            """INSERT INTO session_legend_spans
               (session_id, t_start_ms, t_end_ms, origem, fechado_por,
                created_at)
               VALUES (?,?,?,?,?,?)""",
            [(session_id, s.t_start_ms, s.t_end_ms, s.origem, s.fechado_por,
              now()) for s in spans])
    return len(spans)


def finish_session(
    con: sqlite3.Connection,
    session_id: int,
    record: ConversationRecord,
) -> None:
    """Fecha a sessão como `completed`. `exit_met` fica NULL de propósito.

    O critério de saída depende de **produção**, e produção só é conhecida
    depois do avaliador batch (F1.5/F1.6). Preencher `exit_met` aqui exigiria
    perguntar ao modelo ao vivo se ele cumpriu a agenda — que é exatamente o
    veredito em tempo real que a tese (c) proíbe. Fica NULL até o batch.

    ### F5.3: seis campos que o record entregava e este módulo jogava fora

    `ended_by` e `summary_de` eram calculados em quatro pontos de
    `live_backend.py`, chegavam inteiros no `ConversationRecord` e **não eram
    lidos**. O resultado é que não há como saber por que a sessão 9 terminou:
    ela está `completed` com `abort_reason` NULL, o que elimina as três saídas
    de erro e deixa três candidatas que produzem um banco byte a byte idêntico.

    Os outros quatro nasceram nesta fase: os dois contadores de erro de
    pipeline (item 12 do placar) e os dois de barge-in — que só respondem
    juntos, porque é a **diferença** entre eles que distingue "não houve
    barge-in" de "o corte não disparou".
    """
    # `audio_path` NULL não é uma lacuna: é o que faz `evaluator/runner._audio`
    # (:186-191) RECUSAR a sessão. O backend de texto (sandbox) devolve
    # `user_audio_path=None` porque o aluno digitou em vez de falar, e uma
    # sessão sem fala do aluno não pode ser avaliada — ver o campo em
    # `interfaces.ConversationRecord`.
    audio = caminho_para_banco(record.user_audio_path)

    # `transcript_path` vinha de `user_audio_path.parent`, que só acertava
    # porque o WAV e o `turns.json` são colocalizados — deriva o diretório da
    # sessão de um arquivo que por acaso mora nele. Agora vem do campo que diz
    # o que é. O fallback pelo `.parent` fica para o backend que ainda não
    # preenche `session_dir`; sem áudio E sem `session_dir` não há de onde
    # derivar, e NULL é a resposta honesta.
    sdir = record.session_dir or (
        record.user_audio_path.parent if record.user_audio_path else None)
    transcript = caminho_para_banco(sdir / "turns.json") if sdir else None

    with con:
        con.execute(
            """UPDATE sessions
               SET status='completed', duration_s=?, audio_path=?,
                   transcript_path=?, ended_by=?, summary_de=?,
                   n_erros_pipeline=?, n_erros_pipeline_fatais=?,
                   primeiro_erro_nao_fatal=?,
                   barge_in_vistos=?, barge_in_efetivos=?
             WHERE id=?""",
            (record.duration_s, audio, transcript,
             record.ended_by, record.summary_de,
             record.n_erros_pipeline, record.n_erros_pipeline_fatais,
             record.primeiro_erro_nao_fatal,
             record.barge_in_vistos, record.barge_in_efetivos, session_id),
        )


def session_dir(sessions_root: pathlib.Path, session_id: int) -> pathlib.Path:
    return sessions_root / f"{session_id:05d}"


def dump_turns_json(path: pathlib.Path, record: ConversationRecord) -> None:
    """Cópia legível fora do banco. Fica em `data/` — gitignored, é dado pessoal."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "backend": record.backend,
                "model": record.model,
                "started_at": record.started_at,
                "duration_s": record.duration_s,
                "turns": [
                    {"idx": t.idx, "speaker": t.speaker, "text_live": t.text_live,
                     "ended_ms": t.ended_ms}
                    for t in record.turns
                ],
                "vad_segments": [
                    {"t_start_ms": s.started_ms, "t_end_ms": s.ended_ms}
                    for s in record.vad_segments
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
