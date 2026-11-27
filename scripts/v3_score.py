"""F3.0 / V-3 — precisão e recall dos candidatos a filtro, contra o rótulo humano.

Não escreve no banco, não chama API, roda quantas vezes se quiser:

    .venv\\Scripts\\python scripts\\v3_score.py

Lê `baselines/asr_hallucination/sessaoNNNNN.yaml` e responde a única pergunta que
justifica ter incomodado o ouvido do Bruno: **algum destes filtros separa
alucinação de fala real bem o bastante para virar corte automático?**

### Os três candidatos, e por que eles não são intercambiáveis

1. **`avg_logprob`** — estatística da **C2** (Groq). Já está em produção como
   desqualificador de transcrição, limiar -1,21. Prevê: a C2 alucinou.
2. **`pal/s`** — palavras da **C4** (Gemini verbatim) sobre a duração do WAV.
   Prevê: a C4 alucinou. É o eixo físico do F2.16 — ninguém fala 26 palavras
   por segundo.
3. **OU dos dois** — prevê: *este segmento está contaminado em alguma engine*.
   O rótulo verdadeiro correspondente é `rotulo_c2` alucinação **ou**
   `rotulo_c4` alucinação. É a pergunta certa para o caminho de card, onde o que
   importa é se dá para confiar no segmento, não em qual engine errou.

Medir o (1) contra o rótulo da C4, ou o (2) contra o da C2, daria número — e o
número seria lixo. Cada candidato é pontuado contra o rótulo da engine que ele
de fato julga.

### As duas leituras de `parcial`

`parcial` (parte real, parte inventada) não tem resposta óbvia, então saem as
duas colunas:

- **estrita** — só `alucinacao` conta como positivo. `parcial` vai para o lado
  da fala real. É a leitura conservadora do corte: cortar `parcial` seria jogar
  fora fala que existiu.
- **ampla** — `alucinacao` + `parcial` contam como positivo. É a leitura do
  caminho de card: um card construído sobre metade inventada é um card errado.

Se as duas leituras discordarem sobre qual limiar escolher, isso **é o
resultado** e vai para o fechamento assim — não se escolhe a que dá melhor
número.

### O que este script NÃO faz

Não escolhe limiar e não liga filtro nenhum. Ele produz a tabela; a decisão é do
Bruno, e o gate de `pal/s` no caminho de card é o bloco 8. C-9: heurística sem
taxa de erro medida não vira filtro — e agora a taxa existe, o que muda é que a
conversa passa a ser sobre número.
"""

from __future__ import annotations

import argparse
import pathlib

import yaml
from rich.console import Console
from rich.table import Table

ROOT = pathlib.Path(__file__).resolve().parent.parent
console = Console()

#: O limiar em produção mais dois vizinhos de cada lado. O -1,21 não é sagrado:
#: ele saiu de uma inspeção da sessão 6, não de uma otimização.
LIMIARES_LOGPROB = (-0.50, -0.80, -1.21, -1.60, -2.00)

#: Fala corrida de B2 fica em 2–3 pal/s; os 21 segmentos da sessão 6 sem nenhum
#: lema da agenda vão de 0,2 a 2,5. A varredura começa acima disso de propósito.
LIMIARES_PALS = (2.5, 3.0, 3.5, 4.0, 5.0, 6.0, 8.0)

#: Os dois contraexemplos duros do F2.7/F2.16. Aparecem sempre, mesmo que a
#: tabela agregada fique bonita — foram eles que motivaram a fixture.
DESTAQUES = (13, 14, 12, 15)


def _pr(vp: int, fp: int, fn: int) -> tuple[float | None, float | None]:
    prec = vp / (vp + fp) if (vp + fp) else None
    rec = vp / (vp + fn) if (vp + fn) else None
    return prec, rec


