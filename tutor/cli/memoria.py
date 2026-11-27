"""`tutor memory` — dossiê + resumos por sessão (migration 0069). NÃO é RAG."""

from __future__ import annotations

import typer
from rich.console import Console

from tutor.config import get_settings
from tutor.memory import resumo
from tutor.session.persist import session_dir
from tutor.state import db

app = typer.Typer(no_args_is_help=True,
                  help="Memória sobre o Bruno: dossiê + resumos das sessões.")
console = Console()


def _con():
    s = get_settings()
    con = db.connect(s.db_path)
    db.migrate(con, s.migrations_dir)
    return s, con


@app.command("show")
def memory_show() -> None:
    """O que a próxima sessão vai receber: dossiê + as 3 últimas sessões."""
    _, con = _con()
    ctx = resumo.contexto(con)
    if not ctx["dossie"] and not ctx["sessoes"]:
        console.print("[yellow]memória vazia[/] — nenhuma sessão resumida ainda.")
        return
    console.print("[bold]Dossiê[/]\n" + (ctx["dossie"] or "[dim](vazio)[/]"))
    for titulo, s in zip(("Última sessão", "Penúltima", "Antepenúltima"),
                         ctx["sessoes"]):
        console.print(f"\n[bold]{titulo}[/] ({s['quando']})\n{s['texto']}")


@app.command("resumir")
def memory_resumir(
    session_id: int = typer.Option(..., "--session", "-s"),
) -> None:
    """Refaz o resumo de uma sessão e o dossiê. **Gasta 1 chamada Gemini.**"""
    settings, con = _con()
    r = resumo.resumir_com_settings(
        con, session_id, settings,
        sdir=session_dir(settings.sessions_dir, session_id))
    if r is None:
        console.print(f"[yellow]sessão {session_id} curta demais "
                      f"(< {resumo.MIN_FALAS_DO_ALUNO} falas do aluno).[/]")
        raise typer.Exit(1)
    console.print(f"[bold]Detalhado[/]\n{r.detalhado}\n\n[bold]Dossiê[/]\n{r.dossie}")
