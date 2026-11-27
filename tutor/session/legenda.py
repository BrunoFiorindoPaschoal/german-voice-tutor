"""Fase 6, bloco 15 — o interruptor de legenda, e quem tem direito de gravar.

### O problema que este módulo resolve

O Bruno quer virar a legenda **no meio da conversa**, de um clique. Mas quem
está conversando é um **subprocesso** (`tutor session run`), e quem tem o botão
é a **GUI**, cuja conexão com o banco leva `PRAGMA query_only = ON`. Os dois não
compartilham nem processo nem conexão, e não podem: a GUI que escrevesse a linha
do span estaria pondo o relógio do navegador dentro da medição da sessão.

Então o contrato é este, e é o mesmo do canal ao vivo, invertido:

    GUI  --escreve-->  legenda.control  --lê-->  processo da sessão --> span

A GUI escreve **um arquivo de controle** e nada mais. O processo da sessão é o
**único** que grava span, no **relógio dele**, e é ele quem decide o que vira
linha. Se a GUI morrer, o arquivo fica onde está e a sessão continua com o
último pedido — que é o que de fato aconteceu.

### O `seq`, e por que ele não é um booleano só

Um arquivo com `{"ligada": true}` sozinho não distingue «ele ligou de novo» de
«o arquivo ainda diz o que dizia». Com relógio de arquivo (`mtime`) seria pior:
resolução de segundo em alguns sistemas, e um `touch` viraria um span. O `seq` é
monotônico e vem de quem pediu; o processo da sessão só age quando ele **muda**,
e uma releitura do mesmo `seq` não abre nem fecha nada.

### O que acontece quando alguém morre

* **GUI morre com a legenda ligada** → o span continua aberto, e a sessão
  continua legendada. É o que aconteceu; fechar sozinho seria a tela decidindo
  pela sessão.
* **Sessão morre com a legenda ligada** → o span fecha no fim da sessão, com
  `fechado_por = 'fim_da_sessao'`. «Ele desligou» e «acabou ligada» são coisas
  diferentes e não podem sair do mesmo dado.
* **Arquivo de controle ilegível** → é ignorado e **contado**, nunca engolido.
  Um `except: pass` aqui faria o interruptor parar de funcionar em silêncio, que
  é o 12º item do placar com outra roupa.

### O relógio

O mesmo `t0` do canal ao vivo, passado de fora pelo runner — é por isso que
`Interruptor` exige `t0` em vez de chamar `time.time()` sozinho. Assim o span e
o evento que a tela mostra falam do mesmo instante.

**Ele não é exatamente o relógio dos turnos.** `TranscriptCollector` fixa o dele
em `mark_start()`, quando o pipeline de fato começa, e a diferença é o tempo de
subida do backend. Para o que o span mede — quanto tempo a legenda esteve na
tela — isso não importa; para casar span com turno ao milissegundo, importaria,
e por isso está escrito aqui em vez de suposto lá.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import pathlib
import time

#: Quanto o processo da sessão espera entre duas leituras do arquivo de
#: controle. **`NAO_CALIBRADO`**, como `_SSE_INTERVALO_S` e `_SSE_OCIOSO_MAX_S`
#: do servidor.
#:
#: O que se sabe: o enunciado pede que o interruptor responda «na hora, não no
#: próximo turno», e 150 ms está abaixo do que se percebe como espera. O que
#: **não** se sabe: quanto custa. Um `stat` a cada 150 ms num arquivo de uma
#: linha é irrelevante em qualquer medida plausível, mas «plausível» não é
#: medido, e o baseline de latência não foi refeito com isto rodando. Se algum
#: dia ele for calibrado, o número vai vir de uma run com e sem — não daqui.
_LEGENDA_POLL_S = 0.15

#: O nome do arquivo. Mora no diretório da sessão, ao lado de `live.jsonl` e
#: `turns.json` — pelo mesmo motivo declarado no canal: o projeto já tem um
#: lugar onde se procuram os artefatos de uma sessão, e um segundo lugar é uma
#: pergunta a mais para quem for reabrir isto em janeiro.
_NOME = "legenda.control"


def caminho_de(session_dir: pathlib.Path) -> pathlib.Path:
    return session_dir / _NOME


@dataclasses.dataclass(frozen=True)
class Pedido:
    """O que a GUI pediu. Não é o estado da sessão — é o pedido."""

    ligada: bool
    seq: int


@dataclasses.dataclass
class Span:
    """Um intervalo em que a legenda esteve na tela, no relógio da sessão."""

    t_start_ms: int
    t_end_ms: int | None = None
    origem: str = "gui"
    fechado_por: str | None = None

    @property
    def aberto(self) -> bool:
        return self.t_end_ms is None


# ---------------------------------------------------------------- lado da GUI
def pedir(caminho: pathlib.Path, ligada: bool) -> int:
    """Grava o pedido, atomicamente, e devolve o `seq` novo.

    Atomicamente porque o leitor está lendo a 150 ms e um `write` em duas
    partes seria lido pela metade — e um JSON pela metade viraria «pedido
    ilegível», ou seja, o interruptor falhando exatamente quando foi usado.
    `os.replace` é atômico no NTFS e no POSIX; escrever por cima não é.
    """
    atual = ler_pedido(caminho)
    novo = Pedido(ligada=ligada, seq=(atual.seq + 1) if atual else 1)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temp = caminho.with_suffix(".control.tmp")
    temp.write_text(
        json.dumps({"ligada": novo.ligada, "seq": novo.seq,
                    "escrito_em": time.time()}),
        encoding="utf-8")
    os.replace(temp, caminho)
    return novo.seq


def ler_pedido(caminho: pathlib.Path) -> Pedido | None:
    """O último pedido, ou `None` se não há arquivo ou ele está ilegível.

    `None` para as duas coisas é de propósito **aqui**: quem precisa distinguir
    é o `Interruptor`, que conta a falha de leitura. Devolver uma exceção faria
    todo chamador ter de tratá-la, e o tratamento certo é sempre o mesmo —
    continuar com o último estado conhecido.
    """
    try:
        d = json.loads(caminho.read_text(encoding="utf-8"))
        return Pedido(ligada=bool(d["ligada"]), seq=int(d["seq"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


# ------------------------------------------------------------ lado da sessão
class Interruptor:
    """Traduz pedidos em spans. Vive no processo da sessão.

    Não fala com o banco: acumula spans em memória e o runner os persiste no
    fim, junto com os turnos. É a mesma forma do `TranscriptCollector` — quem
    observa não escreve, e quem escreve o faz uma vez, no fim, com a sessão
    inteira na mão.
    """

    def __init__(self, t0: float, *, ligada_no_inicio: bool = False,
                 ao_virar=None):
        self._t0 = t0
        #: Chamado com `(ligada, t_ms)` quando o estado muda. É por aqui que o
        #: evento `span` chega ao canal — e é `None` nos testes, porque um
        #: interruptor que exigisse canal não seria testável sozinho.
        self._ao_virar = ao_virar
        self._ultimo_seq: int | None = None
        self.spans: list[Span] = []
        #: Leituras que falharam. **Aparece na tela**, como o `n_perdidos` do
        #: canal: um interruptor que parou de responder tem de poder dizer isso.
        self.n_ilegiveis = 0
        self.primeiro_motivo: str | None = None
        if ligada_no_inicio:
            # `--legenda` na linha de comando: a sessão nasce legendada, e o
            # span começa em zero. Sem isto, `legenda_condicao = 1` sairia com
            # `legenda_estado = 'off'` — a incoerência que `v_legenda_incoerente`
            # existe para acusar.
            self._abrir(0, origem="cli")

    # ------------------------------------------------------------- consulta
    @property
    def ligada(self) -> bool:
        return bool(self.spans) and self.spans[-1].aberto

    def t_ms(self) -> int:
        return int((time.time() - self._t0) * 1000)

    # ------------------------------------------------------------- mudança
    def _abrir(self, t_ms: int, origem: str = "gui") -> None:
        self.spans.append(Span(t_start_ms=max(0, t_ms), origem=origem))
        if self._ao_virar:
            self._ao_virar(True, max(0, t_ms))

    def _fechar(self, t_ms: int, por: str) -> None:
        span = self.spans[-1]
        span.t_end_ms = max(span.t_start_ms, t_ms)
        span.fechado_por = por
        if self._ao_virar:
            self._ao_virar(False, span.t_end_ms)

    def aplicar(self, pedido: Pedido | None) -> bool:
        """Age só quando o `seq` muda. Devolve se algo virou.

        Um pedido `None` (arquivo ausente ou ilegível) **não** desliga a
        legenda: ausência de pedido não é pedido de desligar, e tratá-la assim
        faria a legenda cair sozinha se o disco piscasse.
        """
        if pedido is None or pedido.seq == self._ultimo_seq:
            return False
        self._ultimo_seq = pedido.seq
        if pedido.ligada == self.ligada:
            return False
        if pedido.ligada:
            self._abrir(self.t_ms())
        else:
            self._fechar(self.t_ms(), "gui")
        return True

    def sincronizar(self, caminho: pathlib.Path) -> bool:
        """Lê o arquivo e aplica. Conta a leitura ilegível em vez de engoli-la."""
        if caminho.exists():
            pedido = ler_pedido(caminho)
            if pedido is None:
                self.n_ilegiveis += 1
                if self.primeiro_motivo is None:
                    self.primeiro_motivo = (
                        f"{caminho.name} existe e não é um pedido legível")
                return False
            return self.aplicar(pedido)
        return False

    def encerrar(self, t_ms: int | None = None) -> None:
        """Fecha o span aberto, se houver, no fim da sessão.

        `fechado_por = 'fim_da_sessao'` e não `'gui'`: um span que acabou porque
        a sessão acabou não diz que ele desligou a legenda, e ler os dois como a
        mesma coisa faria «ele usou legenda até o fim» e «ele desligou no fim»
        sairem idênticos.
        """
        if self.ligada:
            self._fechar(self.t_ms() if t_ms is None else t_ms,
                         "fim_da_sessao")

    def resumo(self) -> dict:
        """O que a tela e o relatório precisam para não mentir sobre isto."""
        fechados = [s for s in self.spans if not s.aberto]
        return {
            "n_spans": len(self.spans),
            "ms_com_legenda": sum((s.t_end_ms or 0) - s.t_start_ms
                                  for s in fechados),
            "ligada_agora": self.ligada,
            "ilegiveis": self.n_ilegiveis,
            "primeiro_motivo": self.primeiro_motivo,
        }


async def acompanhar(caminho: pathlib.Path, interruptor: Interruptor,
                     intervalo: float = _LEGENDA_POLL_S) -> None:
    """Fica lendo o arquivo de controle até ser cancelada.

    Roda como task ao lado do pipeline, **fora** do caminho de áudio: ela não
    toca frame, não toca transporte e não pode atrasar a fala. Uma exceção aqui
    também não pode derrubar a sessão — ela é contada no interruptor e o laço
    continua, porque a alternativa é o Bruno perder a sessão inteira por causa
    de um arquivo de uma linha.
    """
    while True:
        try:
            interruptor.sincronizar(caminho)
        except Exception as e:                                   # noqa: BLE001
            interruptor.n_ilegiveis += 1
            if interruptor.primeiro_motivo is None:
                interruptor.primeiro_motivo = f"{type(e).__name__}: {e}"
        await asyncio.sleep(intervalo)
