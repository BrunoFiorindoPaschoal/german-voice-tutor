"""O eixo de gramática: que tópico o bloco da sessão trabalha. Bloco 5.

### Não existe um segundo scheduler, e aqui isso é literal

A §12 do spec proíbe cronograma paralelo, e a proibição foi escrita pensando no
Anki. Ela vale igual aqui: este módulo **não** tem stability, difficulty,
meia-vida, curva nem parâmetro ajustável. Tem um dicionário de dois valores —
`INTERVALO` — e um `ORDER BY`. Se algum dia isto precisar de mais que isso, a
resposta certa é medir antes, não modelar.

### Por que o veredito vem da sessão SEGUINTE

Julgar na mesma sessão em que o tópico foi ensinado mede eco: o Bruno acabou de
ouvir a regra, repete a estrutura certa nos dois minutos seguintes, e o eixo
registra vitória. É o mesmo erro que a partição A × B custou uma migration para
não cometer no conjunto B — produzir o que a tutora acabou de dizer não é
produção.

O preço está declarado e é real: existe uma janela em que o tópico está
`pendente`, sem veredito, e nessa janela ele usa o intervalo CURTO. Conservador
de propósito — na dúvida o tópico volta.

### O que este módulo não sabe

Se 30/7 é pedagogicamente melhor que 21/7. Não há dado: são 4 sessões
avaliadas, zero blocos de gramática dados, e o veredito nem existe ainda. O que
`scripts/grammar_interval_calibration.py` responde é outra pergunta, mecânica e
respondível hoje: **quantos tópicos cada configuração deixa elegíveis por
sessão, projetado no tempo** — e ali a resposta é forte o bastante para decidir
o tamanho do bloco.
"""

from __future__ import annotations

import datetime as dt
import re
import sqlite3

#: As 17 do §7. Cópia da CHECK, na mesma ordem, para que a comparação seja
#: visual. `tests/test_gramatica.py` falha se as duas listas divergirem.
CATEGORIAS: tuple[str, ...] = (
    "adjektivdeklination", "genus", "kasus_rektion", "wechselpraeposition",
    "praepositionalverb", "verbstellung", "konjunktiv", "genitiv",
    "kollokation", "modalpartikel", "konnektor", "register",
    "nominalstil", "wortstellung_information",
    "lexikalische_luecke", "umschreibung", "lusismus",
)

#: Intervalo em dias por desfecho. **Toda a "inteligência" de agendamento do
#: eixo está nestas três linhas**, e é assim que deve continuar.
#:
#: **Não é 30/7, e o 30 do F2.17 não transpõe.** Medido em
#: `grammar_interval_calibration.py`, 17 tópicos, 1 sessão/dia, K=1: com
#: `superado`=30 o poço seca em **55 de 120 sessões** (46 %), primeira seca no
#: dia 17. Com 14 seca em **0 de 120**. A razão é aritmética e não pedagógica:
#: a 1 tópico por sessão o ciclo completo dos 17 leva 17 dias, então qualquer
#: intervalo acima de 17 é decorativo por construção. O 30 funciona na coorte
#: porque lá o poço tem 1 678 itens, não 17.
INTERVALO: dict[str, int] = {
    "superado": 14,
    "reincidiu": 7,
    "pendente": 7,
}

#: **Um tópico por sessão.** O bloco de ~10 min do bloco 6 não comporta mais, e
#: a tabela do script fecha a questão: a K=2 o intervalo de 14 d é decorativo em
#: **56 de 120** sessões (a 30 d, em 91 de 120 — 76 %). O limite é 17/K dias.
K_POR_SESSAO = 1


