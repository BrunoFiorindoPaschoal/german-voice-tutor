"""`tutor gui` — sobe a GUI local e abre o navegador. Fase 6, bloco 7.

Não substitui `tutor dashboard` nem `tutor profile`: os dois continuam
funcionando pelo terminal, e há teste que exige isso. O que a GUI acrescenta é
a mesma leitura numa página que se atualiza sozinha, e — a partir do bloco 12 —
um botão que chama o runner por subprocesso.
"""

from __future__ import annotations

import typer
from rich.console import Console

from tutor.config import get_settings
from tutor.state import db
from tutor.ui import servidor

app = typer.Typer(no_args_is_help=False, help="GUI local (Fase 6).")
console = Console()


@app.callback(invoke_without_command=True)
def gui_cmd(
    ctx: typer.Context,
    porta: int = typer.Option(
        servidor.PORTA_PADRAO, "--porta", "-p",
        help="0 pede uma porta efêmera ao sistema"),
    abrir: bool = typer.Option(
        True, "--abrir/--nao-abrir", help="abre o navegador"),
) -> None:
    if ctx.invoked_subcommand:
        return
    s = get_settings()

    # O migrate roda AQUI e não por requisição: as conexões do servidor são
    # `query_only`, e uma delas tentando migrar falharia no meio de um GET com
    # «readonly database» — erro verdadeiro, mensagem inútil.
    con = db.connect(s.db_path)
    db.migrate(con, s.migrations_dir)
    con.close()

    console.print("[dim]A GUI lê view, nunca tabela (C-F4-1), e não escreve no "
                  "Anki. `push --escrever` continua sendo você digitando no "
                  "terminal.[/]")
    servidor.servir(s.db_path, porta=porta, abrir=abrir)


@app.command("replay")
def replay_cmd(
    sessao: int = typer.Argument(..., help="sessão já gravada"),
    aceleracao: float = typer.Option(
        60.0, "--aceleracao", help="0 escreve tudo de uma vez"),
    forcar: bool = typer.Option(
        False, "--forcar", help="sobrescreve um canal existente"),
) -> None:
    """Reproduz uma sessão gravada no canal ao vivo. ZERO API, zero áudio.

    Existe para a tela de sessão poder ser exercitada sem gastar uma sessão —
    e para a suíte rodar o caminho inteiro do canal contra a 12, que já
    aconteceu e não muda mais.

    **Ele não prova que o runner emite estes eventos nos pontos certos.** O
    replay lê o banco depois; o runner escreve durante. Isso é o bloco 12, e
    nenhum teste offline o substitui.
    """
    from tutor.session import canal as C
    from tutor.session import persist, replay

    s = get_settings()
    con = db.connect(s.db_path)
    db.migrate(con, s.migrations_dir)

    destino = C.caminho_de(persist.session_dir(s.sessions_dir, sessao))
    # Um replay que sobrescrevesse o canal de uma sessão de verdade apagaria o
    # registro do que aconteceu e o substituiria por uma reconstrução — que é
    # a forma de laboratório de «âncora chutada». Recusa alta, e a saída é
    # explícita.
    if destino.exists() and not forcar:
        console.print(
            f"[red]{destino} já existe.[/] Se ela é o canal de uma sessão de "
            "verdade, sobrescrevê-la troca o que aconteceu por uma "
            "reconstrução. `--forcar` faz isso mesmo assim.")
        raise typer.Exit(1)

    c = replay.reproduzir(con, sessao, destino, aceleracao=aceleracao)
    r = c.resumo()
    console.print(f"[green]{r['escritos']} eventos[/] em {destino}")
    if r["perdidos"]:
        console.print(f"[red]{r['perdidos']} PERDIDOS[/] — "
                      f"{r['primeiro_motivo']}")
    console.print("[dim]Abra `tutor gui` e vá em Sessão. Os eventos carregam "
                  "`replay: true` — a tela diz que não é ao vivo.[/]")
