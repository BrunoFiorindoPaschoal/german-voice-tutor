"""Fase 6, bloco 10 — o canal ao vivo. Uma linha JSON por evento.

O processo da sessão anexa eventos a `live.jsonl`, dentro do diretório da
sessão; a GUI segue o arquivo e empurra por SSE. Arquivo e não socket, e não
tabela, por três motivos:

- **o canal não pode participar da sessão.** Um append num arquivo aberto em
  modo texto não bloqueia, não faz round-trip e não tem estado de conexão para
  perder. A GUI pode cair, subir, ficar fechada a sessão inteira, e nada disso
  chega ao caminho de voz;
- **ele sobrevive à sessão.** Depois que ela acaba o arquivo continua lá, e é
  o que o replay do teste relê;
- **ele não é fonte de verdade de nada.** O banco continua sendo escrito pelos
  mesmos caminhos de sempre, no fim, por `persist`. Se este arquivo sumir
  inteiro, nenhuma métrica muda. É por isso que ele pode se dar ao luxo de
  nunca levantar.

### Falhar aqui não derruba a sessão, e não desaparece

`Canal.emitir` não levanta. Isso é a mesma escolha de `_legendar` — a conversa
é o produto e o canal é a narração dela. **Mas engolir a exceção e seguir é o
12º item do placar**, um erro fatal que virou `logger.warning` e deixou o
pipeline vivo com o websocket morto. Por isso a exceção é CONTADA
(`n_perdidos`), o primeiro motivo fica guardado, e a contagem sai na tela junto
com os eventos.

A tela precisa distinguir três coisas que se parecem: **«a sessão está em
silêncio»**, **«a GUI não está recebendo»** e **«perdi 14 eventos»**. Sem o
contador, as três são a mesma tela vazia — e «não apareceu nada na tela» não é
evidência de nada.

### O que NÃO vai para o canal

Nada que seja juízo. O canal carrega o que aconteceu (turno fechou, marca dita,
tarefa emitida, barge-in visto, erro de pipeline) e nunca o que aquilo
significa. Quem julga é o avaliador, depois, com o áudio na mão — e um veredito
que aparecesse ao vivo seria contabilidade em tempo real pedida ao modelo
conversacional, que é a tese arquitetural nº 3 do §2 ao contrário.

### Desvio declarado do enunciado

O §5 pedia `runs/<session_id>/live.jsonl`. O arquivo mora no diretório da
sessão (`data/sessions/00013/live.jsonl`), junto de `turns.json`, dos segmentos
e do áudio bruto. Uma árvore `runs/` paralela seria um segundo lugar onde
procurar os artefatos da mesma sessão, e o projeto já tem um.
"""

from __future__ import annotations

import json
import pathlib
import threading
import time

#: Os tipos que o canal aceita. Lista fechada de propósito: um tipo novo é uma
#: coisa nova na tela, e a tela tem de saber desenhá-la. Tipo desconhecido é
#: gravado assim mesmo (o canal nunca recusa dado) mas conta como perdido para
#: efeito de aviso — a tela diz que recebeu algo que não sabe mostrar.
TIPOS = (
    "inicio",        # a sessão começou; carrega formato e legenda
    "turno",         # um turno FECHOU: quem, texto, se foi cortado
    "marca",         # fronteira de bloco anunciada pela tutora
    "tarefa",        # emissão de tarefa do drill
    "bargein",       # interrupção VISTA (efetiva ou não)
    "erro",          # erro de pipeline, fatal ou não
    "fim",           # a sessão acabou; carrega `ended_by`
    # ------------------------------------------------- bloco 15 (legenda)
    "span",          # o interruptor virou: `ligada` e o instante
    "legenda",       # texto da tutora LIBERADO PELO ÁUDIO que já tocou
    # ------------------------------------------------- bloco 25 (fim do fim)
    #
    # `objetivos` é o que sobrou da `end_session` depois que ela deixou de
    # encerrar. A tutora diz que acha que o critério foi cumprido, e a tela
    # avisa; quem decide continuar ou parar é o Bruno.
    #
    # É DICA, nunca autoridade — a mesma regra do `tarefa` desde o F6.18.
    # Quem sabe se o critério foi mesmo cumprido é `ExitCriterion.evaluate`
    # sobre `production_events`, e ele roda DEPOIS da sessão, porque produção
    # só é conhecida lá. A tela diz isso ao lado do aviso.
    "objetivos",     # a tutora relata que o Abbruchkriterium caiu
    "objetivos_recusado",  # o portão de código recusou a chamada prematura
    # ------------------------------------------------- Fase 7, bloco 6 (missão)
    "marco",         # emissão de marco (Meilenstein) da missão — DICA, nunca
                     # autoridade, mesma regra de "tarefa" desde o F6.18
    # ------------------------------------------------- redesign da GUI, Fase 2
    "voz",           # ouvindo | pensando | falando, + `aluno` (VAD local).
                     # Só na mudança; `EstadoDaVoz` em voice/processors.py
)