#: F6.4 (S1) — de que classe de palavra a PRIMEIRA rodada de cada categoria
#: precisa, e quantas unidades. Lido do texto alemão de `prompt._TAREFAS_DE`, à
#: mão, porque «vier Paare von Substantiven» são OITO substantivos e nenhuma
#: regex sabe disso. `None` é a categoria que não tira item nenhum da agenda —
#: ela pede frases, situações ou perguntas que a tutora inventa.
#:
#: Esta é a ÚNICA definição: `scripts/itens_por_categoria.py` a importa daqui.
#: Duas cópias divergiriam no dia em que o texto do prompt mudasse, e a que
#: divergisse recusaria (ou aceitaria) um tópico em silêncio.
EXIGENCIA: dict[str, tuple[str | None, int]] = {
    "adjektivdeklination": ("nomen", 3),
    "genus": ("nomen", 5),
    "kasus_rektion": ("verb", 4),
    "wechselpraeposition": (None, 0),      # Orte, inventados
    "praepositionalverb": ("verb", 5),
    "verbstellung": (None, 0),             # Hauptsätze, inventados
    "konjunktiv": (None, 0),               # Fragen, inventadas
    "genitiv": ("nomen", 8),               # QUATRO PARES
    "kollokation": ("nomen", 5),
    "modalpartikel": (None, 0),
    "konnektor": (None, 0),
    "register": (None, 0),
    "nominalstil": (None, 0),
    "wortstellung_information": (None, 0),
    "lexikalische_luecke": (None, 0),
    "umschreibung": (None, 0),
    "lusismus": (None, 0),
}


def cumprivel(categoria: str, classes: dict[str, int] | None) -> bool:
    """A agenda do dia cobre a exigência de classe desta categoria?

    `classes` é `{wortart: quantos}` da agenda. **`None` devolve `True`**, e não
    por conveniência: sem agenda não há informação, e recusar por ausência de
    dado seria a mesma coisa que aprovar por ausência de dado — só que na
    direção que esvazia o eixo. Quem não passa agenda mantém o comportamento
    anterior, e o `tutor grammar next` é exatamente esse caso.
    """
    classe, n = EXIGENCIA.get(categoria, (None, 0))
    if classe is None or classes is None:
        return True
    return classes.get(classe, 0) >= n


class GramaticaViolada(RuntimeError):
    """Uma regra do eixo foi violada em Python antes de chegar ao SQL."""


def _dias(a: str, b: str) -> float:
    """Diferença em dias entre dois ISO. Tolerante a data pura."""
    fmt = lambda s: dt.datetime.fromisoformat(s[:19] if len(s) > 10 else s)  # noqa: E731
    return (fmt(a) - fmt(b)).total_seconds() / 86400.0


def recencia(con: sqlite3.Connection) -> list[tuple[str, str]]:
    """`[(categoria, started_at da sessão mais recente)]`, mais recente antes.

    **`sessions.started_at`, nunca `error_events.created_at`.** O `created_at`
    é quando o avaliador rodou: as sessões 7 e 8, separadas por 5 h de fala,
    foram avaliadas com 2 min de diferença. Ordenar por ele ordenaria pela
    ordem em que o avaliador foi disparado, que não é fato sobre o aluno.
    """
    return [(r[0], r[1]) for r in con.execute(
        """SELECT e.category, max(s.started_at) AS quando
             FROM error_events e
             JOIN sessions s ON s.id = e.session_id
            GROUP BY e.category
            ORDER BY quando DESC, e.category ASC""")]


def estado(con: sqlite3.Connection) -> list[sqlite3.Row]:
    """As 17 linhas, do mais frio para o mais quente. NULL primeiro (C-F4-8)."""
    return list(con.execute(
        """SELECT category, last_taught_at, last_taught_session, last_outcome,
                  n_taught
             FROM grammar_topics
            ORDER BY last_taught_at ASC, category ASC"""))


def elegivel(linha: sqlite3.Row | dict, hoje: str,
             intervalo: dict[str, int] | None = None) -> bool:
    """Nunca ensinado é elegível. Ensinado espera o intervalo do desfecho."""
    iv = intervalo or INTERVALO
    if not linha["last_taught_at"]:
        return True
    desfecho = linha["last_outcome"] or "pendente"
    return _dias(hoje, linha["last_taught_at"]) >= iv[desfecho]


