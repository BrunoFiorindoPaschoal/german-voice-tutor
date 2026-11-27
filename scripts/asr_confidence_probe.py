"""F2.3/V-1 — o Groq expõe confiança por segmento? E ela separa o vazamento?

**Verificado na API real, não suposto** (2026-08-05): o `verbose_json` do
`whisper-large-v3-turbo` traz `avg_logprob`, `no_speech_prob`,
`compression_ratio` e `temperature` por segmento — **mas só quando se pede
`timestamp_granularities[]=segment`**. A C2 de produção pede `word`, e com `word`
sozinho o array `segments` volta **vazio**. Foi por isso que o campo nunca
apareceu: ele não estava ausente da API, estava ausente do nosso pedido.

Este script mede, não conserta. Ele **não escreve no banco** — reexecuta a C2
sobre os recortes que já estão em disco, só trocando a granularidade, e imprime
a confiança ao lado do texto para se ver se o sinal separa alucinação de fala.

O rótulo `alucinado` aqui é **provisório e meu, não do Bruno**: sai de casamento
com o próprio prompt e das alucinações clássicas do Whisper em silêncio. Se o
sinal separar, o filtro principiado do V-1 existe e o V-3 (rotular à mão) fica
desnecessário; se não separar, é o V-3 que decide, e aí o rótulo tem de vir do
ouvido humano (C-9).

Uso:
    .venv\\Scripts\\python scripts\\asr_confidence_probe.py --session 6
"""

from __future__ import annotations

import argparse
import pathlib
import re
import statistics
import time

import httpx

from tutor.config import caminho_do_banco, get_settings
from tutor.evaluator.engines import GROQ_URL
from tutor.evaluator.prompts import LITERAL_PROMPT_DE
from tutor.state.db import connect

_T = re.compile(r"[^\W\d_]+", re.UNICODE)
_PROMPT_TOKENS = {t.casefold() for t in _T.findall(LITERAL_PROMPT_DE)}

#: Alucinações clássicas do Whisper em silêncio. Não vêm do nosso prompt, mas
#: são a mesma classe de falha e contaminam o I-3 do mesmo jeito.
_CLASSICAS = ("vielen dank", "das war's für heute", "untertitel", "abonniert",
              "amara.org")

#: Grafias truncadas de `Korrigiere`/`Häsitationen` que o modelo devolve quando
#: cai no prompt. Não são palavras do alemão; entram por não haver como um
#: casamento por token pegá-las.
_TRUNCADAS = ("korsai", "körgier", "korgier", "korschei", "körrigier")


def rotulo_provisorio(texto: str) -> str:
    baixo = texto.casefold()
    if any(x in baixo for x in _CLASSICAS):
        return "alucinado"
    if any(x in baixo for x in _TRUNCADAS):
        return "alucinado"
    toks = [t.casefold() for t in _T.findall(texto)]
    if not toks:
        return "vazio"
    if sum(1 for t in toks if t in _PROMPT_TOKENS) / len(toks) >= 0.5:
        return "alucinado"
    return "fala?"


def sondar(path: pathlib.Path, key: str, model: str) -> dict:
    data = {
        "model": model,
        "response_format": "verbose_json",
        "language": "de",
        # A ÚNICA diferença para a C2 de produção.
        "timestamp_granularities[]": "segment",
        "prompt": LITERAL_PROMPT_DE,
        "temperature": "0",
    }
    # Mesmo tratamento de 429 da `engines.groq_c2`: o `retry-after` é o que a
    # API manda esperar. Não inventamos rate limit — perguntamos.
    for _ in range(6):
        with path.open("rb") as fh:
            r = httpx.post(GROQ_URL, headers={"Authorization": f"Bearer {key}"},
                           data=data, files={"file": (path.name, fh, "audio/wav")},
                           timeout=180)
        if r.status_code == 429:
            time.sleep(float(r.headers.get("retry-after", 8)) + 1)
            continue
        break
    r.raise_for_status()
    d = r.json()
    segs = d.get("segments") or []
    return {
        "texto": (d.get("text") or "").strip(),
        "duracao": d.get("duration"),
        "n_seg": len(segs),
        # Média ponderada não vale a pena: quase todo recorte tem 1 segmento.
        "avg_logprob": statistics.mean(s["avg_logprob"] for s in segs) if segs else None,
        "no_speech_prob": max((s["no_speech_prob"] for s in segs), default=None),
        "compression_ratio": statistics.mean(
            s["compression_ratio"] for s in segs) if segs else None,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", type=int, required=True)
    ap.add_argument("--out", type=pathlib.Path, default=None)
    args = ap.parse_args()

    s = get_settings()
    con = connect(s.db_path)
    key = s.groq_api_key.get_secret_value()

    linhas = []
    for r in con.execute(
        """SELECT segment_idx, text, audio_path FROM asr_transcripts
            WHERE session_id=? AND config_label='C2' ORDER BY segment_idx""",
        (args.session,)
    ):
        p = caminho_do_banco(r["audio_path"])
        if not p.exists():
            continue
        d = sondar(p, key, s.groq_stt_model)
        linhas.append({"idx": r["segment_idx"], "gravado": r["text"],
                       "rotulo": rotulo_provisorio(r["text"]), **d})
        print(f"  seg{r['segment_idx']:03d} {d['avg_logprob']:+.3f} "
              f"{linhas[-1]['rotulo']:<10} {d['texto'][:50]!r}")

    texto = _relatorio(args.session, linhas)
    destino = args.out or (
        s.sessions_dir / f"{args.session:05d}" / "asr_confianca.md")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto, encoding="utf-8")
    print("\n" + texto)
    print(f"-> {destino}")