class Canal:
    """Escreve `live.jsonl`. Uma instância por sessão, thread-safe.

    O `lock` existe porque o caminho de voz é assíncrono e os taps de latência
    rodam em pontos diferentes do pipeline: duas linhas entrelaçadas no meio
    de um `write` dariam um JSON inválido que o leitor descartaria em silêncio.
    """

    def __init__(self, destino: pathlib.Path, t0: float | None = None):
        self.destino = destino
        self._t0 = t0 if t0 is not None else time.time()
        self._lock = threading.Lock()
        #: Quantos eventos não conseguiram ser escritos. **Aparece na tela.**
        self.n_perdidos = 0
        #: O motivo do primeiro. Um contador sozinho diz que dói e não onde.
        self.primeiro_motivo: str | None = None
        self.n_escritos = 0
        destino.parent.mkdir(parents=True, exist_ok=True)

    def emitir(self, tipo: str, **campos) -> None:
        """Anexa um evento. **Nunca levanta**, e nunca some.

        O `flush` é a cada linha, e é caro de propósito: sem ele a GUI mostra
        um canal parado durante uma sessão inteira e ninguém descobre por quê
        até o processo terminar. Uma sessão dura 12 minutos e escreve algumas
        centenas de linhas — o custo é irrelevante e o silêncio não é.
        """
        linha = {"t_ms": int((time.time() - self._t0) * 1000),
                 "tipo": tipo, **campos}
        try:
            texto = json.dumps(linha, ensure_ascii=False)
            with self._lock:
                with self.destino.open("a", encoding="utf-8") as fh:
                    fh.write(texto + "\n")
                    fh.flush()
                self.n_escritos += 1
        except Exception as e:                                   # noqa: BLE001
            with self._lock:
                self.n_perdidos += 1
                if self.primeiro_motivo is None:
                    self.primeiro_motivo = f"{type(e).__name__}: {e}"

    def resumo(self) -> dict:
        """O que a tela precisa para não mentir sobre o próprio canal."""
        return {"escritos": self.n_escritos, "perdidos": self.n_perdidos,
                "primeiro_motivo": self.primeiro_motivo,
                "arquivo": str(self.destino)}


def ler(destino: pathlib.Path) -> list[dict]:
    """Relê o canal inteiro. Linha corrompida vira evento de erro, não sumiço.

    Descartar a linha ilegível em silêncio faria o leitor mostrar um canal
    plausível e incompleto, que é pior que um canal com um buraco declarado.
    """
    if not destino.exists():
        return []
    eventos = []
    for i, linha in enumerate(destino.read_text(encoding="utf-8").splitlines()):
        if not linha.strip():
            continue
        try:
            eventos.append(json.loads(linha))
        except json.JSONDecodeError as e:
            eventos.append({"t_ms": None, "tipo": "erro",
                            "texto": f"linha {i + 1} ilegível no canal: {e}",
                            "fatal": False, "do_leitor": True})
    return eventos


def caminho_de(session_dir: pathlib.Path) -> pathlib.Path:
    return session_dir / "live.jsonl"
