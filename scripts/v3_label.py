"""F3.0 / V-3 — rotulagem da fixture de alucinação do ASR, um clipe por vez.

Interativo. **Só o Bruno roda**, no PowerShell, porque o instrumento aqui é o
ouvido dele e não tem substituto: o `avg_logprob` e o `pal/s` são candidatos a
filtro, e medir a precisão deles contra um rótulo que eu mesmo inventei seria
medir a minha impressão vestida de métrica (C-9).

    .venv\\Scripts\\python scripts\\v3_label.py --session 6

**Retomável.** Grava no YAML a cada rótulo, não no fim. Sair no segmento 12 com
`q` e voltar depois continua do 12. Nada se perde num Ctrl-C.

### As duas decisões de método que este script materializa

**1. Os números aparecem DEPOIS, nunca antes.** Você pediu que o comando
mostrasse `avg_logprob`, `pal/s` e duração. Ele mostra — como *conferência*,
depois de gravar o rótulo. Mostrar antes tornaria a rotulagem uma concordância
com o filtro, e a precisão medida em cima disso seria circular: o filtro
acertaria por construção. A duração aparece antes porque você a ouve de
qualquer jeito ao tocar o clipe; ela não é informação nova.

**2. A saída NÃO usa WASAPI.** Medido de ouvido em 2026-08-05: mesmo fone, mesmo
arquivo, mesma taxa, sob MME sai limpo e sob WASAPI sai distorcido a ponto de
não se entender — e o PortAudio não avisa em nenhum dos dois. Rotular alucinação
ouvindo áudio distorcido envenenaria a fixture inteira, e o erro seria invisível.
Por isso este script importa `PREFERENCIA_HOST_API_OUT` de `tutor/voice/devices.py`
em vez de resolver o dispositivo por conta própria. O `resolve_device()` do
`record_regression.py` prefere WASAPI **também na saída** — para gravar frase
lida isso não importava; aqui importaria.

### São dois rótulos por clipe, um por engine

Você ouve uma vez e julga dois textos. Não é redundância: `avg_logprob` é
estatística da **C2** e `pal/s` alto é sintoma da **C4**, e no mesmo clipe as
duas erram de formas opostas. No seg15, a C2 diz `"Schreibe Häsitationen"` (eco
do prompt, 2 palavras) e a C4 diz 43 palavras em 2,42 s. Um rótulo só tornaria
a precisão de um dos dois filtros incalculável.

### Teclas

    f  fala_real     o texto daquela engine corresponde ao que você ouve
    a  alucinacao    o texto é invenção: eco do prompt, "Vielen Dank", legenda
    p  parcial       parte corresponde, parte é invenção
    ESPAÇO           tocar de novo
    d  marca/desmarca `duvida` neste segmento
    n  escrever uma nota
    s  pular (fica sem rótulo, volta na próxima rodada)
    v  voltar um segmento
    q  sair (o que foi rotulado está gravado)
"""

from __future__ import annotations

import argparse
import msvcrt
import pathlib
import re
import sys

import numpy as np
import sounddevice as sd
import soundfile as sf
import soxr
import yaml
from rich.console import Console
from rich.panel import Panel

from tutor.voice.devices import PREFERENCIA_HOST_API_OUT

ROOT = pathlib.Path(__file__).resolve().parent.parent
console = Console()

ROTULOS = {"f": "fala_real", "a": "alucinacao", "p": "parcial"}


# --------------------------------------------------------------------------- #
# Teclado (Windows)
# --------------------------------------------------------------------------- #

def getkey() -> str:
    ch = msvcrt.getch()
    if ch in (b"\x00", b"\xe0"):          # teclas estendidas
        msvcrt.getch()
        return ""
    if ch == b"\x03":                     # Ctrl-C
        raise KeyboardInterrupt
    try:
        return ch.decode("utf-8", "ignore").lower()
    except Exception:
        return ""


