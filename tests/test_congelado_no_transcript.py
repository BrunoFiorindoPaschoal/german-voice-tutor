"""F5.14 — a lista do que é congelado a partir de `asr_transcripts` não pode
envelhecer em silêncio.

O §8.5 do fechamento parcial da Fase 5 é o motivo inteiro deste arquivo:

> reavaliar não move só o veredito. Move tudo que foi congelado a partir do
> transcript. Eu previ duas baixas (a fila e os fatos) e havia uma terceira.
> Antes da próxima reavaliação, a pergunta é «o que mais foi congelado a partir
> de `asr_transcripts`?», e a resposta não é óbvia por inspeção — foi um teste
> que a deu.

Havia uma quarta: `lt_matches`. Estes testes existem para que a quinta seja
achada por varredura e não por sorte.
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.evaluator import congelados as C
from tutor.evaluator import runner as R
from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    c.execute("""INSERT INTO sessions (id, started_at, agenda, status)
                 VALUES (6, 'x', '{}', 'evaluated')""")
    c.commit()
    return c


def test_toda_FK_para_asr_transcripts_esta_DECLARADA(con):
    """A varredura que a §8.5 pediu, virada em guarda.

    Uma tabela nova que aponte para `asr_transcripts` e não entre em
    `DEPENDENTES` é exatamente o que aconteceu com `bruno_facts` entre a Fase 4
    e a reavaliação de 2026-08-08: chegou depois, ninguém releu a lista, e o
    conserto custou 203 chamadas para ser descoberto.
    """
    declarados = {d.nome for d in C.DEPENDENTES}
    tabelas = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")]
    apontam = {t for t in tabelas
               for f in con.execute(f'PRAGMA foreign_key_list("{t}")')
               if f["table"] == "asr_transcripts"}
    faltando = apontam - declarados
    assert not faltando, (
        f"tabelas que apontam para asr_transcripts e não estão declaradas em "
        f"tutor/evaluator/congelados.py: {sorted(faltando)}. "
        "Declare o tratamento (religado/apagado/marcado) antes de reavaliar "
        "qualquer coisa — ver o §8.5 do FASE-5-FECHAMENTO-PARCIAL.md.")


def test_todo_dependente_declarado_ainda_existe(con):
    """Ponteiro morto é pior que lacuna declarada — mesma regra do DIRECAO_DE_ERRO.

    Uma lista que cita tabela apagada dá a mesma confiança que uma lista certa,
    e é a legenda errada outra vez.
    """
    tabelas = {r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for d in C.DEPENDENTES:
        assert d.tratamento in C.TRATAMENTOS
        if d.tratamento == "fora_do_banco":
            assert (pathlib.Path(__file__).resolve().parent.parent
                    / d.nome).exists(), f"{d.nome} não existe mais"
        else:
            assert d.nome in tabelas, f"{d.nome} não é tabela deste banco"


def test_o_inventario_conta_contra_o_banco(con):
    """A lista sem número é frase; com número é decisão."""
    con.execute("""INSERT INTO lt_matches (session_id, segment_idx, rule_id,
                     lt_category, message, offset_chars, length_chars, trecho)
                   VALUES (6, 1, 'R', 'C', 'm', 0, 5, 'keine')""")
    con.commit()
    por_nome = {d.nome: n for d, n in C.inventario(con, 6)}
    assert por_nome["lt_matches"] == 1
    assert por_nome["baselines/asr_hallucination/"] is None  # não mora no banco


# --------------------------------------------------------------------------- #
# A quarta baixa
# --------------------------------------------------------------------------- #

def test_reavaliar_MARCA_lt_matches_em_vez_de_apagar(con):
    """Apagar destruiria a prova de que a defasagem existiu; deixar em silêncio
    seria mostrar offset que recorta outro texto. A terceira saída é marcar."""
    con.execute("""INSERT INTO lt_matches (session_id, segment_idx, rule_id,
                     lt_category, message, offset_chars, length_chars, trecho)
                   VALUES (6, 1, 'R', 'C', 'm', 0, 5, 'keine')""")
    con.commit()

    R._limpar_derivados(con, 6)

    linha = con.execute("SELECT defasado_em, trecho FROM lt_matches").fetchone()
    assert linha["trecho"] == "keine", "a linha não pode ser apagada"
    assert linha["defasado_em"], "e não pode sobreviver sem marca"


def test_lt_matches_nao_esta_em_DERIVADOS_e_isso_e_deliberado():
    assert "lt_matches" not in R._DERIVADOS


def test_as_82_linhas_reais_ja_nascem_marcadas(con):
    """A migration 0035 carimba as sessões que a reavaliação de 2026-08-08
    tocou. Se alguém a reescrever para carimbar só as que quebraram por
    substring, este teste é onde a discussão volta: 39 de 82 é o que a
    aproximação vê, e 82 é o que se sabe."""
    caminho = MIGR / "0035_congelado_no_transcript.sql"
    sql = caminho.read_text(encoding="utf-8")
    assert "UPDATE lt_matches" in sql and "defasado_em = '2026-08-08'" in sql
    assert "session_id IN (5, 6, 7, 8, 9)" in sql
