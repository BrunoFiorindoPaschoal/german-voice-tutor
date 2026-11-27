"""`tutor latency` — F3.1. Lê o que foi medido; não mede e não otimiza nada.

    tutor latency report              a última rodada
    tutor latency report --session 7  a última rodada daquela sessão
    tutor latency report --json       a mesma coisa, citável fora do terminal
    tutor latency runs                o que existe medido
    tutor latency compare 1 2         C-F3-12: as duas são comparáveis?

O relatório é o comando único que o C-F3-3 exige: qualquer número de latência
que este projeto citar sai daqui, com commit e configuração ao lado.
"""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

from tutor.config import get_settings
from tutor.session import latency as lat
from tutor.state import db

app = typer.Typer(no_args_is_help=True, help="Latência do loop de voz (Fase 3).")
console = Console()


def _con():
    settings = get_settings()
    con = db.connect(settings.db_path)
    db.migrate(con, settings.migrations_dir)
    return settings, con


def _ms(x: float | None) -> str:
    return "—" if x is None else f"{x:.0f}"


@app.command("runs")
def latency_runs(limit: int = typer.Option(20, "--limit", "-n")) -> None:
    """Rodadas medidas, da mais nova para a mais velha."""
    _, con = _con()
    t = Table("run", "sessão", "commit", "modelo", "voz", "saída",
              "host API saída", "ciclos", title="rodadas de latência")
    for r in con.execute(
        """SELECT r.*, (SELECT COUNT(DISTINCT cycle_idx) FROM latency_marks m
                         WHERE m.run_id = r.id) AS ciclos
             FROM latency_runs r ORDER BY r.id DESC LIMIT ?""", (limit,)
    ):
        t.add_row(str(r["id"]), str(r["session_id"]), r["git_commit"] or "—",
                  (r["model"] or "—")[-28:], r["voice"] or "—",
                  (r["out_device"] or "—")[:22], r["out_host_api"] or "—",
                  str(r["ciclos"]))
    console.print(t)
    console.print("[dim]C-F3-12: rodadas com config diferente NÃO se comparam. "
                  "`tutor latency compare A B` responde se dá.[/]")


@app.command("compare")
def latency_compare(a: int = typer.Argument(...), b: int = typer.Argument(...)) -> None:
    """As duas rodadas são comparáveis? (C-F3-12, em código.)"""
    _, con = _con()
    ra, rb = lat.carregar_run(con, a), lat.carregar_run(con, b)
    pode, difs = lat.comparaveis(ra, rb)
    if pode:
        console.print(f"[green]comparáveis[/] — run {a} e run {b} rodaram na "
                      "mesma configuração.")
        return
    console.print(f"[bold red]NÃO comparáveis.[/] {len(difs)} campo(s) mudaram "
                  "entre as duas rodadas:")
    t = Table("campo", f"run {a}", f"run {b}")
    for k in difs:
        t.add_row(k, str(ra.get(k)), str(rb.get(k)))
    console.print(t)
    console.print("\n[dim]C-F3-12: trocar modelo, voz, taxa, dispositivo ou "
                  "provider invalida o baseline. Re-meça o baseline inteiro "
                  "antes de comparar — não existe comparação entre configs "
                  "diferentes.[/]")


@app.command("proxy")
def latency_proxy(
    session: int = typer.Option(..., "--session", "-s"),
) -> None:
    """Latência APROXIMADA de uma sessão anterior ao F3.1. Não é a medida.

    Existe para responder, sem gastar sessão nova, qual parcela domina. Os
    quatro limites estão impressos abaixo da tabela e no docstring de
    `tutor/session/latency.py` — este número não substitui `latency report` e
    não entra em baseline nenhum.
    """
    _, con = _con()
    pares = lat.proxy_pre_instrumentacao(con, session)
    if not pares:
        console.print(f"[yellow]sessão {session}: sem par (segmento de VAD, "
                      "turno da tutora) para aproximar.[/]")
        raise typer.Exit(1)

    vals = sorted(p[2] for p in pares)
    t = Table("fim de fala (ms)", "1º texto da tutora (ms)", "delta (ms)",
              title=f"sessão {session} — APROXIMAÇÃO, não medição",
              title_justify="left")
    for a, b, d in pares:
        t.add_row(str(a), str(b), f"[bold]{d}[/]")
    console.print(t)
    console.print(f"  n={len(vals)} · mediana [bold]{lat._quantil(vals, 0.5):.0f}[/] "
                  f"ms · p90 {lat._quantil(vals, 0.9):.0f} ms · "
                  f"min {vals[0]} · max {vals[-1]}")
    console.print(
        "\n[yellow]Os quatro limites, e eles são grandes:[/]\n"
        "  1. o âncora do fim é o TEXTO da tutora, não o áudio dela — o "
        "transcript vem em mensagem separada e o sinal do viés é desconhecido;\n"
        "  2. a fila de saída não está aqui, e o buffer do dispositivo menos "
        "ainda;\n"
        "  3. o casamento é heurístico: o último segmento de VAD antes do turno "
        "pode ser uma rajada isolada, não o fim da fala;\n"
        "  4. n é o número de turnos da tutora — minúsculo.\n"
        "[dim]Serve para saber qual parcela domina antes de gastar sessão. "
        "Não entra em baseline e não se cita como latência medida.[/]")


