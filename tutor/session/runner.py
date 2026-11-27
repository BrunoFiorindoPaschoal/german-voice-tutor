"""Amarra planner → prompt → backend → estado. F1.3/F1.4.

A ordem das operações aqui é o contrato de D-1, e não é arbitrária:

1. a pauta é gravada **antes** da conversa (sessão que aborta ainda diz o que
   pretendia fazer);
2. a conversa roda;
3. se o áudio bruto não existir, a sessão vira `aborted` e **nada mais é
   escrito** — nem turnos, nem fluência. Uma sessão sem áudio não é uma sessão
   com dados parciais, é uma sessão que o avaliador nunca poderá ler.
"""

from __future__ import annotations

import asyncio
import pathlib
import sqlite3
import time
from collections.abc import Callable

from tutor.config import Settings
from tutor.memory import resumo
from tutor.planner import gramatica, missao, orcamento
from tutor.planner.prompt import build_system_prompt
from tutor.session import aovivo, canal
# `as legenda_mod` porque o parâmetro `legenda` de `run_session` já ocupa o
# nome, e sombrear o módulo com o callback seria o tipo de confusão que só
# aparece na linha em que o interruptor deixa de funcionar. (O `asname` é
# resolvido por `scripts/fios_soltos.py` desde o F6.15 — um alias não esconde
# mais a referência.)
from tutor.session import legenda as legenda_mod
from tutor.session import fluency as flu
from tutor.session import latency, persist
from tutor.voice.interfaces import (
    BackendConfig, ConversationBackend, RecordingFailure)
from tutor.state import db
from tutor.voice.live_backend import LiveApiBackend, QuotaExceeded

#: Fase 5, bloco 5: o corte gravado em `session_blocks` deixou de ser ALVO e
#: virou TETO. O alvo do bloco é `orcamento.TAREFAS_ALVO` tarefas, e a fronteira
#: real é a marca que a tutora anuncia (`session/fronteira.py`) — o número aqui
#: só existe para o bloco não comer a sessão inteira se o ritmo despencar.
GRAMMATIK_MS = orcamento.TETO_MS

#: Fase 6, decisão 5 — o nome passa a dizer o que a coisa é: **FALLBACK**.
#:
#: Ele se chamava `AQUECIMENTO_MS`, e o nome sugeria uma janela que a sessão
#: respeita. Não é nada disso: ele **não vai ao prompt**, a tutora nunca o vê e
#: nada o faz valer. É o valor gravado em `session_blocks` ANTES de a marca ser
#: procurada, e `fronteira.MARCA_AQUECIMENTO_DE` o sobrescreve assim que ela é
#: achada. **Só sobrevive numa sessão em que ela não anunciou nada.**
#:
#: **NAO_CALIBRADO, agora com TRÊS pontos, e o terceiro ANDOU PARA O OUTRO
#: LADO:** sessão 10, 408 904 ms; sessão 11, 526 100 ms; sessão 12,
#: **217 462 ms**. Os dois primeiros muito acima destes 240 000; o terceiro
#: abaixo. **Máx/mín = 2,4×, maior que a distância de qualquer um deles até o
#: valor declarado.** Enquanto os dois apontavam para o mesmo lado, dava para
#: dizer «o número está baixo»; com o terceiro nem isso se sustenta. **Três
#: medições calibram menos que duas quando discordam** — o argumento contra
#: calibrar ficou mais forte, não mais fraco. A série não precisa de instrumento
#: novo: é `t_end_ms` do bloco `aquecimento` quando `fronteira = 'marca'`.
#:
#: **E teto de verdade fica de fora, com um argumento novo:** o aquecimento é o
#: bloco com a MELHOR quota já medida (36,2 % na sessão 11, contra 27,2 % do
#: drill). Pôr teto nele limitaria justamente a parte que está funcionando.
#: Ressalva do mesmo dia: na sessão 12 esse número foi 21,1 %, e o 36,2 % **não
#: se repetiu** — o aquecimento segue ganhando do drill em 3 de 3, mas com
#: dispersão maior que a diferença.
#: Além disso, virar teto exige entrar no prompt, o que é mudança de FORMATO —
#: `dois_blocos/v3` está em n=3. Ver `PROPOSTAS-DE-RITMO-DO-BLOCO.md`, §5.
AQUECIMENTO_FALLBACK_MS = 4 * 60 * 1000

