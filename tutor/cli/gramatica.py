"""`tutor grammar` — o eixo de gramática. §7.2, bloco 5.

C-F4-4: começa cego. O tópico é uma categoria da taxonomia (que é técnica, não
alemão de estudo), mas a TAREFA é alemão inteiro e só aparece com `--reveal`.
"""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

from tutor.config import get_settings
from tutor.planner import gramatica as G
from tutor.planner.prompt import _TAREFAS_DE
from tutor.state import db

app = typer.Typer(no_args_is_help=True,
                  help="Eixo de gramática (§7.2). Sem FSRS próprio.")
console = Console()


def _con():
    s = get_settings()
    con = db.connect(s.db_path)
    db.migrate(con, s.migrations_dir)
    return con


@app.command("status")
def grammar_status(
    reveal: bool = typer.Option(False, "--reveal", help="mostra a tarefa em alemão"),
) -> None:
    """Os 17 tópicos, do mais frio ao mais quente, com elegibilidade."""
    con = _con()
    hoje = db.now()
    t = Table("tópico", "ensinado", "último desfecho", "elegível",
              *(["tarefa"] if reveal else []),
              title="eixo de gramática — 17 tópicos do §7")
    n_livres = 0
    for r in G.estado(con):
        livre = G.elegivel(r, hoje)
        n_livres += livre
        linha = [r["category"],
                 r["last_taught_at"][:10] if r["last_taught_at"] else "[dim]nunca[/]",
                 r["last_outcome"] or "[dim]—[/]",
                 "[green]sim[/]" if livre else "[dim]não[/]"]
        if reveal:
            linha.append(_TAREFAS_DE[r["category"]])
        t.add_row(*linha)
    t.caption = (
        f"elegíveis hoje: {n_livres}/17 · intervalo "
        f"{G.INTERVALO['superado']} d se superado, {G.INTERVALO['reincidiu']} d se "
        f"reincidiu ou pendente. Denominador 17, não monotônico. "
        f"'nunca' não é atraso: 9 das 17 categorias jamais apareceram em "
        f"error_events, e alcançá-las é o trabalho da metade rotativa.")
    console.print(t)


@app.command("next")
def grammar_next(
    reveal: bool = typer.Option(False, "--reveal"),
) -> None:
    """Que tópico o próximo bloco trabalha, e por qual metade da híbrida."""
    con = _con()
    escolhidos, avisos = G.escolher(con, db.now())
    for c, como in escolhidos:
        console.print(f"\n[bold]{c}[/]  ([cyan]{como}[/])")
        if reveal:
            console.print(f"  [dim]{_TAREFAS_DE[c]}[/]")
    if not reveal:
        console.print("\n[dim]`--reveal` mostra a tarefa em alemão.[/]")
    for a in avisos:
        console.print(f"\n[yellow]{a}[/]")


@app.command("calibration")
def grammar_calibration() -> None:
    """Números medidos que sustentam o intervalo e o tamanho do bloco."""
    console.print(
        "\nRode [bold].venv\\Scripts\\python scripts\\grammar_interval_calibration.py[/]"
        "\n\nResumo do que ele mede (17 tópicos, 1 sessão/dia, 120 dias):\n"
        "  · K=1, superado=30 → intervalo decorativo em [bold]55/120[/] sessões\n"
        "  · K=1, superado=14 → [bold]0/120[/]  ← o escolhido\n"
        "  · K=2, superado=30 → [bold]91/120[/] (76 %)\n"
        "\nA regra por trás: a K tópicos/sessão o ciclo dos 17 leva 17/K dias, "
        "e intervalo acima disso não prende nada. O 30 do F2.17 não transpõe — "
        "lá o poço tem 1 678 itens.\n")


@app.command("verdicts")
def grammar_verdicts() -> None:
    """Blocos dados, veredito e o delta contra a autoavaliação (C-F4-2)."""
    con = _con()
    linhas = list(con.execute(
        """SELECT session_id, category, escolha, self_assessment, verdict,
                  n_erros_depois, verdict_session
             FROM grammar_blocks ORDER BY id"""))
    if not linhas:
        console.print(
            "[yellow]nenhum bloco de gramática dado ainda.[/] A tabela existe e "
            "o caminho tem teste ponta a ponta; ela está vazia porque o formato "
            "de duas partes é o experimento do bloco 6 e ainda não rodou.")
    else:
        t = Table("sessão", "tópico", "metade", "autoaval.", "veredito", "erros depois")
        for r in linhas:
            t.add_row(str(r["session_id"]), r["category"], r["escolha"],
                      r["self_assessment"] or "—", r["verdict"] or "[dim]pendente[/]",
                      "—" if r["n_erros_depois"] is None else str(r["n_erros_depois"]))
        console.print(t)

    c = con.execute("SELECT * FROM v_gramatica_calibracao").fetchone()
    console.print(
        f"\n[bold]calibração[/]: superconfiança {c['superconfianca'] or 0} · "
        f"subestima {c['subestima'] or 0} · calibrado {c['calibrado'] or 0} "
        f"— denominador [bold]{c['denominador']}[/]")
    console.print(f"[dim]{c['legenda']}[/]")
    # F5.30 — legenda obrigatória, e ela é desconfortável de propósito.
    #
    # `julgar()` conta `error_events` da sessão seguinte, e 56 dos 77
    # `error_events` da história estão ancorados em segmento cujo verbatim da
    # C4 passa de 3,0 pal/s — o corte do gate de card, que nunca foi aplicado
    # a este caminho. Os DOIS vereditos que existem hoje são `reincidiu`, e o
    # da sessão 10 se apoia em 4 erros, os 4 acima do corte.
    #
    # Sem esta linha o número passa por retenção medida. Legenda ausente faz
    # perguntar; legenda errada faz decidir — e aqui a decisão seria reensinar
    # um tópico por causa de frases que o Bruno não disse.
    console.print(
        "[yellow]PROCEDÊNCIA[/][dim]: o veredito conta `error_events` da sessão "
        "seguinte, e nenhum deles passa pelo gate de 3,0 pal/s — que existe só "
        "no caminho do card. Rode `scripts/ancoragem_pal_s.py` antes de tratar "
        "`reincidiu` como retenção medida.[/]")
