"""Sandbox — o protocolo de turno entre o aluno simulado e o processo da sessão.

### O problema, e por que ele é o mesmo da legenda

O aluno simulado conversa em alemão com a tutora chamando um comando por turno
(`tutor sandbox say "..."`). Mas quem está conversando é um **subprocesso** com
uma sessão da Live API aberta e com estado — um websocket que não pode ser
reaberto a cada turno sem virar outra conversa —, e quem digita é **outro
processo**, que nasce e morre a cada chamada. Os dois não compartilham nem
processo nem conexão.

É exatamente a forma do interruptor de legenda (`session/legenda.py`), com uma
diferença: lá o fluxo é de mão única (a GUI pede, a sessão obedece), aqui é
request/response — o `say` precisa da resposta dela de volta.

    say  --escreve-->  turno.control  --lê-->  processo da sessão
    say  <----lê----   turno.reply    <-escreve-  processo da sessão

### Por que a resposta NÃO vai pelo `live.jsonl`

O canal ao vivo já grava todo turno dos dois falantes, e seria tentador ler dali.
Mas o `live.jsonl` é **append-only** e `canal.TIPOS` é lista fechada
(`canal.py:59-84`) — acrescentar um tipo obriga a GUI a saber desenhá-lo. O que
um request/response precisa é de um **slot único, sobrescrito, chaveado pelo
pedido que ele responde**, e é isso que `turno.reply` é. O `live.jsonl` continua
recebendo tudo de graça, porque o `TranscriptCollector` já emite `turno` para os
dois lados.

### O `seq`, nos dois sentidos

No pedido ele faz o que faz na legenda: o processo da sessão só age quando o
`seq` **muda**, então uma releitura do mesmo arquivo não injeta o turno duas
vezes — e injetar duas vezes aqui não é um span a mais, é **um turno a mais para
a tutora e cota gasta em dobro**.

Na resposta ele faz o trabalho inverso, e é o que impede o bug mais fácil deste
desenho: `say` só aceita uma resposta cujo `seq` seja **o do próprio pedido**.
Sem isso, uma resposta atrasada do turno anterior satisfaria o `say` seguinte, e
o aluno simulado leria a fala errada como se fosse a resposta à sua — sem erro nenhum, e
com a conversa inteira deslocada de um turno a partir dali.

### O fim entra pelo mesmo arquivo

`acao="encerrar"` é um pedido como outro qualquer, com o mesmo `seq` monotônico.
Não é sinal: `session/parada.py` é estado de processo (`_ESTADO`) e
`parada.pedir_fim()` só funciona de dentro. O processo da sessão lê o pedido e
chama `parada.pedir_fim()` ele mesmo — **o mesmo caminho cooperativo do botão da
GUI e das sessões 11, 12 e 15**, que é o único que já provou entregar a sessão
inteira. E usar o mesmo `seq` é o que impede o `end` de correr com um `say` em
voo.

### Leitura ilegível é CONTADA, nunca engolida

Mesmo contrato da legenda: um `except: pass` aqui faria o protocolo parar de
funcionar em silêncio, que é o 12º item do placar com outra roupa. O que a
contagem custa é uma linha; o que ela compra é a diferença entre «ela está
pensando» e «o laço morreu», que de fora são idênticos.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import pathlib
import time

#: Quanto o processo da sessão espera entre duas leituras do `turno.control`.
#:
#: **`NAO_CALIBRADO`**, irmão declarado de `_LEGENDA_POLL_S = 0.15`
#: (`session/legenda.py:72`) e dos dois do SSE.
#:
#: O que se sabe: o aluno simulado está bloqueado dentro do `say` enquanto isto roda,
#: então o poll é o piso da latência que ele percebe. O que **não** se sabe é
#: quanto custa — um `stat` a cada 100 ms num arquivo de uma linha é irrelevante
#: em qualquer medida plausível, mas «plausível» não é medido, e o baseline de
#: latência não foi refeito com isto rodando. Não há sessão de sandbox nenhuma
#: ainda; se algum dia for calibrado, o número vem de uma rodada com e sem.
POLL_S = 0.10

#: Quanto o `say` espera pela resposta da tutora antes de desistir.
#:
#: **`NAO_CALIBRADO`.** O que se sabe: a mediana de `rede_e_modelo` medida no
#: baseline é ~1 242 ms — mas para o PRIMEIRO fragmento de áudio, e um turno
#: inteiro dela são dezenas de fragmentos. O que não se sabe é a cauda.
#:
#: 90 s é folgado **de propósito**: este número nunca deve ser encostado num
#: turno normal, e encostar nele já é o defeito, não o limite. Um timeout curto
#: transformaria lentidão em turno perdido e cota gasta sem resposta.
TIMEOUT_RESPOSTA_S = 90.0

_NOME_CONTROLE = "turno.control"
_NOME_RESPOSTA = "turno.reply"

#: O `seq` do turno de ABERTURA — o que a tutora diz sem que ninguém tenha
#: pedido, disparado pelo `kickoff_de`. Zero porque `pedir()` começa em 1: assim
#: a abertura não pode colidir com pedido nenhum.
SEQ_ABERTURA = 0

ACOES = ("falar", "encerrar")

#: Estados de uma resposta. `timeout` e `erro` são diferentes de propósito: o
#: primeiro é «ela não respondeu a tempo», o segundo é «o pedido foi recusado»
#: (teto de turnos, ação desconhecida). Colapsá-los faria o aluno simulado tentar de novo
#: num caso em que tentar de novo é inútil e caro.
ESTADOS = ("ok", "timeout", "erro")


def caminho_controle(session_dir: pathlib.Path) -> pathlib.Path:
    return session_dir / _NOME_CONTROLE


def caminho_resposta(session_dir: pathlib.Path) -> pathlib.Path:
    return session_dir / _NOME_RESPOSTA


def descartar_obsoletos(session_dir: pathlib.Path) -> None:
    """Apaga `turno.control`/`turno.reply` que sobraram de OUTRA sessão.

    `sandbox seed --force` copia um banco cujo `max(sessions.id)` voltou a ser
    22, então a sessão seguinte é a 23 outra vez e reusa `sessions/00023/` — que
    ainda tem o `turno.control` da rodada anterior, possivelmente
    `{"acao": "encerrar", "seq": 11}`. O Condutor age quando o `seq` muda de
    `None`, então ele executaria o `encerrar` velho e mataria a abertura.
    Medido no swarm de 2026-09-08: custou o kickoff de duas sondas.

    Chamado no início de `sandbox_runner._conduzir`, não no `__init__` do
    Condutor: apagar é ação da montagem da sessão, como o runner já faz com
    `legenda.control` — e os testes do protocolo escrevem o controle antes de
    construir o Condutor de propósito.
    """
    for p in (caminho_controle(session_dir), caminho_resposta(session_dir)):
        p.unlink(missing_ok=True)


@dataclasses.dataclass(frozen=True)
class Pedido:
    """O que o aluno simulado pediu. Não é o estado da conversa — é o pedido."""

    texto: str
    seq: int
    acao: str = "falar"


@dataclasses.dataclass(frozen=True)
class Resposta:
    """O que a tutora respondeu, chaveado pelo pedido que ela responde."""

    seq: int
    texto: str
    estado: str = "ok"
    turno_idx: int | None = None
    detalhe: str | None = None


def _escrever_atomico(caminho: pathlib.Path, payload: dict) -> None:
    """`os.replace` porque o outro lado está lendo a cada 100 ms.

    Escrever por cima não é atômico: o leitor apanharia meio JSON, que viraria
    «pedido ilegível» — ou seja, o protocolo falhando exatamente quando foi
    usado. `os.replace` é atômico no NTFS e no POSIX.
    """
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temp = caminho.with_suffix(caminho.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, caminho)


# ------------------------------------------------------------ lado do aluno simulado
def pedir(caminho: pathlib.Path, texto: str, acao: str = "falar") -> int:
    """Grava o pedido e devolve o `seq` novo. O `seq` nunca reinicia."""
    if acao not in ACOES:
        raise ValueError(f"ação desconhecida: {acao!r}. Conhecidas: {ACOES}")
    atual = ler_pedido(caminho)
    seq = (atual.seq + 1) if atual else 1
    _escrever_atomico(caminho, {"texto": texto, "seq": seq, "acao": acao,
                                "escrito_em": time.time()})
    return seq


def ler_resposta(caminho: pathlib.Path) -> Resposta | None:
    """A última resposta, ou `None` se não há arquivo ou ele está ilegível.

    `None` para as duas coisas, como em `legenda.ler_pedido`: quem precisa
    distinguir é quem conta, e o tratamento certo é sempre o mesmo — continuar
    esperando.
    """
    try:
        d = json.loads(caminho.read_text(encoding="utf-8"))
        return Resposta(seq=int(d["seq"]), texto=str(d["texto"]),
                        estado=str(d.get("estado", "ok")),
                        turno_idx=d.get("turno_idx"),
                        detalhe=d.get("detalhe"))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def esperar_resposta(caminho: pathlib.Path, seq: int, *,
                     timeout_s: float = TIMEOUT_RESPOSTA_S,
                     vivo=None, poll_s: float = POLL_S) -> Resposta | None:
    """Bloqueia até a resposta DESTE `seq` chegar. `None` = timeout ou morte.

    `vivo` é um predicado opcional — se ele passar a devolver falso, a espera
    para na hora em vez de queimar o timeout inteiro contra um processo que já
    morreu. Distinguir «morreu» de «demorou» é o ponto: são a mesma tela e
    exigem ações opostas.
    """
    limite = time.monotonic() + timeout_s
    while time.monotonic() < limite:
        r = ler_resposta(caminho)
        # `r.seq != seq` é a resposta do turno ANTERIOR ainda no arquivo. Aceitá-la
        # deslocaria a conversa inteira em um turno, em silêncio.
        if r is not None and r.seq == seq:
            return r
        if vivo is not None and not vivo():
            return None
        time.sleep(poll_s)
    return None


# ----------------------------------------------------------- lado da sessão
def ler_pedido(caminho: pathlib.Path) -> Pedido | None:
    try:
        d = json.loads(caminho.read_text(encoding="utf-8"))
        acao = str(d.get("acao", "falar"))
        return Pedido(texto=str(d["texto"]), seq=int(d["seq"]), acao=acao)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def responder(caminho: pathlib.Path, resposta: Resposta) -> None:
    _escrever_atomico(caminho, {
        "seq": resposta.seq, "texto": resposta.texto,
        "estado": resposta.estado, "turno_idx": resposta.turno_idx,
        "detalhe": resposta.detalhe, "escrito_em": time.time(),
    })


class Condutor:
    """Traduz pedidos em turnos. Vive no processo da sessão.

    Mesma forma do `legenda.Interruptor`: acumula o que precisa em memória, não
    fala com o banco, e age **só quando o `seq` muda**.
    """

    def __init__(self, session_dir: pathlib.Path, *, max_turnos: int,
                 falar=None, encerrar=None):
        self._controle = caminho_controle(session_dir)
        self._resposta = caminho_resposta(session_dir)
        #: `async def falar(texto) -> Resposta`; injetado para que o Condutor
        #: seja testável sem pipecat e sem API.
        self._falar = falar
        self._encerrar = encerrar
        self._ultimo_seq: int | None = None
        self.max_turnos = max_turnos
        self.turnos_usados = 0
        self.fim_pedido = False
        #: Leituras que falharam. **Aparece na tela**, como o `n_ilegiveis` da
        #: legenda e o `n_perdidos` do canal.
        self.n_ilegiveis = 0
        self.primeiro_motivo: str | None = None

    def publicar_abertura(self, texto: str, turno_idx: int | None = None) -> None:
        """O turno que a tutora diz sem que ninguém tenha pedido.

        Ele não responde a pedido nenhum, então vai com `SEQ_ABERTURA = 0`, que
        `pedir()` nunca produz. `sandbox start` espera exatamente por ele.
        """
        responder(self._resposta,
                  Resposta(seq=SEQ_ABERTURA, texto=texto, turno_idx=turno_idx))

    def _contar_ilegivel(self, motivo: str) -> None:
        self.n_ilegiveis += 1
        if self.primeiro_motivo is None:
            self.primeiro_motivo = motivo

    async def _atender(self, pedido: Pedido) -> None:
        if pedido.acao == "encerrar":
            self.fim_pedido = True
            responder(self._resposta, Resposta(
                seq=pedido.seq, texto="", estado="ok",
                detalhe="fim pedido; a sessão encerra pelo caminho cooperativo"))
            if self._encerrar is not None:
                self._encerrar()
            return

        # Teto de turnos. Recusa é RESPOSTA, não silêncio: um orçamento que só
        # existe num aviso impresso no `start` não é orçamento, e o aluno simulado
        # precisa saber por que parou para poder encerrar em vez de insistir.
        if self.turnos_usados >= self.max_turnos:
            responder(self._resposta, Resposta(
                seq=pedido.seq, texto="", estado="erro",
                detalhe=f"teto de {self.max_turnos} turnos atingido. "
                        f"Rode `tutor sandbox end`."))
            return

        self.turnos_usados += 1
        try:
            r = await self._falar(pedido.texto)
        except Exception as e:                                   # noqa: BLE001
            # Falha de um turno não derruba a sessão: a conversa inteira valeria
            # menos que um turno perdido, e o aluno simulado pode decidir encerrar.
            responder(self._resposta, Resposta(
                seq=pedido.seq, texto="", estado="erro",
                detalhe=f"{type(e).__name__}: {e}"))
            return
        responder(self._resposta, dataclasses.replace(r, seq=pedido.seq))

    async def sincronizar(self) -> bool:
        """Lê o controle e atende. Devolve se atendeu alguma coisa."""
        if not self._controle.exists():
            return False
        pedido = ler_pedido(self._controle)
        if pedido is None:
            self._contar_ilegivel(
                f"{self._controle.name} existe e não é um pedido legível")
            return False
        if pedido.seq == self._ultimo_seq:
            return False
        if pedido.acao not in ACOES:
            self._ultimo_seq = pedido.seq
            responder(self._resposta, Resposta(
                seq=pedido.seq, texto="", estado="erro",
                detalhe=f"ação desconhecida: {pedido.acao!r}"))
            return False
        self._ultimo_seq = pedido.seq
        await self._atender(pedido)
        return True

    def resumo(self) -> dict:
        return {
            "turnos_usados": self.turnos_usados,
            "max_turnos": self.max_turnos,
            "ultimo_seq": self._ultimo_seq,
            "fim_pedido": self.fim_pedido,
            "ilegiveis": self.n_ilegiveis,
            "primeiro_motivo": self.primeiro_motivo,
        }


async def acompanhar(condutor: Condutor, intervalo: float = POLL_S) -> None:
    """Fica lendo o controle até ser cancelada.

    Roda como task ao lado do pipeline, **fora** do caminho de áudio. Uma exceção
    aqui não pode derrubar a sessão — é contada e o laço continua, porque a
    alternativa é perder a conversa inteira por causa de um arquivo de uma linha.
    """
    while True:
        try:
            await condutor.sincronizar()
        except asyncio.CancelledError:
            raise
        except Exception as e:                                   # noqa: BLE001
            condutor._contar_ilegivel(f"{type(e).__name__}: {e}")
        await asyncio.sleep(intervalo)
