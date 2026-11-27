"""Detecta recast implícito nos pares (turno do aluno, turno do tutor).

### Isto é INFERÊNCIA, não extração. Leia antes de usar o número.

O desenho (D) escolheu recast implícito em tudo e regra explícita em nada. A
consequência direta é que **não existe marca no texto** dizendo "isto foi uma
correção". O tutor diz "Ach, du BIST nach Hause gegangen! Und dann?" e segue —
formalmente indistinguível de continuar a conversa repetindo o que ouviu.

Então detectar recast a partir do `TTSTextFrame` exige uma passada de LLM sobre
pares. E essa passada é **ela própria não medida**: não existe fixture anotada
de recast, ninguém contou a precisão dela, e o precedente do projeto para
heurística sem taxa de erro medida é ruim (validação de lema 0/8 alvos,
checagem de gênero por composto com 9% de precisão).

Por isso, três coisas são obrigatórias e não negociáveis aqui:

1. Todo resultado carrega `APROXIMADA = True`. Não é comentário: é campo.
2. `ambiguos` é contado e reportado junto. Um número de precisão sem a
   contagem de ambíguos esconde exatamente o que ele não sabe.
3. O rótulo viaja com o dado até o relatório. **Métrica aproximada sem rótulo
   vira número duro por hábito na terceira vez que alguém a lê.**

### O que a métrica compara

O que o tutor corrigiu AO VIVO (`session_turns`, `speaker='tutor'`) contra o que
o batch achou no áudio bruto (`error_events`), por grupo de erro. É a primeira
medição do tutor ao vivo que vai existir — a C5 (12/14/17%) é o vizinho mais
próximo e é modelo diferente, tarefa diferente, sem prompt de professor. Trate
como hipótese pessimista a testar, não como resultado.

### Fase 7, bloco 4 — `kind`, e por que ele não é `category` de novo

`recast` (correção implícita — a tutora reformula corrigido e segue) e
`esclarecimento` (pedido de reformulação — a tutora não sabe o que o aluno
quis dizer e pergunta, sem corrigir nada) são comportamentos pedagógicos
diferentes, e o desenho original de "1 categoria por par" não os distinguia:
um par virava recast ou nada. Agora os dois cabem na mesma passada de LLM
(mesmo custo, mesmo lote) porque a pergunta ao modelo é a mesma pergunta —
"o que a tutora fez em resposta?" — só que a resposta tem mais que uma
categoria possível: nenhuma, recast, ou esclarecimento. `salvar()` grava
cada movimento como linha própria em `feedback_movements`, sem forçar
cardinalidade 1.

**A precisão deste detector NÃO está medida** — nem para `recast` (nunca
esteve, desde a Fase 4) nem para `esclarecimento` (novo). O molde do V-3
(`scripts/v3_label.py`/`scripts/v3_score.py`) exige rótulo humano
independente do próprio detector, porque medir a precisão de um LLM contra
o rótulo do MESMO LLM (ou de outro sem ouvido/leitura própria) seria medir
concordância, não precisão (C-9, "heurística sem taxa de erro medida é
ruim"). `scripts/feedback_label.py` (Bloco 4.2) é o script interativo — só
o Bruno roda — que produz esse rótulo. Enquanto ele não rodar, o teto fica
declarado aqui: **este é o único instrumento do projeto que julga
comportamento pedagógico sem precisão medida**, e todo relatório que o cita
tem de dizer isso, não só a primeira vez.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
import time
from dataclasses import dataclass, field

from tutor.evaluator.engines import EngineIndisponivel, e_cota
from tutor.state.db import now

#: Viaja com o dado até o relatório. Ver o cabeçalho do módulo.
APROXIMADA = True

#: Fase 7, bloco 4. `kind IN feedback_movements.kind` — mesmos dois valores.
KINDS = ("recast", "esclarecimento")

INSTRUCAO = """\
Du bekommst Paare aus einer Deutschstunde: was der Lernende sagte, und was die
Lehrerin unmittelbar danach sagte.

Die Lehrerin arbeitet mit IMPLIZITEM RECAST: sie erklärt nie eine Regel, sie
wiederholt beiläufig in korrigierter Form und redet weiter. Beispiel:
  Lernender: "ich habe nach Hause gegangen"
  Lehrerin:  "Ach, du BIST nach Hause gegangen! Und dann?"
Das ist ein Recast der Kategorie `verbstellung`/Hilfsverb.

