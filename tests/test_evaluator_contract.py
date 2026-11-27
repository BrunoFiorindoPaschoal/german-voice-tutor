"""I-1 e a taxonomia fechada, como validação. Sem API."""

from __future__ import annotations

import pathlib
import typing

import pytest

from tutor.evaluator.contract import (
    MORFOLOGIA,
    Categoria,
    ContratoViolado,
    parse,
)

_MIGRATION = (pathlib.Path(__file__).resolve().parent.parent
              / "migrations" / "0004_sessions_and_evaluation.sql")


def _minimo(**extra):
    return {"transcript_verbatim": "ich habe nach Hause gegangen", **extra}


def test_veredito_minimo_passa():
    v = parse(_minimo())
    assert v.transcript_verbatim.startswith("ich habe")
    assert v.errors == []


def test_sem_transcricao_nao_e_veredito():
    """A diferença medida: 81,0% com transcrição, 14,3% sem."""
    with pytest.raises(ContratoViolado):
        parse({"errors": [{"category": "genus", "evidence_de": "der Mädchen"}]})


def test_transcricao_vazia_nao_e_veredito():
    with pytest.raises(ContratoViolado):
        parse({"transcript_verbatim": "   "})


def test_erro_sem_trecho_e_recusado():
    """Afirmar um erro sem o trecho é afirmação sem prova."""
    with pytest.raises(ContratoViolado):
        parse(_minimo(errors=[{"category": "genus", "evidence_de": ""}]))


def test_categoria_fora_da_taxonomia_e_recusada():
    with pytest.raises(ContratoViolado):
        parse(_minimo(errors=[{"category": "aussprache", "evidence_de": "x"}]))


def test_confianca_fora_de_0_1_e_recusada():
    with pytest.raises(ContratoViolado):
        parse(_minimo(errors=[
            {"category": "genus", "evidence_de": "der Mädchen", "confidence": 1.4}
        ]))


def test_alvo_produzido_exige_trecho_literal():
    """A `CHECK` de `production_events` recusaria depois; melhor recusar aqui."""
    with pytest.raises(ContratoViolado):
        parse(_minimo(produced_targets=[{"lemma": "bohren", "evidence_de": ""}]))


def test_taxonomia_do_contrato_bate_com_a_do_banco():
    """Se as duas divergirem, a inserção falha no banco em vez de gravar lixo."""
    do_contrato = set(typing.get_args(Categoria))

    # Lemos a lista direto do SQL da migration: é a fonte da `CHECK`.
    sql = _MIGRATION.read_text(encoding="utf-8")
    bloco = sql.split("category    TEXT    NOT NULL CHECK (category IN (")[1]
    bloco = bloco.split("))")[0]
    do_banco = {p.strip().strip("',") for p in bloco.replace("\n", " ").split()
                if p.strip().startswith("'")}

    assert do_contrato == do_banco, (
        f"só no contrato: {do_contrato - do_banco} · só no banco: {do_banco - do_contrato}"
    )


def test_morfologia_do_contrato_bate_com_a_check_do_i2():
    """I-2 protege exatamente estas categorias, e a `CHECK` é quem manda."""
    sql = _MIGRATION.read_text(encoding="utf-8")
    bloco = sql.split("category NOT IN (")[1].split(")")[0]
    da_check = {p.strip().strip("',") for p in bloco.replace("\n", " ").split()
                if p.strip().startswith("'")}
    assert MORFOLOGIA == da_check