#: Cada candidato de filtro, com a chave que ele lê e os limiares a tabelar.
#: A regra é sempre "descartar quando `chave <= limiar`".
_CANDIDATOS = (
    ("avg_logprob", "avg_logprob", (-1.5, -1.3, -1.25, -1.21, -1.1, -1.0, -0.9,
                                    -0.7, -0.5)),
    ("duração (s)", "duracao", (2.0, 3.0, 4.0, 5.0, 6.3, 7.0, 8.0)),
    ("compression_ratio", "compression_ratio", (0.60, 0.65, 0.70, 0.75, 0.80)),
)


def _limiares(linhas: list[dict]) -> list[str]:
    """Precisão e recall de cada candidato — C-9: heurística só com taxa medida.

    Sobre os rótulos PROVISÓRIOS. Se o filtro for para produção, estes números
    têm de ser refeitos sobre o conjunto rotulado à mão do V-3.
    """
    alu = [x for x in linhas if x["rotulo"] == "alucinado"]
    if not alu:
        return []

    out = ["", "## Cada candidato de filtro, com precisão e recall medidos", "",
           f"Denominador: **{len(alu)} alucinados de {len(linhas)}** "
           f"({100 * len(alu) / len(linhas):.0f}%). Regra: descartar quando "
           "`valor <= limiar`.", ""]
    for nome, chave, candidatos in _CANDIDATOS:
        out += [f"### {nome}", "",
                "| limiar | descartados | acertos | falsos positivos | precisão | recall |",
                "|---:|---:|---:|---:|---:|---:|"]
        for c in candidatos:
            d = [x for x in linhas if x[chave] is not None and x[chave] <= c]
            tp = sum(1 for x in d if x["rotulo"] == "alucinado")
            fp = len(d) - tp
            p = 100 * tp / len(d) if d else 0.0
            out.append(f"| {c} | {len(d)} | {tp} | {fp} | {p:.0f}% | "
                       f"{100 * tp / len(alu):.0f}% |")
        out.append("")
    return out


def _relatorio(session_id: int, linhas: list[dict]) -> str:
    grupos: dict[str, list[float]] = {}
    for r in linhas:
        if r["avg_logprob"] is not None:
            grupos.setdefault(r["rotulo"], []).append(r["avg_logprob"])

    out = [
        f"# Confiança do ASR por segmento — sessão {session_id}",
        "",
        "> **V-1, verificado na API instalada.** O `verbose_json` do Groq traz",
        "> `avg_logprob`, `no_speech_prob` e `compression_ratio` por segmento —",
        "> **só com `timestamp_granularities[]=segment`**. A C2 de produção pede",
        "> `word`, e aí `segments` volta vazio. O campo nunca esteve ausente da",
        "> API; estava ausente do nosso pedido.",
        ">",
        "> O rótulo abaixo é **provisório e automático** (casamento com o prompt",
        "> + alucinações clássicas do Whisper). Ele não substitui o V-3: se o",
        "> filtro for para produção, o conjunto rotulado tem de vir do ouvido.",
        "",
        "| rótulo | n | avg_logprob min | mediana | máx |",
        "|---|---:|---:|---:|---:|",
    ]
    for k, v in sorted(grupos.items()):
        v = sorted(v)
        out.append(f"| {k} | {len(v)} | {v[0]:+.3f} | "
                   f"{statistics.median(v):+.3f} | {v[-1]:+.3f} |")

    out += _limiares(linhas)
    out += ["", "| seg | rótulo | avg_logprob | no_speech | compress | dur | texto |",
            "|---:|---|---:|---:|---:|---:|---|"]
    for r in sorted(linhas, key=lambda x: (x["avg_logprob"] or 0)):
        out.append(
            f"| {r['idx']} | {r['rotulo']} | {r['avg_logprob']:+.3f} | "
            f"{r['no_speech_prob']:.3f} | {r['compression_ratio']:.2f} | "
            f"{r['duracao']:.2f}s | {r['texto'][:60]} |")
    out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    main()
