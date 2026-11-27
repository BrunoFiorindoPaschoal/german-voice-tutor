"""Fase 6, bloco 15 — os três eventos do canal que nunca tiveram emissor.

### O achado que este módulo conserta

`canal.TIPOS` é uma lista fechada de propósito: «um tipo novo é uma coisa nova
na tela, e a tela tem de saber desenhá-la». Só que três dos sete —
`marca`, `tarefa` e `bargein` — **não tinham nenhum emissor em produção**. A
sessão 13, a primeira lançada pela GUI, escreveu **62 eventos: 60 `turno`, 1
`inicio`, 1 `fim`**. Nenhum dos três apareceu, e não podia aparecer.

Eles apareciam num lugar só: `tutor/session/replay.py`, que os reconstrói **do
banco, depois**. Ou seja, a tela da sessão foi exercitada por replay com
eventos que uma sessão ao vivo não produz. É a forma nova do 9º item do placar
— a tela parecia certa porque foi validada pelo caminho errado, e ninguém teria
descoberto até alguém olhar a GUI durante uma conversa e ver a coluna «tarefa N
de 10» parada em zero.

### O que este módulo é, e o que ele NÃO é

É **casamento literal**, com as mesmas constantes e o mesmo regex que o lote
pós-sessão usa — importados, não copiados. `fronteira.MARCA_DE`,
`fronteira.MARCA_AQUECIMENTO_DE`, `fronteira.normalizar` e `pos._TAREFA`. Duas
grafias da mesma frase em dois arquivos é a maneira conhecida de o detector
procurar o que ninguém mandou dizer.

**Não é autoridade.** Quem decide fronteira de bloco é `pos.rodar()`, e quem
decide a lista de tarefas é `v_tarefas` — depois, com o transcript inteiro na
mão, com desempate de reemissão (F5.16), com os cinco motivos de pareamento e
com o descarte contado. Aqui não há nada disso: é uma varredura de uma frase
por vez, sem memória do que veio antes.

A consequência é que o «tarefa N de 10» da tela **pode divergir** do número
final, e a tela diz isso com todas as letras. Um contador ao vivo que se
apresentasse como o número da sessão seria um segundo contador não calibrado —
e o projeto já tem uma regra para isso: `production_state` é view derivada,
nunca contador escrito à mão.

### Por que ele mora em `tutor/session/` e não em `tutor/voice/`

Porque `tutor/voice/` não importa `tutor/session/` — o caminho de voz não
depende da camada que persiste. O runner injeta esta função no coletor, como já
injeta a legenda e o canal. Um `import` na direção errada seria mais curto e
faria o pipeline de áudio depender do lote pós-sessão.
"""

from __future__ import annotations

from collections.abc import Iterable

from tutor.session import fronteira
from tutor.session.pos import _MEILENSTEIN, _TAREFA

#: Quantos Redebeiträge LIVRES do aluno o portão de `objectives_met` exige
#: DEPOIS da marca de fim (Grammatikblock ou Mission). É o mesmo número que o
#: prompt (`_abbruch_de`) diz em prosa — «mindestens fünf Redebeiträge» —, aqui
#: para o handler poder recusar uma chamada prematura sem depender de o modelo
#: contar. Ver `tutor/voice/ferramentas.py` e o item 5 de "Problemas
#: estruturais conhecidos" em `PROMPT-CHANGELOG.md`: a prosa do portão falhou
#: 3 rodadas de swarm (v6 segurou, v7 falhou r6, v8 falhou r7 disparando após
#: UM Redebeitrag). O modelo julga «beides erreicht» errado ao vivo; o que ele
#: não erra é a estrutura observável — marca dita, turnos contados.
PORTAO_REDEBEITRAEGE_LIVRES = 5


def portao_objectives_met(turns: Iterable) -> bool:
    """A tutora já PODE relatar que o critério do dia caiu?

    Duas condições, as MESMAS que `_abbruch_de` descreve em prosa, e as duas
    puramente estruturais (não é veredito de produção nem de erro — D-2/D-3
    proíbem *julgar* «ele produziu o alvo?», não contar turnos nem casar uma
    string que a própria tutora foi mandada dizer):

    1. a marca de fim (`MARCA_DE` do Grammatikblock OU `MARCA_MISSAO_DE`) já
       apareceu numa fala da tutora;
    2. houve pelo menos `PORTAO_REDEBEITRAEGE_LIVRES` Redebeiträge do ALUNO
       depois dessa fala.

    `turns` é a lista cronológica do `TranscriptCollector` (`.turns()`), objetos
    com `.speaker` (`'user'`/`'tutor'`) e `.text_live`. Conta-se o lado do
    ALUNO de propósito: uma chamada de ferramenta pode duplicar um turno da
    tutora na gravação (`texto_backend.DUPLICACAO_APOS_FERRAMENTA`), e o do
    aluno não.

    **Conservador:** sem marca, ou marca sem os 5 turnos, devolve `False` — o
    handler então recusa a chamada e a tutora segue conversando. É a mesma
    direção do «Im Zweifel rufst du die Funktion NICHT» que já está no prompt.
    Na voz, uma transcrição perdida/mesclada desconta a MENOS, o que mantém a
    recusa (nunca libera cedo demais); no sandbox a contagem é limpa.
    """
    marca_de = fronteira.normalizar(fronteira.MARCA_DE)
    marca_missao = fronteira.normalizar(fronteira.MARCA_MISSAO_DE)
    depois_da_marca = False
    livres = 0
    for t in turns:
        speaker = getattr(t, "speaker", None)
        texto = getattr(t, "text_live", None) or ""
        if not depois_da_marca:
            if speaker == "tutor":
                norm = fronteira.normalizar(texto)
                if marca_de in norm or marca_missao in norm:
                    depois_da_marca = True
            continue
        if speaker == "user":
            livres += 1
    return depois_da_marca and livres >= PORTAO_REDEBEITRAEGE_LIVRES


