"""Comandos de sessão. Padrão da Fase 0: ajuda em português, erros concretos."""

from __future__ import annotations

import asyncio
import contextlib
import json

import typer
from rich.console import Console
from rich.table import Table

from tutor.config import caminho_do_banco, get_settings
from tutor.session import parada
from tutor.planner.prompt import build_system_prompt
from tutor.session import fluency as flu
from tutor.state import db
from tutor.ui import read

# `tutor.session.runner` puxa o Pipecat, que carrega ~3 s de dependências e
# imprime o próprio banner. Importar aqui no topo faria `tutor cohort status`
# pagar por isso. O import mora dentro dos comandos que de fato conversam.

app = typer.Typer(no_args_is_help=True, help="Sessões de conversa (Fase 1).")
console = Console()


def _con():
    settings = get_settings()
    con = db.connect(settings.db_path)
    db.migrate(con, settings.migrations_dir)
    return settings, con


@app.command("prompt")
def session_prompt() -> None:
    """Mostra o prompt de sistema que uma sessão livre usaria agora. NÃO grava nada."""
    from tutor.memory import resumo
    _settings, con = _con()
    console.print(build_system_prompt(con, contexto=resumo.contexto(con)))


def _resumir_fim(con, settings, session_id: int | None) -> None:
    """Memória: resume a sessão que acabou de terminar (1 chamada Gemini).

    Falha aqui nunca derruba nada — a sessão já está gravada, e
    `tutor memory resumir -s N` refaz à mão.
    """
    if session_id is None:
        return
    from tutor.memory import resumo
    from tutor.session.persist import session_dir
    try:
        r = resumo.resumir_com_settings(
            con, session_id, settings,
            sdir=session_dir(settings.sessions_dir, session_id))
    except Exception as exc:  # noqa: BLE001
        console.print(f"[bold yellow]memória NÃO atualizada[/] ({type(exc).__name__}: "
                      f"{exc}). Refaça com: tutor memory resumir -s {session_id}")
        return
    if r is None:
        console.print("[dim]memória: sessão curta demais, sem resumo.[/]")
    else:
        console.print(f"[green]memória atualizada[/]: {r.linha}")


@app.command("run")
def session_run(
    dois_blocos: bool = typer.Option(
        False, "--dois-blocos",
        help="EXPERIMENTO do bloco 6: ~10 min de gramática antes da conversa. "
             "O default é o formato livre, que é o CONTROLE."),
    missao: bool = typer.Option(
        False, "--missao",
        help="Fase 7, bloco 6: cenário de missão (TBLT) no lugar do drill de "
             "gramática. Mutuamente exclusivo com --dois-blocos."),
    legenda: bool = typer.Option(
        True, "--legenda/--sem-legenda",
        help="mostra o que foi dito NA TELA durante a conversa. Default "
             "LIGADA (Fase 7, bloco 9+) — `--sem-legenda` desliga se o Bruno "
             "quiser produção sem leitura assistida. Muda o que a sessão mede "
             "e entra na versão de formato (C-F5-2). "
             "`tutor session transcript <id>` faz o mesmo DEPOIS, de graça."),
) -> None:
    """Roda uma sessão de conversa. Ctrl+C encerra limpo.

    O áudio bruto é gravado sempre (D-1). Se a gravação falhar, a sessão é
    marcada `aborted` e NÃO é avaliada — não existe degradação silenciosa.

    """
    from tutor.session import runner
    from tutor.voice.interfaces import RecordingFailure
    from tutor.voice.live_backend import QuotaExceeded

    settings, con = _con()

    if dois_blocos and missao:
        console.print("[bold red]--dois-blocos e --missao são mutuamente "
                      "exclusivos — a missão ocupa o LUGAR do drill.[/]")
        raise typer.Exit(1)

    topico = metade = None
    avisos_gramatica: list[str] = []
    cenario_escolhido = None
    avisos_missao: list[str] = []
    if dois_blocos:
        from tutor.planner import gramatica as G
        # Sem agenda (2026-10-16) não há classe gramatical a conferir: `None`
        # desliga a S1. `{}` recusaria toda categoria com exigência de classe.
        escolhidos, avisos = G.escolher(con, db.now(), classes_da_agenda=None)
        topico, metade = escolhidos[0]
        avisos_gramatica = avisos
        for a in avisos:
            console.print(f"[yellow]{a}[/]")
        console.print(
            f"[bold]experimento — formato de dois blocos.[/] Gramática: "
            f"[cyan]{topico}[/] ({metade}), ~10 min, depois conversa livre.")
        console.print(
            "[dim]Esta sessão NÃO entra no grupo de controle. O controle é o "
            "formato livre, e ele já tem n=3 medido: 33,5 %, 22,8 % e 28,8 % "
            "de quota de fala — as três abaixo do piso de 60 %.[/]")
    elif missao:
        from tutor.planner import missao as M
        cenario_escolhido, avisos_missao = M.escolher(con, classes_da_agenda=None)
        for a in avisos_missao:
            console.print(f"[yellow]{a}[/]")
        if cenario_escolhido is None:
            console.print("[bold red]nenhum cenário de missão disponível — "
                          "veja mission_scenarios.[/]")
            raise typer.Exit(1)
        console.print(
            f"[bold]Fase 7, bloco 6 — missão.[/] Cenário: "
            f"[cyan]{cenario_escolhido.nome}[/] "
            f"(foco: {cenario_escolhido.foco_categoria}), depois conversa "
            f"livre.")
        console.print(
            "[dim]PRIMEIRA sessão deste formato — não há n>0 medido ainda. "
            "PROPOSTA-MISSAO-TBLT.md §4 tem a previsão pré-registrada.[/]")

    console.print(f"\nmodelo: [cyan]{settings.gemini_model_live}[/]  "
                  f"mic: [cyan]{settings.audio_input_device}[/]  "
                  f"saída: [cyan]{settings.audio_output_device}[/]")
    console.print("[dim]Ctrl+C encerra a sessão e fecha o áudio.[/]\n")
    if legenda:
        console.print(
            "[yellow]LEGENDA AO VIVO LIGADA.[/] A sessão grava que teve "
            "legenda (C-F5-2).\n")

    _encerramento_por_sinal()
    try:
        session_id, f = _rodar_com_demolicao_limitada(
            runner.run_session(
                con, settings, topico_gramatica=topico,
                metade_gramatica=metade or "reativo",
                avisos_gramatica=avisos_gramatica,
                cenario_missao=cenario_escolhido,
                avisos_missao=avisos_missao,
                legenda=_legendar if legenda else None),
            con)
    except RecordingFailure as exc:
        console.print(f"\n[bold red]SESSÃO ABORTADA — falha de gravação.[/]\n{exc}")
        console.print("[dim]A sessão foi marcada 'aborted' e não será avaliada.[/]")
        raise typer.Exit(1)
    except QuotaExceeded as exc:
        console.print(f"\n[bold yellow]Cota da Live API estourada.[/]\n{exc}")
        raise typer.Exit(2)
    except KeyboardInterrupt:
        # Bloco 25. Encerrar por sinal é o caminho NORMAL desde que a
        # `end_session` perdeu o poder de encerrar — logo ele precisa de uma
        # mensagem, e não de um traceback.
        #
        # **A mensagem que estava aqui era falsa nas duas metades**, e a sessão
        # 16 provou: ela dizia «não havia turnos para gravar» e «ela foi marcada
        # aborted», e naquele dia havia 45 turnos e a sessão ficou `running`.
        # Este `except` não sabe nenhuma das duas coisas — quem sabe é o banco.
        # Afirmar daqui é a legenda errada do achado 7, escrita por mim: a
        # ausente faz perguntar, a errada faz o Bruno acreditar que perdeu (ou
        # que salvou) o que não perdeu (ou não salvou).
        console.print("\n[bold yellow]Encerrando por sinal.[/]")
        _print_estado_apos_sinal(con)
        ult = con.execute("SELECT id FROM sessions WHERE status='completed' "
                          "ORDER BY id DESC LIMIT 1").fetchone()
        _resumir_fim(con, settings, ult["id"] if ult else None)
        raise typer.Exit(130)

    console.print(f"\n[green]sessão {session_id} concluída.[/]")
    _print_motivo_do_fim(con, session_id)
    _print_fluency(f)
    _resumir_fim(con, settings, session_id)
    console.print(f"[dim]tutor session show {session_id}[/]")