# --------------------------------------------------------------------------- #
# Saída de áudio — MME primeiro, WASAPI por último. Ver o cabeçalho.
# --------------------------------------------------------------------------- #

def achar_saida(fragmento: str | None) -> int | None:
    """Índice do dispositivo de saída, respeitando `PREFERENCIA_HOST_API_OUT`.

    A lista vem de `tutor/voice/devices.py` e não é copiada aqui de propósito:
    ela e a `PREFERENCIA_HOST_API_IN` são duas listas separadas por medição, e
    duplicar uma delas num script é como começam as unificações acidentais.
    """
    if not fragmento:
        return None
    if fragmento.lstrip("-").isdigit():
        return int(fragmento)

    agulha = fragmento.lower()
    achados: dict[str, int] = {}
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] <= 0 or agulha not in d["name"].lower():
            continue
        api = sd.query_hostapis(d["hostapi"])["name"]
        achados.setdefault(api, i)

    if not achados:
        raise SystemExit(
            f"nenhum dispositivo de saída casa com {fragmento!r}. "
            "O fone está ligado e pareado?")

    for api in PREFERENCIA_HOST_API_OUT:
        if api in achados:
            console.print(f"[dim]saída: {sd.query_devices(achados[api])['name']} "
                          f"via {api}[/]")
            return achados[api]

    api, idx = next(iter(achados.items()))
    console.print(f"[yellow]saída só existe via {api} — fora da preferência. "
                  f"Se soar distorcido, PARE: o rótulo não vale.[/]")
    return idx


def tocar(caminho: pathlib.Path, device: int | None) -> None:
    audio, sr = sf.read(str(caminho), dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)

    # WASAPI em modo compartilhado não reamostra: um clipe de 16 kHz num fone de
    # 44,1 kHz devolve `Invalid sample rate [-9997]`. Reamostrar com `soxr` antes
    # é o que o projeto já faz em `_adapt_for_device()`.
    alvo = sr
    if device is not None:
        try:
            nativa = int(sd.query_devices(device)["default_samplerate"])
            if not _suporta(device, sr):
                audio = soxr.resample(audio, sr, nativa)
                alvo = nativa
        except Exception:
            pass
    try:
        sd.play(audio, alvo, device=device)
        sd.wait()
    except Exception as exc:
        console.print(f"[yellow]  não consegui reproduzir: {exc}[/]")


def _suporta(device: int, taxa: int) -> bool:
    try:
        sd.check_output_settings(device=device, samplerate=taxa, channels=1)
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# O YAML — editado por LINHA, não regravado por `yaml.dump`
# --------------------------------------------------------------------------- #
#
# `yaml.safe_load` + `yaml.dump` destruiria o cabeçalho inteiro, que é onde mora
# a instrução de como rotular e o aviso do C-9. O arquivo é a documentação do
# próprio método; regravá-lo pela biblioteca seria apagar isso a cada tecla.

_RE_SEG = re.compile(r"^  - seg: (\d+)\s*$")
_RE_CAMPO = re.compile(r"^    (rotulo_c2|rotulo_c4|duvida|nota):")