@app.command("report")
def latency_report(
    session: int | None = typer.Option(None, "--session", "-s",
                                       help="a última rodada daquela sessão"),
    run: int | None = typer.Option(None, "--run", help="uma rodada específica"),
    saida_json: bool = typer.Option(False, "--json",
                                    help="JSON, para citar fora do terminal"),
) -> None:
    """Latência DECOMPOSTA por etapa, com mediana, p90 e n (C-F3-4)."""
    _, con = _con()
    r = (lat.carregar_run(con, run) if run is not None
         else lat.ultimo_run(con, session))
    if r is None:
        alvo = f"a sessão {session}" if session else "nenhuma sessão"
        console.print(f"[yellow]sem latência medida para {alvo}.[/]")
        console.print("[dim]A instrumentação entrou no F3.1: só sessões "
                      "rodadas a partir dela têm marcas. Rode "
                      "`tutor session run`.[/]")
        raise typer.Exit(1)

    if saida_json:
        console.print_json(lat.dump(con, r["id"]))
        return

    cic = lat.ciclos(con, r["id"])
    dists = lat.distribuicoes(cic)

    console.print(f"[bold]run {r['id']}[/] · sessão {r['session_id']} · "
                  f"commit [cyan]{r['git_commit'] or '—'}[/] · "
                  f"{len(cic)} ciclos")
    console.print(f"  modelo [cyan]{r['model']}[/] · voz [cyan]{r['voice']}[/] "
                  f"· {r['language']}")
    console.print(f"  entrada  {r['in_device']} via [cyan]{r['in_host_api']}[/] "
                  f"@ {r['in_sample_rate']} Hz -> pipeline "
                  f"{r['pipeline_sample_rate']} Hz")
    console.print(f"  saída    {r['out_device']} via [cyan]{r['out_host_api']}[/] "
                  f"@ {r['out_sample_rate']} Hz · KeepAliveMixer "
                  f"{'ligado' if r['keepalive_mixer'] else 'DESLIGADO'}")
    console.print(f"  Silero local: start {r['vad_start_secs']}s · stop "
                  f"{r['vad_stop_secs']}s · confiança {r['vad_confidence']}")
    if r["server_vad"]:
        console.print(
            "  [yellow]fim de turno decidido pelo VAD do SERVIDOR[/] — o Silero "
            "local é observador, não gatilho (ver migration 0014)")
    console.print()

    t = Table("etapa", "n", "mediana", "p90", "min", "max",
              title="latência decomposta, em ms", title_justify="left")
    doc = {nome: expl for nome, _, _, expl in lat.ETAPAS}
    for d in dists:
        t.add_row(d.nome, str(d.n), _ms(d.mediana), _ms(d.p90),
                  _ms(d.minimo), _ms(d.maximo))
    console.print(t)
    for d in dists:
        console.print(f"  [dim]{d.nome}: {doc[d.nome]}[/]")
    console.print()

    orc = lat.orcamento(dists)
    o = Table("parcela", "mediana (ms)", "n",
              title=f"orçamento contra o alvo de {orc['alvo_ms']} ms — "
                    "voz a voz", title_justify="left")
    for p in orc["parcelas"]:
        o.add_row(p["nome"], _ms(p["mediana_ms"]), str(p["n"]))
    nm = orc["nao_medido"]
    o.add_row(nm["nome"], "[yellow]NÃO MEDIDA[/]", "—")
    o.add_row("[bold]soma das parcelas medidas[/]",
              f"[bold]{_ms(orc['soma_das_medianas_ms'])}[/]", "")
    console.print(o)
    console.print(f"  [dim]{nm['nome']}: {nm['o_que_e']} "
                  f"Mede-se no {nm['onde_se_mede']}.[/]")
    console.print(f"  [dim]mediana do total medido ponta a ponta: "
                  f"{_ms(orc['mediana_do_total_ms'])} ms (n={orc['n_total']}). "
                  "Difere da soma acima porque mediana não é aditiva — as duas "
                  "aparecem para que a diferença seja vista, não escolhida.[/]")

    soma = orc["soma_das_medianas_ms"]
    if soma is not None and orc["n_total"]:
        folga = orc["alvo_ms"] - soma
        cor = "green" if folga > 0 else "red"
        console.print(f"\n  [{cor}]folga para o alvo: {folga:+.0f} ms[/] — e ela "
                      "ainda tem de pagar o buffer do dispositivo, que não "
                      "está medido.")
    console.print("\n[dim]Este comando MEDE. Nenhuma otimização foi aplicada no "
                  "F3.1, por desenho: o C-F3-5 exige as três contra-regressões "
                  "do bloco 2 antes e depois de qualquer ganho.[/]")