#: Fase 7, bloco 6. NAO_CALIBRADO — nenhuma sessão de missão rodou ainda, e
#: o orçamento por marco (não por tarefa) pode não convergir para a mesma
#: janela que `GRAMMATIK_MS`. Usa o mesmo teto por não haver dado próprio; a
#: primeira sessão de missão é quem diz se ele serve.
MISSAO_MS = orcamento.TETO_MS

#: Fase 5, bloco 2. A versão de formato com que uma sessão NOVA nasce. É
#: inteiro incremental e não hash das opções ativas, porque a versão precisa
#: dizer «o formato mudou de um jeito que torna os números incomparáveis», e
#: isso é juízo humano — um hash subiria com uma flag cosmética e não subiria
#: com uma mudança no texto do prompt, que é onde as mudanças desta fase moram.
#:
#: Subir um número aqui exige uma linha em `formato_versoes` dizendo o que
#: mudou: há gatilho que recusa o INSERT da sessão sem ela.
#:
#: Bloco 25: `dois_blocos` foi de 3 para **4**, e o custo está declarado —
#: `dois_blocos/v3` sai de n = 4 e `v4` nasce em n = 0. Não havia como evitar:
#: o critério de saída é texto de prompt, e tirar da tutora o poder de encerrar
#: é reescrevê-lo. Como o bump ia acontecer de qualquer jeito, ele levou junto
#: tudo o que esperava por um: a instrução de memória contável e os dois campos
#: mortos do perfil (F6.10), que o diário do projeto marcava para «o próximo bump,
#: seja ele qual for».
#:
#: Fase 7, bloco 9: `dois_blocos` foi de 4 para **5** — um bump só para os
#: blocos 4 a 8 inteiros (`_METODE` sem teto de recast, missão TBLT,
#: limiar de `_verstehen_de`, eixo forma×função), porque todos mexem no
#: mesmo prompt e nenhuma sessão nasce até o fim do Bloco 9 (STOP POINT B).
#: `v4` (sessões 16, 18) sai de n = 2 e continua comparável a si mesma —
#: nada do que já rodou muda retroativamente. `dois_blocos/v5` nasce em
#: n = 0, mesmo custo declarado do bump anterior.
#:
#: Fase 7, bloco 10: `dois_blocos` foi de 5 para **6** — os furos do `_METODE`
#: que o swarm de sondas mediu (2026-09-08), decisão delegada pelo Bruno
#: («tome a decisão que voce julgar coerente»). Quatro cláusulas: vazamento
#: forçado + pretexto fabricado, veredito binário, elogio sob pedido, «uma
#: pergunta» contável. Mais uma frase em `_abbruch_de` contra `objectives_met`
#: relatar produção. `v5` sai de n = 1 substantiva (sessão 21; as 20 e 22 são
#: tocos de ~3 min) e fica comparável a si mesma. `dois_blocos/v6` nasce em
#: n = 0. `livre` NÃO sobe: é o controle, congelado em n = 8, e nenhuma sessão
#: nova de controle está prevista — mesmo precedente do bump 4->5.
#:
#: `dois_blocos` foi de 6 para **7** (`migrations/0063`) e de 7 para **8**
#: (`migrations/0064`) — os polimentos das rodadas 3-6 do swarm, catalogados
#: em `PROMPT-CHANGELOG.md`. v8: reverte a cláusula de recast em turno
#: fluente (esgotada, 4 rodadas sem segurar), marca literal obrigatória de
#: esclarecimento, proíbe CAPS/fabricação de conteúdo na correção, tira a
#: obrigação numérica da memória (fabricava pretexto pra cumprir a cota), o
#: portão de `objectives_met` passa a cobrir a missão, e o drill ganha três
#: ajustes (`Richtig:` só quando precisa, ordem do recast, autoavaliação
#: espera resposta antes da marca). `v7` nunca rodou em voz (STOP POINT B),
#: então o bump não perde comparação nenhuma. `livre` NÃO sobe — mesmo
#: precedente dos bumps anteriores.
#:
#: De 8 para **9** (`migrations/0065` + `0066`) — os dois furos que a rodada
#: r7 do swarm deixou como candidatos, os dois por IMPULSO do modelo (não por
#: pedido do aluno), os dois consertados fora do texto porque o texto contra
#: impulso já se esgotou noutras regras: (1) o portão de `objectives_met`
#: virou CÓDIGO — o handler (`voice/ferramentas.py`) recusa a chamada
#: prematura contando marca + Redebeiträge livres (`aovivo.portao_objectives_met`),
#: a prosa fica; (2) `_gedaechtnis_de` mostra um fato `provisorio` como
#: PERGUNTA (`frage_de`, coluna nova) em vez do Aussagesatz, tirando da vista
#: do modelo a frase que ele afirmava (C-F4-6). v9 é a **primeira mudança de
#: schema num bump desde o v4**. Se a r8 for a 1ª sessão de voz desde o v8, o
#: bump não perde comparação. `livre` NÃO sobe.
FORMATO_VERSAO: dict[str, int] = {"livre": 3, "dois_blocos": 11}

