"""O perfil que ancora os tópicos de conversa. Fase 6, bloco 8.

### Por que este módulo nasceu agora

O upsert vivia inline dentro de `tutor profile --set`, em `tutor/cli/main.py`.
Enquanto o único gatilho era o CLI, isso não incomodava ninguém. Com a GUI
editando o mesmo dado, a escolha era entre dois `INSERT ... ON CONFLICT`
escritos separadamente — que é como se ganha um segundo comportamento sem
perceber — e uma função só, com dois chamadores. O CLI passou a chamar esta;
ele não ganhou caminho novo, ele perdeu SQL próprio.

### O que ele NÃO faz, e é decisão declarada

**Não valida nada.** Não há esquema de chaves, não há tipo, não há tamanho, e
uma chave nova é criada por qualquer string. Isso não é omissão desta rodada: é
o que já acontecia, e o enunciado do bloco 8 é explícito em não inventar
validação onde não há. Inventá-la aqui seria decidir, por acidente de
refatoração, o que o tutor pode saber sobre o Bruno.

O que existe no lugar é `uso_no_prompt`, em `v_profile`: a tela diz, ao lado do
campo, se o prompt lê aquela chave. Não recusa — informa. A diferença importa
porque **duas das nove chaves gravadas hoje são mortas**: `lingua_materna` e
`objetivo_nivel` existem no banco e o prompt diz a mesma coisa em prosa
hardcoded, então editá-las grava a linha e não muda uma palavra do que o tutor
recebe. Ver a migration 0044.
"""

from __future__ import annotations

import sqlite3

from tutor.state import db

#: As chaves que `prompt._perfil_de()` de fato lê. Duplicada aqui e em
#: `v_profile` — e `tests/test_gui_perfil.py` amarra as duas ao código-fonte do
#: prompt, para que a oitava chave não apareça em um lugar só.
CHAVES_LIDAS = (
    "formacao", "vida_alemanha", "interesses_tecnicos",
    "interesses_academicos", "interesses_lazer", "objetivo_carreira",
    "registro",
    # Bloco 25: as duas que eram mortas. `prompt._perfil_de()` passou a lê-las
    # no lugar da prosa hardcoded, e isso subiu `formato_versao` para 4 — o
    # diário do projeto marcava as duas para «o próximo bump, seja ele qual for».
    "lingua_materna", "objetivo_nivel",
)

#: Gravadas, plausíveis, e não lidas: o prompt as diria em prosa fixa.
#:
#: **Hoje está VAZIA, e isso é resultado, não sobra.** Ela tinha duas entradas
#: (`lingua_materna`, `objetivo_nivel`) até o bloco 25. A tupla fica porque o
#: estado `ignorada` fica: sem ele, a próxima chave morta cairia em
#: `desconhecida`, que é o balde do erro de digitação — e a 0044 gastou trinta
#: linhas explicando por que as duas coisas não podem sair iguais. É a forma do
#: F6.1: um estado hoje vazio não é um estado que sobra.
CHAVES_IGNORADAS: tuple[str, ...] = ()


def definir(con: sqlite3.Connection, chave: str, valor: str) -> str:
    """Grava um par. Devolve `uso_no_prompt` do que acabou de gravar.

    Devolver o uso, e não `None`, é o que permite ao chamador avisar na hora —
    tanto o CLI quanto a GUI. Uma chave desconhecida gravada em silêncio é o
    erro de digitação que só aparece na sessão seguinte, quando o prompt monta
    sem a linha e ninguém liga uma coisa à outra.
    """
    chave, valor = chave.strip(), valor.strip()
    if not chave:
        raise ValueError("chave vazia")
    with con:
        con.execute(
            "INSERT INTO profile (key, value, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, "
            "updated_at=excluded.updated_at",
            (chave, valor, db.now()))
    if chave in CHAVES_LIDAS:
        return "lida"
    return "ignorada" if chave in CHAVES_IGNORADAS else "desconhecida"


def remover(con: sqlite3.Connection, chave: str) -> bool:
    """Apaga uma chave. Devolve se ela existia.

    2026-09-25: o perfil carregava desde o dia 1 um objetivo de carreira
    («Praktikum bzw. Werkstudentenstelle») copiado do rascunho de prompt, e
    `_perfil_de` o dizia à tutora como «Aktuelles Ziel» em toda sessão. Gravar
    valor vazio esconderia a linha do prompt e deixaria a chave viva na
    tabela, com cara de dado; apagar é o que o Bruno quer dizer.
    """
    with con:
        n = con.execute("DELETE FROM profile WHERE key=?",
                        (chave.strip(),)).rowcount
    return n > 0


# Não há `ler()` aqui, e a ausência é escolha. Eu tinha escrito uma, e ela
# nasceu sem chamador: o CLI lê `v_profile` para mostrar `uso_no_prompt`, e a
# GUI lê `read.perfil()`. Um leitor a mais seria uma terceira definição de «o
# perfil» para divergir das outras duas — e `scripts/fios_soltos.py` NÃO a
# pegou, pelo motivo que está registrado no F6.12.