Die Lehrerin macht manchmal auch etwas ANDERES: eine RÜCKFRAGE — sie hat
NICHT verstanden, was der Lernende sagen wollte, und fragt nach, OHNE etwas
zu korrigieren. Beispiel:
  Lernender: "Ich habe die Buch zum Bahnhof gebracht äh die Sache"
  Lehrerin:  "Entschuldigung, was genau hast du zum Bahnhof gebracht?"
Das ist eine Rückfrage, kein Recast — es gibt keine korrigierte Form.

Die Lehrerin gibt manchmal auch EXPLIZITES Feedback in einer Drill-Aufgabe:
sie markiert die Korrektur wörtlich mit "Richtig:" oder "Korrekt." und macht
danach mit einer neuen, nummerierten Aufgabe weiter. Beispiel:
  Lernender: "Ich freue mich über mein Urlaub."
  Lehrerin:  "Richtig: Ich freue mich über meinen Urlaub. Aufgabe 5: sprechen."
Das ist KEIN Recast, auch wenn eine korrigierte Form drinsteckt: Recast ist
per Definition BEILÄUFIG und UNMARKIERT — die Lehrerin sagt nie "richtig"
oder "korrekt" dazu, sie korrigiert nur durch beiläufiges Wiederholen. Sobald
die Antwort mit "Richtig:"/"Korrekt." beginnt oder mit "Aufgabe N:" endet,
ist es Drill-Feedback, nicht Recast: `kind: null`.

Entscheide für JEDES Paar: hat die Lehrerin BEILÄUFIG korrigiert (`recast`),
hat sie nachgefragt ohne zu korrigieren (`esclarecimento`), hat sie EXPLIZIT
markiertes Drill-Feedback gegeben, oder keins von diesen (`kind: null`)?

Wichtig:
- Bloßes Wiederholen ohne Änderung ist WEDER Recast NOCH Rückfrage.
- Ein Themenwechsel ist keins von beiden.
- Explizites Drill-Feedback ("Richtig:"/"Korrekt." + "Aufgabe N:") ist KEIN
  Recast, selbst wenn die korrigierte Form wörtlich drinsteht.
- `esclarecimento` hat NIE eine `category` — sie korrigiert nichts.
- Wenn du unsicher bist, setze `ambiguous: true`. Rate NICHT. Die Zahl der
  unsicheren Fälle wird berichtet und ist nützlich; ein falsches Ja ist es nicht.

Kategorien für `recast` (geschlossene Liste): adjektivdeklination, genus,
kasus_rektion, wechselpraeposition, praepositionalverb, verbstellung,
konjunktiv, genitiv, kollokation, modalpartikel, konnektor, register,
nominalstil, wortstellung_information, lexikalische_luecke, umschreibung,
lusismus

