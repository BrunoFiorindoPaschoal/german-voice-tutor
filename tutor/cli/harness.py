"""`tutor harness` — F3.2. As contra-regressões do C-F3-5, num comando só.

    tutor harness run --session 6

Roda antes e depois de qualquer otimização. Uma otimização que melhora o tempo
e piora qualquer uma destas é rejeitada por padrão e volta como pergunta.
"""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

from tutor.config import get_settings
from tutor.session import harness as hn
from tutor.state import db

app = typer.Typer(no_args_is_help=True, help="Contra-regressões de qualidade (Fase 3).")
console = Console()


def _n(x: float | None) -> str:
    return "—" if x is None else f"{x:.0f}"


@app.command("run")
def harness_run(
    session: int = typer.Option(..., "--session", "-s"),
) -> None:
    """As três medidas de contra-regressão de uma sessão."""
    settings = get_settings()
    con = db.connect(settings.db_path)
    db.migrate(con, settings.migrations_dir)

    v = hn.verbosidade(con, session)
    if v.n == 0:
        console.print(f"[yellow]sessão {session}: nenhuma fala da tutora.[/]")
        raise typer.Exit(1)

    console.print(f"[bold]contra-regressões · sessão {session}[/]\n")

    t = Table("medida", "n", "mediana", "p90", "min", "max",
              title="1. verbosidade — palavras por fala da tutora",
              title_justify="left")
    t.add_row("palavras/fala", str(v.n), _n(v.mediana), _n(v.p90),
              _n(v.minimo), _n(v.maximo))
    console.print(t)
    console.print(f"  {v.linhas} linhas de `session_turns` agrupadas em {v.n} "
                  f"falas · {v.total_palavras} palavras no total")
    console.print("  [dim]a unidade é a FALA (linhas contíguas da tutora), não "
                  "a linha: a sessão 5 grava um fragmento por linha e a 6 grava "
                  "o turno inteiro — palavras por linha não compara as duas.[/]")
    if not v.agregado:
        console.print("  [dim]esta sessão está no formato fragmentado.[/]")
    console.print("  [dim]cai depois de uma otimização = a tutora ficou mais "
                  "lacônica para o número de latência melhorar. C-F3-5.[/]\n")

    for i, (nome, o_que_e) in enumerate(hn.MEDIDAS_DE_AUDIO, start=2):
        console.print(f"[bold]{i}. {nome}[/] — [cyan]`tutor harness audio`[/]")
        console.print(f"  [dim]{o_que_e}[/]")
    console.print("\n[dim]As duas de áudio precisam do fone ligado e fazem "
                  "barulho; por isso ficam num comando separado deste.[/]")


