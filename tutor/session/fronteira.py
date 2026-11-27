"""Fase 5, bloco 1.2 — a fronteira de bloco deixa de ser alvo e vira marca.

### O problema, com o número

`runner.py` grava `session_blocks` com o corte de 10 minutos que o desenho
pediu. A Live API **não** emite marca de fim de bloco, então esse corte é
**alvo, não medida** — está escrito no próprio `runner.py:151-156`.

Na sessão 9 a diferença foi de uma ordem de grandeza no tempo: o drill de
`kollokation` durou **66 s** (1,3 s a 66,2 s, 5 tarefas emitidas) dentro de um
bloco declarado de **600 s**. Os 534 s restantes são conversa livre com o
rótulo `grammatik` colado. A quota da janela declarada é 23,8 %; a do drill de
fato é **13,1 %**.

### A escolha, e o custo de cada candidata

Duas maneiras de a fronteira virar marca real:

| candidata | instante | custo |
|---|---|---|
| ferramenta `end_block`, irmã de `end_session` | exato | **mexe no loop de voz**: registro de tool, handler, caminho novo em `converse` |
| a tutora ANUNCIA e o turno é achado depois | granularidade de turno (~s) | uma regra no prompt + um `SELECT`. **Zero linha no caminho de voz** |

O enunciado pediu a mais barata **que não mexe no loop de voz**, e isso decide
sozinho: a primeira mexe. Há ainda um precedente contra ela — não se sabe se
`end_session` chegou a ser chamada na sessão 9, porque `ended_by` nunca foi
persistido; uma segunda ferramenta herdaria a mesma cegueira.

### A direção do erro, declarada

A frase é procurada **normalizada** (minúsculas, sem pontuação, espaços
colapsados) e por conteúdo, não por igualdade: o turno pode trazer mais texto em
volta. Se o modelo parafrasear, nada é encontrado, a fronteira continua `alvo` e
`v_quota_fala.pct` continua NULL.

>>> O erro possível é FALHAR EM MEDIR, nunca medir a fronteira errada. <<<

### Quando roda

No lote pós-sessão (`tutor/session/pos.py`), nunca ao vivo — D-2/D-3. Corrigir
uma fronteira depois é `UPDATE` em `session_blocks`, jamais reavaliação.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

#: A frase que a tutora tem de dizer para fechar o bloco de gramática. Vive
#: aqui, e `tutor/planner/prompt.py` a importa — duas grafias da mesma frase em
#: dois arquivos é a maneira conhecida de o detector procurar o que ninguém
#: mandou dizer. Há teste que exige a frase literal dentro do prompt montado.
MARCA_DE = "Soweit der Grammatikblock."

#: A mesma frase normalizada, que é o que de fato se procura.
_ALVO = "soweit der grammatikblock"

#: Fase 5, bloco 6 — a frase que fecha o AQUECIMENTO e abre a gramática. Mesmo
#: mecanismo, outra frase, e as duas são procuradas de forma independente: achar
#: uma e não a outra move uma fronteira só, e a que não foi achada continua
#: `alvo`. Medir metade é melhor que inventar a outra metade.
MARCA_AQUECIMENTO_DE = "So, jetzt zum Grammatikblock."

_ALVO_AQUECIMENTO = "so jetzt zum grammatikblock"

#: Fase 7, bloco 5. NÃO é uma fronteira de bloco — `_FRONTEIRAS`/`aplicar()`
#: não a procuram, e ela não move `session_blocks`. É o mesmo argumento do
#: cabeçalho do módulo (duas grafias da mesma frase é como o detector passa
#: a procurar o que ninguém mandou dizer), aplicado a uma frase que
#: `_METODE` manda a tutora usar como abertura de um pedido de
#: esclarecimento — para que, se um detector literal (molde `_TAREFA` em
#: `session/pos.py`) um dia quiser contar isso sem LLM, a frase exista num
#: lugar só. Hoje a contagem real é `feedback_movements.kind='esclarecimento'`
#: (Bloco 4, uma passada de LLM) — esta constante não alimenta isso ainda.
MARCA_ESCLARECIMENTO_DE = "Entschuldigung, was meinst du genau?"

#: Fase 7, bloco 6. A missão ocupa o LUGAR do bloco de gramática — ela tem a
#: própria frase de entrada (o aquecimento pode fechar para um dos dois, e só
#: um dos dois existe por sessão, ver a migration `0056`) e a própria frase
#: de saída. Duas frases NOVAS, não reaproveitadas: usar `MARCA_DE` para os
#: dois formatos misturaria, na mesma constante, sessões que rodaram drill
#: com sessões que rodaram missão — exatamente o erro que a versão de
#: formato existe para impedir em outro nível.
MARCA_AQUECIMENTO_MISSAO_DE = "So, jetzt zur Mission."
MARCA_MISSAO_DE = "Mission abgeschlossen."

_ALVO_AQUECIMENTO_MISSAO = "so jetzt zur mission"
_ALVO_MISSAO = "mission abgeschlossen"

_NAO_PALAVRA = re.compile(r"[^\w\s]+", re.UNICODE)


def normalizar(texto: str | None) -> str:
    """Minúsculas, sem pontuação, espaços colapsados. Nada de stemming."""
    if not texto:
        return ""
    return " ".join(_NAO_PALAVRA.sub(" ", texto.casefold()).split())


@dataclass(frozen=True)
class Marca:
    turn_idx: int
    #: Instante em ms do FIM do turno de anúncio, ou do início se não houver
    #: fim. O bloco acaba quando ela acaba de anunciar, não quando começa.
    t_ms: int


def detectar(con: sqlite3.Connection, session_id: int,
             alvo: str = _ALVO) -> Marca | None:
    """O primeiro turno da tutora que contém o anúncio. `None` se não houver.

    `alvo` já vem normalizado — são as duas constantes deste módulo, e não texto
    de fora. Passar frase crua aqui não acha nada, o que é a direção de erro
    correta e não vale um guard.
    """
    for r in con.execute(
        "SELECT idx, started_ms, ended_ms, text_live FROM session_turns "
        "WHERE session_id=? AND speaker='tutor' ORDER BY idx", (session_id,)
    ):
        if alvo not in normalizar(r["text_live"]):
            continue
        t = r["ended_ms"] if r["ended_ms"] is not None else r["started_ms"]
        if t is None:
            # Turno sem relógio não serve de fronteira: a fronteira É um
            # instante. Melhor não achar do que achar sem saber onde.
            continue
        return Marca(turn_idx=r["idx"], t_ms=int(t))
    return None


#: As fronteiras que este módulo sabe mover, em ordem: (frase normalizada, o
#: bloco que ela FECHA, o bloco que ela ABRE). O aquecimento é do bloco 6 e a
#: entrada dele vem primeiro porque é a primeira da sessão — a ordem aqui é a
#: da linha do tempo, e é a que faz a leitura do código bater com a da aula.
#:
#: Fase 7, bloco 6 — duas entradas NOVAS para a missão, que ocupa o lugar do
#: `grammatik`. `"aquecimento"` aparece como `fecha` em DUAS linhas — a do
#: drill e a da missão — e isso é seguro porque `session_blocks` só tem
#: `grammatik` OU `mission` por sessão (trigger da migration 0056, nunca os
#: dois): `aplicar()` descarta a entrada cujo `abre` não existe na sessão, e
#: sobra exatamente uma. Ver o comentário dentro de `aplicar()`.
_FRONTEIRAS = (
    (_ALVO_AQUECIMENTO,        "aquecimento", "grammatik"),
    (_ALVO_AQUECIMENTO_MISSAO, "aquecimento", "mission"),
    (_ALVO,                    "grammatik",   "gespraech"),
    (_ALVO_MISSAO,             "mission",     "gespraech"),
)


def aplicar(con: sqlite3.Connection, session_id: int) -> Marca | None:
    """Move as fronteiras dos blocos da sessão para as marcas. Idempotente.

    Cada fronteira é tratada **sozinha**: achar o anúncio do aquecimento e não
    achar o da gramática move uma e deixa a outra em `alvo`. Medir metade é o
    resultado honesto quando metade foi dita; costurar a que falta a partir da
    que existe seria inventar um instante.

    Um par só é movido quando os DOIS blocos dele existem — a sessão v2 não tem
    `aquecimento`, e a v3 tem os três. Retorna a marca da fronteira da
    **gramática**, que é a que a quota do drill depende, ou `None` se ela não
    foi aplicada.
    """
    blocos = {r["kind"]: r["id"] for r in con.execute(
        "SELECT id, kind FROM session_blocks WHERE session_id=?", (session_id,))}
    # `fecha` pode repetir entre linhas de `_FRONTEIRAS` (hoje só
    # "aquecimento", que fecha para "grammatik" OU para "mission") — por
    # isso o `abre` é guardado JUNTO com a marca, e não recuperado depois por
    # um dict genérico `fecha -> abre`, que colidiria na segunda entrada.
    achadas: dict[str, tuple[str, Marca]] = {}
    for alvo, fecha, abre in _FRONTEIRAS:
        if fecha not in blocos or abre not in blocos or fecha in achadas:
            continue
        marca = detectar(con, session_id, alvo)
        if marca is not None:
            achadas[fecha] = (abre, marca)

    with con:
        for fecha, (abre, marca) in achadas.items():
            con.execute("UPDATE session_blocks SET t_end_ms=?, "
                        "marca_turn_idx=? WHERE id=?",
                        (marca.t_ms, marca.turn_idx, blocos[fecha]))
            # `marca_turn_idx` do bloco do meio é escrita duas vezes numa
            # sessão de três blocos — pela marca que o abre e pela que o fecha
            # — e a que fica é a que o FECHA, porque `_FRONTEIRAS` está em
            # ordem cronológica. É o que se quer: a marca que interessa num
            # bloco é a que diz onde ele terminou.
            con.execute("UPDATE session_blocks SET t_start_ms=?, "
                        "marca_turn_idx=coalesce(marca_turn_idx, ?) WHERE id=?",
                        (marca.t_ms + 1, marca.turn_idx, blocos[abre]))

        # `fronteira` é do BLOCO, não da marca, e vale para os dois lados dele:
        # dizer `marca` com um lado ainda no alvo era o erro que este trecho
        # existe para não cometer — a quota do bloco sairia de uma janela
        # medida à esquerda e chutada à direita, que é a sessão 9 pela metade.
        #
        # A borda que é o começo ou o fim da SESSÃO conta como medida
        # (`sessions.duration_s` existe), pelo mesmo motivo que o bloco `livre`
        # sintético é `sessao` e não `alvo`.
        ordem = [k for k in ("aquecimento", "grammatik", "mission", "gespraech")
                 if k in blocos]
        for i, kind in enumerate(ordem):
            esquerda = i == 0 or ordem[i - 1] in achadas
            direita = i == len(ordem) - 1 or kind in achadas
            if esquerda and direita:
                con.execute("UPDATE session_blocks SET fronteira='marca' "
                            "WHERE id=?", (blocos[kind],))
    # A "gramática" que este retorno documenta é literal só no NOME do
    # parâmetro histórico (F5.1): é a fronteira do bloco do MEIO, seja ele
    # `grammatik` ou `mission` — os dois nunca coexistem (trigger da 0056),
    # então no máximo um dos dois `.get()` devolve algo.
    par = achadas.get("grammatik") or achadas.get("mission")
    return par[1] if par else None
