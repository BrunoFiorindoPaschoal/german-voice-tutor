"""Fase 5, bloco 5 — o orçamento do bloco de gramática é de TAREFAS.

O C-F4-12 previu que o bloco viraria aula. Não previu o que aconteceu: **ele
acabou.** A sessão 9 declarou uma janela de 0 a 600 000 ms e o drill inteiro
coube entre 1,3 s e 66,2 s — cinco itens, 11 % da janela. O resto dos dez
minutos foi conversa livre rotulada como bloco de gramática, e é dali que saía
o 23,8 % que a tela chamava de quota do bloco (bloco 1).

O conserto não é esticar o tempo. É parar de orçar em tempo.

## Por que o tempo não serve de orçamento

Duas medidas, ambas da sessão 9, ambas com n minúsculo:

* **12,0 s por tarefa** no drill: da emissão da tarefa 1 (`Frage`, 1 288 ms) à
  forma correta da tarefa 5 (`führen`, 61 403 ms), dividido por 5. São cinco
  tarefas de UMA palavra, e o Bruno respondeu as cinco.
* **63,0 s de ciclo** tutora → tutora na conversa livre da mesma sessão
  (mediana de 7 ciclos, de 18,4 a 173,1 s). É o que custa um turno em que ele
  fala uma frase inteira.

Uma tarefa que pede FRASE — e onze das dezessete pedem — não foi medida.
Nenhuma vez. O que se sabe é que ela está **entre** 12 e 63 segundos, e essa
faixa é larga demais para converter em número de tarefas:

    N tarefas    a 12,0 s        a 63,0 s
    ---------    ------------    ------------
        5           60 s            315 s
        8           96 s            504 s
       10          120 s            630 s
       12          144 s            756 s
       15          180 s            945 s
       45          540 s          2 835 s

Para preencher 600 s honestamente seriam 10 tarefas pelo limite de cima ou 50
pelo de baixo. Não existe N que satisfaça os dois. **Então o tempo deixa de ser
o alvo**: vira teto.

## O que passa a ser o desenho

`TAREFAS_ALVO = 10` é o orçamento, e o bloco acaba quando ele se esgota — a
tutora anuncia a marca do bloco 1 e a fronteira vira medida. `TETO_MS` continua
sendo 600 000 e é só isso: um teto, para o bloco não virar a sessão inteira se
o ritmo despencar.

Dez, e não outro número, porque é o **menor** orçamento cuja estimativa alcança
a janela declarada. Cinco e oito cabem no teto sempre (no máximo 315 s e 504 s)
— seriam o bloco da sessão 9 de novo, com outro rótulo. De dez para cima todos
cruzam, e aí o critério vira o oposto: quanto menor, menos ele aposta num ritmo
que ninguém mediu. Dez dobra a produção medida da sessão 9 e, no pior ritmo já
observado nesta máquina, encosta no teto sem depender dele.

A sessão 10 mede. Até lá isto é um alvo com aritmética explícita, não um
resultado — e `v_orcamento_de_tarefas` mostra o alvo ao lado do que de fato
saiu, para que a próxima escolha de N venha de dado e não de novo desta prosa.
"""

from __future__ import annotations

#: Quantas tarefas a tutora deve emitir E fechar no bloco de gramática.
TAREFAS_ALVO = 10

#: Teto duro, em ms. Não é mais alvo: é o ponto em que o bloco para de comer a
#: sessão. A fronteira REAL é a marca (`session/fronteira.py`).
TETO_MS = 10 * 60 * 1000

#: Segundos por tarefa no drill de palavra única. Medido na sessão 9, n = 5
#: tarefas, um bloco. **Não é o custo de uma tarefa que pede frase.**
SEG_POR_TAREFA_DRILL = 12.0

#: Segundos de ciclo tutora → tutora na conversa livre. Mediana de 7 ciclos da
#: sessão 9. Serve de limite SUPERIOR para a tarefa que pede frase.
SEG_POR_CICLO_LIVRE = 63.0

#: A faixa em que uma tarefa que pede frase deve cair. Ninguém mediu esse
#: ponto, e declarar a faixa é o que sobra: entre o drill e o ciclo livre.
FAIXA_SEG_POR_TAREFA = (SEG_POR_TAREFA_DRILL, SEG_POR_CICLO_LIVRE)

#: Candidatos considerados, com o que cada um produz. É a tabela do docstring,
#: em dado, para o script de calibração não a reescrever à mão.
CANDIDATOS = (5, 8, 10, 12, 15, 45)


def estimativa_s(n_tarefas: int) -> tuple[float, float]:
    """Duração estimada do bloco, em segundos: (piso, teto) da faixa medida."""
    lo, hi = FAIXA_SEG_POR_TAREFA
    return n_tarefas * lo, n_tarefas * hi


def cabe_no_teto(n_tarefas: int) -> str:
    """`sempre`, `nunca` ou `talvez` — se a estimativa cruza `TETO_MS`.

    `talvez` é o único veredito aceitável para o orçamento escolhido: `sempre`
    quer dizer que o bloco é curto demais para a janela declarada, e `nunca`
    quer dizer que o teto será batido antes do orçamento acabar, que é a
    sessão 9 ao contrário.
    """
    piso, teto = estimativa_s(n_tarefas)
    limite = TETO_MS / 1000
    if teto <= limite:
        return "sempre"
    if piso >= limite:
        return "nunca"
    return "talvez"


def configuracoes() -> list[dict]:
    """A tabela de candidatos, com o número que cada um produz."""
    return [
        {
            "n_tarefas": n,
            "estimativa_min_s": round(estimativa_s(n)[0]),
            "estimativa_max_s": round(estimativa_s(n)[1]),
            "cabe_no_teto": cabe_no_teto(n),
            "escolhido": n == TAREFAS_ALVO,
        }
        for n in CANDIDATOS
    ]
