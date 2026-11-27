"""Sandbox — amarra o condutor de turnos ao backend de texto.

Este módulo é fino de propósito. Ele **não** reimplementa `run_session`: passa o
backend de texto como parâmetro e deixa a mesma função que roda as sessões do
Bruno fazer tudo o mais — `create_session`, `session_blocks`,
`gramatica.registrar`, fluência, canal, legenda.

O que sobra aqui é só a peça que não existe do lado da voz: alguém tem de
**dirigir** a conversa, porque o aluno é um processo de fora que escreve pedidos
num arquivo. Do lado da voz quem dirige é o microfone.

### Por que o condutor é uma fábrica injetada

`tutor/voice/` não pode depender de `tutor/session/` — é a mesma regra que faz
`sinais=aovivo.sinais_de` ser injetado em `BackendConfig` em vez de importado
(`interfaces.py:91-93`). Então o backend recebe uma corrotina pronta e não sabe
o que ela faz; quem sabe é este módulo.
"""

from __future__ import annotations

import asyncio
import sqlite3

from loguru import logger

from tutor.config import Settings
from tutor.session import parada, turno
from tutor.session import runner as SR
from tutor.voice.texto_backend import LiveTextoBackend

#: Quanto o condutor espera pelo turno de ABERTURA — o que a tutora diz sozinha,
#: disparada pelo `kickoff_de`.
#:
#: **`NAO_CALIBRADO`**, e mais folgado que `turno.TIMEOUT_RESPOSTA_S` por um
#: motivo declarado: a abertura paga também a subida do websocket e o envio da
#: `system_instruction` inteira, que os turnos seguintes não pagam. Quanto isso
#: custa não foi medido — nenhuma sessão de sandbox rodou.
TIMEOUT_ABERTURA_S = 120.0

#: Teto de turnos do aluno por sessão de sandbox.
#:
#: **`NAO_CALIBRADO`.** O que se sabe: as sessões reais do Bruno têm 36 a 45
#: turnos no total (os dois falantes somados), em 700 a 850 s. 25 turnos MEUS é
#: da ordem de metade de uma sessão real do lado dela, que é o lado caro.
#:
#: Ele existe porque a cota da Live API é **a mesma** que o Bruno usa: um laço
#: meu sem teto consumiria a cota do dia dele, e quem perderia a sessão seguinte
#: seria ele. Um orçamento que só existe num aviso impresso não é orçamento.
MAX_TURNOS = 25


async def run_sandbox_session(
    con: sqlite3.Connection, settings: Settings,
    *, topico_gramatica: str | None = None,
    metade_gramatica: str = "reativo",
    avisos_gramatica: list[str] | None = None,
    cenario_missao=None, avisos_missao: list[str] | None = None,
    max_turnos: int = MAX_TURNOS,
):
    """A MESMA `run_session`, com o backend de texto no lugar do de voz."""
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY ausente no .env")
    if not settings.gemini_model_live:
        raise RuntimeError(
            "GEMINI_MODEL_LIVE vazio. O sandbox usa o MESMO modelo das sessões "
            "do Bruno de propósito — escolher outro tornaria os achados "
            "inaplicáveis a elas.")

    def _condutor_de(backend: LiveTextoBackend):
        return _conduzir(backend, max_turnos=max_turnos)

    backend = LiveTextoBackend(
        api_key=settings.gemini_api_key.get_secret_value(),
        condutor_de=_condutor_de,
    )

    return await SR.run_session(
        con, settings,
        topico_gramatica=topico_gramatica,
        metade_gramatica=metade_gramatica,
        avisos_gramatica=avisos_gramatica,
        cenario_missao=cenario_missao,
        avisos_missao=avisos_missao,
        # A legenda é sempre ligada no sandbox, e é honesto: o aluno é um leitor
        # de texto por definição, não há como "cegá-lo". Sem isto o alemão não
        # sairia no canal (F6.18 exige span aberto) e eu não teria o que ler.
        legenda=lambda quem, texto: None,
        backend=backend,
    )


async def _conduzir(backend: LiveTextoBackend, *, max_turnos: int) -> None:
    """Publica a abertura e depois fica atendendo pedidos até ser cancelada."""
    # O `session_dir` só existe depois que `converse` começa — ele vem do
    # `session_id`, que vem do banco. Esperar por ele é mais honesto que
    # recebê-lo por fora e torcer para bater.
    while backend.session_dir is None:
        await asyncio.sleep(0.05)

    # `sessions/000NN/` pode ser reusado depois de `seed --force` (o `max(id)`
    # do banco copiado voltou a 22). Um `turno.control` obsoleto lá dentro diz
    # `encerrar` e mata esta sessão no turno 0 — custou o kickoff de duas
    # sondas em 2026-09-08. Apaga antes de o Condutor começar a ler.
    turno.descartar_obsoletos(backend.session_dir)

    async def _falar(texto: str) -> turno.Resposta:
        t = await backend.dizer(texto, timeout_s=turno.TIMEOUT_RESPOSTA_S)
        if t is None:
            return turno.Resposta(
                seq=-1, texto="", estado="timeout",
                detalhe=f"a tutora não respondeu em "
                        f"{turno.TIMEOUT_RESPOSTA_S:.0f} s")
        return turno.Resposta(seq=-1, texto=t.text_live, turno_idx=t.idx)

    cond = turno.Condutor(
        backend.session_dir, max_turnos=max_turnos,
        falar=_falar,
        # O fim vai pelo caminho COOPERATIVO, o mesmo do botão da GUI e das
        # sessões 11, 12 e 15 — não por sinal. `parada` é estado de processo.
        encerrar=parada.pedir_fim,
    )

    abertura = await backend.esperar_abertura(TIMEOUT_ABERTURA_S)
    if abertura is None:
        # Sem abertura a conversa não existe, e dizer isso é melhor que deixar
        # o `sandbox start` esperando um turno que nunca vem.
        cond.publicar_abertura(
            "", turno_idx=None)
        logger.error("a tutora não abriu a conversa em {} s", TIMEOUT_ABERTURA_S)
    else:
        cond.publicar_abertura(abertura.text_live, turno_idx=abertura.idx)

    await turno.acompanhar(cond)
