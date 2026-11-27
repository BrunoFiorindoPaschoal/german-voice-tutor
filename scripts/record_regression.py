#!/usr/bin/env python3
"""PARTE 1 — Harness de gravação do teste de regressão do Whisper (SPEC §10).

Grava as 20 frases da fixture, uma por vez, em duas versões:
  data/whisper_test/raw/NN.wav   sample rate nativo do device (nada tocado)
  data/whisper_test/16k/NN.wav   16 kHz mono

As duas são guardadas de propósito: se o downsample mudar o resultado da
transcrição, isso por si só é um achado.

Uso:
    python scripts/record_regression.py --list-devices
    python scripts/record_regression.py selftest --device 21 --output-device 24
    python scripts/record_regression.py --device 21 --output-device 24
    python scripts/record_regression.py --device 21 --only 06,11,20
    python scripts/record_regression.py spontaneous --device 21

Teclas: ESPAÇO inicia e para a gravação; depois [a]ceitar [r]egravar [p]ular [q]sair.

Se não ouvir a reprodução: o output padrão do Windows pode não ser o fone.
Rode `--list-devices`, ache o seu, e passe `--output-device N`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import msvcrt
import pathlib
import sys
import time

import numpy as np
import sounddevice as sd
import soundfile as sf
import soxr
import yaml
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "config" / "whisper_regression_de.yaml"
OUT = ROOT / "data" / "whisper_test"
TARGET_SR = 16_000

console = Console()


# --------------------------------------------------------------------------- #
# Teclado (Windows)
# --------------------------------------------------------------------------- #

def getkey() -> str:
    ch = msvcrt.getch()
    if ch in (b"\x00", b"\xe0"):       # teclas estendidas
        msvcrt.getch()
        return ""
    if ch == b"\x03":                   # Ctrl-C
        raise KeyboardInterrupt
    try:
        return ch.decode("utf-8", errors="ignore").lower()
    except Exception:
        return ""


def drain_keys() -> None:
    while msvcrt.kbhit():
        msvcrt.getch()


# --------------------------------------------------------------------------- #
# Gravação
# --------------------------------------------------------------------------- #

def resolve_device(spec: str | None, kind: str) -> int | None:
    """Aceita índice OU trecho do nome.

    Índices do PortAudio no Windows NÃO são estáveis: conectar ou desconectar um
    fone Bluetooth renumera tudo. Selecionar por nome sobrevive a isso.
    """
    if spec is None or spec == "":
        return None
    if spec.lstrip("-").isdigit():
        return int(spec)

    key = "max_input_channels" if kind == "input" else "max_output_channels"
    needle = spec.lower()
    matches = [(i, d) for i, d in enumerate(sd.query_devices())
               if d[key] > 0 and needle in d["name"].lower()]
    if not matches:
        raise SystemExit(f"Nenhum dispositivo de {kind} casa com {spec!r}. "
                         "Use --list-devices.")
    # Preferir WASAPI: é o caminho moderno e de menor latência no Windows.
    for i, d in matches:
        if sd.query_hostapis(d["hostapi"])["name"] == "Windows WASAPI":
            return i
    return matches[0][0]


def device_samplerate(device: int | None) -> int:
    info = sd.query_devices(device if device is not None else sd.default.device[0], "input")
    return int(info["default_samplerate"])


def warn_bluetooth_mic(device: int | None) -> None:
    """Usar o microfone de um fone Bluetooth força o perfil HFP: o áudio inteiro
    cai para 16 kHz mono, qualidade de telefone. Isso contaminaria o teste — você
    não saberia se o Whisper normalizou o erro ou se não ouviu direito."""
    if device is None:
        device = sd.default.device[0]
    try:
        info = sd.query_devices(device)
    except Exception:
        return
    name = info["name"].lower()
    bt_hint = any(t in name for t in ("bluetooth", "bthhfenum", "jbl", "airpod",
                                      "kopfhörer", "headset"))
    if bt_hint or int(info["default_samplerate"]) <= 16000:
        console.print(
            f"[bold yellow]⚠ '{info['name']}' parece ser microfone de fone "
            f"Bluetooth ({int(info['default_samplerate'])} Hz).[/]\n"
            "[yellow]  O Windows força o perfil HFP e o áudio vira banda estreita.\n"
            "  Para ESTE teste, grave pelo microfone USB e apenas OUÇA pelo fone.[/]\n")


def record_until_key(device: int | None, samplerate: int, channels: int,
                     max_seconds: float) -> np.ndarray:
    """Grava até o usuário apertar ESPAÇO (ou estourar max_seconds)."""
    chunks: list[np.ndarray] = []
    started = time.time()
    peak = 0.0
    session_peak = 0.0

    def callback(indata, frames, time_info, status):
        nonlocal peak, session_peak
        if status:
            pass                        # xruns são registrados no fim, não abortam
        chunks.append(indata.copy())
        level = float(np.abs(indata).max())
        peak = max(peak, level)
        session_peak = max(session_peak, level)

    drain_keys()
    with sd.InputStream(device=device, samplerate=samplerate, channels=channels,
                        dtype="float32", callback=callback):
        while True:
            if msvcrt.kbhit():
                if getkey() == " ":
                    break
            elapsed = time.time() - started
            if elapsed > max_seconds:
                console.print("[yellow]limite de tempo atingido[/]")
                break
            bar = "#" * min(int(peak * 40), 40)
            # stdout direto: `console.print` do rich não lida bem com \r.
            # `max` é o pico da gravação inteira — o instantâneo decai a zero
            # assim que você para de falar e parece (falsamente) mudo.
            sys.stdout.write(f"\r  REC {elapsed:5.1f}s  |{bar:<40}| "
                             f"max {session_peak:.2f}   ")
            sys.stdout.flush()
            peak *= 0.82                # decaimento, para o medidor respirar
            time.sleep(0.05)
    sys.stdout.write("\n")
    sys.stdout.flush()
    if not chunks:
        return np.zeros((0, channels), dtype="float32")
    return np.concatenate(chunks, axis=0)


def to_mono_16k(audio: np.ndarray, samplerate: int) -> np.ndarray:
    mono = audio.mean(axis=1) if audio.ndim > 1 else audio
    if samplerate == TARGET_SR:
        return mono.astype("float32")
    return soxr.resample(mono.astype("float32"), samplerate, TARGET_SR)


def _adapt_for_device(audio: np.ndarray, samplerate: int, dev_index: int
                      ) -> tuple[np.ndarray, int]:
    """Adapta taxa e canais ao dispositivo de saída.

    O WASAPI em modo compartilhado NÃO reamostra: gravar a 48 kHz e mandar para
    um fone de 44,1 kHz devolve `Invalid sample rate [-9997]`. Reamostramos aqui
    em vez de depender do host API.
    """
    info = sd.query_devices(dev_index)
    target_sr = int(info["default_samplerate"])
    out = audio

    if samplerate != target_sr:
        mono = out.mean(axis=1) if out.ndim > 1 else out
        out = soxr.resample(mono.astype("float32"), samplerate, target_sr)

    if out.ndim == 1:
        out = out[:, None]
    want = min(int(info["max_output_channels"]), 2)
    if want > out.shape[1]:
        out = np.repeat(out, want, axis=1)

    return out.astype("float32"), target_sr


def playback(audio: np.ndarray, samplerate: int, device: int | None = None) -> None:
    """Reproduz, tentando o dispositivo pedido e caindo para alternativas.

    O output padrão do Windows costuma NÃO ser o fone — aqui a saída padrão era
    `Lautsprecher (USB2.0 Device)`, caixas USB.
    """
    candidates: list[int | None] = []
    if device is not None:
        candidates.append(device)
        # Mesmo aparelho em outro host API: MME e DirectSound são mais tolerantes.
        try:
            name = sd.query_devices(device)["name"]
            for i, d in enumerate(sd.query_devices()):
                if (i != device and d["max_output_channels"] > 0
                        and d["name"] == name):
                    candidates.append(i)
        except Exception:
            pass
    candidates.append(None)                       # padrão do sistema, por último

    last_error = None
    for cand in candidates:
        idx = cand if cand is not None else sd.default.device[1]
        try:
            data, sr = _adapt_for_device(audio, samplerate, idx)
            api = sd.query_hostapis(sd.query_devices(idx)["hostapi"])["name"]
            console.print(f"  [dim]reproduzindo em: {sd.query_devices(idx)['name']} "
                          f"@ {sr} Hz [{api}][/]")
            sd.play(data, sr, device=cand)
            sd.wait()
            return
        except Exception as exc:
            last_error = exc
            console.print(f"  [dim]falhou nesse dispositivo ({exc}); tentando outro…[/]")

    console.print(f"[yellow]  não consegui reproduzir em nenhum dispositivo: "
                  f"{last_error}[/]")
    console.print("[yellow]  use --no-playback e confira os .wav depois, "
                  "ou tente outro --output-device[/]")


def report_capture(audio: np.ndarray, samplerate: int) -> dict:
    """Mostra o nível ANTES de reproduzir: separa 'microfone mudo' de
    'reprodução no dispositivo errado', que era a ambiguidade aqui."""
    mono = to_mono_16k(audio, samplerate)
    st = stats(mono)
    console.print(f"  capturado: {st['duration_s']}s  pico {st['peak']:.3f}  "
                  f"rms {st['rms']:.4f}")
    if st["peak"] < 0.01:
        console.print("[red]  ⚠ o MICROFONE não capturou nada (pico ~0). "
                      "Não é problema de reprodução — troque o --device.[/]")
    else:
        warn_levels(st)
    return st


def stats(mono16k: np.ndarray) -> dict:
    if mono16k.size == 0:
        return {"duration_s": 0.0, "peak": 0.0, "rms": 0.0, "clipped_samples": 0}
    return {
        "duration_s": round(len(mono16k) / TARGET_SR, 2),
        "peak": round(float(np.abs(mono16k).max()), 4),
        "rms": round(float(np.sqrt(np.mean(mono16k ** 2))), 4),
        "clipped_samples": int((np.abs(mono16k) >= 0.999).sum()),
    }


def warn_levels(st: dict) -> None:
    if st["peak"] < 0.05:
        console.print("[yellow]  ⚠ sinal muito baixo — aproxime o microfone[/]")
    elif st["clipped_samples"] > 10:
        console.print(f"[yellow]  ⚠ {st['clipped_samples']} amostras clipadas — "
                      "afaste o microfone ou baixe o ganho[/]")


def save(stem: str, raw: np.ndarray, sr_native: int, subdir_raw: str = "raw",
         subdir_16k: str = "16k") -> dict:
    (OUT / subdir_raw).mkdir(parents=True, exist_ok=True)
    (OUT / subdir_16k).mkdir(parents=True, exist_ok=True)

    raw_path = OUT / subdir_raw / f"{stem}.wav"
    k16_path = OUT / subdir_16k / f"{stem}.wav"

    sf.write(raw_path, raw, sr_native, subtype="PCM_24")
    mono = to_mono_16k(raw, sr_native)
    sf.write(k16_path, mono, TARGET_SR, subtype="PCM_16")

    st = stats(mono)
    warn_levels(st)
    console.print(f"  [green]salvo[/] {raw_path.name}  "
                  f"({sr_native} Hz, {raw.shape[1] if raw.ndim > 1 else 1} ch) "
                  f"e 16k/  —  {st['duration_s']}s")
    return {"raw": str(raw_path), "k16": str(k16_path),
            "native_sr": sr_native, **st}


# --------------------------------------------------------------------------- #
# Apresentação
# --------------------------------------------------------------------------- #

def show_sentence(item: dict, index: int, total: int) -> None:
    console.clear()
    spoken = item["spoken"]
    span = item.get("error_span", "")

    body = Text()
    body.append("\n")
    # A frase, destacada. O trecho de erro fica marcado para você produzir o
    # erro de propósito — é esse trecho que o teste mede.
    lo = spoken.lower().find(span.lower()) if span else -1
    if lo >= 0:
        body.append("   " + spoken[:lo], style="bold white")
        body.append(spoken[lo:lo + len(span)], style="bold red underline")
        body.append(spoken[lo + len(span):] + "\n", style="bold white")
    else:
        body.append("   " + spoken + "\n", style="bold white")
    body.append("\n")

    console.print(Panel(
        body,
        title=f"[bold]{index}/{total}  —  frase {item['id']}[/]",
        subtitle=f"[dim]{item['group']} · {item['category']}[/]",
        padding=(1, 2), border_style="cyan",
    ))
    if span:
        console.print(f"  alvo do teste: [red]{span}[/]  "
                      "[dim](fale exatamente assim, com o erro)[/]")
    if item.get("note"):
        console.print(f"  [dim]{item['note']}[/]")
    console.print("\n  [bold]ESPAÇO[/] para começar a gravar  ·  [dim]p pula · q sai[/]")


# --------------------------------------------------------------------------- #

def run_sentences(args, fixture: dict) -> None:
    items = fixture["sentences"]
    if args.only:
        wanted = {s.strip() for s in args.only.split(",")}
        items = [i for i in items if i["id"] in wanted]

    sr = args.samplerate or device_samplerate(args.device)
    channels = args.channels
    manifest_path = OUT / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) \
        if manifest_path.exists() else {}

    console.print(f"[dim]device={args.device} samplerate={sr} channels={channels}[/]")
    time.sleep(1.0)

    for idx, item in enumerate(items, 1):
        stem = item["id"]
        if stem in manifest and not args.redo:
            console.print(f"[dim]{stem} já gravado — pulando (use --redo)[/]")
            continue

        while True:
            show_sentence(item, idx, len(items))
            key = getkey()
            if key == "q":
                console.print("saindo.")
                _write_manifest(manifest_path, manifest)
                return
            if key == "p":
                console.print("[yellow]pulada.[/]")
                time.sleep(0.6)
                break
            if key != " ":
                continue

            console.print("\n  [red]gravando[/] — ESPAÇO para parar\n")
            audio = record_until_key(args.device, sr, channels, args.max_seconds)
            if audio.size == 0:
                console.print("[yellow]nada gravado.[/]")
                time.sleep(0.8)
                continue

            report_capture(audio, sr)
            if not args.no_playback:
                playback(audio, sr, args.output_device)

            console.print("\n  [bold]a[/]ceitar  ·  [bold]r[/]egravar  ·  "
                          "[bold]p[/]ular  ·  [bold]q[/]sair")
            while True:
                choice = getkey()
                if choice in ("a", "r", "p", "q"):
                    break
            if choice == "a":
                manifest[stem] = {
                    "id": stem, "group": item["group"], "category": item["category"],
                    "spoken": item["spoken"], "recorded_at": dt.datetime.now().isoformat(
                        timespec="seconds"),
                    **save(stem, audio, sr),
                }
                _write_manifest(manifest_path, manifest)
                break
            if choice == "p":
                break
            if choice == "q":
                _write_manifest(manifest_path, manifest)
                return

    _write_manifest(manifest_path, manifest)
    console.print(f"\n[green]{len(manifest)} de {len(fixture['sentences'])} "
                  f"frases gravadas.[/]  manifesto: {manifest_path}")


def run_spontaneous(args) -> None:
    """Fala espontânea: um arquivo livre de ~2 min. É a que realmente vale."""
    sr = args.samplerate or device_samplerate(args.device)
    console.clear()
    console.print(Panel(
        Text(
            "\n  Fale livremente em alemão por ~2 minutos.\n\n"
            "  Sugestões (escolha uma e desenvolva):\n"
            "   · descreva seu projeto de laboratório e o que travou nele\n"
            "   · explique um jogo que você jogou e por que o design funciona\n"
            "   · conte como foi resolver alguma Behörde em Munique\n\n"
            "  NÃO se autocorrija. NÃO leia. Hesite, erre, recomece — é\n"
            "  exatamente esse material que o teste precisa medir.\n",
            style="bold white"),
        title="[bold]fala espontânea[/]", padding=(1, 2), border_style="magenta"))
    console.print("\n  [bold]ESPAÇO[/] para começar  ·  ESPAÇO de novo para parar")

    while getkey() != " ":
        pass
    console.print("\n  [red]gravando[/]\n")
    audio = record_until_key(args.device, sr, args.channels, args.max_seconds_free)
    if audio.size == 0:
        console.print("[yellow]nada gravado.[/]")
        return
    report_capture(audio, sr)

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    stem = f"spontaneous-{stamp}"
    info = save(stem, audio, sr)

    path = OUT / "spontaneous_manifest.json"
    existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    existing[stem] = {"id": stem, "kind": "spontaneous",
                      "recorded_at": dt.datetime.now().isoformat(timespec="seconds"),
                      **info}
    _write_manifest(path, existing)
    console.print(f"\n[green]salvo.[/] {info['duration_s']}s")


def run_selftest(args) -> None:
    """Grava 3 s, mostra o nível e reproduz. Resolve áudio antes de gastar
    as 20 frases descobrindo que o dispositivo estava errado."""
    sr = args.samplerate or device_samplerate(args.device)
    din = args.device if args.device is not None else sd.default.device[0]
    dout = args.output_device if args.output_device is not None else sd.default.device[1]
    console.print(f"entrada: [cyan]{sd.query_devices(din)['name']}[/]  ({sr} Hz)")
    console.print(f"saída  : [cyan]{sd.query_devices(dout)['name']}[/]")
    console.print("\n  Fale qualquer coisa por ~3 segundos. [bold]ESPAÇO[/] para começar.")
    while getkey() != " ":
        pass
    console.print("\n  [red]gravando 3s[/] (ESPAÇO para parar antes)\n")
    audio = record_until_key(args.device, sr, args.channels, 3.0)
    if audio.size == 0:
        console.print("[red]nada capturado.[/]")
        return
    st = report_capture(audio, sr)
    playback(audio, sr, args.output_device)
    console.print()
    if st["peak"] < 0.01:
        console.print("[red]Microfone mudo — troque --device.[/]")
    else:
        console.print("[green]Microfone OK.[/] Se você NÃO ouviu a reprodução, "
                      "troque --output-device (o áudio foi gravado, é a saída).")


def _write_manifest(path: pathlib.Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# --------------------------------------------------------------------------- #

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", nargs="?", default="sentences",
                    choices=["sentences", "spontaneous", "selftest"])
    ap.add_argument("--device", default=None,
                    help="microfone: índice OU trecho do nome (ex: 'USB2.0')")
    ap.add_argument("--output-device", default=None,
                    help="saída: índice OU trecho do nome (ex: 'JBL')")
    ap.add_argument("--no-playback", action="store_true")
    ap.add_argument("--samplerate", type=int, default=None)
    ap.add_argument("--channels", type=int, default=1)
    ap.add_argument("--only", help="ids separados por vírgula, ex: 06,11,20")
    ap.add_argument("--redo", action="store_true", help="regrava as já feitas")
    ap.add_argument("--max-seconds", type=float, default=30.0)
    ap.add_argument("--max-seconds-free", type=float, default=240.0)
    ap.add_argument("--list-devices", action="store_true")
    args = ap.parse_args()

    if args.list_devices:
        din, dout = sd.default.device
        console.print(f"[dim]padrão do sistema: entrada={din} saída={dout}[/]\n")
        for label, kind, default in (("ENTRADA (--device)", "max_input_channels", din),
                                     ("SAÍDA (--output-device)", "max_output_channels", dout)):
            console.print(f"[bold]{label}[/]")
            for i, d in enumerate(sd.query_devices()):
                if d[kind] > 0:
                    api = sd.query_hostapis(d["hostapi"])["name"]
                    mark = " [green]← padrão[/]" if i == default else ""
                    console.print(f"{i:>3}: {d['name'][:46]:<48} ch={d[kind]} "
                                  f"sr={int(d['default_samplerate'])} [{api}]{mark}")
            console.print()
        return 0

    # Resolve nome → índice antes de qualquer uso, e avisa sobre mic Bluetooth.
    args.device = resolve_device(args.device, "input")
    args.output_device = resolve_device(args.output_device, "output")
    warn_bluetooth_mic(args.device)

    fixture = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    try:
        if args.mode == "selftest":
            run_selftest(args)
        elif args.mode == "spontaneous":
            run_spontaneous(args)
        else:
            run_sentences(args, fixture)
    except KeyboardInterrupt:
        console.print("\ninterrompido.")
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