def proxima_metade(con: sqlite3.Connection) -> str:
    """`'reativo'` ou `'rotativo'` — a híbrida, alternando bloco a bloco.

    A alternância é o que faz a metade rotativa existir de verdade. Se a regra
    fosse "reativo quando houver erro recente elegível, rotativo caso
    contrário", o reativo ganharia quase sempre: as 8 categorias com erro
    observado reincidem, e **as 9 sem erro nenhum nunca seriam escolhidas** —
    o eixo pareceria saudável cobrindo metade da taxonomia para sempre.
    """
    ultimo = con.execute(
        "SELECT escolha FROM grammar_blocks ORDER BY id DESC LIMIT 1").fetchone()
    return "rotativo" if (ultimo and ultimo[0] == "reativo") else "reativo"


def escolher(con: sqlite3.Connection, hoje: str, *,
             k: int = K_POR_SESSAO, metade: str | None = None,
             intervalo: dict[str, int] | None = None,
             classes_da_agenda: dict[str, int] | None = None,
             ) -> tuple[list[tuple[str, str]], list[str]]:
    """A escolha híbrida. Devolve `([(categoria, 'reativo'|'rotativo')], avisos)`.

    Reativo: entre os elegíveis, o que apareceu em `error_events` na sessão mais
    recente. Rotativo: entre os elegíveis, o mais frio.

    **A escassez é declarada, nunca silenciosa.** Se não há elegível bastante, a
    função cai para o mais frio ainda assim e devolve o aviso — porque uma
    sessão sem bloco de gramática, com a UI mostrando um bloco vazio e nenhuma
    explicação, é exatamente a falha de interface que o F3.12 já cobrou uma vez.

    ### F6.4 (S1) — `classes_da_agenda` e o que ela custa

    A regra 0a do prompt afirma «Die Liste oben gibt dir N davon». A lista é a
    agenda do dia, montada por `stability` e por lista de origem, e ela **não
    sabe nada sobre classe de palavra**. Na sessão 11 o tópico foi `genus`, a
    tarefa pede cinco substantivos, a agenda trouxe quatro, e a tutora pediu o
    artigo de seis verbos e um adjetivo. O Bruno protestou duas vezes.

    Passando `{wortart: quantos}`, a escolha **recusa** a categoria cuja
    exigência a agenda não cobre e cai para a seguinte, com aviso.

    **O custo está declarado e é pedagógico, não técnico:** `genitiv` pede oito
    substantivos e **nenhuma das 11 agendas da história** os teve; `genus`,
    `kollokation` e `praepositionalverb` são cumpríveis em 3 de 11. Com a S1
    ligada, esses tópicos quase nunca são escolhidos — a S1 troca «a tutora
    improvisa fora da classe» por «o tópico caro não acontece». A saída de
    verdade é a S3 (a classe de cada alvo vai ao prompt), que é mudança de
    formato e espera o próximo bump.
    """
    linhas = {r["category"]: r for r in estado(con)}       # frio → quente
    livres = [c for c, r in linhas.items() if elegivel(r, hoje, intervalo)]
    lado = metade or proxima_metade(con)
    avisos: list[str] = []
    escolhidos: list[tuple[str, str]] = []
    usados: set[str] = set()

    if lado == "reativo":
        candidatos = [c for c, _ in recencia(con) if c in livres]
        if not candidatos:
            avisos.append(
                "era a vez do REATIVO e nenhuma categoria com erro recente está "
                "elegível — o bloco cai para rotação. Não é escassez: é o eixo "
                "dizendo que o que errou há pouco ainda está dentro do intervalo.")
            lado = "rotativo"
    if lado == "rotativo":
        candidatos = [c for c in linhas if c in livres]     # já ordenado

    # F6.4 (S1). A recusa acontece AQUI, sobre a lista já ordenada por
    # elegibilidade: o próximo da fila é o próximo da MESMA fila, e não de uma
    # ordem nova. Recusar depois de escolher mudaria a ordem do eixo em vez de
    # pular um item dela.
    recusados = [c for c in candidatos if not cumprivel(c, classes_da_agenda)]
    if recusados:
        candidatos = [c for c in candidatos if c not in recusados]
        for c in recusados:
            classe, n = EXIGENCIA[c]
            tem = (classes_da_agenda or {}).get(classe, 0)
            avisos.append(
                f"S1: `{c}` RECUSADO — a tarefa dele pede {n} {classe} e a "
                f"agenda de hoje tem {tem}. A regra 0a do prompt afirmaria um "
                f"número sobre uma lista que não o tem, e a tutora fecharia a "
                f"diferença inventando fora da classe (sessão 11: seis verbos e "
                f"um adjetivo num drill de `genus`). O custo desta recusa é "
                f"pedagógico: tópico caro quase nunca é escolhido. A saída de "
                f"verdade é a S3, e ela é mudança de formato.")

    for c in candidatos[:k]:
        escolhidos.append((c, lado))
        usados.add(c)

    if len(escolhidos) < k:
        faltam = k - len(escolhidos)
        # O último recurso ignora o intervalo — e, se houver como, também
        # respeita a S1: sair do intervalo já é uma concessão, sair do intervalo
        # E prometer itens que não existem seriam duas.
        resto = [c for c in linhas if c not in usados
                 and cumprivel(c, classes_da_agenda)]
        if not resto:
            resto = [c for c in linhas if c not in usados]
            avisos.append(
                "S1: NENHUM tópico cumprível sobrou, nem fora do intervalo. O "
                "bloco acontece assim mesmo — bloco vazio seria pior — e a "
                "tutora vai improvisar fora da classe pedida.")
        for c in resto[:faltam]:
            escolhidos.append((c, lado))
            usados.add(c)
        avisos.append(
            f"ESCASSEZ: {faltam} tópico(s) entraram FORA do intervalo, pelo "
            f"mais frio. Elegíveis hoje: {len(livres)} de 17. Isto não é bug — "
            f"é o que `grammar_interval_calibration.py` projeta e prevê.")
    return escolhidos, avisos


