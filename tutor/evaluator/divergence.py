"""I-3: onde as duas engines discordam, preservado como sinal.

> "toda divergência vira linha em `asr_divergences` com o trecho isolado dos
> dois lados. É o único sinal gratuito de pronúncia que existe."

O contexto concreto: o R inicial do Bruno vira H (`Regelkreis` → `Hägelkreis`),
mas R em cluster sobrevive. Isso não aparece em transcript nenhum sozinho — só
aparece quando duas engines ouvem coisas diferentes no mesmo áudio. **Suprimir
divergência é apagar o dado.**

Nenhuma categoria de pronúncia é criada aqui, de propósito: acumula-se primeiro.

### Por que a comparação é por token e não por substring

Herdado do §10, e é a mesma razão de lá: a frase 06 opõe `Systeme` a `Systemen`,
e uma comparação por substring diria que `Systeme` está presente em `Systemen`.
A pontuação é normalizada fora da comparação, mas o **texto original de cada
lado** é o que vai para o banco — normalizar o que se grava seria destruir
justamente o detalhe que interessa.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

#: Token = palavra (inclui letras alemãs). Pontuação e dígitos ficam de fora da
#: COMPARAÇÃO; o texto gravado continua sendo o original.
_TOKEN = re.compile(r"[^\W\d_]+", re.UNICODE)


@dataclass(frozen=True)
class Divergencia:
    """Um trecho onde A e B discordam, com os dois lados preservados."""

    #: Vazio de um lado = divergência por omissão (uma engine ouviu, a outra
    #: não). É legítima — daí `asr_divergences` não ter CHECK de não-vazio nos
    #: spans, ao contrário de `asr_transcripts.text`.
    span_a: str
    span_b: str
    token_index: int
    kind: str  # 'substitution' | 'insertion' | 'deletion'


def tokenizar(texto: str) -> list[str]:
    return _TOKEN.findall(texto)


def _chave(token: str) -> str:
    """Forma usada só para COMPARAR. Nunca é o que se grava."""
    return token.casefold()


def comparar(texto_a: str, texto_b: str) -> list[Divergencia]:
    """Diff por token entre duas transcrições do MESMO segmento.

    `token_index` é a posição em palavras dentro de A — é o que a coluna de
    `asr_divergences` guarda. Offset temporal fica NULL: a Live API não dá word
    timestamps (R3), e inventar um seria fabricar precisão.
    """
    a, b = tokenizar(texto_a), tokenizar(texto_b)
    matcher = difflib.SequenceMatcher(
        None, [_chave(t) for t in a], [_chave(t) for t in b], autojunk=False
    )

    saida: list[Divergencia] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        saida.append(
            Divergencia(
                span_a=" ".join(a[i1:i2]),
                span_b=" ".join(b[j1:j2]),
                token_index=i1,
                # A nomenclatura é do ponto de vista de A: o que B tem a mais é
                # `insertion`, o que B não tem é `deletion`.
                kind={"replace": "substitution",
                      "insert": "insertion",
                      "delete": "deletion"}[tag],
            )
        )
    return saida


def similaridade(texto_a: str, texto_b: str) -> float:
    """Quanto as duas engines escreveram a mesma coisa, de 0 a 1.

    Por token, com a mesma `_chave()` do resto do módulo — dois transcripts que
    só diferem em caixa e pontuação são o mesmo transcript.
    """
    a = [_chave(t) for t in tokenizar(texto_a)]
    b = [_chave(t) for t in tokenizar(texto_b)]
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def concordam(texto_a: str, texto_b: str, *, limiar: float) -> bool:
    """As duas engines ouviram o MESMO ÁUDIO? É o insumo do I-2.

    I-2: morfologia só vira correção categórica com `engines_agree=1`. Medido:
    nenhuma engine única passa de 70% em morfologia, e o teto real é 50% — que
    é cara ou coroa. Uma correção de `adjektivdeklination` afirmada sobre uma
    engine só é um palpite com cara de veredito.

    **A pergunta mudou em 2026-08-05 (F2.11), e a mudança é deliberada.** Antes
    perguntávamos "as duas escreveram este trecho igual?", por subsequência de
    tokens do `evidence_de`. Isso deu acordo em 0 de 13 erros da sessão 6, e a
    auditoria mostrou que 6 dos 13 eram artefato do critério: o trecho carrega
    tanto tokens VIZINHOS ao erro (`Gehalt`, `eine`/`einer`) quanto o token DO
    PRÓPRIO erro (`feschtenden`), e exigir acordo sobre o segundo é exigir que
    as duas engines errem igual.

    Agora a pergunta é sobre o segmento inteiro: **a segunda engine estava
    ouvindo?** Quem decide *o que* foi dito continua sendo o verbatim (I-1);
    esta função só decide se há uma segunda escuta com que contar.

    `limiar` é obrigatório e vem de `EvaluatorSettings.agreement_min_ratio` —
    a tabela dos 13 e o custo da troca estão no comentário de lá.
    """
    return similaridade(texto_a, texto_b) >= limiar


def ancorado(transcript: str, trecho: str) -> bool:
    """`trecho` de fato ocorre em `transcript`? Barato, determinístico, e I-1.

    O contrato já diz que `evidence_de` tem de ser um recorte literal do
    `transcript_verbatim`. Dizer não basta: um modelo pode devolver a correção
    no lugar do trecho, ou repetir o lema que lhe foi dado. Isso passa por
    `min_length=1` no Pydantic e pela `CHECK (evidence_de <> '')` do banco, e
    ainda assim é afirmação sem prova — exatamente o que I-1 recusa.

    Medido na sessão 6: os 10 alvos vieram com o lema como evidência. Todos os
    10 estavam mesmo no verbatim, então a checagem passa — mas ela é o que
    separa "estava lá" de "o modelo repetiu o que eu pedi".
    """
    alvo = [_chave(t) for t in tokenizar(trecho)]
    if not alvo:
        return False
    return _contem(tokenizar(transcript), alvo)


def _contem(tokens: list[str], alvo: list[str]) -> bool:
    it = iter(_chave(t) for t in tokens)
    return all(any(t == esperado for t in it) for esperado in alvo)
