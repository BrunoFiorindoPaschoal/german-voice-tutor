"""Fase 5 — o lote pós-sessão que **não gasta API**.

### Por que ele existe separado do avaliador

`evaluator/runner.avaliar()` corta áudio, chama duas engines por segmento e
custa cota. O que este módulo faz é texto sobre `session_turns`, e custa zero.
Separá-lo tem duas consequências que valem:

1. as sessões 6–9 podem ser reprocessadas quantas vezes for preciso, sem
   gastar nada;
2. uma sessão pode ter a fronteira, a autoavaliação e as tarefas gravadas
   **antes** de alguém decidir se vai pagar pela avaliação.

`avaliar()` o chama no fim, para que o caminho normal continue sendo um comando
só. E ele é **idempotente**: tudo é `UPDATE` ou `INSERT OR REPLACE` por chave.

### D-2/D-3 continuam valendo

Nada aqui roda ao vivo e nada aqui emite veredito sobre a língua. O que se lê é
o que a tutora **emitiu** — que não é ASR, é a remontagem dos `TTSTextFrame` —
e o que se extrai são marcas literais que o prompt mandou ela dizer. Quando a
marca não está lá, o campo fica NULL e o motivo fica gravado.

### A direção do erro, em todas as extrações deste módulo

As marcas são procuradas **normalizadas** e por conteúdo. Se o modelo
parafrasear, **nada é encontrado**: a fronteira continua `alvo`, a
autoavaliação continua NULL, a tarefa não é registrada. Falhar em medir, nunca
medir errado.

### O que ele NÃO consegue fazer, e por quê

`session_tasks.acertou` só é derivável no lado negativo. Decidir se uma resposta
em alemão está certa é juízo sobre a língua, e juízo sobre a língua é do
avaliador — que custa API e roda em outro lugar. Aqui deriva-se: a tutora deu a
forma correta, logo ele errou. O resto é `NULL` com motivo.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field

from tutor.planner import gramatica
from tutor.session import fronteira
from tutor.state.db import now

#: A marca de tarefa emitida. A tutora escreve `Aufgabe 3: Antrag`, e o número
#: é dela — não da ordem em que os turnos aparecem. Numerar aqui, contando
#: turnos, quebraria no dia em que ela emitisse duas tarefas no mesmo turno.
#:
#: **F5.25 — o corte é na frase, não na linha.** Ele era `(?:$|\n)`, e a sessão
#: 11 mostrou o preço. Ela reemitiu dois itens acrescentando a instrução na
#: MESMA linha:
#:
#:     turno 27  «Aufgabe 1: Erbse»                          -> prompt «Erbse»
#:     turno 29  «Aufgabe 1: Erbse. Welchen Artikel hat …»    -> prompt «Erbse.
#:                                                               Welchen Artik…»
#:
#: Os dois normalizados não batiam, então a reemissão não era reconhecida como
#: reemissão: caía no ramo de colisão de `idx` e era descartada com um aviso
#: dizendo que a tutora «reusou um número para um item DIFERENTE». Era o mesmo
#: item. Legenda errada é pior que legenda ausente, e esta mandava reabrir uma
#: decisão de chave por causa de um ponto final.
#:
#: A direção do erro do corte novo é a segura: cortar cedo demais só encurta o
#: prompt, e prompt encurtado que deixe de casar volta ao comportamento de hoje
#: — colisão contada. Nenhum item das sessões 9, 10 e 11 tem ponto interno; se
#: um dia tiver, o que se perde é o resto da frase, não a tarefa.
_TAREFA = re.compile(r"aufgabe\s*(\d+)\s*[:.\-–]\s*(.+?)(?:$|[.!?\n])",
                     re.IGNORECASE | re.UNICODE)

#: A marca da forma correta. A regra 1 do prompt já mandava dar a forma certa
#: uma vez; a Fase 5 só a tornou localizável.
_CERTA = re.compile(r"richtig\s*[:.\-–]\s*(.+?)(?:$|[.!?\n])",
                    re.IGNORECASE | re.UNICODE)

#: O fechamento POSITIVO, da regra 1c (Fase 5, bloco 5). Existe porque «tarefa
#: sem `Richtig:`» misturava duas coisas: a tarefa que ele acertou e a tarefa
#: que a tutora nunca fechou. Só a segunda é falha de desenho.
#:
#: Palavra inteira e com ponto, porque `korrekt` solto é adjetivo comum e
#: casaria em «das ist korrekt formuliert». Se ela parafrasear, nada casa e a
#: tarefa conta como não fechada — conservador na direção certa: o erro sobra
#: para o lado que acusa o desenho, nunca para o que o absolve.
_KORREKT = re.compile(r"(?<![\w])korrekt\s*[.!]", re.IGNORECASE | re.UNICODE)

#: A autoavaliação, em alemão, dita pelo Bruno. Palavra inteira: `unsicher`
#: contém `sicher` e casar por substring inverteria a resposta — o pior erro
#: possível neste campo, porque ele alimenta o delta contra o veredito.
_AUTO = re.compile(r"(?<![\w])(un)?sicher(?![\w])", re.IGNORECASE | re.UNICODE)

#: Fase 7, bloco 6. A marca de marco atingido na missão — equivalente a
#: `_TAREFA`, mesmo desenho de corte (na frase, não na linha; ver o
#: comentário de `_TAREFA` acima sobre o F5.25). **Deliberadamente sem** as
#: defesas que `_TAREFA`/`extrair_tarefas` acumularam (reemissão, corte às
#: cegas, resposta antes da emissão): nenhuma delas foi observada numa
#: sessão de missão, porque nenhuma rodou ainda. Ver `migrations/0056_
#: mission_scenarios.sql` para o argumento completo.
_MEILENSTEIN = re.compile(
    r"meilenstein\s*(\d+)\s*[:.\-–]\s*(.+?)(?:$|[.!?\n])",
    re.IGNORECASE | re.UNICODE)


@dataclass
class ResultadoPos:
    session_id: int
    marca_de_fronteira: fronteira.Marca | None = None
    autoavaliacao: str | None = None
    autoavaliacao_turno: int | None = None
    #: Quantos turnos do Bruno ficaram entre a pergunta e a resposta. Zero na
    #: sessão 9; 1 na 11, e é por isso que a janela de um turno perdia o dado.
    autoavaliacao_pulados: int = 0
    n_tarefas: int = 0
    n_sem_forma_certa: int = 0
    n_sem_resposta: int = 0
    n_fechada_antes_da_resposta: int = 0
    n_resposta_ambigua: int = 0
    #: F5.26. Tarefas cujo único candidato a resposta tinha terminado antes de
    #: a emissão acabar. Contado mesmo quando a tarefa achou outra resposta
    #: depois — como o descarte por ambiguidade, pelo mesmo motivo.
    n_resposta_anterior: int = 0
    n_turnos_descartados: int = 0
    n_erradas: int = 0
    n_sem_fechamento: int = 0
    n_reemitidas: int = 0
    n_reemissoes: int = 0
    n_idx_colidido: int = 0
    tarefas_alvo: int | None = None
    #: Fase 7, bloco 6.
    n_marcos: int = 0
    avisos: list[str] = field(default_factory=list)


def _turnos(con, session_id: int) -> list[sqlite3.Row]:
    return list(con.execute(
        "SELECT idx, speaker, text_live, started_ms, ended_ms FROM session_turns "
        "WHERE session_id=? ORDER BY idx", (session_id,)))


# --------------------------------------------------------------- autoavaliação
#: F5.27. Quantos turnos do Bruno a autoavaliação pode esperar depois da
#: pergunta. Era **1** implicitamente, e a sessão 11 mostrou que 1 é pouco por
#: um motivo que não é dele:
#:
#:     71 tutora  «Korrekt. Wie sicher fühlst du dich …? Sicher oder unsicher?»
#:     72 Bruno   «den Missverstehen»      <- resposta atrasada da tarefa 10
#:     73 tutora  «Soweit der Grammatikblock. …»
#:     74 Bruno   «unsicher»               <- a autoavaliação, e ela existe
#:
#: O turno 72 é o mesmo atraso que o F5.26 mede nas tarefas: ela perguntou por
#: cima da resposta anterior. Com janela 1, o campo ficava NULL **com o dado
#: gravado duas linhas abaixo** — não é conservadorismo, é perder medição por
#: um defeito de ritmo que já tem nome em outro lugar.
#:
#: Três é o número: cobre a resposta atrasada mais a marca de fim de bloco, que
#: é o que se interpôs aqui. E a janela é limitada de novo pelo BLOCO — um
#: `sicher` do bloco de conversa não é autoavaliação de nada.
_AUTO_JANELA_TURNOS = 3

#: Negação adjacente. `nicht sicher` casa `sicher` e seria gravado como
#: `sicher` — a inversão exata que o `_AUTO` de palavra inteira existe para
#: impedir, entrando pela outra porta. Aqui não se traduz: recusa-se.
_NEGACAO = re.compile(r"(?<![\w])(nicht|kein[a-z]*|nie)\s+$",
                      re.IGNORECASE | re.UNICODE)

#: O preço da janela larga, e o limiar que o paga.
#:
#: Alargar a janela sozinho reabre o falso positivo que a janela de um turno
#: fechava: «Ja, sicher, das Wetter war schön» é `sicher` como partícula, não
#: como autoavaliação, e viraria `sicher` gravado. O teste que guarda isso é de
#: antes desta mudança e ela o quebrou — o que é o teste fazendo o trabalho.
#:
#: A saída não é escolher entre os dois: é exigir **mais evidência quanto mais
#: longe da pergunta**. No turno imediatamente seguinte vale o que já valia; a
#: partir do segundo, o turno precisa ser essencialmente só a palavra.
#:
#: Os candidatos, medidos nos 18 turnos que seguem a pergunta nas três sessões
#: que tiveram bloco de gramática (9, 10 e 11 — n=3, e isso é pouco):
#:
#:     limiar    autoavaliações achadas    falsos
#:     ≤ 1 pal.        3 de 3                0
#:     ≤ 2 pal.        3 de 3                0      <- escolhido
#:     sem limiar      3 de 3                0 aqui, 1 no caso sintético
#:
#: As três reais são turnos de UMA palavra («sicher», «unsicher», «unsicher»).
#: Dois dá folga para «Ja, unsicher» sem admitir frase. Nenhum outro turno da
#: janela casa `_AUTO` em sessão nenhuma, então o limiar não tira nada hoje —
#: ele existe para o dia em que tirar.
_AUTO_MAX_PALAVRAS_TARDIO = 2


def extrair_autoavaliacao(
    turnos: list[sqlite3.Row], fim_do_bloco: int | None = None,
) -> tuple[str, int, int] | None:
    """A resposta do Bruno à pergunta da regra 3 do bloco de gramática.

    Devolve `(valor, turno, turnos_pulados)`, ou `None`. `turnos_pulados` é o
    número de turnos dele que vieram antes e não traziam a palavra — ele não
    muda o valor, e existe para que «achou de primeira» e «achou no terceiro»
    não virem o mesmo registro. Zero é o caso da sessão 9.

    Ancorar na pergunta e não varrer a sessão inteira continua sendo a regra: o
    que mudou (F5.27) é que a janela deixou de ser de um turno e passou a ser
    de `_AUTO_JANELA_TURNOS`, ainda dentro do bloco de gramática. Um `sicher`
    de vinte minutos depois continua fora do alcance, por dois limites e não
    por um.

    Na sessão 9 isto existia falado — turno 9 pergunta, turno 12 responde
    «sicher» — e `grammar_blocks.self_assessment` era NULL, porque
    `gramatica.autoavaliar()` não tinha chamador nenhum. `grep -rn autoavaliar
    tutor/` devolvia só a definição.
    """
    pergunta = None
    for t in turnos:
        if t["speaker"] != "tutor":
            continue
        n = fronteira.normalizar(t["text_live"])
        if "sicher" in n and ("wie sicher" in n or "unsicher" in n):
            pergunta = t["idx"]
            break
    if pergunta is None:
        return None
    pulados = 0
    for t in turnos:
        if t["idx"] <= pergunta or t["speaker"] != "user":
            continue
        if fim_do_bloco is not None and t["idx"] > fim_do_bloco:
            return None
        if pulados >= _AUTO_JANELA_TURNOS:
            return None
        texto = t["text_live"] or ""
        m = _AUTO.search(texto)
        if m:
            if pulados and len(re.findall(r"\w+", texto)) > \
                    _AUTO_MAX_PALAVRAS_TARDIO:
                # Longe da pergunta, `sicher` dentro de uma frase é a partícula
                # («Ja, sicher, das Wetter war schön»), não a resposta. Não é
                # recusa da sessão inteira: a busca segue, e o turno conta como
                # pulado.
                pulados += 1
                continue
            if _NEGACAO.search(texto[:m.start()]):
                # «ich bin nicht sicher» é resposta, e é a resposta oposta à
                # que o casamento devolveria. Traduzir a negação aqui seria
                # julgar alemão; então não se grava nada, e o motivo aparece no
                # aviso do lote.
                return None
            return ("unsicher" if m.group(1) else "sicher", t["idx"], pulados)
        pulados += 1
    return None


# -------------------------------------------------------------------- tarefas
def extrair_tarefas(turnos: list[sqlite3.Row],
                    colisoes: list[tuple[int, str]] | None = None) -> list[dict]:
    """Tarefas emitidas, resposta e forma correta. Uma passada, sem API.

    O casamento resposta↔tarefa é **posicional e declarado**: a resposta de uma
    tarefa é o primeiro turno do Bruno depois da **última emissão** dela e antes
    da tarefa seguinte. É a mesma regra que eu apliquei à mão no transcript da
    sessão 9, e ela erra exatamente onde o desenho do bloco erra — quando a
    tutora emite o item seguinte antes de a resposta do anterior chegar, a
    tarefa fica sem resposta. **Esse erro não é do extrator: é o achado.**

    ### F5.16 — repetição verbatim é UM evento, não dois

    A sessão 10 mostrou a tutora dizendo o mesmo `Aufgabe N` duas vezes, sempre
    a pedido do Bruno («Kannst du das wiederholen, bitte?»), e o mesmo
    `Richtig: …` duas vezes, quando ele repetiu a resposta já corrigida. Contar
    cada ocorrência como evento novo dava 16 tarefas para um bloco de 10 e
    colidia no `UNIQUE`.

    A regra vale para as duas marcas e é a mesma: **texto normalizado idêntico
    ao do evento anterior daquele tipo é repetição.** Ela é conservadora na
    direção declarada no topo do módulo — a reemissão não infla o orçamento, e
    a re-correção não fecha a tarefa seguinte com a forma da anterior. Se a
    tutora **parafrasear** ao repetir, nada casa e volta a contar dobrado; isso
    é falhar em medir, que é o lado certo para errar.

    `colisoes` recebe os `(idx, prompt)` em que ela reusou um número para um
    item **diferente**. Não aconteceu na sessão 10, e a lista existe para que o
    dia em que acontecer não seja silencioso: uma tarefa dessas é descartada, e
    o descarte só é honesto se for contado.
    """
    emitidas: list[dict] = []
    # A tarefa que está aberta agora. Era `emitidas[-1]`, e deixou de servir
    # quando a reemissão parou de acrescentar à lista: reabrir a tarefa 2 não
    # a move para o fim.
    aberta: dict | None = None
    ultima_forma: str | None = None
    for t in turnos:
        if t["speaker"] != "tutor":
            continue
        texto = t["text_live"] or ""
        # As duas marcas são varridas **na ordem em que aparecem no texto**, e
        # não uma regex depois da outra. O turno típico do bloco é
        # «Richtig: stellen. Aufgabe 2: Protokoll»: ali o `Richtig` fecha a
        # tarefa 1 e a emissão da 2 vem depois. Varrer os `Aufgabe` primeiro e
        # os `Richtig` depois atribuiria a forma correta à tarefa errada — a
        # que acabou de nascer —, e a tarefa realmente inacabada ficaria
        # marcada como fechada. Silenciosamente.
        marcas = sorted(
            [(m.start(), "tarefa", m) for m in _TAREFA.finditer(texto)]
            + [(m.start(), "certa", m) for m in _CERTA.finditer(texto)]
            + [(m.start(), "korrekt", m) for m in _KORREKT.finditer(texto)])
        for _, tipo, m in marcas:
            if tipo == "tarefa":
                idx, prompt = int(m.group(1)), m.group(2).strip(" .!?;:")
                anterior = next((e for e in emitidas if e["idx"] == idx), None)
                if anterior is not None:
                    if fronteira.normalizar(anterior["prompt_de"]) == \
                            fronteira.normalizar(prompt):
                        anterior["reemissoes"] += 1
                        anterior["turn_ultima_emissao"] = t["idx"]
                        aberta = anterior
                    elif colisoes is not None:
                        colisoes.append((idx, prompt))
                    continue
                emitidas.append({
                    "idx": idx,
                    "turn_emitida": t["idx"],
                    "turn_ultima_emissao": t["idx"],
                    "reemissoes": 0,
                    "prompt_de": prompt,
                    "turn_resposta": None, "resposta_de": None,
                    "forma_certa_de": None, "fechamento": None,
                    "turn_fechamento": None,
                    "fechada_as_cegas": False,
                    "resposta_descartada": False,
                    "resposta_anterior_a_emissao": False,
                })
                aberta = emitidas[-1]
            elif aberta is not None and aberta["fechamento"] is None:
                # Fecha a tarefa aberta mais recente. Se a tutora está um item
                # atrasada (como na sessão 9), é a anterior que fecha — e a mais
                # nova fica sem, que é exatamente o que se quer contar.
                if tipo == "certa":
                    forma = m.group(1).strip(" .!?;:")
                    if ultima_forma is not None and \
                            fronteira.normalizar(forma) == ultima_forma:
                        # Ela repetiu a correção anterior palavra por palavra —
                        # na sessão 10 porque o Bruno repetiu a resposta já
                        # corrigida (turnos 26/27). Fechar a tarefa aberta aqui
                        # gravaria nela a forma certa de OUTRA tarefa: a versão
                        # de laboratório de «legenda errada é pior que ausente».
                        continue
                    aberta["forma_certa_de"] = forma
                    aberta["fechamento"] = "richtig"
                    aberta["turn_fechamento"] = t["idx"]
                    ultima_forma = fronteira.normalizar(forma)
                else:
                    aberta["fechamento"] = "korrekt"
                    aberta["turn_fechamento"] = t["idx"]

    fala = [t for t in turnos
            if t["speaker"] == "user" and (t["text_live"] or "").strip()]

    # F5.20, passada 1: quem foi fechado sem o Bruno ter aberto a boca.
    #
    # Nenhum turno dele entre a última emissão e o fechamento significa que a
    # tutora deu a forma correta — ou disse «Korrekt.» — sobre nada. Contar
    # turnos é mecânico; dizer que o turno seguinte "responde àquela tarefa"
    # seria ler alemão, e ler alemão não mora neste caminho.
    for tarefa in emitidas:
        f = tarefa["turn_fechamento"]
        tarefa["fechada_as_cegas"] = bool(f) and not any(
            tarefa["turn_ultima_emissao"] < t["idx"] < f for t in fala)

    # Passada 2: os turnos que ficam ambíguos por causa disso.
    #
    # Depois de um fechamento às cegas, o primeiro turno do Bruno pode ser a
    # resposta atrasada da tarefa que acabou de fechar ou a da que acabou de
    # abrir. Daqui os dois são indistinguíveis, então ele não vira resposta de
    # ninguém. Foi o que aconteceu no turno 31 da sessão 10, gravado como
    # resposta da tarefa 5 sendo da 4.
    ambiguos: set[int] = set()
    for tarefa in emitidas:
        if not tarefa["fechada_as_cegas"]:
            continue
        seguinte = next((t["idx"] for t in fala
                         if t["idx"] > tarefa["turn_fechamento"]), None)
        if seguinte is not None:
            ambiguos.add(seguinte)

    # F5.26, passada 2.5: quando a emissão terminou, pelo RELÓGIO.
    #
    # A passada 3 pergunta «veio depois?» contando turnos, e na sessão 11 isso
    # não bastou: a tutora emitiu a tarefa 8 (turnos 59, 864 116→867 271 ms)
    # enquanto a resposta da 7 estava no ar, e o transcript dela chegou em
    # 864 560 — 2 711 ms ANTES de a emissão acabar. O número do turno dizia
    # «depois»; o relógio diz que não.
    #
    # A transcrição de um turno do Bruno só chega depois de ele parar de falar,
    # então um transcript anterior ao fim da emissão implica fala inteiramente
    # anterior a ela. Não é ler alemão: é comparar dois carimbos. O VAD, que não
    # participa desta conta, confirma — segmentos 49–50 da sessão 11 vão de
    # 861 063 a 862 704, e ela só começou a falar 1,4 s depois de ele calar.
    fim_da_emissao = {t["idx"]: t["ended_ms"] for t in turnos}

    def _anterior_a_emissao(tarefa: dict, turno) -> bool:
        fim = fim_da_emissao.get(tarefa["turn_ultima_emissao"])
        inicio = turno["started_ms"]
        return fim is not None and inicio is not None and inicio < fim

    # Passada 3: as respostas. Precisa saber onde a tarefa seguinte começa, e
    # isso só se sabe com a lista inteira montada.
    for i, tarefa in enumerate(emitidas):
        limite = (emitidas[i + 1]["turn_emitida"] if i + 1 < len(emitidas)
                  else 10**9)
        candidatos = [t for t in fala
                      if tarefa["turn_ultima_emissao"] < t["idx"] < limite]
        for t in candidatos:
            if _anterior_a_emissao(tarefa, t):
                # Como o descarte por ambiguidade: contado, e não reatribuído.
                # Dizer de qual tarefa ele é exige ler alemão.
                tarefa["resposta_anterior_a_emissao"] = True
                continue
            if t["idx"] in ambiguos:
                # Descartado, e o descarte é contado — nunca silencioso. Se
                # havia OUTRO turno dele na janela, é esse que responde: foi o
                # caso da tarefa 5 da sessão 10, que descartou o 31 e ficou com
                # o 32, que é a resposta certa dela.
                tarefa["resposta_descartada"] = True
                continue
            tarefa["turn_resposta"] = t["idx"]
            tarefa["resposta_de"] = t["text_live"]
            break
    return emitidas


def _acerto(tarefa: dict) -> tuple[int | None, str | None]:
    """`(acertou, motivo_sem_acerto)`. Só o lado negativo é derivável sem API.

    Os cinco motivos mandam consertar coisas diferentes, e é por isso que são
    cinco e não um. `sem_resposta` é o Bruno calado com a tutora esperando;
    `fechada_antes_da_resposta` é ela não ter esperado, que é desenho e não
    aluno; `resposta_ambigua` é haver turno dele que não dá para atribuir sem
    ler alemão; `resposta_anterior_a_emissao` é ela ter emitido o item por cima
    da resposta do anterior (F5.26); `sem_forma_certa` é ela nunca ter fechado
    o item.

    A ordem importa quando mais de um se aplica, e é da causa mais específica
    para a mais geral: o fechamento às cegas explica a ambiguidade do turno
    seguinte, e a sobreposição explica por que o único turno da janela não
    servia. `sem_resposta` fica por último porque é o único que acusa o ALUNO —
    e acusá-lo quando há explicação de desenho disponível é a direção errada.
    """
    if tarefa["turn_resposta"] is None:
        if tarefa["fechada_as_cegas"]:
            return None, "fechada_antes_da_resposta"
        if tarefa["resposta_descartada"]:
            return None, "resposta_ambigua"
        if tarefa["resposta_anterior_a_emissao"]:
            return None, "resposta_anterior_a_emissao"
        return None, "sem_resposta"
    if tarefa["forma_certa_de"]:
        # Ela deu a forma correta, e a regra 1 do prompt diz que ela só a dá
        # quando ele erra. É a única inferência de acerto que não exige julgar
        # alemão.
        return 0, None
    return None, "sem_forma_certa"


# -------------------------------------------------------------- Fase 7, bloco 6
def extrair_marcos(turnos: list[sqlite3.Row]) -> list[dict]:
    """`Meilenstein N: …` da tutora. Uma passada, sem API.

    Simplificado de propósito (ver o comentário de `_MEILENSTEIN` acima):
    cada casamento vira UM marco, sem deduplicar reemissão nem checar se o
    Bruno falou entre um marco e o outro. `extrair_tarefas` só ganhou essas
    defesas depois de bugs REAIS contra sessões reais — nenhuma sessão de
    missão rodou ainda para revelar em que este extrator quebra.
    """
    marcos: list[dict] = []
    vistos: set[int] = set()
    for t in turnos:
        if t["speaker"] != "tutor":
            continue
        texto = t["text_live"] or ""
        for m in _MEILENSTEIN.finditer(texto):
            idx = int(m.group(1))
            if idx in vistos:
                continue
            vistos.add(idx)
            marcos.append({
                "idx": idx,
                "turn_atingido": t["idx"],
                "texto_de": m.group(2).strip(" .!?;:"),
            })
    return marcos


# ----------------------------------------------------------------------- lote
def rodar(con: sqlite3.Connection, session_id: int) -> ResultadoPos:
    """O lote inteiro. Zero API, idempotente, seguro de repetir."""
    res = ResultadoPos(session_id=session_id)
    turnos = _turnos(con, session_id)
    if not turnos:
        res.avisos.append(
            "sessão sem turnos gravados: nada a extrair. Não é falha deste "
            "lote — é a sessão que não tem texto.")
        return res

    # 1. a fronteira de bloco (bloco 1.2)
    res.marca_de_fronteira = fronteira.aplicar(con, session_id)
    if res.marca_de_fronteira is None and con.execute(
            "SELECT count(*) FROM session_blocks WHERE session_id=?",
            (session_id,)).fetchone()[0]:
        res.avisos.append(
            f"a tutora não disse «{fronteira.MARCA_DE}»: a fronteira do bloco "
            f"continua ALVO, e a quota de bloco continua NÃO MEDIDA. Isso é a "
            f"direção conservadora do erro, não uma falha do lote.")

    # 2. a autoavaliação (3.4) — o fio que não tinha chamador
    #
    # A janela é fechada pelo fim do bloco de gramática, traduzido de ms para
    # número de turno aqui: o `_AUTO_JANELA_TURNOS` sozinho deixaria a busca
    # atravessar a fronteira num bloco que termine logo depois da pergunta.
    fim_gram = con.execute(
        "SELECT max(t.idx) FROM session_turns t "
        "JOIN session_blocks b ON b.session_id = t.session_id "
        "WHERE t.session_id=? AND b.kind='grammatik' "
        "AND t.started_ms <= b.t_end_ms", (session_id,)).fetchone()[0]
    achado = extrair_autoavaliacao(turnos, fim_do_bloco=fim_gram)
    blocos_gram = [r[0] for r in con.execute(
        "SELECT category FROM grammar_blocks WHERE session_id=?", (session_id,))]
    if achado and blocos_gram:
        (res.autoavaliacao, res.autoavaliacao_turno,
         res.autoavaliacao_pulados) = achado
        for categoria in blocos_gram:
            gramatica.autoavaliar(con, session_id, categoria,
                                  res.autoavaliacao, now())
        if res.autoavaliacao_pulados:
            res.avisos.append(
                f"autoavaliação achada {res.autoavaliacao_pulados} turno(s) "
                f"DEPOIS da pergunta, não no seguinte (F5.27). O que se "
                f"interpôs na sessão 11 foi a resposta atrasada da última "
                f"tarefa — o mesmo atraso que o F5.26 mede — e a marca de fim "
                f"de bloco. O valor não muda com isso; o número muda, e é ele "
                f"que diz se a janela de {_AUTO_JANELA_TURNOS} está justa.")
    elif blocos_gram:
        res.avisos.append(
            f"bloco de gramática sem autoavaliação extraível. Ela é pedida "
            f"pela regra 3 do prompt e respondida em voz alta; se não está "
            f"aqui, ou a tutora não perguntou, ou ele não respondeu "
            f"`sicher`/`unsicher` nos {_AUTO_JANELA_TURNOS} turnos seguintes, "
            f"ou respondeu com negação («nicht sicher»), que é recusada de "
            f"propósito: casar `sicher` ali gravaria o valor INVERTIDO.")

    # 3. as tarefas (3.5)
    bloco = con.execute(
        "SELECT id, tarefas_alvo FROM session_blocks "
        "WHERE session_id=? AND kind='grammatik'", (session_id,)).fetchone()
    res.tarefas_alvo = bloco["tarefas_alvo"] if bloco else None
    colisoes: list[tuple[int, str]] = []
    tarefas = extrair_tarefas(turnos, colisoes)
    res.n_idx_colidido = len(colisoes)
    with con:
        con.execute("DELETE FROM session_tasks WHERE session_id=?", (session_id,))
        for t in tarefas:
            acertou, motivo = _acerto(t)
            con.execute(
                """INSERT INTO session_tasks
                   (session_id, block_id, idx, turn_emitida,
                    turn_ultima_emissao, reemissoes, turn_fechamento, prompt_de,
                    turn_resposta, resposta_de, forma_certa_de, acertou,
                    motivo_sem_acerto, fechamento, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (session_id, bloco["id"] if bloco else None, t["idx"],
                 t["turn_emitida"], t["turn_ultima_emissao"], t["reemissoes"],
                 t["turn_fechamento"], t["prompt_de"], t["turn_resposta"],
                 t["resposta_de"], t["forma_certa_de"], acertou, motivo,
                 t["fechamento"], now()))
            res.n_tarefas += 1
            res.n_erradas += 1 if acertou == 0 else 0
            res.n_sem_forma_certa += 1 if motivo == "sem_forma_certa" else 0
            res.n_sem_resposta += 1 if motivo == "sem_resposta" else 0
            res.n_fechada_antes_da_resposta += (
                1 if motivo == "fechada_antes_da_resposta" else 0)
            res.n_resposta_ambigua += 1 if motivo == "resposta_ambigua" else 0
            res.n_resposta_anterior += (
                1 if t["resposta_anterior_a_emissao"] else 0)
            res.n_turnos_descartados += 1 if t["resposta_descartada"] else 0
            res.n_sem_fechamento += 1 if t["fechamento"] is None else 0
            res.n_reemitidas += 1 if t["reemissoes"] else 0
            res.n_reemissoes += t["reemissoes"]

    if res.n_idx_colidido:
        res.avisos.append(
            f"{res.n_idx_colidido} tarefa(s) DESCARTADA(S): a tutora reusou um "
            f"número de `Aufgabe` para um item diferente, e o `idx` dela é a "
            f"chave. Só a primeira de cada número foi gravada. Se isso passar "
            f"de esporádico, a numeração dela deixou de servir de chave e a "
            f"decisão do `pos.py:49-51` precisa ser reaberta com este número. "
            f"ATENÇÃO ao ler este aviso em relatório anterior a 2026-08-09: "
            f"até o F5.25 ele disparava também para reemissão do MESMO item "
            f"com a instrução na mesma linha, e as 2 da sessão 11 eram isso.")
    if res.n_resposta_anterior:
        res.avisos.append(
            f"{res.n_resposta_anterior} tarefa(s) em que o candidato a "
            f"resposta TERMINOU ANTES de a emissão acabar (F5.26): a tutora "
            f"emitiu o item por cima da resposta do anterior. É ritmo do "
            f"bloco, e o conserto não é o mesmo do fechamento às cegas — lá "
            f"ela não esperou o aluno falar, aqui ela falou por cima. Contado "
            f"mesmo quando a tarefa achou OUTRA resposta válida na janela, que "
            f"foi o que aconteceu em todas até hoje: nenhuma linha ficou com "
            f"este motivo, e o número é o do candidato descartado. Sessão 10: "
            f"1 (tarefa 5, e é o MESMO turno 31 do F5.20 — o relógio acha por "
            f"conta própria o que o fechamento às cegas já tinha achado, e por "
            f"isso a linha dela não mudou). Sessão 11: 2 (tarefas 8 e 9), e "
            f"nessas duas o guarda do F5.20 não acendia, porque ele TINHA "
            f"falado desde a emissão.")
    if res.n_reemitidas:
        res.avisos.append(
            f"{res.n_reemitidas} tarefa(s) reemitida(s) ({res.n_reemissoes} "
            f"repetição(ões) ao todo): a tutora teve de dizer o mesmo item "
            f"outra vez. É RITMO do bloco, não erro do aluno — na sessão 10 as "
            f"4 primeiras vieram de ele pedir «Kannst du das wiederholen».")

    if res.n_fechada_antes_da_resposta:
        res.avisos.append(
            f"{res.n_fechada_antes_da_resposta} tarefa(s) FECHADA(S) ANTES DA "
            f"RESPOSTA: a tutora deu a forma correta — ou disse «Korrekt.» — "
            f"sem que o Bruno tivesse falado desde a emissão. Não é o aluno "
            f"calado, é o desenho não esperando, e são consertos diferentes. "
            f"Na sessão 10 foram 2 de 10 (tarefas 4 e 9), e nas duas ele "
            f"respondeu no turno IMEDIATAMENTE seguinte ao fechamento.")
    if res.n_turnos_descartados:
        # Contado mesmo quando a tarefa achou OUTRA resposta na janela e o
        # motivo não chegou a ser `resposta_ambigua` — foi o que aconteceu nas
        # duas da sessão 10. Só contar quando sobra buraco tornaria o descarte
        # invisível justamente nos casos em que ele funcionou.
        res.avisos.append(
            f"{res.n_turnos_descartados} turno(s) do Bruno DESCARTADO(S) no "
            f"pareamento: vinham logo depois de um fechamento às cegas e podiam "
            f"ser a resposta atrasada da tarefa anterior. Atribuir seria medir "
            f"errado. Destes, {res.n_resposta_ambigua} deixaram a tarefa "
            f"seguinte sem resposta nenhuma; nos outros havia turno posterior "
            f"na janela, e é ele que responde.")
    if res.n_sem_fechamento:
        res.avisos.append(
            f"{res.n_sem_fechamento} tarefa(s) emitida(s) e NUNCA fechada(s), "
            f"nem com «Richtig: …» nem com «Korrekt.». É problema de RITMO do "
            f"bloco, não do aluno: na sessão 9 a tutora emitiu o substantivo "
            f"seguinte antes de a resposta do anterior chegar, e o primeiro "
            f"item (`Frage`) nunca recebeu fechamento nenhum.")
    if res.tarefas_alvo and res.n_tarefas < res.tarefas_alvo:
        res.avisos.append(
            f"orçamento do bloco NÃO cumprido: {res.n_tarefas} de "
            f"{res.tarefas_alvo} tarefas. Na sessão 9 isso não aparecia porque "
            f"não havia orçamento — o bloco acabou em 66,2 s de 600 000 ms "
            f"declarados e ninguém tinha com o que comparar.")

    # 4. Fase 7, bloco 6 — os marcos da missão (zero API, mesmo espírito das
    # tarefas acima). Só roda quando a sessão TEM bloco `mission`; drill e
    # missão são mutuamente exclusivos (trigger da migration 0056).
    bloco_missao = con.execute(
        "SELECT id, mission_scenario_id FROM session_blocks "
        "WHERE session_id=? AND kind='mission'", (session_id,)).fetchone()
    if bloco_missao:
        marcos = extrair_marcos(turnos)
        with con:
            con.execute("DELETE FROM session_missions WHERE session_id=?",
                       (session_id,))
            for m in marcos:
                con.execute(
                    """INSERT INTO session_missions
                       (session_id, block_id, scenario_id, idx,
                        turn_atingido, texto_de, created_at)
                       VALUES (?,?,?,?,?,?,?)""",
                    (session_id, bloco_missao["id"],
                     bloco_missao["mission_scenario_id"], m["idx"],
                     m["turn_atingido"], m["texto_de"], now()))
        res.n_marcos = len(marcos)
        if not marcos:
            res.avisos.append(
                "bloco de missão sem NENHUM marco extraível. Ela é marcada "
                "pela tutora com «Meilenstein N: …» — se não está aqui, ou "
                "ela não marcou nenhum, ou parafraseou a marca (falhar em "
                "medir, nunca medir errado, mesma regra das outras marcas "
                "deste módulo).")
    return res