class Fixture:
    def __init__(self, caminho: pathlib.Path) -> None:
        self.caminho = caminho
        self.linhas = caminho.read_text(encoding="utf-8").splitlines(keepends=True)
        self.doc = yaml.safe_load(caminho.read_text(encoding="utf-8"))
        self.pos: dict[int, dict[str, int]] = {}
        atual: int | None = None
        for n, linha in enumerate(self.linhas):
            m = _RE_SEG.match(linha)
            if m:
                atual = int(m.group(1))
                self.pos[atual] = {}
                continue
            m = _RE_CAMPO.match(linha)
            if m and atual is not None:
                self.pos[atual][m.group(1)] = n

    @property
    def segmentos(self) -> list[dict]:
        return self.doc["segmentos"]

    def gravar(self, seg: int, rc2: str, rc4: str, duvida: bool,
               nota: str) -> None:
        """Escreve os campos do segmento e persiste NA HORA.

        Gravar a cada segmento, e não no fim, é o que torna o comando retomável
        de verdade: um Ctrl-C no segmento 20 preserva 19 rótulos.
        """
        alvo = self.pos[seg]
        sufixo = "  # fala_real | alucinacao | parcial\n"
        self.linhas[alvo["rotulo_c2"]] = f"    rotulo_c2: {rc2}{sufixo}"
        self.linhas[alvo["rotulo_c4"]] = f"    rotulo_c4: {rc4}{sufixo}"
        self.linhas[alvo["duvida"]] = (
            f"    duvida: {'true' if duvida else 'false'}    # true | false\n")
        if nota:
            limpa = nota.replace('"', "'").strip()
            self.linhas[alvo["nota"]] = f'    nota: "{limpa}"\n'
        self.caminho.write_text("".join(self.linhas), encoding="utf-8")
        for s in self.segmentos:
            if s["seg"] == seg:
                s["rotulo_c2"], s["rotulo_c4"], s["duvida"] = rc2, rc4, duvida


# --------------------------------------------------------------------------- #

def mostrar(seg: dict, i: int, total: int, restantes: int) -> None:
    corpo = (
        f"[bold]duração[/]  {seg['_dur_s']:.2f} s\n\n"
        f"[bold cyan]C2[/] (Groq)\n  {seg['c2_texto'] or '—'}\n\n"
        f"[bold magenta]C4[/] (Gemini verbatim)\n  {seg['c4_texto'] or '—'}"
    )
    console.print(Panel(
        corpo,
        title=f"seg {seg['seg']}  ·  {i + 1}/{total}  ·  faltam {restantes}",
        border_style="cyan"))


