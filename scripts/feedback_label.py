"""Fase 7, bloco 4.2 — rotulagem do par (aluno, tutor), um par por vez.

Interativo. **Só o Bruno roda** — o mesmo motivo do `v3_label.py`: julgar se
a tutora corrigiu, perguntou, ou não fez nada é leitura de alemão, e medir a
precisão do detector contra um rótulo que eu mesmo inventaria seria medir a
minha impressão vestida de métrica (C-9).

    .venv\\Scripts\\python scripts\\feedback_label.py

**Retomável.** Grava a cada rótulo. Sair com `q` e voltar depois continua de
onde parou.

### A mesma disciplina do V-3: os números do modelo aparecem DEPOIS

O campo `_modelo_kind` já está no arquivo (gravado por `feedback_fixture.py`)
mas **não é mostrado** antes de você rotular — só na conferência, depois.
Mostrar antes tornaria a rotulagem uma concordância com o detector.

### Teclas

    r  recast          a tutora corrigiu implicitamente
    e  esclarecimento  a tutora pediu para reformular, sem corrigir
    n  nenhum          nem uma coisa nem outra
    d  marca/desmarca `duvida` neste par
    o  escrever uma nota
    s  pular (fica sem rótulo, volta na próxima rodada)
    v  voltar um par
    q  sair (o que foi rotulado está gravado)

Quando `kind=recast`, pede a categoria em seguida (lista fechada do
contrato).
"""

from __future__ import annotations

import pathlib
import re
import sys

import yaml
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt

ROOT = pathlib.Path(__file__).resolve().parent.parent
console = Console()

FIXTURE = ROOT / "baselines" / "feedback_movements" / "fixture.yaml"

CATEGORIAS = [
    "adjektivdeklination", "genus", "kasus_rektion", "wechselpraeposition",
    "praepositionalverb", "verbstellung", "konjunktiv", "genitiv",
    "kollokation", "modalpartikel", "konnektor", "register", "nominalstil",
    "wortstellung_information", "lexikalische_luecke", "umschreibung",
    "lusismus",
]

ROTULOS = {"r": "recast", "e": "esclarecimento", "n": "nenhum"}


def getkey() -> str:
    import msvcrt
    ch = msvcrt.getch()
    if ch in (b"\x00", b"\xe0"):
        msvcrt.getch()
        return ""
    if ch == b"\x03":
        raise KeyboardInterrupt
    try:
        return ch.decode("utf-8", "ignore").lower()
    except Exception:
        return ""


# --------------------------------------------------------------------------- #
# O YAML — editado por LINHA, não regravado por `yaml.dump` (mesmo motivo do
# `v3_label.py`: preservar o cabeçalho, que é a documentação do método).
# --------------------------------------------------------------------------- #

_RE_PAR = re.compile(r"^- session_id: (\d+)\s*$")
_RE_CAMPO = re.compile(
    r"^  (rotulo_humano_kind|rotulo_humano_category|duvida|nota):")


class Fixture:
    def __init__(self, caminho: pathlib.Path) -> None:
        self.caminho = caminho
        self.linhas = caminho.read_text(encoding="utf-8").splitlines(keepends=True)
        self.doc = yaml.safe_load(caminho.read_text(encoding="utf-8"))
        self.pos: dict[int, dict[str, int]] = {}
        atual = -1
        for n, linha in enumerate(self.linhas):
            m = _RE_PAR.match(linha)
            if m:
                atual += 1
                self.pos[atual] = {}
                continue
            m = _RE_CAMPO.match(linha)
            if m and atual >= 0:
                self.pos[atual][m.group(1)] = n

    @property
    def segmentos(self) -> list[dict]:
        return self.doc["segmentos"]

    def gravar(self, i: int, kind: str, category: str | None, duvida: bool,
               nota: str) -> None:
        alvo = self.pos[i]
        self.linhas[alvo["rotulo_humano_kind"]] = f"  rotulo_humano_kind: {kind}\n"
        cat_txt = category if category else "null"
        self.linhas[alvo["rotulo_humano_category"]] = (
            f"  rotulo_humano_category: {cat_txt}\n")
        self.linhas[alvo["duvida"]] = (
            f"  duvida: {'true' if duvida else 'false'}\n")
        if nota:
            limpa = nota.replace('"', "'").strip()
            self.linhas[alvo["nota"]] = f'  nota: "{limpa}"\n'
        self.caminho.write_text("".join(self.linhas), encoding="utf-8")
        seg = self.segmentos[i]
        seg["rotulo_humano_kind"] = kind
        seg["rotulo_humano_category"] = category
        seg["duvida"] = duvida


