"""`tutor eval` — avaliação batch da sessão. F1.5/F1.7.

`--dry-run` mostra quantas chamadas de API a rodada vai gastar **antes** de
gastar. Isso não é conveniência: o free tier do Gemini é 500 RPD, a Live API não
expõe `countTokens`, e o teto só se descobre batendo nele. Saber que uma sessão
de 10 minutos custa N chamadas é o que diz quantas sessões cabem no dia.
"""

from __future__ import annotations

import pathlib

import typer
from rich.console import Console
from rich.table import Table

from tutor.config import get_settings
from tutor.state import db

app = typer.Typer(no_args_is_help=True, help="Avaliação batch (Fase 1).")
console = Console()


def _con():
    settings = get_settings()
    con = db.connect(settings.db_path)
    db.migrate(con, settings.migrations_dir)
    return settings, con


def _tmp(settings, session_id: int) -> pathlib.Path:
    """Os recortes ficam ao lado do áudio da sessão, não em `%TEMP%`.

    Assim `eval run` é reexecutável e auditável: dá para ouvir exatamente o
    pedaço que a engine ouviu quando um veredito parecer estranho.
    """
    return settings.sessions_dir / f"{session_id:05d}" / "segments"


@app.command("run")
def eval_run(
    session_id: int = typer.Option(..., "--session", "-s"),
    dry_run: bool = typer.Option(
        False, "--dry-run",
        help="Só conta as chamadas de API. Não gasta cota, não escreve nada."),
    sem_recast: bool = typer.Option(
        False, "--sem-recast",
        help="Pula o detector de recast (que é aproximado e custa 1 chamada/12 pares)."),
) -> None:
    """Avalia a sessão sobre o ÁUDIO BRUTO (D-3). Nunca em tempo real."""
    from tutor.evaluator import runner

    settings, con = _con()
    try:
        if dry_run:
            o = runner.orcar(con, session_id, settings,
                             tmp=_tmp(settings, session_id))
            _print_orcamento(o)
            _print_congelados(con, session_id)
            return
        res = runner.avaliar(con, session_id, settings,
                             tmp=_tmp(settings, session_id),
                             com_recast=not sem_recast)
    except ValueError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(1) from exc

    _print_resultado(res, settings, session_id)


def _print_orcamento(o) -> None:
    console.print(
        f"\n[bold]{o.n_segmentos} segmentos[/] de fala "
        f"({o.fala_s:.0f}s dos {o.audio_s:.0f}s gravados)")
    if o.n_descartados:
        console.print(f"  [dim]{o.n_descartados} descartados por serem curtos "
                      "demais para dar contexto a qualquer engine[/]")
    t = Table("provedor", "chamadas", "por quê")
    t.add_row("Gemini", str(o.chamadas_gemini),
              "1 por segmento (transcreve E julga no mesmo turno, I-1) + recast")
    t.add_row("Groq", str(o.chamadas_groq), "1 por segmento (C2)")
    console.print(t)
    console.print(f"  {o.n_pares_recast} pares para o detector de recast")
    console.print("\n[dim]nada foi gasto. Rode sem --dry-run para valer.[/]")


def _print_congelados(con, session_id: int) -> None:
    """F5.14 — o que reavaliar MOVE além do veredito, antes de gastar cota.

    A pergunta é do §8.5 do fechamento parcial, e ela é barata aqui e cara
    depois: em 2026-08-08 eu previ duas baixas, houve três, e a quarta
    (`lt_matches`) só apareceu quando alguém foi procurar.
    """
    from tutor.evaluator import congelados

    console.print("\n[bold]o que mais foi congelado a partir do transcript "
                  "desta sessão[/] (F5.14)")
    t = Table("dependente", "n", "o que acontece com ele")
    for d, n in congelados.inventario(con, session_id):
        rotulo = {"religado": "[green]religado[/]", "apagado": "[dim]apagado[/]",
                  "marcado": "[yellow]sobrevive DEFASADO[/]",
                  "fora_do_banco": "[yellow]fora do banco[/]"}[d.tratamento]
        t.add_row(d.nome, "—" if n is None else str(n), rotulo)
    console.print(t)
    console.print("[dim]Detalhe e história de cada um: "
                  "`tutor/evaluator/congelados.py`. Grave o snapshot ANTES "
                  "(baselines/error_events/) — ele é o único caminho de volta.[/]")