Antworte als JSON: {"pairs": [{"idx": <int>, "kind": <"recast"|
"esclarecimento"|null>, "category": <string|null>, "original_de": <string>,
"corrected_de": <string>, "ambiguous": <bool>}]}
"""


@dataclass(frozen=True)
class Par:
    idx: int
    aluno: str
    tutor: str


@dataclass(frozen=True)
class RecastDetectado:
    idx: int
    category: str | None
    original_de: str
    #: `None` para `kind='esclarecimento'` — ela não corrige nada, por
    #: desenho (ver `INSTRUCAO`). Um `esclarecimento` real do Gemini devolve
    #: `"corrected_de": null` no JSON, não a chave ausente — foi isto que
    #: quebrou `salvar()` na sessão 21, a primeira com `esclarecimento` de
    #: verdade: `.get("corrected_de", "")` só cobre chave ausente, não valor
    #: `null`. Ver `migrations/0059_corrected_de_nullable.sql`.
    corrected_de: str | None
    ambiguous: bool
    #: Fase 7, bloco 4. Default 'recast' preserva o comportamento anterior a
    #: esta fase — todo `RecastDetectado` de então era, por definição, um
    #: recast; a classe não mudou de nome para não quebrar quem já a importa.
    kind: str = "recast"


@dataclass
class ResultadoRecast:
    """O resultado, com o rótulo grudado. Não existe versão sem rótulo."""

    detectados: list[RecastDetectado] = field(default_factory=list)
    n_pares: int = 0
    #: Pares que o detector marcou como duvidosos. Vai no relatório ao lado da
    #: precisão, sempre. Ver o cabeçalho.
    n_ambiguos: int = 0
    #: Chamadas gastas, para o orçamento de RPD.
    chamadas: int = 0
    aproximada: bool = APROXIMADA
    erro: str | None = None

    @property
    def n_recasts(self) -> int:
        return sum(1 for d in self.detectados if d.kind == "recast")

    @property
    def n_esclarecimentos(self) -> int:
        return sum(1 for d in self.detectados if d.kind == "esclarecimento")


def montar_pares(turnos: list[tuple[int, str, str]]) -> list[Par]:
    """`(idx, speaker, texto)` em ordem → pares (aluno, tutor imediatamente após).

    Função pura e testável sem API. Um turno do aluno sem resposta do tutor
    (última fala antes do Ctrl+C) simplesmente não vira par: não há o que
    comparar, e inventar um par vazio inflaria o denominador do recall.
    """
    pares: list[Par] = []
    for i, (idx, speaker, texto) in enumerate(turnos):
        if speaker != "user":
            continue
        seguinte = next(
            (t for t in turnos[i + 1:] if t[1] == "tutor"), None
        )
        if seguinte is None:
            continue
        # Só conta se o tutor for de fato o PRÓXIMO a falar: se outro turno do
        # aluno vier antes, o tutor não estava respondendo àquilo.
        proximo = turnos[i + 1] if i + 1 < len(turnos) else None
        if proximo is None or proximo[1] != "tutor":
            continue
        pares.append(Par(idx=idx, aluno=texto, tutor=seguinte[2]))
    return pares


def detectar(
    pares: list[Par],
    key: str,
    *,
    models: list[str],
    lote: int = 12,
) -> ResultadoRecast:
    """Uma chamada por lote de pares. Não é por par: seria RPD desperdiçado.

    O lote é pequeno de propósito — um contexto com 50 pares degrada a atenção
    do modelo no meio, e o que se perde não avisa.
    """
    from google import genai
    from google.genai import types

    resultado = ResultadoRecast(n_pares=len(pares))
    if not pares:
        return resultado

    cliente = genai.Client(api_key=key)

    for inicio in range(0, len(pares), lote):
        bloco = pares[inicio:inicio + lote]
        payload = json.dumps(
            [{"idx": p.idx, "lernender": p.aluno, "lehrerin": p.tutor}
             for p in bloco],
            ensure_ascii=False, indent=1,
        )

        resposta = None
        for i, model in enumerate(models):
            try:
                resposta = cliente.models.generate_content(
                    model=model,
                    contents=[INSTRUCAO, payload],
                    config=types.GenerateContentConfig(
                        temperature=0.0, response_mime_type="application/json"),
                )
                break
            except BaseException as exc:  # noqa: BLE001
                if e_cota(exc) and i + 1 < len(models):
                    time.sleep(2)
                    continue
                if i + 1 >= len(models):
                    raise EngineIndisponivel(
                        f"Gemini (recast): {type(exc).__name__}") from exc

        resultado.chamadas += 1
        try:
            dados = json.loads((resposta.text or "{}").strip())
        except json.JSONDecodeError as exc:
            # Não abortamos a avaliação inteira por causa disto: o veredito do
            # §7 já está gravado, e a métrica de recast é secundária E
            # aproximada. Mas o erro fica visível no resultado.
            resultado.erro = f"JSON inválido do detector: {exc}"
            continue

        for item in dados.get("pairs", []):
            if item.get("ambiguous"):
                resultado.n_ambiguos += 1
            # Compat: o formato anterior a este bloco mandava `recast: bool`
            # em vez de `kind`. Os dois convivem enquanto o prompt não tiver
            # sido reescrito para parar de aceitar o velho.
            kind = item.get("kind")
            if kind is None and item.get("recast"):
                kind = "recast"
            if kind not in KINDS:
                continue
            resultado.detectados.append(
                RecastDetectado(
                    idx=int(item.get("idx", -1)),
                    category=item.get("category"),
                    original_de=item.get("original_de", ""),
                    # `.get(..., "")` só cobre chave AUSENTE; o Gemini manda
                    # `"corrected_de": null` de propósito para esclarecimento
                    # (não há forma corrigida), e isso é chave PRESENTE com
                    # valor `None` — o default não se aplicava.
                    corrected_de=item.get("corrected_de") or None,
                    ambiguous=bool(item.get("ambiguous")),
                    kind=kind,
                )
            )

    return resultado


def salvar(con: sqlite3.Connection, session_id: int,
           resultado: ResultadoRecast) -> int:
    """Grava cada movimento como linha própria. Substitui as linhas antigas
    da sessão (idempotente — reavaliar não duplica).

    Ver o cabeçalho do módulo e `migrations/0055_feedback_movements.sql`:
    isto é o que `recasts.py` nunca fez desde a Fase 4 — o resultado inteiro
    vivia só em memória e no `.md`.
    """
    agora = now()
    with con:
        con.execute("DELETE FROM feedback_movements WHERE session_id=?",
                     (session_id,))
        for m in resultado.detectados:
            con.execute(
                """INSERT INTO feedback_movements
                   (session_id, pair_idx, kind, category, original_de,
                    corrected_de, ambiguous, created_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (session_id, m.idx, m.kind, m.category, m.original_de,
                 m.corrected_de, int(m.ambiguous), agora),
            )
    return len(resultado.detectados)


