"""Hesitação INTRA-TURNO — F3.5. A que o `inter_turn_silence_ms` nunca mediu.

O F2.6 renomeou `long_pause_ms` para `inter_turn_silence_ms` porque o nome
antigo prometia hesitação e media outra coisa, e a razão está medida: o piso
dos 78 intervalos da sessão 6 é exatamente 280 ms, que é `stop_secs`. O VAD só
fecha um segmento depois de 280 ms de silêncio — logo **toda hesitação mais
curta que isso fica DENTRO do segmento e nunca vira intervalo**. Aquela métrica
mede silêncio entre turnos e é o que ela declara medir.

Este módulo olha dentro do segmento, que é o que faltava.

### Como, e por que offline

Duas passadas do **mesmo** Silero sobre o `user_raw.wav`, sobre a **mesma
grade de quadros**, com dois `stop` diferentes:

- passada GROSSA, `stop = vad.stop_secs` (0,28 s): reproduz o que a sessão viu;
- passada FINA, `stop = hesitation_min_ms` (0,15 s por default): parte o mesmo
  áudio em pedaços menores.

Um vão que a passada fina enxerga e a grossa não é uma pausa **dentro** de uma
fala. É essa a definição.

### O teto que eu declarei e que a sessão 7 refutou

A primeira versão deste módulo dizia que a faixa medida era
`[hesitation_min_ms, stop_secs)` — 150 a 280 ms — com o argumento de que acima
de `stop_secs` o turno fecha e a pausa deixa de ser intra-turno. O argumento é
plausível e está **errado**, e quem mostrou foi a própria medição: a sessão 7
devolve p90 de 413 ms e pausas de 480 e 544 ms *dentro* de falas.

A causa é a máquina de estados, não um bug de contagem. A passada grossa só
fecha depois de **9 quadros CONSECUTIVOS** abaixo do limiar (280 ms / 32 ms).
Um blip de voz de 1 a 5 quadros no meio do vão zera esse contador — a fala
grossa continua aberta — e ao mesmo tempo é curto demais para reabrir a
passada fina, que exige `start_secs` (6 quadros) acima do limiar. O resultado
é um vão longo, sem 9 silêncios seguidos, que nenhuma das duas passadas fecha.

Então: **não há teto.** O piso é `hesitation_min_ms`; o teto é o que a fala do
Bruno produzir. O que `stop_secs` limita é o silêncio CONTÍGUO, e pausa real
raramente é contígua — tem respiração, tem sílaba fraca, tem ruído de boca.

Isso não invalida a medida; muda o que ela declara. E o caso vale registrar por
si: um limiar que parece um teto porque aparece na fórmula, e não é.

Offline, e não no loop de voz, por três razões e não por comodidade: o C-F3-9
manda trabalho pesado para fora do caminho quente; rodar VAD duas vezes ao vivo
entraria no orçamento de latência que a fase inteira existe para proteger; e o
áudio bruto em disco permite recalcular com outro limiar sem gastar sessão.

### O que esta métrica NÃO é

**Não é `filler_ratio`.** Aquela conta "äh", "ähm", "also" e sai do verbatim do
avaliador — é hesitação *preenchida*. Esta é hesitação *silenciosa*. As duas
são complementares e somá-las seria inventar um número.

**Não é um filtro.** C-F3-10 / C-9: nenhum limiar daqui rejeita segmento,
descarta transcript ou muda a pauta. É um número que se olha, e o dia em que
alguém quiser que ele decida alguma coisa, precisa antes de uma fixture
rotulada pelo Bruno — como o V-3.

### O limiar NÃO é calibrado

`hesitation_min_ms = 150` é um ponto de partida escolhido de olho na grade de
quadros do Silero (32 ms a 16 kHz, ou seja ~5 quadros), não medido contra fala
real rotulada. Não o cite como calibrado. O comando aceita `--min-ms` justamente
para que a sensibilidade seja visível em vez de acreditada.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
import wave
from dataclasses import dataclass

from tutor.session.latency import _quantil
from tutor.state.db import now

#: Piso default da pausa que conta como hesitação. Ver o cabeçalho: NÃO é
#: calibrado, e existe em config para que trocá-lo seja um argumento e não um
#: patch.
HESITATION_MIN_MS_DEFAULT = 150


@dataclass(frozen=True)
class Pausa:
    """Um vão de silêncio dentro de uma fala. `dentro_de` é o índice da fala."""

    inicio_ms: int
    fim_ms: int
    dentro_de: int

    @property
    def duracao_ms(self) -> int:
        return self.fim_ms - self.inicio_ms


@dataclass(frozen=True)
class Hesitacao:
    """O resultado de uma janela (sessão inteira ou um bloco), com a
    configuração ao lado (C-F3-3). Fase 7, bloco 2.3: `kind` distingue as
    linhas — `'sessao'` é a sessão inteira e é o valor de sempre; os outros
    são os mesmos de `session_blocks.kind` (`aquecimento`, `grammatik`,
    `gespraech`, `livre`)."""

    session_id: int
    n_falas: int
    fala_total_ms: int
    pausas: list[Pausa]
    frame_ms: float
    confidence: float
    start_secs: float
    stop_secs: float
    min_ms: int
    #: `'sessao'` (default, e o único valor até o bloco 2.3 da Fase 7) ou o
    #: `kind` de um `session_blocks` (`aquecimento`, `grammatik`, `gespraech`,
    #: `livre`).
    kind: str = "sessao"

    @property
    def n(self) -> int:
        return len(self.pausas)

    @property
    def mediana_ms(self) -> float | None:
        return _quantil([p.duracao_ms for p in self.pausas], 0.5)

    @property
    def p90_ms(self) -> float | None:
        return _quantil([p.duracao_ms for p in self.pausas], 0.9)

    @property
    def maxima_ms(self) -> int | None:
        """A maior pausa observada. Existe porque NÃO há teto teórico.

        Enquanto eu acreditava num teto de `stop_secs`, esta propriedade seria
        redundante. Como o teto não existe (ver o cabeçalho), o máximo medido é
        a única coisa que diz até onde a métrica de fato foi.
        """
        return max((p.duracao_ms for p in self.pausas), default=None)

    @property
    def acima_do_stop_secs(self) -> int:
        """Quantas pausas passam de `stop_secs`. Na sessão 7 são 4 de 28.

        Não é anomalia a filtrar: é a consequência medida de a passada grossa
        exigir silêncio CONSECUTIVO. Fica visível para que ninguém reencontre
        o mesmo raciocínio errado daqui a três meses.
        """
        teto = self.stop_secs * 1000
        return sum(1 for p in self.pausas if p.duracao_ms > teto)

    @property
    def por_minuto_de_fala(self) -> float | None:
        """Normalizada pelo tempo de FALA, não pelo de parede.

        O mesmo cuidado do `words_per_minute` do F1.4: sessão com muito
        silêncio teria taxa artificialmente baixa se o denominador fosse o
        relógio de parede.
        """
        if self.fala_total_ms <= 0:
            return None
        return self.n / (self.fala_total_ms / 60000)

    def config(self) -> dict:
        return {
            "frame_ms": round(self.frame_ms, 2),
            "confidence": self.confidence,
            "start_secs": self.start_secs,
            "stop_secs_grosso": self.stop_secs,
            "min_ms_fino": self.min_ms,
            "piso_ms": self.min_ms,
            "maxima_observada_ms": self.maxima_ms,
            "acima_do_stop_secs": self.acima_do_stop_secs,
            "NAO_CALIBRADO": ["min_ms_fino"],
            "mede": "pausa SILENCIOSA dentro de uma fala. Não é filler_ratio, "
                    "que conta 'äh'/'ähm' e sai do verbatim do avaliador.",
            "teto": "NÃO HÁ. `stop_secs` limita o silêncio CONTÍGUO, e a "
                    "passada grossa exige 9 quadros consecutivos abaixo do "
                    "limiar — um blip de voz de 1 a 5 quadros zera esse "
                    "contador sem reabrir a passada fina. Medido na sessão 7: "
                    "p90 413 ms, máximas de 480 e 544 ms.",
        }


# ------------------------------------------------------------------ a passada

def confiancas(
    wav_path: pathlib.Path, analyzer
) -> tuple[list[float], float]:
    """Confiança de voz por quadro, do arquivo inteiro. `(valores, frame_ms)`.

    Uma passada só do modelo serve às DUAS segmentações — é o que garante que
    a grossa e a fina caiam na mesma grade. Segmentar duas vezes com duas
    passadas independentes deixaria os limites desalinhados por até um quadro,
    e um quadro (32 ms) é 20% da menor pausa que se quer medir.
    """
    with wave.open(str(wav_path), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(
                f"{wav_path.name}: esperado PCM mono 16-bit, veio "
                f"{w.getnchannels()} canal(is) de {w.getsampwidth() * 8} bits"
            )
        taxa = w.getframerate()
        bruto = w.readframes(w.getnframes())

    if taxa != analyzer.sample_rate:
        raise ValueError(
            f"{wav_path.name} está a {taxa} Hz e o analisador a "
            f"{analyzer.sample_rate} Hz. Reamostrar aqui mudaria o áudio que "
            "a sessão de fato ouviu — corrija a origem."
        )

    n = analyzer.num_frames_required()
    passo = n * 2                       # bytes por quadro, 16-bit mono
    frame_ms = n / taxa * 1000
    valores = [
        analyzer.voice_confidence(bruto[i:i + passo])
        for i in range(0, len(bruto) - passo + 1, passo)
    ]
    return valores, frame_ms


def segmentar(
    conf: list[float], frame_ms: float, *,
    confidence: float, start_secs: float, stop_secs: float,
) -> list[tuple[int, int]]:
    """Confiança por quadro → falas `(inicio_ms, fim_ms)`.

    Reimplementa a máquina de estados do `VADAnalyzer` (`vad_analyzer.py:189-243`)
    em cima de um array em vez de um stream, e **desconta `start_secs` e
    `stop_secs` dos limites** — a mesma correção que o `VadSegmentTap` faz ao
    vivo (D-4). Sem o desconto, todo vão medido sairia deslocado e as duas
    passadas nem seriam comparáveis entre si.
    """
    if frame_ms <= 0:
        return []
    quadros_start = max(1, round(start_secs * 1000 / frame_ms))
    quadros_stop = max(1, round(stop_secs * 1000 / frame_ms))

    falas: list[tuple[int, int]] = []
    falando = False
    acima = 0
    abaixo = 0
    inicio = 0

    for i, c in enumerate(conf):
        if c >= confidence:
            acima += 1
            abaixo = 0
            if not falando and acima >= quadros_start:
                falando = True
                inicio = i - quadros_start + 1
        else:
            abaixo += 1
            acima = 0
            if falando and abaixo >= quadros_stop:
                falando = False
                falas.append((int(inicio * frame_ms),
                              int((i - quadros_stop + 1) * frame_ms)))
    if falando:
        falas.append((int(inicio * frame_ms), int(len(conf) * frame_ms)))
    return falas


def pausas_internas(
    grossas: list[tuple[int, int]], finas: list[tuple[int, int]]
) -> list[Pausa]:
    """Os vãos que a passada FINA vê e a GROSSA não. Ver o cabeçalho.

    Um vão fica atribuído à fala grossa que o contém. Vão que não cai dentro de
    nenhuma fala grossa é silêncio ENTRE turnos — já medido pelo
    `inter_turn_silence_ms`, e contá-lo aqui de novo seria somar a mesma pausa
    em duas métricas com nomes diferentes.
    """
    saida: list[Pausa] = []
    for idx, (g_ini, g_fim) in enumerate(grossas):
        dentro = [f for f in finas if f[0] >= g_ini and f[1] <= g_fim]
        for anterior, seguinte in zip(dentro, dentro[1:]):
            saida.append(Pausa(inicio_ms=anterior[1], fim_ms=seguinte[0],
                               dentro_de=idx))
    return saida


def _exige_faixa_nao_vazia(min_ms: int, stop_secs: float) -> None:
    if min_ms >= stop_secs * 1000:
        raise ValueError(
            f"min_ms={min_ms} não é menor que stop_secs={int(stop_secs * 1000)} ms. "
            "A faixa medida ficaria vazia: uma pausa maior que `stop_secs` "
            "fecha o turno e deixa de ser intra-turno por construção."
        )


def _fatiar(conf: list[float], frame_ms: float,
           janela_ms: tuple[int, int | None] | None) -> list[float]:
    """O trecho de `conf` dentro da janela, em quadros. `None` = tudo.

    Fase 7, bloco 2.3: o corte por bloco NÃO roda o Silero de novo — fatia o
    array de confiança que uma passada só já calculou. `t_end_ms=None` é o
    último bloco de uma sessão (`gespraech`, sem fim declarado) e vai até o
    fim do array.
    """
    if janela_ms is None or frame_ms <= 0:
        return conf
    ini_ms, fim_ms = janela_ms
    i0 = max(0, int((ini_ms or 0) / frame_ms))
    i1 = len(conf) if fim_ms is None else min(len(conf), int(fim_ms / frame_ms) + 1)
    return conf[i0:i1]


def medir_de_confiancas(
    conf: list[float], frame_ms: float, *, session_id: int,
    confidence: float, start_secs: float, stop_secs: float,
    min_ms: int = HESITATION_MIN_MS_DEFAULT,
    kind: str = "sessao",
    janela_ms: tuple[int, int | None] | None = None,
) -> Hesitacao:
    """As duas passadas e a diferença entre elas, sobre um array de confiança
    JÁ CALCULADO. Reusada por `medir()` (janela = sessão inteira) e por
    `medir_por_blocos()` (uma chamada por bloco, mesma inferência)."""
    _exige_faixa_nao_vazia(min_ms, stop_secs)
    fatia = _fatiar(conf, frame_ms, janela_ms)
    grossas = segmentar(fatia, frame_ms, confidence=confidence,
                        start_secs=start_secs, stop_secs=stop_secs)
    finas = segmentar(fatia, frame_ms, confidence=confidence,
                      start_secs=start_secs, stop_secs=min_ms / 1000)
    return Hesitacao(
        session_id=session_id,
        kind=kind,
        n_falas=len(grossas),
        fala_total_ms=sum(f - i for i, f in grossas),
        pausas=pausas_internas(grossas, finas),
        frame_ms=frame_ms,
        confidence=confidence,
        start_secs=start_secs,
        stop_secs=stop_secs,
        min_ms=min_ms,
    )


def medir(
    wav_path: pathlib.Path, analyzer, *, session_id: int,
    confidence: float, start_secs: float, stop_secs: float,
    min_ms: int = HESITATION_MIN_MS_DEFAULT,
) -> Hesitacao:
    """As duas passadas e a diferença entre elas. Uma inferência só do modelo.
    Sempre `kind='sessao'` — é o caminho do comando `tutor session hesitation`
    e do backfill, que não conhecem bloco."""
    _exige_faixa_nao_vazia(min_ms, stop_secs)
    conf, frame_ms = confiancas(wav_path, analyzer)
    return medir_de_confiancas(
        conf, frame_ms, session_id=session_id, confidence=confidence,
        start_secs=start_secs, stop_secs=stop_secs, min_ms=min_ms)


def medir_por_blocos(
    con: sqlite3.Connection, wav_path: pathlib.Path, analyzer, *,
    session_id: int, confidence: float, start_secs: float, stop_secs: float,
    min_ms: int = HESITATION_MIN_MS_DEFAULT,
) -> list[Hesitacao]:
    """`kind='sessao'` (a sessão inteira) + uma linha por `session_blocks`
    existente, todas da MESMA passada do Silero. Sessão sem `session_blocks`
    (formato `livre`) devolve só a linha `sessao` — não inventa bloco."""
    _exige_faixa_nao_vazia(min_ms, stop_secs)
    conf, frame_ms = confiancas(wav_path, analyzer)
    resultados = [medir_de_confiancas(
        conf, frame_ms, session_id=session_id, confidence=confidence,
        start_secs=start_secs, stop_secs=stop_secs, min_ms=min_ms)]
    for r in con.execute(
        "SELECT kind, t_start_ms, t_end_ms FROM session_blocks "
        "WHERE session_id=? ORDER BY t_start_ms", (session_id,)):
        resultados.append(medir_de_confiancas(
            conf, frame_ms, session_id=session_id, confidence=confidence,
            start_secs=start_secs, stop_secs=stop_secs, min_ms=min_ms,
            kind=r["kind"], janela_ms=(r["t_start_ms"], r["t_end_ms"])))
    return resultados


# ---------------------------------------------------------------- persistência

def salvar(con: sqlite3.Connection, h: Hesitacao) -> None:
    """Uma linha por `(session_id, kind)`, com a config que a torna
    reproduzível (C-F3-3).

    `REPLACE`: recalcular com outro `--min-ms` substitui a linha em vez de
    empilhar. É o oposto da regra do `produced` (C-15, append-only) e a
    diferença é de propósito — `produced` é veredito sobre o aluno e não pode
    encolher; isto é uma medida sobre um arquivo de áudio que não muda, e duas
    linhas com limiares diferentes só serviriam para alguém citar a mais
    favorável.
    """
    with con:
        con.execute(
            """INSERT OR REPLACE INTO hesitation_metrics
               (session_id, kind, n_pausas, mediana_ms, p90_ms, fala_total_ms,
                n_falas, por_minuto_de_fala, config, computed_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (h.session_id, h.kind, h.n, h.mediana_ms, h.p90_ms, h.fala_total_ms,
             h.n_falas, h.por_minuto_de_fala,
             json.dumps(h.config(), ensure_ascii=False), now()),
        )


def salvar_todos(con: sqlite3.Connection, hs: list[Hesitacao]) -> None:
    """`salvar()` para uma lista — o que `medir_por_blocos()` devolve."""
    for h in hs:
        salvar(con, h)
