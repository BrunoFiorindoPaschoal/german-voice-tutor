"""Fase 6, bloco 10 — reproduzir uma sessão gravada no canal ao vivo.

**Zero API, zero áudio, zero microfone.** Relê uma sessão do banco e escreve no
canal os mesmos eventos que o processo da sessão teria escrito, na mesma ordem
e com os mesmos instantes, opcionalmente acelerados.

### Por que isto existe, e não é um brinquedo

A tela de sessão é a única parte da GUI cujo dado só nasce durante uma sessão —
e sessão custa uma sessão. Sem replay, a única forma de exercitar o canal seria
rodar a 13, e o teste dela seria «olhei e pareceu certo». Com replay, a suíte
roda o caminho inteiro (escrita do canal, leitura, contagem de perdidos,
render) contra a sessão 12, que já aconteceu e não muda mais.

O que ele **não** prova: que o runner de verdade emite estes eventos nos
pontos certos. Isso é o bloco 12, e nenhum teste offline o substitui — o
replay lê o banco DEPOIS, e o runner escreve DURANTE. Dizer que o canal está
testado sem essa ressalva seria a mesma família de «tem teste» que não prova
que devolve dado.

### Os eventos que ele reconstrói, e o que ele NÃO reconstrói

Reconstrói: `inicio`, `turno` (com `interrompida`, que é o corte do C-F3-7),
`marca` (fronteira de bloco de fato achada por `pos.rodar()`), `tarefa`, `fim`.

**Não** reconstrói `bargein` nem `erro`. Os dois existem no banco só como
CONTAGEM na linha da sessão (`barge_in_vistos`, `n_erros_pipeline`), sem
instante: não há como saber em que momento aconteceram. Inventar um instante
plausível para fazer o replay parecer mais completo seria fabricar dado dentro
do instrumento que existe para medir. Eles saem no evento `fim`, como número.
"""

from __future__ import annotations

import pathlib
import sqlite3
import time

from tutor.session import canal as C


def eventos_de(con: sqlite3.Connection, session_id: int) -> list[dict]:
    """A sessão inteira como lista de eventos, ordenada por instante.

    Lê `v_transcript`, `v_tarefas` e `session_blocks`. Este módulo é
    `tutor.session`, não `tutor.ui` — C-F4-1 é sobre a camada de tela.
    """
    s = con.execute(
        "SELECT id, formato, formato_versao, legenda_ao_vivo, duration_s, "
        "       ended_by, barge_in_vistos, barge_in_efetivos, "
        "       n_erros_pipeline, n_erros_pipeline_fatais, status "
        "  FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if s is None:
        raise ValueError(f"sessão {session_id} não existe")

    ev: list[dict] = [{
        "t_ms": 0, "tipo": "inicio", "session_id": session_id,
        "formato": f"{s['formato']}/v{s['formato_versao']}",
        "legenda_ao_vivo": bool(s["legenda_ao_vivo"]),
        "replay": True,
    }]

    for b in con.execute(
            "SELECT kind, t_start_ms, fronteira, category FROM session_blocks "
            " WHERE session_id = ? ORDER BY t_start_ms", (session_id,)):
        ev.append({
            "t_ms": b["t_start_ms"], "tipo": "marca", "bloco": b["kind"],
            "categoria": b["category"],
            # `alvo` quer dizer que a marca NÃO foi dita e a janela é declarada.
            # Mostrar as duas iguais faria a tela afirmar fronteira medida onde
            # há só uma constante — é o F5.1 na tela.
            "medida": b["fronteira"] == "marca",
        })

    for t in con.execute(
            "SELECT idx, speaker, text_live, started_ms, interrompida, "
            "       n_palavras FROM v_transcript WHERE session_id = ? "
            " ORDER BY idx", (session_id,)):
        ev.append({
            "t_ms": t["started_ms"] or 0, "tipo": "turno", "idx": t["idx"],
            "quem": t["speaker"], "texto": t["text_live"],
            "n_palavras": t["n_palavras"],
            "interrompida": bool(t["interrompida"]),
        })

    # A tarefa não tem instante próprio; o que ela tem é o turno em que foi
    # emitida. O instante vem daquele turno — derivado, e não inventado.
    inicio_do_turno = {
        r["idx"]: r["started_ms"] or 0 for r in con.execute(
            "SELECT idx, started_ms FROM v_transcript WHERE session_id = ?",
            (session_id,))}
    for t in con.execute(
            "SELECT idx, turn_emitida, prompt_de, acertou, reemissoes "
            "  FROM v_tarefas WHERE session_id = ? ORDER BY idx",
            (session_id,)):
        ev.append({
            "t_ms": inicio_do_turno.get(t["turn_emitida"], 0),
            "tipo": "tarefa", "idx": t["idx"], "texto": t["prompt_de"],
            "acertou": t["acertou"], "reemissoes": t["reemissoes"],
        })

    ev.append({
        "t_ms": int((s["duration_s"] or 0) * 1000), "tipo": "fim",
        "ended_by": s["ended_by"], "status": s["status"],
        # Contagens, sem instante: ver a docstring do módulo.
        "barge_in_vistos": s["barge_in_vistos"],
        "barge_in_efetivos": s["barge_in_efetivos"],
        "n_erros_pipeline": s["n_erros_pipeline"],
        "n_erros_pipeline_fatais": s["n_erros_pipeline_fatais"],
        "sem_instante": ["bargein", "erro"],
    })
    return sorted(ev, key=lambda e: (e["t_ms"], e["tipo"] != "inicio"))


def reproduzir(con: sqlite3.Connection, session_id: int,
               destino: pathlib.Path, aceleracao: float = 0.0) -> C.Canal:
    """Escreve a sessão no canal. `aceleracao = 0` escreve tudo de uma vez.

    Zero é o default e é o que a suíte usa: um teste que dorme é um teste que
    alguém marca como lento e depois pula. A aceleração real serve para olhar
    a tela com olho humano, e é aí que ela ganha o nome — `aceleracao=60`
    passa uma sessão de 12 minutos em 12 segundos.
    """
    c = C.Canal(destino, t0=time.time())
    anterior = 0
    for e in eventos_de(con, session_id):
        if aceleracao > 0:
            espera = (e["t_ms"] - anterior) / 1000.0 / aceleracao
            if espera > 0:
                time.sleep(espera)
            anterior = e["t_ms"]
        tipo = e.pop("tipo")
        # `e` traz o `t_ms` da SESSÃO ORIGINAL e ele sobrescreve o do relógio
        # de agora — `emitir` monta `{"t_ms": agora, ..., **campos}`, e
        # `campos` vem por último. Sem isso a tela mostraria uma sessão de 12
        # minutos como se durasse os 2 segundos que o replay levou. Há teste.
        c.emitir(tipo, **e)
    return c
