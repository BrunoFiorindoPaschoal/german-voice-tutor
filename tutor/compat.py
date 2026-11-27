"""Contorno de um guard do nltk que a nossa disposição de diretórios dispara.

**Importar isto ANTES de qualquer coisa do Pipecat.**

## O problema, medido

`pipecat.utils.string.match_endofsentence` importa `nltk`, e o `nltk` 3.10
instala um `MetaPathFinder` (`nltk/inisec.py:128`) que **bloqueia qualquer import
que ele inicie cujo módulo resolva para dentro do diretório de trabalho atual**.
A intenção é impedir que um arquivo malicioso no cwd sequestre um import do nltk.

Neste projeto o `.venv/` fica **dentro** da pasta do projeto. Rodando o `tutor`
de `C:\\Users\\bhfpa\\Desktop\\Bruno\\Tutor` (que é o normal), o
`site-packages` está literalmente sob o cwd, então `Path(spec.origin).
relative_to(cwd)` passa para **toda** dependência e o guard dispara em cascata:

    ImportError: Blocked import of regex from current working directory
    ImportError: Blocked import of defusedxml from current working directory

Não é falha de segurança nossa nem do nltk: é uma heurística de caminho batendo
numa disposição de diretórios legítima. `PYTHONSAFEPATH` e `-P` **não resolvem** —
eles mexem no `sys.path`, e o teste é de caminho físico, não de `sys.path`.

## O contorno

1. Importar o `nltk` com o cwd temporariamente fora da árvore do projeto. O
   guard lê `Path.cwd()` dinamicamente, então de outro diretório ele não
   reconhece o `site-packages` como "dentro do cwd" e deixa passar.
2. Remover o finder do `sys.meta_path` depois. Sem isso, qualquer import
   preguiçoso que o nltk fizesse mais tarde (já de volta no diretório do
   projeto) voltaria a estourar, e o sintoma apareceria no meio de uma sessão
   em vez de na inicialização.

O `chdir` é global, e por isso acontece **uma vez, no import**, antes de existir
qualquer tarefa concorrente. É restaurado em `finally`.

## A alternativa, se isto incomodar

Mover o `.venv/` para fora da pasta do projeto elimina a causa. É mudança no
ambiente do Bruno e no diário do projeto, então não foi feita sem perguntar.
"""

from __future__ import annotations

import contextlib
import os
import pathlib
import sys
import tempfile

_aplicado = False


def _site_packages_dentro_do_cwd() -> bool:
    try:
        cwd = pathlib.Path.cwd().resolve()
    except FileNotFoundError:
        return False
    for p in sys.path:
        if not p or "site-packages" not in p:
            continue
        with contextlib.suppress(ValueError, OSError):
            pathlib.Path(p).resolve().relative_to(cwd)
            return True
    return False


def liberar_nltk() -> None:
    """Idempotente. Sem efeito se o guard não estiver no caminho."""
    global _aplicado
    if _aplicado:
        return
    _aplicado = True

    if not _site_packages_dentro_do_cwd():
        return

    anterior = os.getcwd()
    try:
        os.chdir(tempfile.gettempdir())
        import nltk  # noqa: F401  — só para disparar o import completo
    except Exception:
        # Se nem assim importar, deixamos o erro real aparecer no import do
        # Pipecat, com o traceback dele — que é mais informativo que um nosso.
        return
    finally:
        with contextlib.suppress(OSError):
            os.chdir(anterior)

    # Tira o finder de circulação: um import preguiçoso do nltk no meio de uma
    # sessão estouraria de novo, e aí o sintoma seria muito pior de diagnosticar.
    sys.meta_path = [
        f for f in sys.meta_path
        if type(f).__module__ != "nltk.inisec"
    ]


liberar_nltk()
