"""Lê o `frames.jsonl` de uma sessão de sandbox e diz o que a duplicação É.

O `RegistradorDeFrames` (`tutor/voice/texto_backend.py`, ligado por
`TUTOR_SANDBOX_FRAMELOG=1`) grava a sequência crua de frames DOWNSTREAM. Este
script a lê e responde a pergunta que a nota `DUPLICACAO_APOS_FERRAMENTA` diz
não ser respondível sem o log:

  (a) a Live API REEMITIU a `output_transcription` inteira — aparecem DOIS
      `TTSStoppedFrame` para o mesmo conteúdo (duas falas), e a junção num
      turno só é problema de outro lugar;
  (b) `flush_bot` JUNTOU dois conjuntos de fragmentos — os fragmentos
      repetidos caem entre o MESMO par de `TTSStoppedFrame`, sem stop no meio,
      normalmente com um `LLMFullResponseEndFrame` seguido de um novo
      `LLMFullResponseStartFrame` ali dentro.

    .venv\\Scripts\\python scripts\\sonda_frames.py
    .venv\\Scripts\\python scripts\\sonda_frames.py caminho\\para\\sessions\\00003
"""

from __future__ import annotations

import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _raiz_sandbox() -> pathlib.Path:
    d = os.environ.get("TUTOR_SANDBOX_DIR")
    if d:
        return pathlib.Path(d)
    return ROOT / "data" / "sandbox"


def _sessao_mais_recente(raiz: pathlib.Path) -> pathlib.Path | None:
    sdir = raiz / "sessions"
    if not sdir.exists():
        return None
    cands = [p for p in sdir.iterdir() if (p / "frames.jsonl").exists()]
    return max(cands, default=None, key=lambda p: p.name)


def _duplicado(texto: str) -> bool:
    """Mesma heurística de `sonda_consolidar._duplicado` — o começo reaparece."""
    t = " ".join((texto or "").split())
    if len(t) < 60:
        return False
    cabeca = t[:40]
    i = t.find(cabeca, 1)
    return i > 0 and t[:i].strip() == t[i:].strip()


def analisar(linhas: list[dict]) -> int:
    # Fatia por `TTSStoppedFrame`: cada fatia é um turno do coletor (`flush_bot`).
    turnos: list[list[dict]] = [[]]
    for lin in linhas:
        turnos[-1].append(lin)
        if lin["tipo"] == "TTSStoppedFrame":
            turnos.append([])
    turnos = [t for t in turnos if any(x["tipo"] == "TTSTextFrame" for x in t)]

    if not turnos:
        print("nenhum turno da tutora no log.")
        return 0

    achou = False
    for n, frames in enumerate(turnos):
        texto = "".join(f["texto"] or "" for f in frames
                        if f["tipo"] == "TTSTextFrame")
        n_end = sum(1 for f in frames if f["tipo"] == "LLMFullResponseEndFrame")
        n_start = sum(1 for f in frames
                      if f["tipo"] == "LLMFullResponseStartFrame")
        dup = _duplicado(texto)
        # Injeção NO MEIO da resposta: um turno do aluno entre o primeiro
        # `TTSTextFrame` e o `TTSStoppedFrame` que fecha. Isto SEMPRE gruda
        # duas emissões num turno só — é o gatilho medido na sonda-d, e o
        # `_duplicado` não o pega porque as duas respostas são DIFERENTES.
        idx_tts = next((i for i, f in enumerate(frames)
                        if f["tipo"] == "TTSTextFrame"), None)
        injecao_no_meio = idx_tts is not None and any(
            f["tipo"] in ("InputTextRawFrame", "LLMMessagesAppendFrame")
            for f in frames[idx_tts:])
        if not dup and n_end <= 1 and not injecao_no_meio:
            continue
        achou = True
        print(f"\n--- turno {n} do coletor "
              f"({len(texto)} chars, {n_start} start / {n_end} end) ---")
        print(f"  duplicado no texto: {'SIM' if dup else 'não'}")
        seq = " ".join(
            {"LLMFullResponseStartFrame": "[S", "LLMFullResponseEndFrame": "E]",
             "TTSStoppedFrame": "||", "TTSTextFrame": ".",
             "TranscriptionFrame": "<U>", "InputTextRawFrame": "<in>",
             "LLMMessagesAppendFrame": "<app>"}.get(f["tipo"], f["tipo"])
            for f in frames)
        print(f"  sequência: {seq}")
        if injecao_no_meio:
            print("  => causa (b), GATILHO IDENTIFICADO: um turno do aluno foi "
                  "injetado ANTES de a resposta anterior fechar (sem "
                  "TTSStopped no meio). O servidor seguiu a mesma resposta, "
                  "reemitiu o começo, e `flush_bot` juntou tudo num turno só.\n"
                  "     Normalmente porque um `say` estourou o timeout e o "
                  "condutor mandou o próximo turno. Ver dizer() em "
                  "texto_backend.py — ela agora espera o fim antes de injetar.")
        elif dup:
            print("  => causa (b): fragmentos repetidos ENTRE o mesmo par de "
                  "TTSStopped, sem stop no meio.\n"
                  "     `flush_bot` juntou dois ciclos de resposta num turno só.")

    # E o caso (a): dois turnos consecutivos com o mesmo texto.
    for n in range(len(turnos) - 1):
        t1 = "".join(f["texto"] or "" for f in turnos[n]
                     if f["tipo"] == "TTSTextFrame").strip()
        t2 = "".join(f["texto"] or "" for f in turnos[n + 1]
                     if f["tipo"] == "TTSTextFrame").strip()
        if t1 and t1 == t2:
            achou = True
            print(f"\n--- turnos {n} e {n + 1} têm texto IDÊNTICO ---")
            print("  => causa (a): a Live API reemitiu a fala inteira como um "
                  "segundo turno.\n"
                  "     A junção num registro só (se houver) é de outro ponto.")

    if not achou:
        print("nenhuma duplicação neste log — nem no texto, nem entre turnos.")
    return 0


def main(argv: list[str]) -> int:
    if argv:
        sess = pathlib.Path(argv[0])
    else:
        sess = _sessao_mais_recente(_raiz_sandbox())
        if sess is None:
            print(f"nenhum frames.jsonl em {_raiz_sandbox() / 'sessions'}. "
                  f"Rodou o sandbox com TUTOR_SANDBOX_FRAMELOG=1?")
            return 1
    arq = sess / "frames.jsonl" if sess.is_dir() else sess
    if not arq.exists():
        print(f"{arq} não existe.")
        return 1

    print(f"lendo {arq}")
    linhas = [json.loads(x) for x in arq.read_text(encoding="utf-8").splitlines()
              if x.strip()]
    print(f"{len(linhas)} frames registrados.")

    # `ms` andando para trás = o arquivo tem mais de uma run coladas (um
    # `RegistradorDeFrames` antigo não truncava). Só a última interessa.
    quebras = [i for i in range(1, len(linhas))
               if linhas[i]["ms"] + 500 < linhas[i - 1]["ms"]]
    if quebras:
        ini = quebras[-1]
        print(f"[ATENÇÃO] o arquivo tem {len(quebras) + 1} runs coladas "
              f"(ms reinicia). Analisando só a última, dos {len(linhas) - ini} "
              f"frames finais.")
        linhas = linhas[ini:]

    return analisar(linhas)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
