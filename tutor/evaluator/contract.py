"""O contrato do avaliador. I-1 é validação, não convenção.

> **I-1: nenhum veredito sem transcript verbatim no mesmo turno.**

Isso não é zelo formal, é o resultado medido do §10: mesmo modelo, mesmo áudio,
21 unidades de erro. Obrigado a transcrever antes de julgar → **81,0%**. Julgando
direto do áudio, sem emitir transcrição → **14,3%**. O que ancora o juízo é a
emissão da transcrição verbatim, não o acesso ao áudio.

Por isso `transcript_verbatim` é obrigatório **e não-vazio**, e por isso a
validação roda antes de qualquer linha entrar em `error_events`. Um JSON sem
transcrição não é um veredito ruim: não é um veredito.

`evaluations` tem a mesma regra no nível do banco
(`CHECK (valid = 0 OR transcript_id IS NOT NULL)`), então uma tentativa inválida
ainda é gravada — com `valid=0` e o motivo. Falha de contrato é dado, não coisa
para engolir.

### O que este módulo NÃO decide

Não decide `engines_agree` nem `confidence_tier`: isso é I-2, sai da comparação
entre as duas engines (`divergence.concordam`) e é aplicado por `runner.py`.
Deixar o modelo declarar a própria concordância seria pedir que ele avalie a si
mesmo — que é o que o §10 mostrou não funcionar.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

#: A taxonomia FECHADA do §7. Idêntica à `CHECK` de `error_events` — se as duas
#: divergirem, a inserção falha no banco em vez de gravar categoria inventada.
Categoria = Literal[
    # precisão residual
    "adjektivdeklination", "genus", "kasus_rektion", "wechselpraeposition",
    "praepositionalverb", "verbstellung", "konjunktiv", "genitiv",
    # naturalidade
    "kollokation", "modalpartikel", "konnektor", "register",
    "nominalstil", "wortstellung_information",
    # fluência
    "lexikalische_luecke", "umschreibung", "lusismus",
]

#: As categorias que I-2 protege: morfologia. Correção categórica delas exige
#: `engines_agree=1`. Bate com a primeira `CHECK` de `error_events`.
MORFOLOGIA: frozenset[str] = frozenset({
    "adjektivdeklination", "genus", "kasus_rektion", "wechselpraeposition",
    "genitiv",
})


class Erro(BaseModel):
    """Um erro apontado, com o trecho literal que o sustenta."""

    category: Categoria
    #: Trecho LITERAL do `transcript_verbatim`. Mesma disciplina de I-1 e da
    #: `CHECK` de `production_events`: afirmar sem o trecho é afirmar sem prova.
    evidence_de: str = Field(min_length=1)
    correction_de: str | None = None
    severity: Literal["impede_compreensao", "marca_estrangeiro", "registro"] | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("evidence_de")
    @classmethod
    def _nao_so_espaco(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("evidence_de vazio: erro sem trecho é afirmação sem prova")
        return v


class AlvoProduzido(BaseModel):
    """Um alvo da agenda que apareceu na fala. Insumo do F1.6.

    Detecção de produção **não** é casamento de string: o alemão flexiona
    (`Krankenkasse` → `Krankenkassen`, `der Krankenkasse`). Quem decide é o
    avaliador, que já leu o verbatim e já recebeu a lista de alvos — e tem de
    devolver o trecho literal, senão a `CHECK` de `production_events` recusa.
    """

    lemma: str = Field(min_length=1)
    evidence_de: str = Field(min_length=1)


class LacunaLexical(BaseModel):
    """Circunlóquio: ele quis dizer X e deu a volta. Alimenta `lexical_gaps`.

    Os DOIS campos são obrigatórios, e não por simetria: `lexical_gaps` existe
    para virar card no Anki na Fase 2, e uma lacuna sem a palavra que faltava
    não é acionável — seria uma linha dizendo "aqui faltou alguma coisa".
    `target_word_de` é `NOT NULL` no banco pela mesma razão.
    """

    umschreibung_de: str = Field(min_length=1)
    gemeint_de: str = Field(min_length=1)


class Veredito(BaseModel):
    """A resposta inteira do avaliador para UM segmento.

    A ordem dos campos não é decorativa: `transcript_verbatim` vem primeiro
    porque o modelo preenche na ordem em que gera, e I-1 exige que a
    transcrição seja **emitida antes** do juízo. Um schema que pedisse os erros
    primeiro estaria pedindo exatamente a C5, que mediu 14,3%.
    """

    transcript_verbatim: str = Field(min_length=1)
    errors: list[Erro] = Field(default_factory=list)
    produced_targets: list[AlvoProduzido] = Field(default_factory=list)
    lexical_gaps: list[LacunaLexical] = Field(default_factory=list)
    #: Autocorreção sai daqui, do verbatim — não do VAD e não de regex.
    self_corrections: list[str] = Field(default_factory=list)

    @field_validator("transcript_verbatim")
    @classmethod
    def _i1(cls, v: str) -> str:
        if not v.strip():
            raise ValueError(
                "transcript_verbatim vazio: I-1 proíbe veredito sem transcrição "
                "verbatim no mesmo turno (medido: 81,0% com, 14,3% sem)"
            )
        return v


class ContratoViolado(ValueError):
    """O JSON não é um veredito. Vai para `evaluations` com `valid=0`."""


def parse(payload: object) -> Veredito:
    """Valida sem consertar nada do conteúdo.

    Não normalizamos o transcript, não removemos hesitação, não corrigimos
    ortografia: qualquer "limpeza" aqui apagaria justamente o erro que o
    verbatim existe para preservar.
    """
    try:
        return Veredito.model_validate(payload)
    except Exception as exc:  # noqa: BLE001
        raise ContratoViolado(str(exc)) from exc