def conferir(seg: dict, rc2: str, rc4: str) -> None:
    """Os números, DEPOIS dos rótulos. Nunca antes — ver o cabeçalho."""
    marcado = seg["_marcado_pelo_filtro"]
    acordo = ("concorda" if marcado == (rc2 == "alucinacao")
              else "[yellow]DISCORDA[/]")
    console.print(
        f"  [dim]conferência ·[/] C2: avg_logprob {seg['_avg_logprob']}, "
        f"filtro {'MARCOU' if marcado else 'passou'} → {acordo}   "
        f"[dim]·[/] C4: {seg['_pal_c4']} pal em {seg['_dur_s']:.2f} s = "
        f"[bold]{seg['_pal_s_c4']} pal/s[/]\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--session", type=int, required=True)
    ap.add_argument("--output-device", default="JBL",
                    help="trecho do nome do fone; MME é preferido (ver cabeçalho)")
    ap.add_argument("--fixture", type=pathlib.Path, default=None)
    ap.add_argument("--refazer", action="store_true",
                    help="rotula tudo de novo, inclusive o que já tem rótulo")
    args = ap.parse_args()

    caminho = args.fixture or (ROOT / "baselines" / "asr_hallucination" /
                               f"sessao{args.session:05d}.yaml")
    if not caminho.exists():
        raise SystemExit(
            f"{caminho} não existe.\nGere com: .venv\\Scripts\\python "
            f"scripts\\asr_hallucination_fixture.py --session {args.session}")

    fx = Fixture(caminho)
    segs = fx.segmentos
    device = achar_saida(args.output_device)

    def completo(s: dict) -> bool:
        return bool(s.get("rotulo_c2")) and bool(s.get("rotulo_c4"))

    pendentes = [i for i, s in enumerate(segs) if args.refazer or not completo(s)]
    if not pendentes:
        console.print(f"[green]todos os {len(segs)} segmentos já estão "
                      f"rotulados nas duas engines.[/]")
        console.print("agora rode: [bold].venv\\Scripts\\python "
                      "scripts\\v3_score.py[/]")
        return

    console.print(Panel(
        "[bold]f[/]ala_real   [bold]a[/]lucinacao   [bold]p[/]arcial\n"
        "ESPAÇO tocar de novo · [bold]d[/]úvida · [bold]n[/]ota · "
        "[bold]s[/]altar · [bold]v[/]oltar · [bold]q[/]uit\n\n"
        "[dim]Dois rótulos por clipe: primeiro a C2, depois a C4.\n"
        "Ouça antes de ler — o texto contamina o ouvido.[/]",
        title="V-3", border_style="green"))
    console.print(f"[dim]{len(pendentes)} de {len(segs)} por rotular · "
                  f"grava a cada segmento, dá para sair a qualquer momento[/]\n")

    k = 0
    while 0 <= k < len(pendentes):
        i = pendentes[k]
        seg = segs[i]
        clipe = ROOT / seg["audio"]

        mostrar(seg, i, len(segs), len(pendentes) - k - 1)
        tocar(clipe, device)

        estado = {"duvida": False, "nota": "", "saiu": None}
        rc2 = _perguntar("C2", "cyan", seg, clipe, device, estado)
        if estado["saiu"] == "q":
            break
        if estado["saiu"]:
            k = k + 1 if estado["saiu"] == "s" else max(0, k - 1)
            continue

        rc4 = _perguntar("C4", "magenta", seg, clipe, device, estado)
        if estado["saiu"] == "q":
            break
        if estado["saiu"]:
            k = k + 1 if estado["saiu"] == "s" else max(0, k - 1)
            continue

        fx.gravar(seg["seg"], rc2, rc4, estado["duvida"], estado["nota"])
        console.print(f"  [green]C2 {rc2} · C4 {rc4}[/]"
                      + ("  [yellow](dúvida)[/]" if estado["duvida"] else ""))
        conferir(seg, rc2, rc4)
        k += 1

    feitos = sum(1 for s in segs if completo(s))
    console.print(f"\n[green]{feitos} de {len(segs)} segmentos rotulados[/] "
                  f"em {caminho}")
    if feitos < len(segs):
        console.print("retome com o mesmo comando — ele continua de onde parou.")
    else:
        console.print("agora rode: [bold].venv\\Scripts\\python "
                      "scripts\\v3_score.py[/]")


def _perguntar(qual: str, cor: str, seg: dict, clipe: pathlib.Path,
               device: int | None, estado: dict) -> str:
    """Pede um rótulo para uma engine. Devolve o rótulo, ou põe `saiu` no estado.

    `duvida` e `nota` são do SEGMENTO, não da engine: a dúvida do Bruno é sobre
    o que ele ouviu, e ele ouviu uma coisa só.
    """
    texto = seg["c2_texto" if qual == "C2" else "c4_texto"] or "—"
    while True:
        console.print(f"  [{cor}]{qual}[/] {texto[:88]}")
        console.print("  [dim]f/a/p · ESPAÇO repete · d dúvida · n nota · "
                      "s salta · v volta · q sai[/]", end="\r")
        tecla = getkey()
        console.print(" " * 78, end="\r")
        if tecla == " ":
            tocar(clipe, device)
            continue
        if tecla == "d":
            estado["duvida"] = not estado["duvida"]
            console.print(f"  dúvida: {'SIM' if estado['duvida'] else 'não'}")
            continue
        if tecla == "n":
            estado["nota"] = console.input("  nota: ").strip()
            continue
        if tecla in ("s", "v", "q"):
            estado["saiu"] = tecla
            console.print({"s": "  [dim]saltado — volta na próxima rodada[/]\n",
                           "v": "  [dim]voltando[/]\n",
                           "q": ""}[tecla])
            return ""
        if tecla in ROTULOS:
            return ROTULOS[tecla]


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[dim]interrompido — o que foi rotulado está gravado.[/]")
        sys.exit(130)
