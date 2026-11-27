"""O pedido de fim da sessão, entregue ao laço de eventos em vez de à pilha.

### O que este módulo conserta (sessões 16 e 17)

As duas sessões acabaram do mesmo jeito: o Bruno clicou «encerrar», os dois WAV
fecharam com cabeçalho válido, e a sessão ficou `running` no banco — nem
gravada, nem abortada. A 16 ficou 15 min presa; a 17, 850,6 s e 36 turnos, e o
processo teve de ser morto à mão.

A causa não é o botão, e não é o segundo sinal que eu supus depois da 16.
`signal.signal` roda o handler **na thread principal, entre dois bytecodes**.
Durante a sessão a thread principal está dentro do laço de eventos, parada no
`select()` do IOCP. Um `raise KeyboardInterrupt` dali sobe pela **máquina do
asyncio**, não pela corrotina: sai de `run_forever`, sai de
`run_until_complete`, e cai no `__exit__` de `asyncio.run`, que chama
`_cancel_all_tasks` e espera para sempre por uma task do pipecat que não morre.

A pilha, medida com py-spy no processo preso da sessão 17:

    _poll (asyncio\\windows_events.py:774)
    run_until_complete (asyncio\\base_events.py:678)
    _cancel_all_tasks (asyncio\\runners.py:206)
    close (asyncio\\runners.py:70)
    __exit__ (asyncio\\runners.py:62)
    session_run (tutor\\cli\\session.py:213)

**A corrotina nunca recebe a exceção.** Por isso nenhuma das defesas que eu
construí depois da sessão 16 podia funcionar: o `except KeyboardInterrupt` de
`session/runner.py`, o de `live_backend.py` e a retentativa tripla em volta de
`save_turns_and_segments` estão todos escritos para uma exceção que atravessa a
corrotina, e ela não atravessa. Elas não estavam frouxas — estavam no prédio
errado. É por isso que a 17 repetiu a 16 apesar do bloco 26 inteiro.

### O que se faz no lugar

Encerrar já tinha um caminho cooperativo, e ele era o caminho **provado**: a
`end_session` setava `encerrada`, `_parar_quando_pedido` chamava
`worker.stop_when_done()`, o `converse` devolvia o record inteiro e o runner
gravava. Foi assim que as sessões 11, 12 e 15 acabaram. Quando o bloco 25 tirou
o poder de encerrar do modelo, o botão herdou o posto — e herdou por um lever
diferente, o sinal, sem que ninguém medisse que aquele lever não chega ao mesmo
lugar.

Então o handler deixa de levantar e passa a **entregar o pedido ao laço**, por
`call_soon_threadsafe`. É a chamada certa mesmo vindo da thread principal: o que
ela faz, além de enfileirar, é **acordar o selector** — que é exatamente onde a
thread está parada.

### O que fica de fora, de propósito

Se ninguém registrou laço nenhum, `pedir_fim` devolve `False` e quem chamou
levanta `KeyboardInterrupt` como antes. Essa é a janela **antes** de o pipeline
existir (planejamento, montagem) e **depois** de ele acabar; ali a exceção sobe
pela pilha de verdade, o `except KeyboardInterrupt` de `session/runner.py` a
apanha e `abort_session` roda. Aquele ramo continua certo e continua alcançável
— ele só nunca foi o caso das sessões 16 e 17.

Este módulo não decide nada sobre a sessão. Ele entrega um pedido, diz se
conseguiu entregar, e conta quantas vezes foi chamado. Quem encerra é o
`converse`, como sempre foi.
"""

from __future__ import annotations

import asyncio
import threading

_LOCK = threading.Lock()

#: `loop` e `evento` são a sessão viva; `pedidos` conta quantas vezes o fim foi
#: pedido, inclusive as vezes em que não havia a quem entregar. A contagem é
#: para a tela: quem clica de novo clicou porque achou que nada aconteceu, e
#: ficar mudo confirma a suspeita.
_ESTADO: dict[str, object] = {"loop": None, "evento": None, "pedidos": 0}


def registrar(loop: asyncio.AbstractEventLoop, evento: asyncio.Event) -> None:
    """Diz quem recebe o pedido de fim. Chamado pelo backend, com o laço vivo.

    Registrar duas vezes sem limpar é erro de programa, não condição de
    corrida: só há uma sessão por processo, e a segunda apagaria em silêncio o
    caminho de fim da primeira.
    """
    with _LOCK:
        if _ESTADO["loop"] is not None:
            raise RuntimeError(
                "já há uma sessão registrada para receber o pedido de fim. "
                "Duas sessões no mesmo processo deixariam o botão apontando "
                "para a errada.")
        _ESTADO["loop"] = loop
        _ESTADO["evento"] = evento


def limpar() -> None:
    """Tira o registro. Idempotente — roda em `finally`, inclusive após falha."""
    with _LOCK:
        _ESTADO["loop"] = None
        _ESTADO["evento"] = None


def pedir_fim() -> bool:
    """Pede o fim pelo caminho cooperativo. `False` = não havia a quem pedir.

    Roda **dentro de um handler de sinal**, então não bloqueia, não imprime e
    não levanta: só enfileira. `call_soon_threadsafe` acorda o selector, que é
    onde a thread principal está parada durante a sessão inteira.

    O laço já fechado é caso normal, não erro — é o sinal que chega no intervalo
    entre o fim do pipeline e o fim do processo. Ali não há nada a encerrar, e
    devolver `False` manda quem chamou levantar `KeyboardInterrupt`, que é o
    tratamento certo para essa janela.
    """
    with _LOCK:
        _ESTADO["pedidos"] = int(_ESTADO["pedidos"]) + 1
        loop = _ESTADO["loop"]
        evento = _ESTADO["evento"]
    if loop is None or evento is None or loop.is_closed():
        return False
    try:
        loop.call_soon_threadsafe(evento.set)
    except RuntimeError:
        # O laço fechou entre a leitura e a chamada. Mesma janela de cima.
        return False
    return True


def pedidos() -> int:
    """Quantas vezes o fim foi pedido neste processo. Para a tela, não para a lógica."""
    with _LOCK:
        return int(_ESTADO["pedidos"])


def zerar_pedidos() -> None:
    """Só para os testes: o contador é por processo e a suíte roda vários casos."""
    with _LOCK:
        _ESTADO["pedidos"] = 0