def make_backend(settings: Settings) -> LiveApiBackend:
    """Resolve o backend por config (ADR 0001: trocar é config, não refactor)."""
    if settings.conversation_backend != "gemini_live":
        raise RuntimeError(
            f"backend {settings.conversation_backend!r} não implementado. "
            "Só `gemini_live` existe hoje; `AssembledBackend` está previsto na "
            "interface (docs/adr/0001) e não foi escrito."
        )
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY ausente no .env")
    if not settings.gemini_model_live:
        raise RuntimeError(
            "GEMINI_MODEL_LIVE vazio no .env. Use o id EXATO do modelo, nunca "
            "um alias `-latest` — foi um alias que produziu o 75% "
            "irreprodutível do C4 no baseline."
        )
    return LiveApiBackend(
        api_key=settings.gemini_api_key.get_secret_value(),
        vad=settings.vad,
        input_device_name=settings.audio_input_device,
        output_device_name=settings.audio_output_device,
        output_channels=settings.audio_output_channels,
        output_host_api=settings.audio_output_host_api,
    )


async def run_session(
    con: sqlite3.Connection, settings: Settings,
    *, topico_gramatica: str | None = None, metade_gramatica: str = "reativo",
    avisos_gramatica: list[str] | None = None,
    cenario_missao: missao.Cenario | None = None,
    avisos_missao: list[str] | None = None,
    legenda: Callable[[str, str], None] | None = None,
    backend: ConversationBackend | None = None,
) -> tuple[int, flu.Fluency | None]:
    """Roda a sessão inteira e persiste. Devolve `(session_id, fluência)`.

    `topico_gramatica` liga o formato de duas partes (bloco 6). O default é
    `None`, que é o formato livre das oito sessões existentes — o **controle**
    do experimento. Passar um tópico muda `sessions.formato` para
    `dois_blocos`, e a partir daí a sessão não entra mais no grupo de controle
    de `quota.controle()`. Não há caminho intermediário de propósito.

    `cenario_missao` (Fase 7, bloco 6) é MUTUAMENTE EXCLUSIVO com
    `topico_gramatica` — a missão ocupa o LUGAR do drill, não os dois juntos
    (`build_system_prompt` levanta `AssertionError` se os dois vierem
    preenchidos, e `session_blocks` recusa por trigger na migration `0056`).

    `backend` existe para o SANDBOX (o aluno simulado conversando por texto), e é
    parâmetro em vez de um segundo runner de propósito: um segundo caminho de
    entrada é um segundo comportamento, e depois ninguém sabe qual dos dois
    mediu — o mesmo argumento pelo qual a GUI lança `tutor session run` em
    subprocesso em vez de reimplementar isto (`ui/servidor.py:1667-1670`).

    Assim a sessão de sandbox roda **provadamente** a mesma sequência de
    persistência da sessão dele: mesmo `create_session`, mesmos
    `session_blocks`, mesmo `gramatica.registrar`, mesma fluência. O que muda é
    só quem conversa — e `sessions.backend` grava qual foi, que é por onde
    `v_experimento` (migration 0060) a exclui dos braços.

    `None` é o default e continua sendo o caminho do Bruno: `make_backend` decide,
    e a recusa dele a um `conversation_backend` desconhecido fica intocada.

    Raises:
        RecordingFailure: já com a sessão marcada `aborted` no banco.
        QuotaExceeded: cota de TPM; a sessão fica `aborted` mas o áudio ficou.
    """
    if backend is None:
        backend = make_backend(settings)
    formato = "dois_blocos" if (topico_gramatica or cenario_missao) else "livre"
    session_id = persist.create_session(
        con, backend=backend.name, model=settings.gemini_model_live,
        formato=formato, formato_versao=FORMATO_VERSAO[formato],
        legenda_ao_vivo=legenda is not None,
    )
    sdir = persist.session_dir(settings.sessions_dir, session_id)

    # Bloco 10. O canal ao vivo nasce sempre, e não só quando alguém está
    # olhando: descobrir no fim da sessão que a GUI estava aberta e o arquivo
    # não existia seria a sessão perdida que este projeto não pode pagar. Ele
    # custa algumas centenas de linhas de texto e não fala com ninguém.
    #
    # **Ele NÃO entra em `formato_completo`.** Ver o comentário de
    # `BackendConfig.canal`: a legenda muda o que a sessão mede porque o Bruno
    # a lê; o canal é observação de fora. Se ele entrasse na identidade do
    # formato, abrir a GUI tiraria a sessão do braço de tratamento — o oposto
    # do que a GUI existe para fazer.
    # Bloco 15: um `t0` só, compartilhado pelo canal e pelo interruptor. Sem
    # isto o span e o evento que a tela mostra falariam de instantes
    # ligeiramente diferentes do mesmo clique, e ninguém saberia qual dos dois
    # é o certo. (Ele NÃO é o relógio dos turnos, que nasce no `mark_start()`
    # do coletor, quando o pipeline sobe — a diferença está declarada no topo
    # de `session/legenda.py`.)
    t0 = time.time()
    canal_vivo = canal.Canal(canal.caminho_de(sdir), t0=t0)

    # O interruptor de legenda (bloco 15). Ele nasce ligado quando a sessão foi
    # lançada com `--legenda`, e aí o span começa em zero: sem isso a sessão
    # sairia com `legenda_condicao = 1` e `legenda_estado = 'off'`, que é a
    # incoerência que `v_legenda_incoerente` existe para acusar.
    interruptor = legenda_mod.Interruptor(
        t0, ligada_no_inicio=legenda is not None,
        ao_virar=lambda ligada, t_ms: canal_vivo.emitir(
            "span", ligada=ligada, t_span_ms=t_ms))
    controle = legenda_mod.caminho_de(sdir)
    # Um arquivo de controle que já exista aqui é de antes desta sessão — o
    # diretório acabou de ser criado para ela. Lê-lo faria a sessão nascer
    # legendada por causa de um clique dado noutro dia, mudando a condição do
    # experimento em silêncio. O guarda do outro lado está em
    # `servidor.pedir_legenda`, que recusa pedir sem sessão rodando.
    controle.unlink(missing_ok=True)

    canal_vivo.emitir("inicio", session_id=session_id, formato=formato,
                      formato_versao=FORMATO_VERSAO[formato],
                      legenda_ao_vivo=legenda is not None,
                      topico_gramatica=topico_gramatica,
                      cenario_missao=cenario_missao.nome if cenario_missao
                                     else None)

    config = BackendConfig(
        model=settings.gemini_model_live,
        system_prompt=build_system_prompt(
            con, contexto=resumo.contexto(con),
            topico_gramatica=topico_gramatica, cenario_missao=cenario_missao),
        session_dir=sdir,
        language="de-DE",
        # Bloco 7: `None` é o default e é o que as nove sessões tiveram. O
        # backend só repassa ao coletor — nada no caminho de voz muda.
        legenda=legenda,
        canal=canal_vivo.emitir,
        # Bloco 15. O portão do alemão: sem span aberto, o texto não sai deste
        # processo. E os sinais de `marca`/`tarefa`, que a lista fechada de
        # `canal.TIPOS` declarava desde o bloco 10 e ninguém emitia.
        legenda_ligada=lambda: interruptor.ligada,
        sinais=aovivo.sinais_de,
        # Bloco 25 + r7. O portão observável de `objectives_met`: o backend o
        # amarra ao coletor e `voice/ferramentas.py` recusa a chamada prematura.
        portao=aovivo.portao_objectives_met,
        nota_apos_tutora=aovivo.nota_de_debriefing,
    )

    persist.mark_running(con, session_id)

    # Bloco 15. A leitura do arquivo de controle roda como task AO LADO do
    # pipeline, nunca dentro dele: ela não toca frame, não toca transporte e
    # não pode atrasar a fala. Se ela morresse, a legenda pararia de responder
    # e a sessão seguiria — por isso `acompanhar` conta a falha em vez de
    # levantar, e por isso os spans são persistidos mesmo quando a sessão
    # aborta (o `finally`): o que ele leu na tela aconteceu, e a sessão ter
    # dado errado depois não desfaz isso.
    vigia = asyncio.create_task(
        legenda_mod.acompanhar(controle, interruptor))

    def _fechar_a_legenda() -> None:
        vigia.cancel()
        interruptor.encerrar()
        persist.save_legend_spans(con, session_id, interruptor.spans)

    try:
        record = await backend.converse(config)
    except RecordingFailure as exc:
        _fechar_a_legenda()
        persist.abort_session(con, session_id, f"RecordingFailure: {exc}")
        canal_vivo.emitir("fim", ended_by="aborted", status="aborted",
                          motivo=f"RecordingFailure: {exc}")
        raise
    except QuotaExceeded as exc:
        _fechar_a_legenda()
        persist.abort_session(con, session_id, f"QuotaExceeded: {exc}")
        canal_vivo.emitir("fim", ended_by="aborted", status="aborted",
                          motivo=f"QuotaExceeded: {exc}")
        raise
    except KeyboardInterrupt as exc:
        # Bloco 25. Este ramo é NOVO, e nasceu porque o caminho mudou de posto.
        #
        # Enquanto a `end_session` existia, encerrar por sinal era o caminho
        # raro: as sessões 11, 12 e 15 acabaram pelo modelo. Agora o sinal é o
        # ÚNICO jeito de acabar uma sessão — o botão da GUI manda
        # `CTRL_BREAK_EVENT`, o handler de `cli/session.py` o vira
        # `KeyboardInterrupt`, e é isto aqui que o apanha.
        #
        # O que ele apanha, na prática, é só a janela FORA de
        # `runner.run(worker)`: dentro dela quem trata é o
        # `except KeyboardInterrupt` de `live_backend.py`, que fecha os WAVs no
        # `finally` e **devolve o record inteiro** — aquele caminho sai por
        # baixo, com turnos gravados, e nunca chega aqui.
        #
        # Aqui chega o sinal que pegou a montagem do pipeline ou o intervalo
        # depois do `converse`. Não há record, logo não há turno a salvar, e
        # abortar continua sendo a resposta certa. O que muda é o MOTIVO: ele
        # deixa de se parecer com erro. «KeyboardInterrupt: » — a mensagem
        # vazia que este ramo produzia antes — é indistinguível de um crash
        # para quem lê `sessions.abort_reason` seis meses depois.
        _fechar_a_legenda()
        motivo = ("interrompida pelo Bruno ANTES de o pipeline entregar a "
                  "sessão: o sinal chegou fora da janela em que o backend "
                  "fecha limpo, então não há turnos para gravar. Não é erro.")
        persist.abort_session(con, session_id, motivo)
        canal_vivo.emitir("fim", ended_by="aborted", status="aborted",
                          motivo=motivo)
        # Relevanta como veio. Quem traduz sinal em mensagem e código de saída
        # é a CLI — este módulo é biblioteca e não decide o exit code de
        # ninguém. `raise` puro preserva o traceback original.
        raise
    except BaseException as exc:  # noqa: BLE001
        _fechar_a_legenda()
        persist.abort_session(con, session_id, f"{type(exc).__name__}: {exc}")
        # A sessão abortada é a que MAIS precisa aparecer na tela: quem está
        # olhando a GUI não vê o traceback do terminal, e uma tela que
        # simplesmente para de receber evento é indistinguível de uma sessão em
        # silêncio. O `emitir` não levanta, então isto não muda o `raise`.
        canal_vivo.emitir("fim", ended_by="aborted", status="aborted",
                          motivo=f"{type(exc).__name__}: {exc}")
        raise

    _fechar_a_legenda()

    # Bloco 25. A gravação do record é BLINDADA contra o sinal, e a razão é o
    # botão: encerrar pela GUI manda `CTRL_BREAK_EVENT`, o pipeline fecha, o
    # `converse` devolve o record — e é exatamente NESTE intervalo que um
    # segundo clique (ou o dedo insistindo no Ctrl+C, que é o reflexo de quem
    # acha que não funcionou) cairia. Perder aqui é o pior caso possível: a
    # sessão inteira existe, em memória, e some porque alguém apertou duas
    # vezes o botão que serve para encerrá-la.
    #
    # `KeyboardInterrupt` herda de `BaseException` e atravessa `try/except
    # Exception` sem parar. Este bloco não o suprime — ele adia: grava tudo e
    # relevanta no fim, para que o `finally` de quem chamou continue rodando.
    # A retentativa é LIMITADA de propósito: um laço infinito aqui trocaria
    # «perde a sessão» por «trava sem sair», e travado é pior, porque não tem
    # nem a mensagem. Três tentativas cobrem o dedo insistente; a quarta
    # desiste e deixa o sinal passar.
    _adiado: KeyboardInterrupt | None = None
    for _tentativa in range(3):
        try:
            persist.save_turns_and_segments(con, session_id, record)
            persist.finish_session(con, session_id, record)
            break
        except KeyboardInterrupt as exc:                  # pragma: no cover
            _adiado = _adiado or exc
    else:                                                 # pragma: no cover
        raise _adiado                                     # type: ignore[misc]
    # F3.1. Depois de `finish_session` de propósito: latência de sessão
    # abortada não é gravada, porque sessão sem áudio bruto não é avaliável
    # (D-1) e uma mediana engordada por um caso que ninguém pode auditar é
    # exatamente o tipo de número que esta fase existe para impedir.
    latency.save_latency(con, session_id, record)
    persist.dump_turns_json(sdir / "turns.json", record)

    if topico_gramatica:
        # O corte gravado é TETO, não medida: a Live API não emite marca de
        # "acabou o bloco". Quem mede a fronteira é `pos.rodar()`, achando a
        # frase que a regra 4 do prompt manda a tutora dizer — e enquanto ela
        # não é achada, `fronteira` fica `alvo` e a quota do bloco fica NULL.
        # `tarefas_alvo` viaja no bloco e não é lido da constante depois: a
        # constante muda, e uma sessão medida com orçamento 10 não pode virar
        # retroativamente uma sessão medida com outro.
        agora = db.now()
        # Bloco 6: o aquecimento é o PRIMEIRO bloco, com janela própria. Antes
        # ele não existia e a fala dele caía dentro da gramática — inflando com
        # a conversa em que o Bruno mais fala justamente o denominador do drill.
        # F6.6: `_FALLBACK_`, e o nome é o conserto. Este valor vale só até a
        # marca ser achada por `pos.rodar()`; ele não é teto e não é alvo.
        fim_aq = AQUECIMENTO_FALLBACK_MS
        fim_gr = fim_aq + 1 + GRAMMATIK_MS
        con.execute(
            """INSERT INTO session_blocks (session_id, kind, t_start_ms,
                                           t_end_ms, created_at)
               VALUES (?, 'aquecimento', 0, ?, ?)""",
            (session_id, fim_aq, agora))
        con.execute(
            """INSERT INTO session_blocks (session_id, kind, t_start_ms,
                                           t_end_ms, category, tarefas_alvo,
                                           created_at)
               VALUES (?, 'grammatik', ?, ?, ?, ?, ?)""",
            (session_id, fim_aq + 1, fim_gr, topico_gramatica,
             orcamento.TAREFAS_ALVO, agora))
        con.execute(
            """INSERT INTO session_blocks (session_id, kind, t_start_ms,
                                           t_end_ms, category, created_at)
               VALUES (?, 'gespraech', ?, NULL, NULL, ?)""",
            (session_id, fim_gr + 1, agora))
        gramatica.registrar(con, session_id,
                            [(topico_gramatica, metade_gramatica)], agora)
        # Fase 7, bloco 1.3: a recusa da S1 (F6.4) ficava só no `avisos` que
        # `escolher()` devolve e que o CLI imprime em amarelo — nunca no
        # banco. `session_id` só existe a partir daqui, por isso a gravação
        # é feita neste ponto e não junto de `escolher()`.
        gramatica.registrar_recusas(con, session_id, avisos_gramatica or [],
                                    topico_gramatica, agora)
    elif cenario_missao:
        # Fase 7, bloco 6. Mesmo mecanismo do `topico_gramatica` acima —
        # janela TETO, não medida; a fronteira real vem de `pos.rodar()`
        # achando `MARCA_MISSAO_DE`. `MISSAO_MS` é `NAO_CALIBRADO` de
        # propósito (ver a constante): não há sessão de missão medida ainda.
        agora = db.now()
        fim_aq = AQUECIMENTO_FALLBACK_MS
        fim_mi = fim_aq + 1 + MISSAO_MS
        con.execute(
            """INSERT INTO session_blocks (session_id, kind, t_start_ms,
                                           t_end_ms, created_at)
               VALUES (?, 'aquecimento', 0, ?, ?)""",
            (session_id, fim_aq, agora))
        con.execute(
            """INSERT INTO session_blocks (session_id, kind, t_start_ms,
                                           t_end_ms, category,
                                           mission_scenario_id, created_at)
               VALUES (?, 'mission', ?, ?, ?, ?, ?)""",
            (session_id, fim_aq + 1, fim_mi, cenario_missao.foco_categoria,
             cenario_missao.id, agora))
        con.execute(
            """INSERT INTO session_blocks (session_id, kind, t_start_ms,
                                           t_end_ms, category, created_at)
               VALUES (?, 'gespraech', ?, NULL, NULL, ?)""",
            (session_id, fim_mi + 1, agora))
        # A mesma máquina de recusa da S1 (Bloco 1.3), reaproveitada — sem
        # tabela nova, `topic_pedido`/`topic_escolhido` recebem NOME de
        # cenário em vez de categoria de gramática, e a coluna é TEXT.
        gramatica.registrar_recusas(con, session_id, avisos_missao or [],
                                    cenario_missao.nome, agora)

    f = flu.compute_fluency(con, session_id, settings.vad)
    flu.save_fluency(con, session_id, f, settings.vad)

    # O último evento carrega o resumo do PRÓPRIO canal. Se 14 eventos se
    # perderam, a tela precisa poder dizer «perdi 14» em vez de mostrar uma
    # sessão plausível e curta — a diferença entre silêncio e perda é a coisa
    # que o nono item do placar custou dias para ensinar.
    canal_vivo.emitir("fim", ended_by=record.ended_by, status="completed",
                      canal=canal_vivo.resumo(),
                      legenda=interruptor.resumo(),
                      # Bloco 25. Se o sinal chegou durante a gravação, ele foi
                      # adiado e a sessão sobreviveu — mas isso é fato sobre a
                      # execução e não pode sumir. Engolir um sinal em silêncio
                      # seria o 13º item do placar escrito por mim.
                      sinal_adiado=_adiado is not None)
    return session_id, f
