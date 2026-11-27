"""CLI do tutor.

    tutor session run       conversa (memória resumida no fim)
    tutor memory show       o que a próxima sessão vai lembrar
    tutor profile           mostra/edita o perfil
    tutor latency report    latência decomposta por etapa (Fase 3)
    tutor harness run       contra-regressões de qualidade (Fase 3)
    tutor gui               GUI local em 127.0.0.1 (Fase 6)
"""

from __future__ import annotations

import contextlib
import pathlib
import sys

import typer
from rich.console import Console
from rich.table import Table

from tutor.config import get_settings
from tutor.state import db

# F4.2 — o console do Windows abre em cp1252 quando a saída é redirecionada, e
# a tabela de regras do LT tem `→`. O resultado era um `UnicodeEncodeError` com
# traceback de 40 linhas NO LUGAR do relatório: o comando parecia quebrado
# quando o dado estava pronto. Este projeto escreve alemão e português em toda
# saída — a codificação não é detalhe de apresentação, é condição de funcionar.
for _fh in (sys.stdout, sys.stderr):
    with contextlib.suppress(AttributeError, ValueError):
        _fh.reconfigure(encoding="utf-8", errors="replace")

app = typer.Typer(no_args_is_help=True, add_completion=False,
                  help="Tutor de conversação em alemão.")
lt_app = typer.Typer(no_args_is_help=True, help="LanguageTool self-hosted (§9, etapa 1).")
app.add_typer(lt_app, name="lt")

from tutor.cli.evaluate import app as eval_app  # noqa: E402
from tutor.cli.harness import app as harness_app  # noqa: E402
from tutor.cli.latency import app as latency_app  # noqa: E402
from tutor.cli.gramatica import app as grammar_app  # noqa: E402
from tutor.cli.memoria import app as memory_app  # noqa: E402
from tutor.cli.session import app as session_app  # noqa: E402
from tutor.cli.dash import app as dashboard_app  # noqa: E402
from tutor.cli.gui import app as gui_app  # noqa: E402
from tutor.cli.sandbox import app as sandbox_app  # noqa: E402

app.add_typer(session_app, name="session")
app.add_typer(dashboard_app, name="dashboard")
app.add_typer(gui_app, name="gui")
app.add_typer(eval_app, name="eval")
app.add_typer(latency_app, name="latency")
app.add_typer(harness_app, name="harness")
app.add_typer(memory_app, name="memory")
app.add_typer(grammar_app, name="grammar")
app.add_typer(sandbox_app, name="sandbox")
console = Console()


def _con():
    settings = get_settings()
    con = db.connect(settings.db_path)
    db.migrate(con, settings.migrations_dir)
    return settings, con


@lt_app.command("check")
def lt_check_cmd(
    url: str = typer.Option(None, "--url", help="sobrepõe o `.env`"),
) -> None:
    """Diz se o LanguageTool está no ar E falando o contrato medido.

    Falha ALTO se a major mudou, se a `apiVersion` mudou, ou se o servidor
    subiu sem o pacote de alemão — este último porque um LT mudo responde
    `200` com zero matches para tudo, e isso passaria por "texto limpo".
    """
    from tutor.evaluator import languagetool as lt

    settings = get_settings()
    alvo = url or settings.languagetool_url
    try:
        s = lt.checar(alvo, idioma=settings.languagetool_language)
    except lt.LanguageToolProtocoloMudou as exc:
        console.print(f"[bold red]protocolo do LanguageTool mudou[/]\n{exc}")
        raise typer.Exit(2) from exc
    except lt.LanguageToolIndisponivel as exc:
        console.print(f"[yellow]LanguageTool fora do ar[/]\n{exc}")
        raise typer.Exit(1) from exc

    console.print(
        f"[bold green]LanguageTool no ar[/] em {s.url}\n"
        f"  versão .......... {s.versao} (major {s.major}, testada "
        f"{lt.VERSAO_MAJOR_TESTADA})\n"
        f"  apiVersion ...... {s.api_version}\n"
        f"  premium ......... {'sim' if s.premium else 'não (esperado)'}\n"
        f"  sonda ........... {s.n_matches_sonda} match(es) em "
        f"{lt.SONDA!r}\n"
        f"                    regras: {', '.join(s.regras_sonda)}"
    )
    console.print(
        "\n[dim]O LT preenche `source`, NUNCA `confidence_tier` (C-F4-10), e "
        "roda em batch, nunca no loop (C-F3-9). `tutor session run` não "
        "depende dele.[/]"
    )


