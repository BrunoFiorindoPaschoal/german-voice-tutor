"""Fidelidade ao baseline §10, byte a byte.

Os prompts de `tutor/evaluator/prompts.py` não são texto novo: são as strings
exatas que produziram os 81,0% da C2 e da C4 em
`baselines/asr_error_preservation/2026-08-04.json`.

Editar um dos dois lados sem o outro não quebraria nada em execução — só
tornaria a comparação com o baseline falsa. Este teste é a única coisa entre
essa edição e um número que parece medido e não é.
"""

from __future__ import annotations

import ast
import pathlib

from tutor.evaluator.prompts import LITERAL_PROMPT_DE, VERBATIM_INSTRUCTION

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "run_transcription.py"


def _constante(nome: str) -> str:
    """Lê a constante do script sem importá-lo (ele exige chaves no `.env`)."""
    arvore = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    for no in arvore.body:
        if isinstance(no, ast.Assign) and any(
            isinstance(alvo, ast.Name) and alvo.id == nome for alvo in no.targets
        ):
            return ast.literal_eval(no.value)
    raise AssertionError(f"{nome} não existe mais em {SCRIPT.name}")


def test_prompt_literal_da_c2_bate_com_o_do_baseline():
    assert LITERAL_PROMPT_DE == _constante("LITERAL_PROMPT_DE")


def test_instrucao_verbatim_da_c4_bate_com_a_do_baseline():
    assert VERBATIM_INSTRUCTION == _constante("VERBATIM_INSTRUCTION")