def _print_resultado(res, settings, session_id: int) -> None:
    console.print(f"\n[bold]sessão {res.session_id} avaliada.[/]")
    console.print(f"  {res.n_segmentos} segmentos · {res.n_transcripts} transcrições "
                  f"· {res.n_divergencias} divergências (I-3)")
    console.print(f"  {res.n_erros} erros gravados"
                  + (f", dos quais [yellow]{res.n_erros_suprimidos} de morfologia "
                     "sem concordância entre engines[/] (I-2: viram sinal de "
                     "confiança baixa, não correção)" if res.n_erros_suprimidos else ""))
    if res.n_invalidos:
        console.print(f"  [yellow]{res.n_invalidos} avaliações inválidas[/] "
                      "gravadas com o motivo — veja `evaluations.validation_error`")
    if res.usou_fallback_c3:
        console.print("  [yellow]a Groq não respondeu em algum segmento: caiu para "
                      "faster-whisper (C3).[/] É fallback de DISPONIBILIDADE, não de "
                      "qualidade — 25% contra 50% em morfologia. As linhas estão "
                      "marcadas `is_fallback=1`.")
    console.print(f"  chamadas: Gemini {res.chamadas_gemini} · Groq {res.chamadas_groq}")

    if res.recast is not None:
        console.print(
            f"\n  recasts: [bold]{res.recast.n_recasts}[/] em {res.recast.n_pares} "
            f"pares · [yellow]{res.recast.n_ambiguos} ambíguos[/]")
        console.print("  [yellow]MÉTRICA APROXIMADA[/] — o detector de recast não foi "
                      "medido. Ver o relatório.")

    # F5.29 — o veredito de gramática, que esta sessão fecha para as ANTERIORES.
    # Impresso mesmo vazio quando havia bloco pendente: «nenhum fechado» é
    # informação, e foi a ausência dela que deixou o eixo parado uma fase.
    for v in getattr(res, "vereditos", []):
        console.print(
            f"\n  veredito de gramática: o bloco de `{v['categoria']}` da "
            f"sessão {v['bloco_de']} está [bold]{v['verdict']}[/] — "
            f"{v['n_erros_depois']} erro(s) da categoria nesta sessão")
        console.print("  [dim]vem da sessão SEGUINTE de propósito: julgar na "
                      "mesma mede eco, não retenção.[/]")

    # F5.12/F5.13 — o que a reavaliação MOVEU fora do veredito. Impresso sempre
    # que houver algo, e não só quando dá certo: a §8.5 do fechamento parcial
    # existe porque uma baixa não prevista só apareceu num teste, dias depois.
    if res.fatos_religados or res.fatos_sem_ancora:
        console.print(f"\n  memória: {res.fatos_religados} fato(s) reancorado(s) "
                      "pela chave natural do transcript")
        if res.fatos_sem_ancora:
            console.print(
                f"  [yellow]{len(res.fatos_sem_ancora)} fato(s) sem âncora[/]: a "
                "segmentação nova não tem o mesmo segmento. Âncora chutada seria "
                "a I-1 afirmando procedência falsa — ver `tutor memory list`.")


    lv = res.live_vs_c2
    if lv.get("comparavel"):
        console.print(f"\n  Live × Groq C2: {lv['n_divergencias']} divergências em "
                      f"{lv['palavras_live']} palavras")
        console.print("  [dim]mede quanto o ASR do Google normaliza — NÃO mede o "
                      "tutor: o transcript não está no caminho de percepção do "
                      "modelo.[/]")


