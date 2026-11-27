"""F3.0 / V-3 — gera o esqueleto da fixture de alucinação do ASR.

O filtro de `avg_logprob` tem **teto conhecido**. Medido na sessão 6 com limiar
-1,21: marca 10 dos 37 segmentos, e os 10 são alucinação — precisão 10/10, zero
fala real perdida. Mas escapam pelo menos três alucinações evidentes:

    seg12  "Vielen Dank."             avg_logprob = -0,723
    seg13  "Kürgiere Häsitationen."   avg_logprob = -0,236
    seg15  "Schreibe Häsitationen"    avg_logprob = -0,596

O `seg13` é o contraexemplo canônico: eco literal do `initial_prompt` com
confiança mais alta do que a de vários segmentos de fala real. Nenhum limiar
razoável o pega sem levar fala junto — o sinal não separa os dois casos nessa
faixa.

Daí o V-3: para ir além do filtro é preciso **verdade de campo**, e verdade de
campo aqui é o ouvido do Bruno. Este script escreve o YAML com os campos de
rótulo em branco; quem preenche é `scripts/v3_label.py`, que toca o clipe.

**Os campos NÃO vêm pré-preenchidos**, de propósito, e pelo mesmo motivo do
`recast_fixture.py`: anotar por cima do palpite mede concordância, não verdade.
A classificação "5 alucinações" que aparece nos relatórios da rodada 3 é
**rótulo manual, a olho — não medição**. Nenhuma heurística nova entra sem
esta fixture anotada (C-9).

### O que mudou na Fase 3, e por quê

Três consertos sobre a versão da Fase 2, que gerou um artefato inutilizável:

1. **O destino era `data/`, que é gitignored** (`.gitignore:9`). A fixture é
   verdade de campo cara de produzir e tem de ser versionada; agora ela nasce em
   `baselines/asr_hallucination/`.
2. **O `audio` vinha de `asr_transcripts.audio_path`, que aponta para o
   diretório temporário da rodada** (`D:\\Temp\\tmpXXXX\\`). Aquilo sobrevive por
   acaso e some no próximo boot. Agora o caminho é o canônico e **relativo**,
   `data/sessions/<id>/segments/segNNN.wav` — verificado byte a byte contra o
   temporário antes da troca: 37 de 37 idênticos.
3. **A fixture de 2026-08-05 18:09 ficou defasada** em relação à reavaliação das
   18:36. O `seg13` divergiu — no disco dizia `"Korscheidung."` (-0,551), no
   banco diz `"Kürgiere Häsitationen."` (-0,236). Rotular o arquivo velho seria
   rotular texto que o estado não tem mais. O gerador agora carimba `gerado_em`
   e o `commit`, para que a defasagem seja visível em vez de silenciosa.

### O rótulo é ternário, e são DOIS — um por engine

A Fase 2 pedia `fala` + `c2_ouviu`, e só sobre a C2. Isso não dá para medir os
dois filtros candidatos, porque **eles julgam engines diferentes**:

- `avg_logprob` é estatística da **C2** (Groq). Ele já desqualifica transcrição
  da C2 hoje, com limiar -1,21.
- `pal/s` alto é sintoma da **C4** (Gemini verbatim). Os 17,8 e os 26,1 do F2.16
  são palavras do verbatim da C4 sobre a duração do WAV.

E o sentido do erro é oposto nas duas. As alucinações da C2 são **curtas** —
`"Vielen Dank."`, `"Körgiere Häsitationen."` — então em `pal/s` da C2 elas dão
0,3, exatamente a mesma faixa do silêncio e da fala lenta. Um `pal/s` medido
sobre a C2 não separa nada. Com um rótulo só, a precisão de um dos dois filtros
seria incalculável, e a tabela do critério 4 sairia com metade inventada.

Daí `rotulo_c2` e `rotulo_c4`, cada um ternário:

    fala_real    — o texto daquela engine corresponde ao que se ouve
    alucinacao   — o texto é invenção (eco do prompt, "Vielen Dank", legenda)
    parcial      — parte corresponde, parte é invenção

`parcial` não é preguiça: é a classe que decide se o filtro pode ser binário. Se
ela for grande, cortar o segmento inteiro joga fora fala real junto.

`duvida` continua existindo e continua valendo: ambíguo anotado vale mais que um
chute, porque é o denominador que impede a precisão de parecer melhor do que é.

Uso:
    .venv\\Scripts\\python scripts\\asr_hallucination_fixture.py --session 6
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import pathlib
import subprocess
import wave

from tutor.config import get_settings
from tutor.state.db import connect

ROOT = pathlib.Path(__file__).resolve().parent.parent

CABECALHO = """\
# Fixture de alucinação do ASR — sessão {sid}, {n} segmentos
#
# PREENCHA OUVINDO O CLIPE. Não preencha lendo o texto.
#
#     .venv\\Scripts\\python scripts\\v3_label.py --session {sid}
#
# O comando é retomável: ele pula o que já tem `rotulo` e continua de onde parou.
#
# São DOIS rótulos por segmento, um por engine, porque os dois filtros
# candidatos julgam engines diferentes: `avg_logprob` é estatística da C2,
# `pal/s` alto é sintoma da C4. Você ouve o clipe uma vez e julga os dois textos.
#
#   rotulo_c2 / rotulo_c4:
#            fala_real   — o texto daquela engine corresponde ao que você ouve
#            alucinacao  — o texto é invenção: eco do prompt, "Vielen Dank",
#                          legenda fantasma, fala que não está lá
#            parcial     — parte corresponde, parte é invenção
#   duvida:  true — quando VOCÊ ficaria em dúvida. Ambíguo anotado vale mais que
#                   um chute: é o denominador que impede a precisão de parecer
#                   melhor do que é.
#   nota:    texto livre, opcional
#
# Os campos com `_` na frente são CONFERÊNCIA: `avg_logprob`, `pal/s` e o que o
# filtro atual marcou. O `v3_label.py` só os mostra DEPOIS de gravar seu rótulo.
# Se você abrir este arquivo à mão para anotar, não os leia antes — a anotação
# vira concordância com o filtro, e aí a precisão medida é circular.
#
# Sem esta fixture anotada, nenhuma heurística nova entra (C-9). O filtro atual
# fica como está e o teto fica documentado como dívida aberta.