#: Quanto tempo a demolição do laço pode levar antes de o processo sair à
#: força. NAO_CALIBRADO: não há medição de quanto tempo o pipecat leva para
#: cancelar suas tasks numa saída boa. O que existe medido é o outro lado — nas
#: sessões 16 e 17 ele levou **infinito** (15 min e 13 min, mortos à mão). O
#: valor é folgado de propósito: ele nunca deve encostar numa saída normal, e
#: encostar nele já é o defeito, não o remédio.
_PRAZO_DEMOLICAO_S = 20.0


def _rodar_com_demolicao_limitada(coro, con):
    """`asyncio.run`, mas com prazo para a parte que travou as sessões 16 e 17.

    ### Por que não é `asyncio.run`

    `asyncio.run` fecha o laço num `finally` que chama `_cancel_all_tasks`:
    cancela tudo o que sobrou e **espera sem prazo**. Uma task do pipecat que
    não morre prende o processo para sempre, com a sessão inteira já em disco e
    o microfone ainda preso. Foi o que py-spy achou no processo da sessão 17,
    quatro minutos depois do clique:

        run_until_complete (asyncio\\base_events.py:678)
        _cancel_all_tasks (asyncio\\runners.py:206)
        close (asyncio\\runners.py:70)

    O conserto de verdade é o `session/parada.py` — com o pedido cooperativo, a
    corrotina termina sozinha e não há o que cancelar. Isto aqui é o cinto: se
    sobrar task teimosa por qualquer outro motivo, o processo **sai** em vez de
    ficar. Nesse ponto os turnos já foram gravados (`run_session` grava antes de
    retornar), então sair é barato e ficar é caro.

    ### Por que `asyncio.wait` e não `wait_for`

    `wait_for`, ao estourar, cancela o alvo e **espera esse cancelamento** — que
    é exatamente a espera sem prazo que estamos fugindo. `asyncio.wait` devolve
    `(prontas, presas)` e não espera pelas presas.

    ### O que se perde na saída à força

    `os._exit` não roda `atexit`, não fecha o `con` e não esvazia buffer que
    não tenha sido esvaziado à mão. Por isso o estado é lido do banco e
    impresso **antes**, e o `flush` é explícito: a saída à força não pode ser
    silenciosa, senão ela é o 13º item do placar com a minha assinatura.
    """
    import os
    import sys

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        presas = _demolir(loop)
        if presas:
            console.print(
                f"\n[bold red]{len(presas)} tarefa(s) do pipeline não "
                f"morreram em {_PRAZO_DEMOLICAO_S:.0f} s[/] — este é o "
                f"travamento das sessões 16 e 17, e desta vez o processo SAI "
                f"em vez de ficar preso segurando o microfone.")
            for t in presas[:8]:
                console.print(f"  [dim]presa:[/] {t!r}")
            console.print("\n[bold]o que ficou no banco:[/]")
            try:
                _print_estado_apos_sinal(con)
            except Exception as exc:                      # noqa: BLE001
                console.print(f"[red]não deu para ler o banco:[/] {exc}")
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(3)


def _demolir(loop) -> list:
    """Cancela o que sobrou e devolve o que se recusou a morrer no prazo."""
    pendentes = [t for t in asyncio.all_tasks(loop) if not t.done()]
    presas: list = []
    if pendentes:
        for t in pendentes:
            t.cancel()
        _, presas_set = loop.run_until_complete(
            asyncio.wait(pendentes, timeout=_PRAZO_DEMOLICAO_S))
        presas = list(presas_set)
    if not presas:
        # Só vale a pena fechar direito quando não há ninguém preso; com task
        # presa, estes dois também podem pendurar, e o `os._exit` de cima é o
        # ponto.
        with contextlib.suppress(BaseException):
            loop.run_until_complete(loop.shutdown_asyncgens())
        with contextlib.suppress(BaseException):
            loop.close()
    return presas