@app.command("divergences")
def eval_divergences(
    session_id: int = typer.Option(..., "--session", "-s"),
    limit: int = typer.Option(40, "--limit", "-n"),
) -> None:
    """I-3: onde as duas engines discordaram. O sinal de pronúncia.

    Nada aqui é categoria de pronúncia — ela não existe ainda, de propósito.
    Isto é para acumular e olhar.
    """
    _, con = _con()
    linhas = list(con.execute(
        """SELECT segment_idx, span_a, span_b, kind, token_index
             FROM asr_divergences WHERE session_id=?
            ORDER BY segment_idx, token_index LIMIT ?""", (session_id, limit)))
    if not linhas:
        console.print(f"nenhuma divergência gravada para a sessão {session_id}. "
                      "Ela já foi avaliada? (`tutor eval run --session ...`)")
        return

    t = Table("seg", "tipo", "Groq C2", "Gemini C4")
    for r in linhas:
        t.add_row(str(r["segment_idx"]), r["kind"],
                  r["span_a"] or "[dim](nada)[/]",
                  r["span_b"] or "[dim](nada)[/]")
    console.print(t)
    console.print("[dim]Contexto conhecido: R inicial vira H (Regelkreis → "
                  "Hägelkreis); R em cluster sobrevive.[/]")


@app.command("recasts")
def eval_recasts(
    session_id: int = typer.Option(..., "--session", "-s"),
) -> None:
    """Precisão/recall dos recasts ao vivo, por grupo de erro.

    O rótulo de aproximada aparece antes da tabela, sempre. Não é formalidade:
    métrica aproximada sem rótulo vira número duro por hábito na terceira vez
    que alguém a lê.
    """
    settings, con = _con()
    caminho = settings.sessions_dir / f"{session_id:05d}" / "recasts.md"
    if not caminho.exists():
        console.print(
            f"[yellow]nenhum relatório de recast para a sessão {session_id}.[/]\n"
            "Rode `tutor eval run --session ...` sem `--sem-recast`.")
        raise typer.Exit(1)
    console.print(caminho.read_text(encoding="utf-8"))


