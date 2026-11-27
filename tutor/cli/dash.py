"""`tutor dashboard` — gera a página local. Bloco 10.

Cego por default (C-F4-4). O arquivo vai para `reports/dashboard.html` e não
sobe para lugar nenhum: é HTML estático, sem rede, aberto do disco.
"""

from __future__ import annotations

import pathlib

import typer
from rich.console import Console

from tutor.config import get_settings
from tutor.state import db
from tutor.ui import dashboard, read

app = typer.Typer(no_args_is_help=False, help="Dashboard local (Fase 4).")
console = Console()

DESTINO_PADRAO = pathlib.Path("reports") / "dashboard.html"


@app.callback(invoke_without_command=True)
def dashboard_cmd(
    ctx: typer.Context,
    reveal: bool = typer.Option(
        False, "--reveal", help="mostra o alemão de estudo (agenda e memória)"),
    saida: pathlib.Path = typer.Option(
        DESTINO_PADRAO, "--saida", "-o", help="onde escrever o HTML"),
    abrir: bool = typer.Option(False, "--abrir", help="abre no navegador"),
) -> None:
    if ctx.invoked_subcommand:
        return
    s = get_settings()
    con = db.connect(s.db_path)
    db.migrate(con, s.migrations_dir)

    # C-F4-9. Hoje isto leva menos de um segundo — o ponto é não existir
    # caminho mudo, porque o nono item do placar de falha silenciosa é uma tela
    # em branco durante 13 minutos de backup, e quem olhava matou o processo.
    with console.status("[dim]montando o dashboard…") as st:
        def progresso(titulo: str) -> None:
            st.update(f"[dim]montando: {titulo}…")
        caminho = dashboard.escrever(con, saida, reveal=reveal,
                                     progresso=progresso)

    console.print(f"[green]escrito[/green] {caminho}")
    if not reveal:
        console.print("[dim]A página está CEGA: nenhum lema alemão de estudo "
                      "aparece nela. `--reveal` mostra.[/dim]")
    n_seis = len(read.exigem_legenda(con))
    console.print(f"[dim]{n_seis} números renderizados com legenda obrigatória "
                  f"(C-F4-3); sem ela a página não é gerada.[/dim]")
    if abrir:
        import webbrowser
        webbrowser.open(caminho.resolve().as_uri())