def _encerramento_por_sinal() -> None:
    """Faz `CTRL_BREAK` encerrar como o Ctrl+C encerra. Bloco 15.

    ### Por que isto é preciso

    O botão «encerrar» da GUI tem de fazer **o que o Ctrl+C fazia** — fechar
    limpo, com os turnos gravados e o áudio fechado. Mas a sessão roda em
    subprocesso, e no Windows não há como mandar um Ctrl+C para um filho
    específico: `Popen.terminate()` é `TerminateProcess`, que mata sem deixar o
    `except KeyboardInterrupt` do runner rodar — ou seja, **perderia a sessão
    inteira**, que é o dano que esta GUI existe para não causar.

    O caminho que funciona é `CTRL_BREAK_EVENT` num grupo de processo próprio.
    Ele chega como `SIGBREAK`, cuja ação default encerra o processo **sem**
    levantar `KeyboardInterrupt`. Este handler é o que transforma um no outro.

    Fora do Windows não há `SIGBREAK` e não há nada a fazer: lá o
    `Popen.send_signal(SIGINT)` já vira `KeyboardInterrupt` sozinho.

    ### O SEGUNDO sinal é o que destrói, e por isso ele para aqui (sessão 16)

    A sessão 16 do Bruno rodou 15 min, fechou os dois WAV limpos — e **sumiu do
    banco**. O primeiro `CTRL_BREAK` entrou na janela boa; o segundo, o clique
    de quem achou que o botão não tinha funcionado, caiu dentro do tratamento do
    primeiro e escapou antes de `abort_session` e de `finish_session`. A sessão
    ficou `running`: nem gravada, nem abortada.

    Blindar cada gravação uma a uma foi o que eu tentei no bloco 25, e não
    bastou — cobri `save_turns_and_segments` e `finish_session`, e o sinal caiu
    no pedaço que sobrou. **A retentativa protege o trecho que ela envolve; ela
    não pode proteger o programa inteiro**, porque `KeyboardInterrupt` entra
    entre dois bytecodes quaisquer. O que fecha o problema de verdade é não
    haver segundo `KeyboardInterrupt`: uma vez pedido o encerramento, mais
    sinal só pode destruir trabalho, porque não existe nada que ele adiante.

    Então o gate é aqui, e vale **também para `SIGINT`** — um segundo Ctrl+C no
    terminal faz exatamente o mesmo estrago que o segundo clique.

    O sinal repetido é **contado e dito**, nunca engolido: quem apertou de novo
    apertou porque achou que nada aconteceu, e ficar mudo confirma a suspeita.
    """
    import signal

    # A contagem mora em `parada`, e não aqui. Ter um contador local com o
    # mesmo nome era duas verdades sobre um fato só — e, de quebra, o nome
    # local fazia `scripts/fios_soltos.py` acreditar que `parada.pedidos()`
    # tinha chamador. É o F5.29 outra vez, no meu próprio conserto.

    def _interromper(num, _frame):
        ja = parada.pedidos()
        if ja >= 1:
            # Não levanta. Escrever daqui é seguro (o handler roda entre
            # bytecodes, na thread principal) e é o ponto: o Bruno precisa ver
            # que o pedido dele chegou e que insistir não acelera nada.
            console.print(
                f"[yellow]já estou encerrando[/] — este é o sinal "
                f"nº {ja + 1}, e ele foi IGNORADO de propósito. Gravar a "
                f"sessão leva alguns segundos; um segundo sinal aqui é o que "
                f"faria você perdê-la.")
            return
        # Sessões 16 e 17. **Este `raise` era o defeito**, e não a defesa.
        #
        # O handler roda na thread principal, entre dois bytecodes — e durante
        # a sessão a thread principal está dentro do `select()` do laço de
        # eventos, não dentro da corrotina. A exceção subia pela máquina do
        # asyncio, saía de `run_until_complete` sem nunca entrar na corrotina, e
        # travava no `_cancel_all_tasks` de `asyncio.run`. Nenhum dos
        # `except KeyboardInterrupt` do projeto podia vê-la. A pilha medida
        # está em `tutor/session/parada.py`.
        #
        # Agora o pedido vai pelo caminho cooperativo, que é o mesmo por onde
        # as sessões 11, 12 e 15 saíram inteiras.
        if parada.pedir_fim():
            console.print(
                "\n[yellow]encerrando a sessão.[/] O pedido foi entregue ao "
                "pipeline; ele fecha o áudio e grava os turnos. "
                "[dim]Não aperte de novo — insistir aqui é o que perde a "
                "sessão.[/]")
            return
        # Não havia sessão viva a quem pedir: o sinal chegou antes de o
        # pipeline subir ou depois de ele cair. Aí a exceção sobe pela pilha de
        # verdade e o `except KeyboardInterrupt` de `session/runner.py` a
        # apanha — aquele ramo continua certo, e agora é só ele.
        raise KeyboardInterrupt

    # `SIGBREAK` só existe no Windows; `SIGINT` existe nos dois. Os dois entram
    # pelo mesmo gate para que a contagem seja uma só — o botão da GUI e o
    # Ctrl+C do terminal são o mesmo pedido, e o segundo de qualquer um deles é
    # o perigoso.
    for nome in ("SIGBREAK", "SIGINT"):
        num = getattr(signal, nome, None)
        if num is not None:
            signal.signal(num, _interromper)


