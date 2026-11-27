"""A vez de sondar. Serializa vários agentes contra a MESMA cota da Live API.

### Por que isto existe

`tutor sandbox` já isola por CAMINHO: `TUTOR_SANDBOX_DIR` dá a cada agente o
próprio banco, o próprio `sessions/` e o próprio `sandbox.pid`, então dois
agentes nunca disputam arquivo nenhum. **O que eles disputam é a cota**, e essa
não tem caminho: é uma só, é a do Bruno, e a Live API não expõe quanto sobra
(`live_backend.py:136`). Duas sessões Live simultâneas dobram o consumo
instantâneo e podem estourar o teto no meio das duas — e quem perde a sessão
seguinte é ele.

Então a regra do swarm é: **paralelos para pensar, serializados para gastar.**
Cada agente toma a vez antes do `sandbox start` e a devolve depois do
`sandbox end`.

### O que este arquivo NÃO faz

Não mata processo de ninguém, não força a vez e não decide que a vez alheia
«já devia ter acabado». Um lock que se rouba sozinho é um lock que não existe:
ele derrubaria a sessão de outro agente no meio, e o sintoma seria uma sessão
truncada sem causa aparente. Vez velha demais é **relatada**, e quem decide é
quem está lendo.

    python scripts/sonda_vez.py tomar  --agente sonda-a --espera-s 1800
    python scripts/sonda_vez.py ver
    python scripts/sonda_vez.py devolver --agente sonda-a
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent

#: Acima disto a vez é **relatada** como suspeita. Não é teto de execução e
#: nada acontece automaticamente ao cruzá-lo. NAO_CALIBRADO: a referência é a
#: sessão real do Bruno (700–850 s) mais folga para o lote pós-sessão.
SUSPEITA_S = 1800.0

#: Intervalo de espera. Irmão do `_LEGENDA_POLL_S` e do `turno.POLL_S`.
POLL_S = 2.0


def _lock() -> pathlib.Path:
    raiz = pathlib.Path(os.environ.get("TUTOR_SWARM_DIR",
                                       str(ROOT / "data" / "swarm")))
    raiz.mkdir(parents=True, exist_ok=True)
    return raiz / "vez.lock"


def _ler() -> dict | None:
    p = _lock()
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # Ilegível NÃO é livre. Um lock corrompido lido como ausente é a
        # falha silenciosa que este módulo existe para não ter: dois agentes
        # gastando ao mesmo tempo, sem ninguém sabendo por quê.
        return {"agente": "(ilegível)", "desde": 0.0, "ilegivel": True}


def tomar(agente: str, espera_s: float) -> int:
    limite = time.monotonic() + espera_s
    avisou = False
    while True:
        atual = _ler()
        if atual is None:
            # `x` é exclusivo: se dois agentes chegarem juntos, um perde e
            # volta ao laço. É o mesmo motivo de `os.replace` ser atômico no
            # `legenda.control` — a corrida tem de ser resolvida pelo SO.
            try:
                fd = os.open(_lock(), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump({"agente": agente, "desde": time.time(),
                               "pid": os.getpid()}, f)
                print(f"vez TOMADA por {agente}")
                return 0
            except FileExistsError:
                continue
        if atual.get("agente") == agente:
            print(f"a vez JÁ é de {agente} (reentrante, nada mudou)")
            return 0
        if not avisou:
            idade = time.time() - float(atual.get("desde") or 0)
            print(f"a vez é de {atual.get('agente')} há {idade:.0f} s — "
                  f"esperando (até {espera_s:.0f} s)")
            if idade > SUSPEITA_S:
                print(f"  [ATENÇÃO] passou de {SUSPEITA_S:.0f} s. Pode ser "
                      f"sessão travada. Isto NÃO rouba a vez: confira com "
                      f"`tutor sandbox status` no diretório daquele agente e "
                      f"decida à mão.")
            avisou = True
        if time.monotonic() > limite:
            print(f"não consegui a vez em {espera_s:.0f} s. "
                  f"NÃO gaste cota fora dela.")
            return 2
        time.sleep(POLL_S)


def devolver(agente: str) -> int:
    atual = _ler()
    if atual is None:
        print("a vez já estava livre.")
        return 0
    if atual.get("agente") != agente:
        # Devolver a vez alheia é o mesmo estrago de roubá-la.
        print(f"a vez é de {atual.get('agente')}, não de {agente}. "
              f"NÃO devolvida.")
        return 1
    _lock().unlink(missing_ok=True)
    print(f"vez DEVOLVIDA por {agente}")
    return 0


def ver() -> int:
    atual = _ler()
    if atual is None:
        print("livre")
        return 0
    idade = time.time() - float(atual.get("desde") or 0)
    print(f"ocupada por {atual.get('agente')} há {idade:.0f} s "
          f"(pid {atual.get('pid')})")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("acao", choices=["tomar", "devolver", "ver"])
    p.add_argument("--agente")
    p.add_argument("--espera-s", type=float, default=1800.0)
    a = p.parse_args()

    if a.acao == "ver":
        return ver()
    if not a.agente:
        print("--agente é obrigatório para tomar/devolver.")
        return 1
    return tomar(a.agente, a.espera_s) if a.acao == "tomar" \
        else devolver(a.agente)


if __name__ == "__main__":
    raise SystemExit(main())