def mostrar(seg: dict, i: int, total: int, restantes: int) -> None:
    corpo = (
        f"[bold cyan]Aluno[/]\n  {seg['aluno_de']}\n\n"
        f"[bold magenta]Tutora[/]\n  {seg['tutor_de']}"
    )
    console.print(Panel(
        corpo,
        title=(f"sessão {seg['session_id']} · par {seg['pair_idx']} · "
               f"{i + 1}/{total} · faltam {restantes}"),
        border_style="cyan"))


def conferir(seg: dict, kind: str) -> None:
    modelo = seg.get("_modelo_kind")
    acordo = "concorda" if modelo == kind else "[yellow]DISCORDA[/]"
    console.print(f"  [dim]conferência ·[/] modelo disse "
                  f"[bold]{modelo or 'nenhum'}[/] → {acordo}\n")


def main() -> None:
    if not FIXTURE.exists():
        raise SystemExit(
            f"{FIXTURE} não existe.\nGere com: .venv\\Scripts\\python "
            f"scripts\\feedback_fixture.py --n 20")

    fx = Fixture(FIXTURE)
    segs = fx.segmentos

    def completo(s: dict) -> bool:
        return s.get("rotulo_humano_kind") is not None

    pendentes = [i for i, s in enumerate(segs) if not completo(s)]
    if not pendentes:
        console.print(f"[green]todos os {len(segs)} pares já estão "
                      f"rotulados.[/]")
        console.print("agora rode: [bold].venv\\Scripts\\python "
                      "scripts\\feedback_score.py[/]")
        return

    console.print(Panel(
        "[bold]r[/]ecast   [bold]e[/]sclarecimento   [bold]n[/]enhum\n"
        "[bold]d[/]úvida · [bold]o[/] nota · [bold]s[/]alta · "
        "[bold]v[/]olta · [bold]q[/]uit",
        title="Feedback movements — bloco 4.2", border_style="green"))
    console.print(f"[dim]{len(pendentes)} de {len(segs)} por rotular · "
                  f"grava a cada par[/]\n")

    k = 0
    while 0 <= k < len(pendentes):
        i = pendentes[k]
        seg = segs[i]
        mostrar(seg, i, len(segs), len(pendentes) - k - 1)

        duvida, nota = False, ""
        while True:
            console.print("  [dim]r/e/n · d dúvida · o nota · s salta · "
                          "v volta · q sai[/]", end="\r")
            tecla = getkey()
            console.print(" " * 60, end="\r")
            if tecla == "d":
                duvida = not duvida
                console.print(f"  dúvida: {'SIM' if duvida else 'não'}")
                continue
            if tecla == "o":
                nota = console.input("  nota: ").strip()
                continue
            if tecla in ("s", "v", "q"):
                break
            if tecla in ROTULOS:
                break
            tecla = ""

        if tecla == "q":
            break
        if tecla == "s":
            console.print("  [dim]saltado[/]\n")
            k += 1
            continue
        if tecla == "v":
            k = max(0, k - 1)
            continue

        kind = ROTULOS[tecla]
        category = None
        if kind == "recast":
            category = Prompt.ask("  categoria", choices=CATEGORIAS)

        fx.gravar(i, kind, category, duvida, nota)
        console.print(f"  [green]{kind}[/]"
                      + (f" · {category}" if category else "")
                      + ("  [yellow](dúvida)[/]" if duvida else ""))
        conferir(seg, kind)
        k += 1

    feitos = sum(1 for s in segs if completo(s))
    console.print(f"\n[green]{feitos} de {len(segs)} pares rotulados[/] "
                  f"em {FIXTURE}")
    if feitos < len(segs):
        console.print("retome com o mesmo comando.")
    else:
        console.print("agora rode: [bold].venv\\Scripts\\python "
                      "scripts\\feedback_score.py[/]")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[dim]interrompido — o que foi rotulado está gravado.[/]")
        sys.exit(130)