def _fmt(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


def avaliar(segs: list[dict], prever, positivo) -> dict:
    """Conta VP/FP/FN/VN. `prever(seg)->bool`, `positivo(seg)->bool|None`.

    `positivo` devolve None quando o segmento não tem rótulo para aquela engine
    — esses ficam de fora do denominador em vez de virar negativo por omissão.
    Contar não-rotulado como negativo é o jeito clássico de a precisão parecer
    melhor do que é.
    """
    vp = fp = fn = vn = 0
    for s in segs:
        real = positivo(s)
        if real is None:
            continue
        p = prever(s)
        if p and real:
            vp += 1
        elif p and not real:
            fp += 1
        elif not p and real:
            fn += 1
        else:
            vn += 1
    prec, rec = _pr(vp, fp, fn)
    return {"vp": vp, "fp": fp, "fn": fn, "vn": vn, "prec": prec, "rec": rec,
            "corta": vp + fp, "n": vp + fp + fn + vn}


def _rot(seg: dict, engine: str, ampla: bool) -> bool | None:
    r = seg.get(f"rotulo_{engine}")
    if not r:
        return None
    return r in (("alucinacao", "parcial") if ampla else ("alucinacao",))


def _ou(seg: dict, ampla: bool) -> bool | None:
    a, b = _rot(seg, "c2", ampla), _rot(seg, "c4", ampla)
    if a is None or b is None:
        return None
    return a or b


def linha(tab: Table, nome: str, segs: list[dict], prever, engine_rotulo,
          total: int) -> None:
    est = avaliar(segs, prever, lambda s: engine_rotulo(s, False))
    amp = avaliar(segs, prever, lambda s: engine_rotulo(s, True))
    tab.add_row(
        nome,
        f"{est['corta']}/{total}",
        _fmt(est["prec"]), _fmt(est["rec"]),
        _fmt(amp["prec"]), _fmt(amp["rec"]),
        f"{est['fn']}", f"{est['fp']}",
    )


def cabecalho(titulo: str, sub: str) -> Table:
    t = Table(title=f"{titulo}\n[dim]{sub}[/]", title_justify="left")
    t.add_column("limiar", justify="right")
    t.add_column("corta", justify="right")
    t.add_column("prec.\nestrita", justify="right")
    t.add_column("recall\nestrito", justify="right")
    t.add_column("prec.\nampla", justify="right")
    t.add_column("recall\namplo", justify="right")
    t.add_column("FN\nestr.", justify="right")
    t.add_column("FP\nestr.", justify="right")
    return t


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--session", type=int, default=6)
    ap.add_argument("--fixture", type=pathlib.Path, default=None)
    args = ap.parse_args()

    caminho = args.fixture or (ROOT / "baselines" / "asr_hallucination" /
                               f"sessao{args.session:05d}.yaml")
    if not caminho.exists():
        raise SystemExit(f"{caminho} não existe. Gere e rotule primeiro.")

    doc = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    segs = doc["segmentos"]
    total = len(segs)

    faltam = [s["seg"] for s in segs
              if not (s.get("rotulo_c2") and s.get("rotulo_c4"))]
    if faltam:
        console.print(f"[yellow]{len(faltam)} de {total} segmentos ainda sem "
                      f"os dois rótulos: {faltam}[/]")
        console.print("Rode: [bold].venv\\Scripts\\python scripts\\v3_label.py "
                      f"--session {args.session}[/]")
        console.print("\n[dim]A tabela abaixo sai mesmo assim, sobre os "
                      "rotulados — mas com n parcial ela NÃO decide limiar. "
                      "C-9 continua valendo.[/]\n")

    console.print(f"[dim]fixture {caminho.name} · gerada {doc.get('gerado_em')} "
                  f"· commit {doc.get('commit')} · {total} segmentos[/]\n")

    # --- distribuição do rótulo ------------------------------------------- #
    d = Table(title="O que o Bruno ouviu", title_justify="left")
    d.add_column("engine")
    for c in ("fala_real", "parcial", "alucinacao", "sem rótulo"):
        d.add_column(c, justify="right")
    for eng, nome in (("c2", "C2 Groq"), ("c4", "C4 Gemini verbatim")):
        cont = {k: 0 for k in ("fala_real", "parcial", "alucinacao", None)}
        for s in segs:
            cont[s.get(f"rotulo_{eng}") or None] += 1
        d.add_row(nome, *(str(cont[k]) for k in
                          ("fala_real", "parcial", "alucinacao", None)))
    console.print(d)
    duvidosos = [s["seg"] for s in segs if s.get("duvida")]
    console.print(f"\n[dim]marcados `duvida` pelo Bruno: {len(duvidosos)} "
                  f"{duvidosos or ''} — são o denominador que impede a "
                  f"precisão de parecer melhor do que é[/]\n")

    # --- candidato 1: avg_logprob, contra o rótulo da C2 ------------------- #
    t1 = cabecalho("Candidato 1 — `avg_logprob` sozinho",
                   "estatística da C2, pontuada contra `rotulo_c2`. "
                   "-1,21 é o limiar em produção hoje.")
    for lim in LIMIARES_LOGPROB:
        nome = f"<= {lim:.2f}" + ("  <- atual" if lim == -1.21 else "")
        linha(t1, nome, segs,
              lambda s, L=lim: (s["_avg_logprob"] is not None
                                and s["_avg_logprob"] <= L),
              lambda s, a: _rot(s, "c2", a), total)
    console.print(t1, "\n")

    # --- candidato 2: pal/s, contra o rótulo da C4 ------------------------- #
    t2 = cabecalho("Candidato 2 — `pal/s` sozinho",
                   "palavras da C4 sobre a duração do WAV, pontuada contra "
                   "`rotulo_c4`. Hoje MOSTRA, não filtra.")
    for lim in LIMIARES_PALS:
        linha(t2, f">= {lim:.1f}", segs,
              lambda s, L=lim: (s["_pal_s_c4"] is not None
                                and s["_pal_s_c4"] >= L),
              lambda s, a: _rot(s, "c4", a), total)
    console.print(t2, "\n")

    # --- candidato 3: OU --------------------------------------------------- #
    t3 = cabecalho("Candidato 3 — os dois por OU",
                   "prevê «segmento contaminado em alguma engine», pontuado "
                   "contra `rotulo_c2` OU `rotulo_c4`.")
    for lp in (-1.21, -0.80):
        for ps in (3.0, 4.0, 5.0):
            linha(t3, f"<={lp:.2f} ou >={ps:.1f}", segs,
                  lambda s, L=lp, P=ps: (
                      (s["_avg_logprob"] is not None and s["_avg_logprob"] <= L)
                      or (s["_pal_s_c4"] is not None and s["_pal_s_c4"] >= P)),
                  _ou, total)
    console.print(t3, "\n")

    # --- os contraexemplos duros, um por um -------------------------------- #
    console.print("[bold]Os contraexemplos que motivaram a fixture[/]")
    console.print("[dim]Se o rótulo do Bruno os confirmar como alucinação, "
                  "nenhum `avg_logprob` razoável os pega — foi por isso que a "
                  "fixture existiu.[/]")
    dt = Table()
    for c in ("seg", "texto C2", "rótulo C2", "logprob", "pal/s C4",
              "rótulo C4", "pego pelo atual?"):
        dt.add_column(c, justify="left" if "texto" in c else "right")
    for n in DESTAQUES:
        s = next((x for x in segs if x["seg"] == n), None)
        if s is None:
            continue
        dt.add_row(
            str(n), (s["c2_texto"] or "—")[:34],
            s.get("rotulo_c2") or "[yellow]sem rótulo[/]",
            f"{s['_avg_logprob']}", f"{s['_pal_s_c4']}",
            s.get("rotulo_c4") or "[yellow]sem rótulo[/]",
            "SIM" if s["_marcado_pelo_filtro"] else "[yellow]não[/]")
    console.print(dt)

    console.print("\n[dim]Nada aqui liga filtro nenhum. A tabela é o insumo da "
                  "decisão do bloco 8, e a decisão é do Bruno (C-9).[/]")


if __name__ == "__main__":
    main()