sessao: {sid}
gerado_em: "{quando}"
commit: "{commit}"
limiar_avg_logprob_vigente: {limiar}
n_segmentos: {n}
segmentos:
"""

ITEM = """
  - seg: {idx}
    audio: "{audio}"
    c2_texto: {c2}
    c4_texto: {c4}
    rotulo_c2: # fala_real | alucinacao | parcial
    rotulo_c4: # fala_real | alucinacao | parcial
    duvida:    # true | false
    nota:      #
    # --- conferência (não olhe antes de rotular) ---
    _dur_s: {dur}
    _pal_c2: {palc2}
    _pal_c4: {palc4}
    _pal_s_c2: {psc2}
    _pal_s_c4: {psc4}
    _avg_logprob: {logp}
    _marcado_pelo_filtro: {marcado}
"""


def _yaml_str(s: str | None) -> str:
    if s is None:
        return '""'
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                              cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except Exception:
        return "desconhecido"


def _duracao(p: pathlib.Path) -> float | None:
    """Duração real do WAV. É o dado físico — não a que `vad_segments` declara.

    A armadilha está documentada no `segment_forensics.py`:
    `asr_transcripts.segment_idx` é o índice **fundido** (`GAP_FUSAO_MS`=600),
    não o `vad_segments.idx` cru, e casar as duas tabelas por esse número dá
    durações absurdas.
    """
    if not p.exists():
        return None
    with contextlib.closing(wave.open(str(p), "rb")) as w:
        return w.getnframes() / w.getframerate()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--session", type=int, required=True)
    ap.add_argument("--out", type=pathlib.Path, default=None)
    args = ap.parse_args()

    s = get_settings()
    con = connect(s.db_path)
    sid = args.session

    c2 = {r["segment_idx"]: r for r in con.execute(
        "SELECT * FROM asr_transcripts WHERE session_id=? AND engine='groq'",
        (sid,))}
    c4 = {r["segment_idx"]: r for r in con.execute(
        "SELECT * FROM asr_transcripts WHERE session_id=? AND engine='gemini'",
        (sid,))}
    idxs = sorted(set(c2) | set(c4))

    # O caminho canônico, relativo à raiz. NÃO `audio_path` do banco: aquilo
    # aponta para o diretório temporário da rodada e some no próximo boot.
    seg_dir = pathlib.Path("data") / "sessions" / f"{sid:05d}" / "segments"

    faltando = [i for i in idxs if not (ROOT / seg_dir / f"seg{i:03d}.wav").exists()]
    if faltando:
        raise SystemExit(
            f"ABORTADO: {len(faltando)} clipes não existem em {seg_dir}: "
            f"{faltando}\nSem o áudio não há o que rotular, e uma fixture com "
            f"caminho morto é pior que nenhuma.")

    partes = [CABECALHO.format(
        sid=sid, n=len(idxs), limiar=s.evaluator.asr_avg_logprob_min,
        quando=dt.datetime.now().isoformat(timespec="seconds"), commit=_commit())]

    for i in idxs:
        rel = (seg_dir / f"seg{i:03d}.wav").as_posix()
        dur = _duracao(ROOT / seg_dir / f"seg{i:03d}.wav")
        t2 = c2[i]["text"] if i in c2 else None
        t4 = c4[i]["text"] if i in c4 else None
        n2 = len((t2 or "").split())
        n4 = len((t4 or "").split())
        lp = c2[i]["avg_logprob"] if i in c2 else None
        partes.append(ITEM.format(
            idx=i, audio=rel, c2=_yaml_str(t2), c4=_yaml_str(t4),
            dur="null" if dur is None else f"{dur:.2f}",
            palc2=n2, palc4=n4,
            psc2="null" if not dur else f"{n2 / dur:.2f}",
            psc4="null" if not dur else f"{n4 / dur:.2f}",
            logp="null" if lp is None else f"{lp:.3f}",
            marcado="true" if (i in c2 and c2[i]["excluded_reason"]) else "false",
        ))

    out = args.out or (ROOT / "baselines" / "asr_hallucination" /
                       f"sessao{sid:05d}.yaml")
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        raise SystemExit(
            f"ABORTADO: {out} já existe.\nSobrescrever apagaria rótulos que "
            f"custaram o ouvido do Bruno. Renomeie ou apague à mão, de "
            f"propósito.")
    out.write_text("".join(partes), encoding="utf-8")
    print(f"escrito: {out}  ({len(idxs)} segmentos para rotular)")
    print(f"clipes:  {seg_dir}  (caminho relativo, versionável)")
    print(f"\nrotule com:  .venv\\Scripts\\python scripts\\v3_label.py "
          f"--session {sid}")


if __name__ == "__main__":
    main()