def sinais_de(texto: str | None) -> list[tuple[str, dict]]:
    """O que uma fala da tutora anuncia, em eventos de canal.

    Devolve uma lista de `(tipo, campos)` — vazia é o caso normal, e é a maior
    parte dos turnos. Nunca levanta: quem chama está no fecho de um turno, e um
    erro de regex não pode custar a conversa.

    `texto` é a fala **já truncada** pelo barge-in (C-F3-7). Isso é de propósito:
    uma marca que a tutora ia dizer e não disse porque foi interrompida não foi
    dita, e contá-la moveria a fronteira do bloco para um instante em que ninguém
    ouviu nada.
    """
    if not texto:
        return []
    saida: list[tuple[str, dict]] = []
    try:
        norm = fronteira.normalizar(texto)
        # As duas marcas são procuradas de forma INDEPENDENTE, como em
        # `fronteira.detectar`: achar uma e não a outra move uma fronteira só,
        # e a que não foi achada continua `alvo`.
        if fronteira.normalizar(fronteira.MARCA_AQUECIMENTO_DE) in norm:
            saida.append(("marca", {"bloco": "aquecimento",
                                    "frase": fronteira.MARCA_AQUECIMENTO_DE,
                                    "medida": True}))
        if fronteira.normalizar(fronteira.MARCA_DE) in norm:
            saida.append(("marca", {"bloco": "grammatik",
                                    "frase": fronteira.MARCA_DE,
                                    "medida": True}))
        # Fase 7, bloco 6 — as duas marcas da missão, mesma independência das
        # de cima: `aquecimento->mission` e `mission->gespraech` são frases
        # DIFERENTES das do drill (ver o cabeçalho de `fronteira.py`).
        if fronteira.normalizar(fronteira.MARCA_AQUECIMENTO_MISSAO_DE) in norm:
            saida.append(("marca", {"bloco": "aquecimento",
                                    "frase": fronteira.MARCA_AQUECIMENTO_MISSAO_DE,
                                    "medida": True}))
        if fronteira.normalizar(fronteira.MARCA_MISSAO_DE) in norm:
            saida.append(("marca", {"bloco": "mission",
                                    "frase": fronteira.MARCA_MISSAO_DE,
                                    "medida": True}))
        for m in _MEILENSTEIN.finditer(texto):
            saida.append(("marco", {"idx": int(m.group(1)),
                                    "texto": m.group(2).strip(),
                                    "ao_vivo": True}))
        for m in _TAREFA.finditer(texto):
            # `texto` vai no evento e é ALEMÃO — o portão de `_ao_canal` o
            # apaga quando não há span de legenda aberto. O `idx` não é alemão
            # e sai sempre: saber que a tarefa 7 foi emitida não revela alvo
            # nenhum, e é o número que a tela precisa.
            saida.append(("tarefa", {"idx": int(m.group(1)),
                                     "texto": m.group(2).strip(),
                                     "ao_vivo": True}))
    except Exception:                                            # noqa: BLE001
        return saida
    return saida


def nota_de_debriefing(turns: Iterable) -> str | None:
    """A nota que o backend injeta logo depois de «Mission abgeschlossen.».

    Swarm r4/r5: com o debriefing só no prompt, a tutora cobria apenas o
    ÚLTIMO turno da missão (3/3 sondas, com «aus der GANZEN Mission» escrito).
    O código lhe entrega as frases dele da missão, e ela faz o debriefing com a
    lista na mão.

    Só devolve texto quando o ÚLTIMO turno da tutora é o PRIMEIRO com a marca
    de fim — chamada a cada turno fechado, dispara uma vez; uma reemissão da
    mesma fala (texto duplicado da Live) não dispara de novo.
    """
    turns = list(turns)
    ini = fronteira.normalizar(fronteira.MARCA_AQUECIMENTO_MISSAO_DE)
    fim = fronteira.normalizar(fronteira.MARCA_MISSAO_DE)
    tutora = [i for i, t in enumerate(turns) if getattr(t, "speaker", None) == "tutor"]
    com_fim = [i for i in tutora
               if fim in fronteira.normalizar(getattr(turns[i], "text_live", None) or "")]
    if not com_fim or com_fim[0] != tutora[-1]:
        return None
    comeco = next((i for i in tutora
                   if ini in fronteira.normalizar(turns[i].text_live or "")), -1)
    frases = [t.text_live.strip() for t in turns[comeco + 1:com_fim[0]]
              if getattr(t, "speaker", None) == "user" and (t.text_live or "").strip()]
    if not frases:
        return None
    lista = "\n".join(f"{n}. „{f}“" for n, f in enumerate(frases, 1))
    return ("[Notiz für die Lehrerin — nicht vorlesen, nicht erwähnen] Seine Sätze "
            f"in der Mission, der Reihe nach:\n{lista}\n"
            "Ergänze deine Nachbesprechung von eben in EINEM kurzen Redebeitrag: geh "
            "ALLE diese Sätze durch und nimm höchstens zwei echte Fehler aus der "
            "Liste in «Wie du korrigierst», die du eben NICHT besprochen hast, je "
            "als «Kleine Korrektur: „<richtige Form>“» mit einem kurzen Satz, "
            "warum. Nichts wiederholen, keine neue Frage — er antwortet noch auf "
            "deine letzte. Ist nichts Neues dabei, sag nur: «Der Rest passt.»")