def _print_estado_apos_sinal(con) -> None:
    """Diz o que ACONTECEU com a sessão, lendo o banco. Sessão 16.

    Substitui a frase que este módulo afirmava de cabeça. Aqui não se deduz
    nada: pergunta-se o status, contam-se os turnos e olha-se o disco. As três
    respostas juntas cobrem os casos que se pareciam e não são o mesmo:

    - `evaluated`/`completed` com turnos → deu certo, o sinal chegou na hora boa;
    - `aborted` sem turnos → perdeu-se o registro, e o áudio pode estar salvo;
    - `running` → **o caso da sessão 16**: nem uma coisa nem outra, e é o único
      que exige mão. Ele não deveria mais acontecer, e se acontecer aparece com
      nome próprio em vez de virar «aborted» na boca de quem não sabe.
    """
    r = con.execute(
        "SELECT id, status, ended_by FROM sessions ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if r is None:
        console.print("[dim]nenhuma sessão no banco.[/]")
        return
    sid, status, ended_by = r["id"], r["status"], r["ended_by"]
    n = con.execute("SELECT COUNT(*) FROM session_turns WHERE session_id=?",
                    (sid,)).fetchone()[0]
    console.print(f"sessão [cyan]{sid}[/]: status [bold]{status}[/]"
                  f"{f', ended_by {ended_by}' if ended_by else ''} · "
                  f"[bold]{n}[/] turno(s) gravado(s)")

    from tutor.session import persist
    d = persist.session_dir(get_settings().sessions_dir, sid)
    achados = [p for p in ("user_raw.wav", "bot_raw.wav", "live.jsonl")
               if (d / p).exists()]
    if achados:
        console.print(f"[dim]em disco: {', '.join(achados)} — {d}[/]")

    if status == "running":
        console.print(
            "[bold red]A sessão ficou 'running', que não é um fim.[/] Isso é o "
            "defeito da sessão 16 e ele deveria estar consertado — se você está "
            "lendo isto, ele voltou. O áudio e o `live.jsonl` acima são a "
            "conversa; o banco é que não a registrou.")
    elif n == 0:
        console.print("[yellow]Sem turnos no banco[/] — o sinal pegou antes de o "
                      "pipeline entregar a sessão. O áudio acima é o que sobrou.")


def _print_motivo_do_fim(con, session_id: int) -> None:
    """F5.3.1 — por que a sessão terminou, na tela do Bruno.

    Ele perguntou «isso é feature?» quando a sessão 9 acabou sozinha. A
    resposta tem de estar aqui, não num relatório: até esta fase o motivo era
    calculado, entregue no `ConversationRecord` e descartado por `persist.py`.
    """
    r = con.execute(
        "SELECT ended_by, motivo, summary_de, n_erros_pipeline, "
        "n_erros_que_viraram_warning, primeiro_erro_nao_fatal, "
        "barge_in_vistos, barge_in_efetivos, barge_in_sem_fala_aberta "
        "FROM v_sessao_fim WHERE session_id=?", (session_id,)).fetchone()
    if r is None:
        return
    console.print(f"  [bold]fim:[/] [cyan]{r['ended_by'] or 'NÃO GRAVADO'}[/] "
                  f"[dim]— {r['motivo']}[/]")
    if r["summary_de"]:
        console.print(f"  [dim]resumo da tutora: {r['summary_de']}[/]")

    aviso = r["n_erros_que_viraram_warning"] or 0
    if aviso:
        console.print(
            f"  [bold red]{aviso} erro(s) de pipeline NÃO FATAIS[/] — cada um "
            f"deixa o loop rodando, e o websocket pode ter morrido ali "
            f"(item 12 do placar de falha silenciosa).")
        if r["primeiro_erro_nao_fatal"]:
            console.print(f"  [dim]primeiro: {r['primeiro_erro_nao_fatal']}[/]")

    vistos, efetivos = r["barge_in_vistos"], r["barge_in_efetivos"]
    if vistos is None:
        return
    console.print(
        f"  [dim]barge-in: {vistos} interrupções vistas, {efetivos} cortaram "
        f"fala da tutora ({r['barge_in_sem_fala_aberta']} chegaram com ela "
        f"calada). Os dois números existem porque um só não distingue "
        f"«não houve» de «não disparou».[/]")


@app.command("list")
def session_list(limit: int = typer.Option(20, "--limit", "-n")) -> None:
    """Últimas sessões.

    **Não tem `--reveal`, e a ausência é deliberada.** Auditado no F3.7: este
    comando não imprime uma palavra de alemão — id, data, duração, status,
    contagem de alvos, backend, critério de saída e cortes. É tudo forma. Uma
    flag que não esconde nada tornaria as outras duas decorativas, e o
    `--reveal` do `plan` e do `show` só vale enquanto significar alguma coisa.
    """
    _, con = _con()
    t = Table("id", "início", "dur", "status", "formato", "backend", "cortes")
    for r in con.execute(
        """SELECT s.id, s.started_at, s.duration_s, s.status, s.backend,
                  s.formato,
                  -- F3.4: turnos cortados por barge-in. `interrompida` só
                  -- existe a partir da migration 0016; nas sessões antigas o
                  -- default 0 responde "não medido", que aqui é o mesmo que
                  -- "não aconteceu" — o barge-in não era registrado.
                  COUNT(DISTINCT tu.id) AS cortes
             FROM sessions s
             LEFT JOIN session_turns tu ON tu.session_id = s.id
                                       AND tu.interrompida = 1
            GROUP BY s.id ORDER BY s.id DESC LIMIT ?""", (limit,)):
        t.add_row(str(r["id"]), r["started_at"][:16],
                  f"{(r['duration_s'] or 0)//60}min", r["status"],
                  r["formato"], r["backend"] or "-", str(r["cortes"] or 0))
    console.print(t)


@app.command("show")
def session_show(
    session_id: int = typer.Argument(...),
    reveal: bool = typer.Option(
        False, "--reveal",
        help="mostra os lemas e o texto dos turnos. Contamina a próxima sessão."),
) -> None:
    """Turnos, alvos, produção e critério de saída de uma sessão.

    ### F3.7: por que ISTO também fica atrás de `--reveal`

    A sessão passada é a lista de estudo da próxima. Os alvos que o Bruno
    **não** produziu voltam à pauta em 7 dias (`target_cooldown_not_produced_days`)
    — são exatamente os que aparecem aqui com `produz. -`, e exatamente os que
    a métrica-mestre vai medir de novo. Ler a lista deles e o que a tutora
    disse em volta é estudar para a prova com a prova na mão.

    O que fica visível sem `--reveal` é a FORMA: quantos alvos, de que fonte,
    quantos produziram, quantos turnos, quanto cada um falou, onde houve
    barge-in. É o que se precisa para saber se a sessão correu bem. O conteúdo
    em alemão é o que sai.

    O `show` é também o único lugar onde o C-F3-7 fica visível: turno cortado
    aparece com o ponto do corte e com o texto que o Bruno **não ouviu** — e
    esse texto, quando revelado, vem marcado como não falado, nunca misturado
    ao que foi dito.
    """
    settings, con = _con()
    s = con.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    if not s:
        console.print(f"[red]sessão {session_id} não existe.[/]")
        raise typer.Exit(1)

    console.print(f"[bold]sessão {session_id}[/] — {s['started_at']} · "
                  f"{(s['duration_s'] or 0)//60} min · status [cyan]{s['status']}[/]")
    console.print(f"  backend {s['backend']} · modelo {s['backend_model']}")
    if s["abort_reason"]:
        console.print(f"  [red]abortada:[/] {s['abort_reason']}")
    if s["audio_path"]:
        console.print(f"  áudio: [dim]{s['audio_path']}[/]")

    turnos = con.execute(
        "SELECT * FROM session_turns WHERE session_id=? ORDER BY idx",
        (session_id,)).fetchall()
    if turnos:
        console.print(f"\n[bold]{len(turnos)} turnos[/] "
                      "[dim](texto da Live API — ÍNDICE, nunca insumo de "
                      "veredito: D-2)[/]")
        for r in turnos[:40]:
            cor = "cyan" if r["speaker"] == "user" else "magenta"
            corpo = (r["text_live"] if reveal
                     else f"[dim]{len((r['text_live'] or '').split())} palavras[/]")
            console.print(f"  [{cor}]{r['speaker']:>5}[/] {corpo}")
            _print_corte(r, reveal=reveal)
        if len(turnos) > 40:
            console.print(f"  [dim]… mais {len(turnos) - 40}[/]")

    _print_bargein(turnos)

    n = con.execute("SELECT COUNT(*) FROM vad_segments WHERE session_id=?",
                    (session_id,)).fetchone()[0]
    console.print(f"\n{n} segmentos de VAD local "
                  "[dim](descontados de start_secs/stop_secs)[/]")
    resumo = con.execute("SELECT detalhado_de FROM session_summaries "
                         "WHERE session_id=?", (session_id,)).fetchone()
    if resumo:
        console.print(f"\n[bold]memória (resumo)[/]\n{resumo['detalhado_de']}")


def _print_corte(r, *, reveal: bool) -> None:
    """A marca do C-F3-7 num turno interrompido. Ver `tutor/voice/bargein.py`.

    Aparece mesmo sem `--reveal`, porque «este turno foi cortado e em que
    ponto» é forma, não conteúdo. O texto não falado é que exige `--reveal`, e
    sai marcado — nunca colado ao que foi dito.
    """
    if not _tem(r, "interrompida") or not r["interrompida"]:
        return
    console.print(
        f"        [yellow]cortada por barge-in[/] em "
        f"{r['audio_reproduzido_ms']} ms de {r['audio_recebido_ms']} ms "
        f"recebidos [dim](C-F3-7)[/]")
    nao_falado = r["texto_nao_falado"] or ""
    if not nao_falado:
        return
    if reveal:
        console.print(f"        [dim]NÃO FALADO:[/] [strike]{nao_falado}[/]")
    else:
        console.print(f"        [dim]{len(nao_falado.split())} palavras "
                      f"chegaram do servidor e não foram ditas[/]")


def _print_bargein(turnos) -> None:
    """O total da sessão. Zero é resultado, não «não medido»."""
    cortados = [r for r in turnos if _tem(r, "interrompida") and r["interrompida"]]
    if not turnos:
        return
    perdidas = sum(len((r["texto_nao_falado"] or "").split()) for r in cortados)
    console.print(f"\n[bold]{len(cortados)} turnos cortados por barge-in[/] · "
                  f"{perdidas} palavras chegaram do servidor e nunca foram "
                  "faladas [dim](e por isso não vão ao avaliador — C-F3-7)[/]")


def _tem(row, coluna: str) -> bool:
    """A sessão foi gravada antes da migration 0016?

    Sessões 1–7 não têm as colunas de barge-in preenchidas, e `sqlite3.Row`
    levanta `IndexError` para coluna ausente. Perguntar é mais honesto que um
    `try` mudo: o dado não existe porque a medida não existia, não porque
    falhou.
    """
    try:
        row[coluna]
    except (IndexError, KeyError):
        return False
    return True


@app.command("transcript")
def session_transcript(
    session_id: int = typer.Argument(...),
    reveal: bool = typer.Option(
        False, "--reveal", help="mostra o alemão. Cego por default (C-F4-4)."),
    quem: str = typer.Option(
        "todos", "--quem", help="todos · user · tutor"),
    bloco: str | None = typer.Option(
        None, "--bloco", help="filtra por bloco: aquecimento, grammatik, gespraech"),
) -> None:
    """O transcript da sessão, turno a turno, com os cortes de barge-in.

    ### Por que ele vem ANTES da legenda ao vivo (bloco 7)

    O que o Bruno quer saber é «o que foi mesmo que ela disse?». Isto responde
    a pergunta **sem tocar no que a sessão mede**: ler depois é leitura; ler
    durante muda a tarefa, porque falar com o alemão na tela deixa de ser
    produção oral e vira leitura assistida — e `vivos` contaria a palavra do
    mesmo jeito. A legenda existe (`tutor session run --legenda`), nasce
    desligada, e quando ligada entra na versão de formato (C-F5-2).

    `text_live` é ÍNDICE, nunca insumo de veredito (D-2). Um turno truncado
    aparece com o `[…]` e com o que ela ia dizer e não disse ao lado: sem isso,
    corte de barge-in é indistinguível de bug de transcrição.
    """
    _, con = _con()
    linhas = read.transcript(con, session_id, reveal=reveal)
    if not linhas:
        console.print(f"[yellow]sessão {session_id} sem turnos gravados.[/]")
        raise typer.Exit(1)
    if quem in ("user", "tutor"):
        linhas = [l for l in linhas if l["speaker"] == quem]
    if bloco:
        linhas = [l for l in linhas if l["bloco"] == bloco]

    t = Table(title=f"transcript da sessão {session_id}")
    t.add_column("#", justify="right")
    t.add_column("t")
    t.add_column("quem")
    t.add_column("bloco")
    t.add_column("texto" if reveal else "palavras")
    for l in linhas:
        cor = "cyan" if l["speaker"] == "user" else "magenta"
        texto = l["text_live"] if reveal else f"[dim]{l['n_palavras']}[/]"
        # Migration 0051. Turno reconstruído do canal ANTES do span da legenda
        # não tem texto — o alemão só sai do processo com span aberto (F6.18).
        # Aqui `n_palavras` é 0 corretamente, e mostrar só o 0 seria dizer que
        # ninguém falou num turno em que o Bruno falou 7 palavras. O canal
        # contou; o que ele não sabe é QUAIS.
        if l.get("procedencia") == "canal_sem_texto":
            n = l.get("n_palavras_do_canal")
            texto = (f"[yellow]{n if n is not None else '?'}[/] "
                     f"[dim]palavras, texto não gravado[/]")
        if l["interrompida"]:
            texto = f"{texto} [yellow][…][/]"
        t.add_row(f"{l['idx']}", _mmss(l["started_ms"]),
                  f"[{cor}]{l['speaker']}[/]", l["bloco"] or "—", texto)
        if l["interrompida"] and reveal and l["texto_nao_falado"]:
            t.add_row("", "", "", "",
                      f"[dim]não falado: {l['texto_nao_falado']}[/]")
    console.print(t)

    cortados = [l for l in linhas if l["interrompida"]]
    console.print(
        f"[dim]{len(linhas)} turnos · {len(cortados)} interrompidos. "
        f"O corte é do C-F3-7 e só existe do lado DELA: o barge-in trunca a "
        f"tutora, nunca o Bruno.[/]")
    if not reveal:
        console.print("[dim]cego por default (C-F4-4) — `--reveal` mostra o "
                      "alemão.[/]")


def _legendar(quem: str, texto: str) -> None:
    """A legenda ao vivo (F5.7). Só imprime — não decide, não grava, não altera.

    Chamada quando um turno FECHA, nunca por fragmento: a fala da tutora chega
    em cacos (20 linhas para uma pergunta, medido na sessão 5) e legendar caco
    a caco daria uma tela piscando, pior que nenhuma.
    """
    cor = "cyan" if quem == "user" else "magenta"
    console.print(f"  [{cor}]{quem:>5}[/] {texto}")


def _mmss(ms: int | None) -> str:
    if ms is None:
        return "—"
    return f"{ms // 60000}:{(ms // 1000) % 60:02d}"


@app.command("hesitation")
def session_hesitation(
    session_id: int = typer.Argument(...),
    min_ms: int = typer.Option(
        None, "--min-ms",
        help="piso da pausa que conta como hesitação. NÃO é calibrado."),
    listar: bool = typer.Option(False, "--listar", help="cada pausa, uma linha"),
) -> None:
    """Hesitação INTRA-turno (F3.5). Roda offline sobre o `user_raw.wav`.

    Não é a mesma coisa que `mean_inter_turn_silence_ms`, e a diferença é
    estrutural: aquela mede silêncio ENTRE turnos e tem piso em `stop_secs`
    (280 ms) por construção. Esta olha DENTRO da fala, na faixa
    `[--min-ms, stop_secs)`.

    Também não é `filler_ratio`: aquela é hesitação preenchida ("äh", "ähm") e
    sai do verbatim do avaliador. Esta é hesitação silenciosa.
    """
    import pathlib

    from pipecat.audio.vad.silero import SileroVADAnalyzer

    from tutor.session import hesitation as hz

    settings, con = _con()
    s = con.execute("SELECT audio_path FROM sessions WHERE id=?",
                    (session_id,)).fetchone()
    if not s:
        console.print(f"[red]sessão {session_id} não existe.[/]")
        raise typer.Exit(1)
    if not s["audio_path"]:
        console.print(f"[yellow]sessão {session_id} não tem áudio bruto.[/] "
                      "Sessão abortada não é medível — e isso é D-1, não bug.")
        raise typer.Exit(1)
    wav = caminho_do_banco(s["audio_path"])
    if not wav.exists():
        console.print(f"[red]{wav} não está no disco.[/]")
        raise typer.Exit(1)

    piso = min_ms if min_ms is not None else hz.HESITATION_MIN_MS_DEFAULT
    analyzer = SileroVADAnalyzer(sample_rate=settings.vad.sample_rate)
    # `sample_rate=` no construtor só guarda a intenção: `VADAnalyzer.__init__`
    # deixa `self._sample_rate = 0` e quem o aplica é o `StartFrame` do
    # pipeline (`vad_analyzer.py:140-147`). Fora do pipeline, aplicar é nosso —
    # sem isto o `num_frames_required()` responde pela taxa 0.
    analyzer.set_sample_rate(settings.vad.sample_rate)
    try:
        h = hz.medir(
            wav, analyzer, session_id=session_id,
            confidence=settings.vad.confidence,
            start_secs=settings.vad.start_secs,
            stop_secs=settings.vad.stop_secs,
            min_ms=piso,
        )
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(1)
    hz.salvar(con, h)

    console.print(f"[bold]hesitação intra-turno · sessão {session_id}[/]")
    console.print(f"  [dim]{wav.name} · {h.n_falas} falas · "
                  f"{h.fala_total_ms / 1000:.0f}s de fala[/]\n")

    t = Table("métrica", "valor")
    t.add_row("pausas internas", str(h.n))
    t.add_row("mediana", f"{h.mediana_ms:.0f} ms" if h.mediana_ms else "—")
    t.add_row("p90", f"{h.p90_ms:.0f} ms" if h.p90_ms else "—")
    t.add_row("máxima", f"{h.maxima_ms} ms" if h.maxima_ms else "—")
    t.add_row("por minuto de fala",
              f"{h.por_minuto_de_fala:.1f}" if h.por_minuto_de_fala else "—")
    console.print(t)

    teto = int(h.stop_secs * 1000)
    console.print(f"  [dim]piso {piso} ms. NÃO há teto: {h.acima_do_stop_secs} "
                  f"das {h.n} pausas passam de `stop_secs` ({teto} ms). A "
                  f"passada grossa exige 9 quadros CONSECUTIVOS abaixo do "
                  f"limiar, e um blip de voz de 1 a 5 quadros zera esse "
                  f"contador sem reabrir a passada fina.[/]")
    console.print(f"  [yellow]NÃO CALIBRADO:[/] [dim]--min-ms={piso} é ~"
                  f"{piso / h.frame_ms:.0f} quadros do Silero, não um número "
                  f"medido contra fala rotulada (C-9).[/]")
    console.print("  [dim]não é `filler_ratio` (hesitação preenchida, do "
                  "verbatim) e não se soma com ela.[/]")

    if listar and h.pausas:
        t2 = Table("fala", "início (ms)", "duração (ms)")
        for p in h.pausas:
            t2.add_row(str(p.dentro_de), str(p.inicio_ms), str(p.duracao_ms))
        console.print(t2)


@app.command("pos")
def session_pos(
    session_id: int = typer.Argument(..., help="a sessão a reprocessar"),
) -> None:
    """O lote pós-sessão que NÃO gasta API (F5.3).

    Fronteira de bloco, autoavaliação e tarefas emitidas. Roda automaticamente
    no fim de `tutor eval run`; existe como comando próprio para que sessões
    antigas possam ser reprocessadas sem gastar cota nenhuma.

    É idempotente: repetir não duplica nada.
    """
    from tutor.session import pos as P

    _, con = _con()
    if con.execute("SELECT 1 FROM sessions WHERE id=?",
                   (session_id,)).fetchone() is None:
        console.print(f"[red]sessão {session_id} não existe.[/]")
        raise typer.Exit(1)

    r = P.rodar(con, session_id)
    console.print(f"[bold]lote pós-sessão · sessão {session_id}[/] "
                  "[dim](zero chamadas de API)[/]\n")

    if r.marca_de_fronteira:
        console.print(f"  fronteira de bloco: [green]MARCA[/] no turno "
                      f"{r.marca_de_fronteira.turn_idx}, "
                      f"{r.marca_de_fronteira.t_ms} ms")
    else:
        console.print("  fronteira de bloco: [yellow]continua ALVO[/] "
                      "[dim]— a quota de bloco fica NÃO MEDIDA[/]")

    if r.autoavaliacao:
        console.print(f"  autoavaliação: [green]{r.autoavaliacao}[/] "
                      f"[dim](turno {r.autoavaliacao_turno})[/]")
    else:
        console.print("  autoavaliação: [dim]não extraída[/]")

    alvo = f" de {r.tarefas_alvo}" if r.tarefas_alvo else " [dim](sem orçamento)[/]"
    console.print(f"  tarefas emitidas: [cyan]{r.n_tarefas}[/]{alvo} · "
                  f"erradas {r.n_erradas} · "
                  f"sem fechamento {r.n_sem_fechamento} · "
                  f"sem forma correta {r.n_sem_forma_certa} · "
                  f"sem resposta {r.n_sem_resposta}")
    if r.n_tarefas:
        console.print("  [dim]`acertou` só é derivável no lado negativo: "
                      "julgar alemão é do avaliador, e custa API. "
                      "«Korrekt.» fecha a tarefa e NÃO vira acerto. "
                      "`sem fechamento` é a tarefa que a tutora nunca "
                      "fechou — é achado sobre o RITMO, não buraco.[/]")
    for a in r.avisos:
        console.print(f"  [yellow]{a}[/]")


@app.command("experimento")
def session_experimento(
    misturar_versoes: bool = typer.Option(
        False, "--misturar-versoes",
        help="C-F5-1: agrega versões de formato diferentes. A ressalva vai na tela."),
) -> None:
    """Os braços do experimento de dois blocos, com a VERSÃO de formato.

    Um `dois_blocos/v2` mede outra coisa que um `dois_blocos/v1` — fronteira de
    bloco, orçamento de tarefas, aquecimento e legenda ao vivo mudam o que a
    sessão faz. Agregar os dois numa média não mede nenhum dos dois, e por isso
    a agregação recusa por default (C-F5-1, o mesmo desenho de
    `tutor latency compare`).
    """
    from tutor.session import experimento as X

    _, con = _con()
    t = Table("sessão", "formato", "braço", "turnos do Bruno", "o que mudou",
              title="experimento de dois blocos — por versão de formato")
    for s in X.sessoes(con):
        cor = {"controle": "cyan", "tratamento": "magenta"}.get(s.braco, "dim")
        nota = s.motivo_excluida or (s.mudou or "")
        t.add_row(str(s.session_id), s.formato_completo,
                  f"[{cor}]{s.braco}[/]", str(s.n_turnos_bruno), nota[:70])
    console.print(t)

    for braco in (X.CONTROLE, X.TRATAMENTO):
        try:
            ss, versoes = X.agregar(con, braco, ressalva=misturar_versoes)
        except X.VersoesMisturadas as exc:
            console.print(f"\n[bold red]{braco}: agregação RECUSADA[/]\n{exc}")
            continue
        if not ss:
            console.print(f"\n[dim]{braco}: nenhuma sessão.[/]")
            continue
        aviso = ("  [bold yellow]RESSALVA: versões misturadas "
                 f"({', '.join(sorted(versoes))}) — a média não mede nenhuma "
                 "delas.[/]") if len(versoes) > 1 else ""
        console.print(f"\n[bold]{braco}[/]: n={len(ss)} · "
                      f"{', '.join(sorted(versoes))}{aviso}")
        if len(ss) == 1:
            console.print("  [yellow]n=1.[/] [dim]Nenhuma conclusão sai daqui. "
                          "E o número do tratamento estava ERRADO até o bloco 1 "
                          "desta fase.[/]")


@app.command("quota")
def session_quota(
    session_id: int = typer.Argument(None, help="omitido: mostra o controle inteiro"),
    misturar_versoes: bool = typer.Option(
        False, "--misturar-versoes",
        help="C-F5-1: agrega versões de formato diferentes, com ressalva na tela."),
) -> None:
    """Quota de fala do Bruno, por bloco. Piso de 60 % (bloco 6)."""
    from tutor.session import experimento as X
    from tutor.session import quota as Q

    _, con = _con()
    if session_id is None:
        try:
            linhas = Q.controle(con, ressalva_de_versao=misturar_versoes)
        except X.VersoesMisturadas as exc:
            console.print(f"[bold red]agregação RECUSADA (C-F5-1)[/]\n{exc}")
            raise typer.Exit(1)
        titulo = "controle — formato livre, sessões com turnos de usuário"
        if misturar_versoes:
            console.print("[bold yellow]RESSALVA: versões de formato "
                          "misturadas nesta média.[/]")
    else:
        linhas = Q.por_bloco(con, session_id)
        titulo = f"sessão {session_id} — quota de fala por bloco"

    if not linhas:
        console.print("[yellow]nada a medir.[/]")
        raise typer.Exit(1)

    t = Table("sessão/bloco", "tópico", "Bruno", "tutora", "quota", "veredito",
              title=titulo)
    for q in linhas:
        if not q.fronteira_medida:
            pct, cor = "NÃO MEDIDA", "yellow"
        else:
            pct = "—" if q.pct is None else f"{q.pct:.1f} %"
            cor = "green" if q.aprovado else ("dim" if q.aprovado is None else "red")
        t.add_row(f"{q.session_id} · {q.kind}", q.category or "—",
                  str(q.palavras_bruno), str(q.palavras_tutora),
                  f"[{cor}]{pct}[/]", q.veredito)
    t.caption = (
        f"denominador = palavras do bloco (Bruno + tutora), nunca tempo · piso "
        f"{Q.PISO_PCT:.0f} % · não monotônico\n"
        f"Abaixo do piso é [bold]{Q.VEREDITO_ABAIXO}[/] — o bloco foi desenhado "
        f"para que ele fale, e se ele não falou é o desenho que não elicitou.\n"
        f"[yellow]Bloco de drill (`grammatik`) tem piso PRÓPRIO e ele está "
        f"NÃO CALIBRADO:[/] {Q.RAZAO_PISO_NAO_CALIBRADO}\n"
        f"[dim]E o melhor bloco já medido não foi desenhado para nada: "
        f"{Q.MELHOR_BLOCO_MEDIDO}[/]\n"
        f"[dim]Contado sobre `text_live` nos dois falantes. DIREÇÃO DO ERRO "
        f"(corrigida na Fase 5): barge-in NÃO subconta o Bruno — o corte é "
        f"assimétrico e só trunca a tutora, que é o denominador. O que desloca "
        f"o numerador é `text_live` não ser verbatim, e o sinal varia (1,48× na "
        f"sessão 6, 1,02× na 7, 0,94× na 8): não é piso, é estimativa de "
        f"direção incerta.[/]")
    console.print(t)


@app.command("fluency")
def session_fluency(
    session_id: int = typer.Argument(...),
    recompute: bool = typer.Option(
        False, "--recompute",
        help="recalcula com os limiares atuais (inter_turn_silence_ms mudou?)"),
) -> None:
    """Métricas de fluência, com a origem de cada número."""
    settings, con = _con()
    if recompute:
        f = flu.compute_fluency(con, session_id, settings.vad)
        flu.save_fluency(con, session_id, f, settings.vad)
        _print_fluency(f)
        return
    r = con.execute("SELECT * FROM fluency_metrics WHERE session_id=?",
                    (session_id,)).fetchone()
    if not r:
        console.print(f"[yellow]sessão {session_id} sem métricas. "
                      "Use --recompute.[/]")
        raise typer.Exit(1)

    t = Table("métrica", "valor", "origem")
    t.add_row("words_per_minute (tempo de FALA)",
              f"{r['words_per_minute']:.1f}" if r["words_per_minute"] else "-",
              r["computed_from"] or "-")
    t.add_row("  wpm sobre tempo de parede",
              f"{r['wpm_wall_clock']:.1f}" if r["wpm_wall_clock"] else "-",
              "[dim]outra métrica — não é fluência[/]")
    # O nome diz o que a métrica mede: silêncio ENTRE TURNOS. O piso destes
    # intervalos é `stop_secs` por construção, então hesitação intra-turno
    # nunca entrou nesta conta — e a Fase 4 não pode plotá-la como se tivesse.
    piso = int(_vad_config(r).get("stop_secs", 0) * 1000) or None
    t.add_row("mean_inter_turn_silence_ms",
              f"{r['mean_inter_turn_silence_ms']:.0f}"
              if r["mean_inter_turn_silence_ms"] else "-",
              r["computed_from"] or "-")
    t.add_row("inter_turn_silence_count",
              str(r["inter_turn_silence_count"])
              if r["inter_turn_silence_count"] is not None else "-",
              f"{r['computed_from'] or '-'} · limiar "
              f"{_vad_config(r).get('inter_turn_silence_ms', '?')} ms"
              + (f", piso {piso} ms" if piso else ""))
    t.add_row("mean_turn_length_words",
              f"{r['mean_turn_length_words']:.1f}"
              if r["mean_turn_length_words"] else "-",
              r["computed_from"] or "-")
    # As duas de baixo NÃO saem do VAD: saem do `transcript_verbatim` do
    # avaliador batch, e por isso têm proveniência própria (`text_metrics_from`,
    # migration 0008). Mostrar as seis sob `computed_from='silero_local'` faria
    # a linha mentir sobre metade de si.
    origem_texto = r["text_metrics_from"] or "avaliador batch — não sai do VAD"
    t.add_row("self_correction_count",
              str(r["self_correction_count"])
              if r["self_correction_count"] is not None else "[yellow]pendente[/]",
              f"[dim]{origem_texto}[/]")
    t.add_row("filler_ratio",
              f"{r['filler_ratio']:.3f}" if r["filler_ratio"] is not None
              else "[yellow]pendente[/]",
              f"[dim]{origem_texto}[/]")
    if r["filler_count"] is not None and r["verbatim_words"]:
        t.add_row("  (numerador / denominador)",
                  f"{r['filler_count']} / {r['verbatim_words']}",
                  "[dim]ratio sozinho não se audita[/]")
    console.print(t)
    console.print(f"[dim]tempo de fala {r['speech_time_s']:.0f}s de "
                  f"{r['wall_time_s']:.0f}s de parede · "
                  f"{r['words_total']} palavras[/]")
    if r["vad_config"]:
        cfg = json.loads(r["vad_config"])
        console.print(f"[dim]limiares usados: {cfg}[/]")
        if cfg.get("mede"):
            console.print(f"[yellow]o que estas duas medem: {cfg['mede']}[/]")
        if cfg.get("NAO_CALIBRADO"):
            console.print(f"[yellow]NÃO CALIBRADO: "
                          f"{', '.join(cfg['NAO_CALIBRADO'])}[/]")


def _vad_config(r) -> dict:
    return json.loads(r["vad_config"]) if r["vad_config"] else {}


def _print_fluency(f) -> None:
    if f is None:
        return
    console.print(
        f"  fala {f.speech_time_s:.0f}s de {f.wall_time_s:.0f}s · "
        f"{f.words_total} palavras em {f.n_user_turns} turnos · "
        f"{f.n_segments} segmentos de VAD")
    if f.words_per_minute:
        console.print(f"  WPM (tempo de fala) {f.words_per_minute:.1f}")
    if f.mean_inter_turn_silence_ms is not None:
        console.print(
            f"  silêncio entre turnos: média {f.mean_inter_turn_silence_ms:.0f} ms · "
            f"{f.inter_turn_silence_count} acima do limiar "
            "[dim](não é hesitação intra-turno — Fase 3)[/]")