@app.command("profile")
def profile_cmd(
    set_: list[str] = typer.Option(None, "--set", help="chave=valor"),
    unset: list[str] = typer.Option(
        None, "--unset", help="apaga a chave; a linha some do prompt"),
) -> None:
    """Mostra ou edita o perfil que ancora os tópicos de conversa.

    O upsert saiu daqui no bloco 8 e virou `tutor.state.profile.definir()`, que
    é o que a GUI também chama. Não é um caminho novo para a GUI: é o CLI
    perdendo SQL próprio, para que não existam duas escritas do mesmo dado
    escritas em lugares diferentes.
    """
    from tutor.state import profile as perfil

    _, con = _con()
    avisos: list[tuple[str, str]] = []
    if set_:
        for pair in set_:
            key, _, value = pair.partition("=")
            uso = perfil.definir(con, key, value)
            if uso != "lida":
                avisos.append((key.strip(), uso))
    for chave in unset or []:
        if not perfil.remover(con, chave):
            console.print(f"[yellow]`{chave}` não existia — nada apagado.[/]")
    t = Table("chave", "valor", "uso no prompt")
    for r in con.execute("SELECT key, value, uso_no_prompt FROM v_profile "
                         "ORDER BY key"):
        t.add_row(r["key"], r["value"], r["uso_no_prompt"])
    console.print(t)
    # Gravar e não avisar é o erro de digitação que só aparece na sessão
    # seguinte, quando o prompt monta sem a linha e ninguém liga uma coisa à
    # outra. `ignorada` é pior ainda: o valor está certo e o prompt não o lê.
    for chave, uso in avisos:
        if uso == "desconhecida":
            console.print(f"[yellow]`{chave}` foi gravada, mas o prompt NÃO a "
                          "lê — provavelmente erro de digitação.[/]")
        else:
            console.print(
                f"[yellow]`{chave}` foi gravada e o prompt continua NÃO a "
                "lendo: ele diz a mesma coisa em prosa hardcoded "
                "(`prompt._perfil_de`). Editar aqui não muda a sessão.[/]")


@app.command("axes")
def axes_cmd(
    seis: bool = typer.Option(
        False, "--seis", help="só os seis números que não saem sem legenda"),
) -> None:
    """Registro de eixos (bloco 8): denominador, monotonicidade, legenda.

    A pergunta "qual é o denominador disto?" tem resposta em SQL, não na cabeça
    de quem plota. C-F4-2 e C-F4-3 são CHECKs em `metric_axes`, e há teste que
    **varre** o banco: view nova sem declaração derruba a suíte.
    """
    _, con = _con()
    onde = " WHERE legenda_obrigatoria = 1" if seis else ""
    t = Table("eixo", "view", "denominador", "congelado", "monotônico", "legenda",
              title="registro de eixos — §7.5")
    for r in con.execute(f"SELECT * FROM v_eixos{onde} "
                         "ORDER BY legenda_obrigatoria DESC, axis"):
        t.add_row(
            r["axis"], r["view_name"], r["denominador"],
            "sim" if r["denominador_congelado"] else "não",
            "[yellow]SIM[/]" if r["monotonico"] else "não",
            (r["legenda"] or "[dim]—[/]") if r["legenda_obrigatoria"]
            else "[dim]não exigida[/]")
    t.caption = (
        "Monotônico SIM significa: sobe e nunca desce POR CONSTRUÇÃO. Uma curva "
        "ascendente ali não é evidência de aprendizado — é a definição.\n"
        "Os seis com legenda obrigatória são os da §2 do handoff; a legenda vem "
        "junto do dado em cada view, não num segundo SELECT.")
    console.print(t)


if __name__ == "__main__":
    app()