# --------------------------------------------------------------- escrita
def registrar(con: sqlite3.Connection, session_id: int,
              escolhidos: list[tuple[str, str]], agora: str) -> int:
    """Grava o bloco dado e marca os tópicos como `pendente`."""
    n = 0
    for categoria, como in escolhidos:
        if categoria not in CATEGORIAS:
            raise GramaticaViolada(f"categoria fora do §7: {categoria!r}")
        # `cur.rowcount`, não `con.total_changes`: o segundo é CUMULATIVO na
        # conexão inteira e seria verdadeiro para sempre depois do 1º INSERT,
        # fazendo `n_taught` subir em toda re-execução do mesmo bloco.
        cur = con.execute(
            """INSERT OR IGNORE INTO grammar_blocks
                   (session_id, category, escolha, created_at)
               VALUES (?, ?, ?, ?)""", (session_id, categoria, como, agora))
        if cur.rowcount:
            con.execute(
                """UPDATE grammar_topics
                      SET last_taught_at = ?, last_taught_session = ?,
                          last_outcome = 'pendente', n_taught = n_taught + 1
                    WHERE category = ?""", (agora, session_id, categoria))
            n += 1
    con.commit()
    return n


#: Fase 7, bloco 1.3. Casa o aviso literal que `escolher()` já produz em
#: `avisos.append(f"S1: \`{c}\` RECUSADO — a tarefa dele pede {n} {classe} e a "
#: f"agenda de hoje tem {tem}. ...")`. Mudar o texto do aviso sem mudar este
#: padrão junto faz `registrar_recusas` parar de achar recusa nenhuma, em
#: silêncio — é o 11º item do placar de novo, e por isso há teste que casa os
#: dois lados com a MESMA sessão real.
_RECUSA_RE = re.compile(
    r"S1: `(?P<categoria>[^`]+)` RECUSADO — a tarefa dele pede "
    r"(?P<n>\d+) (?P<classe>\w+) e a agenda de hoje tem (?P<tem>\d+)\.")