@app.command("audio")
def harness_audio(
    fone: str = typer.Option("JBL", "--fone",
                             help="pedaço do nome do endpoint de loopback"),
    espera: float = typer.Option(8.0, "--espera",
                                 help="segundos de vão antes da rajada"),
    repeticoes: int = typer.Option(3, "--repeticoes"),
    pular_mixer: bool = typer.Option(False, "--pular-mixer",
                                     help="só a medida 2, sem a 3"),
) -> None:
    """Medidas 2 e 3 — precisam do fone ligado. Toca tons audíveis.

    O loopback capta o mix do ENDPOINT: depois do motor do Windows e do que o
    PortAudio escreveu, antes do A2DP. Não mede o elo Bluetooth — mas o elo é o
    mesmo em todos os candidatos, então a comparação entre eles é válida.
    """
    import sounddevice as sd

    from tutor.session import loopback as lb

    candidatos = _candidatos_de_saida(sd, fone)
    if not candidatos:
        console.print(f"[red]nenhum dispositivo de saída casa com {fone!r}.[/]")
        raise typer.Exit(1)

    console.print("[bold]2. inteligibilidade[/] — seno de 440 Hz pelo caminho "
                  "real, capturado de volta\n")
    t = Table("candidato", "host API", "ch", "RMS", "pico (Hz)", "THD+N (dB)",
              "fundamental", "veredito")
    resultados = []
    for idx, canais in candidatos:
        r = lb.inteligibilidade(idx, canais, fone)
        resultados.append(r)
        if r.erro:
            t.add_row(f"idx {idx}", r.host_api, str(canais), "—", "—", "—",
                      "—", f"[red]{r.erro[:38]}[/]")
            continue
        t.add_row(f"idx {idx}", r.host_api, str(canais), f"{r.rms:.4f}",
                  f"{r.pico_hz:.1f}", f"{r.thdn_db:+.1f}",
                  f"{r.energia_fundamental_pct:.1f}%",
                  "[green]limpo[/]" if r.limpo else "[red]DISTORCIDO[/]")
    console.print(t)
    console.print(f"  [dim]referência: 440,0 Hz. Pico longe disso = o "
                  f"dispositivo não tocou o que recebeu. Corte em "
                  f"{lb.LIMIAR_THDN_DB:.0f} dB.[/]\n")

    if pular_mixer:
        return

    limpos = [r for r in resultados if not r.erro and r.limpo]
    if not limpos:
        console.print("[yellow]3. perda_de_silaba pulada: nenhum candidato "
                      "passou na medida 2, e medir perda num caminho "
                      "distorcido não significa nada.[/]")
        return
    alvo = limpos[0]
    console.print(f"[bold]3. perda_de_silaba[/] — vão de {espera:.0f} s, "
                  f"depois 1000 ms de tom, em [cyan]{alvo.rotulo}[/]")
    console.print("  [yellow]Piso, não o C-F3-8.[/] [dim]O loopback capta o "
                  "endpoint, que fica ANTES do A2DP; a perda que motivou o "
                  "mixer acontece quando o link Bluetooth adormece, depois do "
                  "tap. Um OutputStream aberto já entrega silêncio ao endpoint "
                  "sem ninguém escrever, então as duas condições empatam por "
                  "construção. Serve para dizer que o problema NÃO é anterior "
                  "ao Bluetooth — não para autorizar mexer no mixer.[/]\n")
    t2 = Table("condição", "n", "chegou (ms)", "perdido (ms)")
    for com_mixer, nome in ((True, "com KeepAliveMixer"), (False, "sem mixer")):
        p = lb.perda_de_silaba(alvo.idx, alvo.canais, fone,
                               com_mixer=com_mixer, espera_s=espera,
                               repeticoes=repeticoes)
        if p.erro:
            t2.add_row(nome, "—", "—", f"[red]{p.erro[:40]}[/]")
            continue
        chegou = ", ".join(f"{c:.0f}" for c in p.capturado_ms)
        t2.add_row(nome, str(p.n), chegou, f"{p.perda_mediana_ms:.0f}")
    console.print(t2)
    console.print("  [dim]«perdido» = 1000 ms menos o que chegou ao endpoint. "
                  "Empate entre as duas linhas é o resultado esperado aqui, e "
                  "não é evidência a favor de remover o mixer.[/]")


def _candidatos_de_saida(sd, fone: str) -> list[tuple[int, int]]:
    """(índice, canais) por host API, para o mesmo fone.

    Mono E estéreo para cada um: a distorção medida em 2026-08-06 depende da
    contagem de canais, não só do host API, e testar só um dos dois esconde
    exatamente o achado.
    """
    alvo = fone.casefold()
    vistos: set[tuple[str, int]] = set()
    saida: list[tuple[int, int]] = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] < 1 or alvo not in d["name"].casefold():
            continue
        host = sd.query_hostapis(d["hostapi"])["name"]
        for canais in (1, 2):
            if canais <= d["max_output_channels"] and (host, canais) not in vistos:
                vistos.add((host, canais))
                saida.append((i, canais))
    return saida