def precisao_recall(
    recasts: list[RecastDetectado],
    erros_do_batch: list[tuple[str, str]],
) -> dict[str, dict[str, float | int]]:
    """Por grupo de erro. Ambos os lados são aproximados — leia o cabeçalho.

    `erros_do_batch` é `(category, evidence_de)` de `error_events`. O casamento
    é por **categoria**, não por trecho: alinhar o trecho que o tutor repetiu ao
    vivo com o trecho que o batch isolou no áudio exigiria alinhamento temporal
    que a Live API não dá (R3). Casar por categoria é grosseiro e é o que dá
    para fazer honestamente — e é mais uma razão para o rótulo de aproximada.

    Só `kind='recast'` entra: `esclarecimento` nunca tem `category` (não
    corrige nada), comparar contra `error_events` não faz sentido para ele.
    """
    grupos: dict[str, dict[str, float | int]] = {}

    cats_batch: dict[str, int] = {}
    for cat, _ in erros_do_batch:
        cats_batch[cat] = cats_batch.get(cat, 0) + 1

    cats_recast: dict[str, int] = {}
    for r in recasts:
        if r.kind == "recast" and r.category:
            cats_recast[r.category] = cats_recast.get(r.category, 0) + 1

    for cat in sorted(set(cats_batch) | set(cats_recast)):
        no_batch = cats_batch.get(cat, 0)
        corrigidos = cats_recast.get(cat, 0)
        acertos = min(no_batch, corrigidos)
        grupos[cat] = {
            "erros_no_audio": no_batch,
            "recasts_ao_vivo": corrigidos,
            # Precisão: dos recasts que o tutor deu, quantos correspondem a erro
            # que o batch confirmou no áudio.
            "precisao": (acertos / corrigidos) if corrigidos else 0.0,
            # Recall: dos erros que o batch achou, quantos o tutor corrigiu.
            "recall": (acertos / no_batch) if no_batch else 0.0,
        }
    return grupos


def escrever_relatorio(
    caminho: pathlib.Path,
    grupos: dict[str, dict[str, float | int]],
    resultado: ResultadoRecast,
) -> None:
    """O rótulo vai no TOPO, antes da tabela. Ver o cabeçalho do módulo."""
    linhas = [
        "# Recasts ao vivo × erros no áudio",
        "",
        "> **MÉTRICA APROXIMADA.** O recast é implícito por desenho: não há marca",
        "> no texto dizendo que aquilo foi uma correção. Estes números vêm de uma",
        "> passada de LLM sobre pares (turno do aluno, turno do tutor), e esse",
        "> detector **não foi medido** — não existe fixture anotada de recast e",
        "> ninguém contou a precisão dele.",
        ">",
        f"> Pares avaliados: **{resultado.n_pares}** · "
        f"recasts detectados: **{resultado.n_recasts}** · "
        f"esclarecimentos detectados: **{resultado.n_esclarecimentos}** · "
        f"**ambíguos: {resultado.n_ambiguos}**",
        ">",
        "> O casamento com o batch é por CATEGORIA, não por trecho: alinhar o",
        "> trecho repetido ao vivo com o trecho isolado no áudio exigiria",
        "> alinhamento temporal que a Live API não dá (R3).",
        ">",
        "> **A precisão deste detector NÃO está medida** — nem para recast",
        "> nem para esclarecimento. É o único instrumento do projeto que",
        "> julga comportamento pedagógico sem taxa de erro medida (C-9). O",
        "> molde do V-3 (`scripts/feedback_label.py`) existe para medi-la; a",
        "> tabela abaixo é útil como contagem, não como precisão até que ela",
        "> rode.",
        "",
        "| grupo de erro | erros no áudio | recasts ao vivo | precisão~ | recall~ |",
        "|---|---:|---:|---:|---:|",
    ]
    for cat, v in grupos.items():
        linhas.append(
            f"| {cat} | {v['erros_no_audio']} | {v['recasts_ao_vivo']} | "
            f"{v['precisao']:.0%} | {v['recall']:.0%} |"
        )
    if not grupos:
        linhas.append("| _(nada a comparar)_ | 0 | 0 | — | — |")
    if resultado.erro:
        linhas += ["", f"**Falha parcial do detector:** {resultado.erro}"]

    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")