def recusas_de_avisos(avisos: list[str]) -> list[dict]:
    """Extrai as recusas estruturadas dos avisos de `escolher()`.

    `escolher()` NÃO muda de assinatura — continua devolvendo só texto — e
    isto evita um segundo caminho que computasse a mesma recusa duas vezes e
    pudesse divergir. Aviso que não casa o padrão (não é recusa de S1) é
    ignorado, não é erro: `escolher()` também usa `avisos` para escassez e
    para a queda de reativo para rotativo.
    """
    saida = []
    for a in avisos:
        m = _RECUSA_RE.search(a)
        if not m:
            continue
        saida.append({
            "categoria": m.group("categoria"),
            "classe": m.group("classe"),
            "quantidade_exigida": int(m.group("n")),
            "quantidade_disponivel": int(m.group("tem")),
        })
    return saida


def registrar_recusas(con: sqlite3.Connection, session_id: int,
                      avisos: list[str], topico_escolhido: str | None,
                      agora: str) -> int:
    """Persiste as recusas da S1 (F6.4) que hoje só existiam como texto em
    amarelo no terminal. Zero linha quando não há recusa."""
    recusas = recusas_de_avisos(avisos)
    for r in recusas:
        con.execute(
            """INSERT INTO topic_recusals
                   (session_id, topico_pedido, topico_escolhido,
                    classe_exigida, quantidade_exigida,
                    quantidade_disponivel, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (session_id, r["categoria"], topico_escolhido, r["classe"],
             r["quantidade_exigida"], r["quantidade_disponivel"], agora))
    if recusas:
        con.commit()
    return len(recusas)


def autoavaliar(con: sqlite3.Connection, session_id: int, categoria: str,
                valor: str, agora: str) -> None:
    """A autoavaliação em alemão. Não toca no intervalo, por desenho."""
    if valor not in ("sicher", "unsicher"):
        raise GramaticaViolada(f"autoavaliação só é sicher|unsicher: {valor!r}")
    con.execute(
        """UPDATE grammar_blocks SET self_assessment = ?, self_at = ?
            WHERE session_id = ? AND category = ?""",
        (valor, agora, session_id, categoria))
    con.commit()


def julgar(con: sqlite3.Connection, session_id: int, agora: str) -> list[dict]:
    """Fecha os blocos pendentes de sessões ANTERIORES usando a sessão dada.

    Chamado depois da avaliação. O gatilho `trg_veredito_exige_sessao_avaliada`
    aborta se a sessão julgadora não estiver `evaluated` — não confie nesta
    função para isso, confie no banco.
    """
    quando = con.execute("SELECT started_at FROM sessions WHERE id = ?",
                         (session_id,)).fetchone()
    if quando is None:
        raise GramaticaViolada(f"sessão {session_id} não existe")

    fechados: list[dict] = []
    for b in con.execute(
        """SELECT b.id, b.session_id, b.category
             FROM grammar_blocks b
             JOIN sessions s ON s.id = b.session_id
            WHERE b.verdict IS NULL AND s.started_at < ?
            ORDER BY b.id""", (quando[0],)):
        n = con.execute(
            "SELECT count(*) FROM error_events WHERE session_id = ? AND category = ?",
            (session_id, b["category"])).fetchone()[0]
        v = "reincidiu" if n else "superado"
        con.execute(
            """UPDATE grammar_blocks
                  SET verdict = ?, verdict_at = ?, verdict_session = ?,
                      n_erros_depois = ?
                WHERE id = ?""", (v, agora, session_id, n, b["id"]))
        con.execute(
            """UPDATE grammar_topics SET last_outcome = ?
                WHERE category = ? AND last_taught_session = ?""",
            (v, b["category"], b["session_id"]))
        fechados.append({"categoria": b["category"], "verdict": v,
                         "n_erros_depois": n, "bloco_de": b["session_id"]})
    con.commit()
    return fechados
