"""F5.14 — o que foi congelado a partir de `asr_transcripts`, declarado.

O §8.5 do fechamento parcial da Fase 5 termina com uma pergunta e uma
admissão: «Antes da próxima reavaliação, a pergunta é *o que mais foi congelado
a partir de `asr_transcripts`?*, e a resposta não é óbvia por inspeção — foi um
teste que a deu.»

Este módulo é a resposta virada em código. Ele existe porque reavaliar **não
move só o veredito**: move tudo que foi congelado a partir do transcript, e o
histórico é que a lista sempre tinha um item a mais do que eu previa. Em
2026-08-08 eu previ duas baixas, houve uma terceira (a fixture do V-3, achada
por um teste) e havia uma quarta que ninguém tinha olhado (`lt_matches`, 39 de
82 trechos apontando para texto que não existe mais).

### O que ele NÃO é

Não é proteção. Nada aqui impede uma reavaliação, e nada aqui desfaz uma. É
**declaração antes do gasto**: `tutor eval run --dry-run` imprime esta lista
com as contagens do banco, para que a pergunta seja feita quando ela ainda é
barata — antes das 203 chamadas, não depois.

### A regra que sustenta a lista

Todo dependente novo tem de entrar aqui, e há teste que varre o `sqlite_master`
e reprova FK para `asr_transcripts` que não esteja declarada
(`tests/test_congelado_no_transcript.py`). Uma lista que envelhece em silêncio
é a legenda errada de novo — pior que lista nenhuma, porque dá confiança.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

#: Como o dependente atravessa (ou não) uma reavaliação.
#: - `religado`: existe chave natural, e o código a refaz sozinho.
#: - `apagado`: é veredito, e reavaliar o substitui por desenho.
#: - `marcado`: sobrevive defasado, e a defasagem fica visível.
#: - `fora_do_banco`: arquivo versionado; nenhum código o toca.
TRATAMENTOS = ("religado", "apagado", "marcado", "fora_do_banco")


@dataclass(frozen=True)
class Dependente:
    nome: str
    via: str
    tratamento: str
    nota: str
    #: SQL que conta as linhas em risco de UMA sessão. `None` para o que não
    #: mora no banco.
    contagem_sql: str | None = None


DEPENDENTES: tuple[Dependente, ...] = (
    Dependente(
        nome="evaluations",
        via="FK evaluations.transcript_id",
        tratamento="apagado",
        nota="é o veredito. Reavaliar substitui — é o ponto do comando.",
        contagem_sql="SELECT count(*) FROM evaluations WHERE session_id=?",
    ),
    Dependente(
        nome="asr_divergences",
        via="FK asr_divergences.transcript_a_id / transcript_b_id",
        tratamento="apagado",
        nota="I-3 é derivado do par de transcripts da rodada; sem rodada, sem par.",
        contagem_sql="SELECT count(*) FROM asr_divergences WHERE session_id=?",
    ),
    Dependente(
        nome="error_events",
        via="FK indireta, via evaluations",
        tratamento="apagado",
        nota="veredito. Mas veja `anki_write_queue`: o id dele é apontado de fora.",
        contagem_sql="SELECT count(*) FROM error_events WHERE session_id=?",
    ),
    Dependente(
        nome="bruno_facts",
        via="FK bruno_facts.evidence_segment_id",
        tratamento="religado",
        nota="F5.12. Chave natural (session_id, segment_idx, config_label). "
             "Segmentação diferente deixa o fato SEM âncora, e isso é o certo: "
             "âncora chutada seria a I-1 afirmando procedência falsa.",
        contagem_sql="SELECT count(*) FROM bruno_facts f JOIN asr_transcripts t "
                     "ON t.id=f.evidence_segment_id WHERE t.session_id=?",
    ),
    Dependente(
        nome="anki_write_queue",
        via="origin_id → error_events.id, SEM foreign key",
        tratamento="religado",
        nota="F5.13. Chave de CONTEÚDO da origem, porque error_events não tem "
             "outra chave natural. Veredito diferente deixa órfão, e órfão é "
             "resultado. Em 2026-08-08 foram 16 de 16, e nenhuma volta.",
        contagem_sql="SELECT count(*) FROM anki_write_queue WHERE session_id=?",
    ),
    Dependente(
        nome="lt_matches",
        via="(session_id, segment_idx) + offsets de caractere no texto",
        tratamento="marcado",
        nota="F5.14, a quarta baixa — e a que ninguém tinha olhado. Não está em "
             "`_DERIVADOS`: sobrevive à reavaliação apontando para texto que "
             "mudou. Medido em 2026-08-08: 39 de 82 trechos não ocorrem em "
             "transcript nenhum, 41 de 82 têm offset que não recorta o trecho. "
             "Rodar o LT de novo custa ZERO cota e limpa a marca.",
        contagem_sql="SELECT count(*) FROM lt_matches WHERE session_id=?",
    ),
    Dependente(
        nome="segment_anchoring",
        via="(session_id, segment_idx) da segmentação corrente",
        tratamento="apagado",
        nota="F6.1. Derivada: `ancoragem.recalcular()` apaga e reescreve, e roda "
             "no fim de `avaliar()` de propósito. Segmentação diferente muda o "
             "`pal/s` de todo segmento, então sobreviver seria pior que sumir — "
             "é o modo de falha do `lt_matches`, evitado por desenho.",
        contagem_sql="SELECT count(*) FROM segment_anchoring WHERE session_id=?",
    ),
    Dependente(
        nome="event_anchor",
        via="reconstruída do `raw_json` da avaliação que originou cada evento",
        tratamento="apagado",
        nota="F6.1, e a QUINTA baixa está aqui dentro. `production_events` "
             "sobrevive à reavaliação por C-15 (append-only) e a PROCEDÊNCIA "
             "dela não: reavaliar substitui a avaliação de onde o trecho veio e "
             "o par (lemma, evidence_de) deixa de casar. Medido em 2026-08-11: "
             "19 dos 43 `produced` ficam sem âncora, e os 19 estão TODOS nas "
             "quatro sessões reavaliadas (6, 7, 8, 9). Eles saem como "
             "`desconhecida` no eixo ancorado — nunca como limpos.",
        contagem_sql="SELECT count(*) FROM event_anchor WHERE session_id=?",
    ),
    Dependente(
        nome="baselines/asr_hallucination/",
        via="c2_texto copiado do transcript, com rótulo HUMANO ao lado",
        tratamento="fora_do_banco",
        nota="F5.12.b. A C2 não é determinística: mesmo áudio, texto diferente "
             "em 1 de 37 segmentos. A fixture NÃO é regenerada — rótulo humano "
             "sobre texto que ninguém julgou seria a versão de laboratório da "
             "«legenda errada é pior que ausente». Ver DEFASADOS em "
             "tests/test_v3_fixture.py.",
    ),
    Dependente(
        nome="baselines/error_events/",
        via="snapshot JSON do veredito e da fila",
        tratamento="fora_do_banco",
        nota="F5.11. É o caminho de volta, e só existe porque foi gravado ANTES. "
             "Grave o próximo antes da próxima reavaliação.",
    ),
)


def inventario(con: sqlite3.Connection, session_id: int) -> list[tuple[Dependente, int | None]]:
    """Quantas linhas de cada dependente esta sessão tem, agora.

    O número é o que dá peso à lista: «`lt_matches` defasa» é uma frase, «50
    linhas de `lt_matches` da sessão 8 vão defasar» é uma decisão.
    """
    saida = []
    for d in DEPENDENTES:
        if d.contagem_sql is None:
            saida.append((d, None))
            continue
        saida.append((d, con.execute(d.contagem_sql, (session_id,)).fetchone()[0]))
    return saida