@app.command("languagetool")
def eval_languagetool(
    session_id: int = typer.Option(..., "--session", "-s"),
    url: str = typer.Option(None, "--url", help="sobrepõe LANGUAGETOOL_URL"),
    regras: bool = typer.Option(
        False, "--regras",
        help="lista as regras NÃO mapeadas por frequência — o trabalho do YAML"),
) -> None:
    """Etapa 1 do §9: LanguageTool sobre o verbatim. Batch, nunca no loop (C-F3-9).

    Roda sobre o transcript **verbatim** do avaliador, um segmento por vez —
    nunca sobre `text_live`, que é índice (D-2), e nunca sobre a sessão colada,
    porque offset sobre texto concatenado não volta para o áudio.

    O determinismo do LanguageTool é sobre o TEXTO, não sobre o áudio: um
    apontamento sobre palavra que o Whisper inventou é um erro fantasma. Por
    isso ele preenche `source` e nunca `confidence_tier` — I-2 continua
    exigindo `engines_agree=1` para morfologia.
    """
    from tutor.evaluator import languagetool as lt

    settings, con = _con()
    alvo = url or settings.languagetool_url

    # F5.14 — o aviso vem ANTES, porque a alternativa é ler 50 apontamentos
    # cujos offsets recortam outro texto sem nada na tela sugerindo desconfiar.
    n_def = con.execute(
        "SELECT count(*) FROM lt_matches WHERE session_id=? AND "
        "defasado_em IS NOT NULL", (session_id,)).fetchone()[0]
    if n_def:
        console.print(
            f"[bold yellow]{n_def} apontamento(s) desta sessão estão "
            "DEFASADOS.[/]\n[dim]O transcript sob eles foi substituído por uma "
            "reavaliação depois que foram gravados: `trecho` e `offset_chars` "
            "recortam um texto que já não está no banco. Esta execução os "
            "substitui, e custa zero cota — o LanguageTool é local.[/]\n")

    try:
        mapa = lt.carregar_mapa(settings.lt_mapping_path)
    except (ValueError, OSError) as exc:
        console.print(f"[red]mapa inválido:[/] {exc}")
        raise typer.Exit(1)

    # F5.14 — `config_label` entra no SELECT porque ele entra na gravação. O
    # `GROUP BY` continua escolhendo uma linha por segmento; o que muda é que
    # agora fica registrado QUAL, e a defasagem de offset passa a ser
    # verificável em vez de estimada por substring.
    segmentos = con.execute(
        """SELECT segment_idx, text, config_label FROM asr_transcripts
            WHERE session_id = ? AND is_fallback = 0 AND excluded_reason IS NULL
            GROUP BY segment_idx ORDER BY segment_idx""", (session_id,)).fetchall()
    if not segmentos:
        console.print(
            f"[yellow]sessão {session_id} não tem transcript verbatim.[/]\n"
            "Rode `tutor eval run --session ...` primeiro: o LanguageTool é a "
            "etapa 1 do §9 sobre o verbatim, e sem verbatim não há o que checar.")
        raise typer.Exit(1)

    con.execute("DELETE FROM lt_matches WHERE session_id = ?", (session_id,))
    todos: list[tuple[lt.Match, str | None, str | None]] = []
    try:
        for r in segmentos:
            achados = lt.verificar(r["text"], url=alvo,
                                   idioma=settings.languagetool_language)
            triado = [(m, *mapa.mapear(m)) for m in achados]
            lt.salvar(con, session_id, r["segment_idx"], triado,
                      config_label=r["config_label"], texto=r["text"])
            todos += triado
    except lt.LanguageToolIndisponivel as exc:
        con.rollback()
        console.print(f"[yellow]LanguageTool indisponível.[/]\n{exc}\n")
        console.print("[dim]Para subir um local (LGPL, custo zero): o "
                      "LanguageTool 6.x exige Java 17+, e o Java desta "
                      "máquina é 1.8.0_212. Ver o relatório do bloco 6.[/]")
        raise typer.Exit(2)
    con.commit()

    trechos_llm = [
        r["evidence_de"] for r in con.execute(
            "SELECT evidence_de FROM error_events WHERE session_id=?",
            (session_id,))]
    s = lt.comparar(todos, trechos_llm)

    console.print(f"[bold]LanguageTool · sessão {session_id}[/] "
                  f"[dim]({len(segmentos)} segmentos, {alvo})[/]\n")
    t = Table("o quê", "n")
    t.add_row("achados totais", str(len(todos)))
    t.add_row("mapeados no §7", str(s.n_lt))
    t.add_row("excluídos como ruído", str(s.excluidos))
    t.add_row("[yellow]sem entrada no YAML[/]", str(s.nao_mapeados))
    console.print(t)

    console.print("\n[bold]sobreposição com o avaliador[/] "
                  "[dim](a pergunta da variância)[/]")
    t2 = Table("fonte", "n")
    t2.add_row("só LanguageTool", str(s.so_lt))
    t2.add_row("ambos", str(s.n_ambos))
    t2.add_row("só avaliador (LLM)", str(s.so_llm))
    console.print(t2)
    console.print(f"  Jaccard: "
                  f"{f'{s.jaccard:.2f}' if s.jaccard is not None else '—'}")
    console.print("  [dim]casamento por TRECHO, não por categoria: as duas "
                  "fontes classificam diferente, e concordar sobre ONDE está "
                  "o erro é a pergunta mais informativa. Exigir igualdade de "
                  "trecho daria zero — foi o erro que o F2.11 já cometeu.[/]")
    console.print("  [dim]se os dois acharem sempre o mesmo, o LT é redundante "
                  "e só encarece o prompt do §9; se nunca, um dos dois está "
                  "olhando para outro lugar.[/]")

    if regras:
        nao = lt.regras_nao_mapeadas(todos)
        if not nao:
            console.print("\n[green]nenhuma regra sem entrada no YAML.[/]")
            return
        t3 = Table("rule_id", "categoria LT", "n",
                   title="regras sem entrada em `config/languagetool_mapping.yaml`")
        for rid, cat, n in nao:
            t3.add_row(rid, cat, str(n))
        console.print(t3)
        console.print("[dim]Nem toda linha vira entrada: a taxonomia do §7 é "
                      "fechada e enviesada para B2→C1. Concordância "
                      "sujeito-verbo é A1/A2 e NÃO deve ser mapeada — não ter "
                      "para onde ir é o resultado certo.[/]")
