"""Bloco 9 — a camada de leitura do dashboard. **Só view, nunca tabela.**

### O contrato, e por que ele é um teste e não uma convenção

C-F4-1: a UI lê view. Este módulo é o único ponto do pacote `tutor.ui` que fala
com o banco, e `tests/test_ui_read.py` **varre o código-fonte** de `tutor/ui/`
atrás de `FROM <nome>` e `JOIN <nome>`, exigindo que cada nome seja uma view
existente. Não é estilo: view é onde o denominador, a monotonicidade e a legenda
estão presos ao dado. Uma tela que lê `latency_marks` direto pode plotar uma
mediana bonita sem a linha que diz que há uma parcela não medida.

O alcance do teste é `tutor/ui/` — a camada nova. Os CLIs das fases 0 a 3 leem
tabela e continuam lendo: reescrevê-los seria quebrar código entregue em fase
anterior, o que o §7 do enunciado manda perguntar antes de fazer. O que **não**
acontece é a camada nova herdar o hábito.

### Cego por default (C-F4-4)

`lemma_de` e `fact_de` são alemão. Toda função que os toca recebe
`reveal: bool = False` e devolve `OCULTO` quando ele é falso. O default é o caso
seguro porque a agenda é um par pergunta/resposta: ver o lema antes da sessão
contamina a métrica-mestre, e a coorte é congelada — um item queimado não volta.

### O que este módulo NÃO faz

Não decide pedagogia, não escreve, e não agrega o que a §2 proibiu agregar:
`rede_e_modelo` sai ciclo a ciclo e não há função aqui que devolva a mediana
dele. Há teste para isso.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

#: O que aparece no lugar do alemão quando `reveal` é falso. Três pontos, não
#: string vazia: campo vazio parece dado faltando; isto parece dado escondido.
OCULTO = "•••"


# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Medida:
    """Um número com o que impede de lê-lo errado grudado nele.

    `n` mora aqui e não é opcional. O enunciado do bloco 10 pede que "n=1
    apareça na tela"; a maneira de garantir isso é não existir caminho que
    devolva o número sem ele.
    """

    nome: str
    valor: float | None
    n: int
    denominador: str = ""
    legenda: str | None = None
    monotonico: bool = False
    unidade: str = ""

    @property
    def n_pequeno(self) -> bool:
        """Abaixo disto o número não descreve, ilustra. O corte é 5 porque é
        onde o `controle()` da quota já cortou, pelo mesmo motivo."""
        return self.n < 5


@dataclass(frozen=True)
class Distribuicao:
    """Valores crus mais os quantis. Existe para os eixos em que a mediana
    sozinha mentiria — `rede_e_modelo` é o caso nomeado na §2."""

    nome: str
    valores: list[int] = field(default_factory=list)
    legenda: str | None = None
    medido: bool = True

    @property
    def n(self) -> int:
        return len(self.valores)

    @property
    def mediana(self) -> float | None:
        return _quantil(self.valores, 0.5)

    @property
    def p90(self) -> float | None:
        return _quantil(self.valores, 0.9)

    @property
    def minimo(self) -> int | None:
        return min(self.valores) if self.valores else None

    @property
    def maximo(self) -> int | None:
        return max(self.valores) if self.valores else None

    @property
    def espalhamento(self) -> float | None:
        """máximo / mínimo. É o número que mostra que a mediana não basta:
        3,7× dentro da run 2 é o que proíbe `rede_e_modelo` de virar linha."""
        if not self.valores or self.minimo in (None, 0):
            return None
        return self.maximo / self.minimo


def _quantil(vals: list[int], q: float) -> float | None:
    """Interpolação linear, a mesma de `tutor/session/latency.py`. Há teste
    comparando os dois — duas definições de mediana seria uma a mais."""
    if not vals:
        return None
    s = sorted(vals)
    if len(s) == 1:
        return float(s[0])
    pos = q * (len(s) - 1)
    baixo = int(pos)
    alto = min(baixo + 1, len(s) - 1)
    return s[baixo] + (s[alto] - s[baixo]) * (pos - baixo)


def _dicts(con: sqlite3.Connection, sql: str, *args) -> list[dict]:
    return [dict(r) for r in con.execute(sql, args)]


# ------------------------------------------------------------------ registro
def eixos(con: sqlite3.Connection) -> list[dict]:
    """O registro do bloco 8. É por aqui que a UI descobre o que precisa de
    legenda — em vez de a lista dos seis estar escrita dentro da tela."""
    return _dicts(con, "SELECT * FROM v_eixos ORDER BY legenda_obrigatoria DESC, axis")


def exigem_legenda(con: sqlite3.Connection) -> set[str]:
    return {r["axis"] for r in eixos(con) if r["legenda_obrigatoria"]}


def _legenda(con: sqlite3.Connection, axis: str) -> str | None:
    r = con.execute(
        "SELECT legenda FROM v_eixos WHERE axis = ?", (axis,)).fetchone()
    return r["legenda"] if r else None


# -------------------------------------------------------------------- perfil
def perfil(con: sqlite3.Connection, reveal: bool = False) -> list[dict]:
    """O perfil, com `uso_no_prompt` grudado em cada linha. Bloco 8.

    Cego por default como tudo o mais: o perfil é prosa ALEMÃ
    («Bewerbungsgespräch für Praktikum bzw. Werkstudentenstelle») e C-F4-4 não
    faz exceção para alemão que não seja alvo de elicitação — o mesmo texto
    aparece na boca da tutora.

    A ordem põe primeiro o que o prompt **não** lê. O campo morto é o que se
    esquece de olhar, e ele é a coisa nova que este bloco descobriu: duas das
    nove chaves gravadas hoje não chegam ao tutor.
    """
    linhas = _dicts(
        con,
        "SELECT * FROM v_profile "
        "ORDER BY CASE uso_no_prompt WHEN 'desconhecida' THEN 0 "
        "WHEN 'ignorada' THEN 1 ELSE 2 END, key")
    if not reveal:
        for l in linhas:
            l["value"] = OCULTO
    return linhas


# ------------------------------------------------------------------- latência
def runs_de_latencia(con: sqlite3.Connection) -> list[int]:
    return [r["run_id"] for r in con.execute(
        "SELECT DISTINCT run_id FROM v_eixo_latencia ORDER BY run_id")]


def latencia(con: sqlite3.Connection, run_id: int) -> list[Distribuicao]:
    """Uma `Distribuicao` por etapa, **na ordem do caminho**, incluindo a
    parcela não medida — que vem da view com `medido = 0` e `t_ms` nulo.

    A não medida sai desta função como sai da view: como uma etapa de verdade,
    com `n = 0`. Quem renderizar em laço a mostra sem precisar lembrar dela.
    """
    por_etapa: dict[str, Distribuicao] = {}
    for r in con.execute(
        "SELECT etapa, t_ms, medido, legenda FROM v_eixo_latencia "
        "WHERE run_id = ? ORDER BY ordem, cycle_idx", (run_id,)
    ):
        d = por_etapa.get(r["etapa"])
        if d is None:
            d = Distribuicao(nome=r["etapa"], valores=[], legenda=r["legenda"],
                             medido=bool(r["medido"]))
            por_etapa[r["etapa"]] = d
        if r["t_ms"] is not None:
            d.valores.append(r["t_ms"])
    return list(por_etapa.values())


def rede_e_modelo(con: sqlite3.Connection, run_id: int) -> Distribuicao:
    """Ciclo a ciclo. Não existe função aqui que devolva a série temporal disto
    entre rodadas, e a ausência é o ponto: a §2 do enunciado proíbe tendência
    porque a variância não foi caracterizada (as N rodadas na mesma
    configuração não foram autorizadas). Distribuição ou nada."""
    linhas = _dicts(
        con, "SELECT t_ms, legenda FROM v_eixo_rede_modelo WHERE run_id = ? "
             "ORDER BY cycle_idx", run_id)
    return Distribuicao(
        nome="rede_e_modelo", valores=[l["t_ms"] for l in linhas],
        legenda=linhas[0]["legenda"] if linhas else _legenda(con, "rede_e_modelo"))


# -------------------------------------------------------------------- fluência
def fluencia(con: sqlite3.Connection) -> list[dict]:
    return _dicts(con, "SELECT * FROM v_eixo_fluencia ORDER BY session_id")


def hesitacao(con: sqlite3.Connection) -> list[dict]:
    """A sessão inteira, uma linha por sessão — o que a tela sempre mostrou.

    Fase 7, bloco 2.3: `v_eixo_hesitacao` ganhou `kind` e passou a ter uma
    linha por bloco também. Sem o filtro aqui, a tabela existente misturaria
    linhas de bloco com a de sessão sob o mesmo `session_id`, sem como
    distinguir uma agregação da outra — é a leitura que `hesitacao_por_bloco`
    existe para separar.
    """
    return _dicts(con, "SELECT * FROM v_eixo_hesitacao WHERE kind = 'sessao' "
                       "ORDER BY session_id")


def hesitacao_por_bloco(con: sqlite3.Connection) -> list[dict]:
    """Fase 7, bloco 2.4. As linhas de `session_blocks` — NÃO CALIBRADO, sem
    piso, sem veredito: só o número, por sessão e por `kind` de bloco."""
    return _dicts(con, "SELECT * FROM v_eixo_hesitacao WHERE kind != 'sessao' "
                       "ORDER BY session_id, kind")


# ----------------------------------------------------------------- mapa de erro
def erros(con: sqlite3.Connection, so_julgadas: bool = True) -> list[dict]:
    """O mapa de calor: 17 categorias × sessões, com zeros explícitos.

    `so_julgadas` é o default porque uma sessão sem `status = 'evaluated'` tem
    zero erros por não ter sido julgada, e um mapa que pintasse essa coluna de
    verde estaria afirmando o contrário do que o dado diz. Com `False` a coluna
    volta, e `julgada = 0` vai junto para a tela poder dizê-lo.
    """
    sql = "SELECT * FROM v_eixo_erros"
    if so_julgadas:
        sql += " WHERE julgada = 1"
    return _dicts(con, sql + " ORDER BY session_id, category")


# --------------------------------------------------------------------- quota
def quota(con: sqlite3.Connection, session_id: int | None = None) -> list[dict]:
    sql = "SELECT * FROM v_quota_fala"
    args: tuple = ()
    if session_id is not None:
        sql += " WHERE session_id = ?"
        args = (session_id,)
    return _dicts(con, sql + " ORDER BY session_id, t_start_ms", *args)


# `piso_da_quota()` foi REMOVIDA na Fase 6 (decisão 2), e a remoção é o ponto.
# Ela devolvia «o piso da quota» com um `LIMIT 1` — e desde que o drill tem piso
# próprio não existe «o piso»: existe o piso de cada bloco, e ele vem em
# `piso_pct` na própria linha, ao lado do número que ele julga. Uma função que
# devolvesse um piso solto convidaria a comparar a quota de um bloco com o piso
# de outro, em silêncio.


# ------------------------------------------------------------- fim de sessão
def transcript(con: sqlite3.Connection, session_id: int,
               reveal: bool = False) -> list[dict]:
    """O transcript de uma sessão, turno a turno (F5.7).

    Cego por default como todo o resto (C-F4-4): sem `--reveal` sai a contagem
    de palavras, não o alemão. `n_palavras` vem da view e é a MESMA definição
    de palavra que a quota usa — registrada em runtime, uma definição só.
    """
    linhas = _dicts(con, "SELECT * FROM v_transcript WHERE session_id=? "
                         "ORDER BY idx", session_id)
    if not reveal:
        for l in linhas:
            l["text_live"] = OCULTO
            l["texto_nao_falado"] = OCULTO if l["texto_nao_falado"] else None
    return linhas


def orcamento_de_tarefas(con: sqlite3.Connection) -> list[dict]:
    """Tarefas emitidas contra o orçamento do bloco, uma linha por bloco.

    `pct_do_orcamento` é NULL nos blocos anteriores à 0031, que não tinham
    orçamento — inclusive o da sessão 9, o único que existe. Bloco sem tarefa
    nenhuma continua tendo linha, com `n_emitidas = 0`.
    """
    return _dicts(con, "SELECT * FROM v_orcamento_de_tarefas "
                       "ORDER BY session_id, block_id")


def tarefas(con: sqlite3.Connection, reveal: bool = False) -> list[dict]:
    linhas = _dicts(con, "SELECT * FROM v_tarefas ORDER BY session_id, idx")
    if not reveal:
        for l in linhas:
            l["prompt_de"] = OCULTO
            l["resposta_de"] = OCULTO if l["resposta_de"] else None
            l["forma_certa_de"] = OCULTO if l["forma_certa_de"] else None
    return linhas


# ------------------------------------------------------------- ancoragem (F6.1)
def erros_ancorados(con: sqlite3.Connection) -> list[dict]:
    """O paralelo do mapa de erros, por sessão e categoria.

    As três procedências saem juntas e nenhuma função aqui devolve só a limpa —
    `n_desconhecida` não é somável a `n_ancorado` nem a `n_acima`, e a maneira
    de garantir isso é não existir caminho que devolva uma sem as outras.
    """
    return _dicts(con, "SELECT * FROM v_eixo_erros_ancorado "
                       "ORDER BY session_id, category")


# ------------------------------------------------------------------ gramática
def gramatica_cobertura(con: sqlite3.Connection) -> Medida | None:
    r = con.execute("SELECT * FROM v_gramatica_cobertura").fetchone()
    if r is None:
        return None
    return Medida(
        nome="gramatica_cobertura", valor=r["numerador"], n=r["denominador"],
        denominador=f"{r['denominador']} categorias da taxonomia do §7",
        legenda=r["legenda"], monotonico=bool(r["monotonico"]),
        unidade="tópicos")


def gramatica_calibracao(con: sqlite3.Connection) -> dict | None:
    r = con.execute("SELECT * FROM v_gramatica_calibracao").fetchone()
    return dict(r) if r else None


def gramatica_topicos(con: sqlite3.Connection) -> list[dict]:
    return _dicts(con, "SELECT * FROM v_gramatica_topicos ORDER BY category")


# -------------------------------------------------------------------- memória
def memoria(con: sqlite3.Connection, reveal: bool = False) -> dict:
    """Dossiê + as 3 últimas sessões resumidas (`memory/resumo.py`, 0069).

    Cego por default: o texto é alemão sobre a vida do Bruno.
    """
    from tutor.memory import resumo
    ctx = resumo.contexto(con)
    if not reveal:
        ctx = {"dossie": OCULTO if ctx["dossie"] else "",
               "sessoes": [{**x, "texto": OCULTO} for x in ctx["sessoes"]]}
    return ctx


# -------------------------------------------------------------------- sessões
def sessoes(con: sqlite3.Connection) -> list[dict]:
    return _dicts(con, "SELECT * FROM v_sessoes ORDER BY id")


# ------------------------------------------------------ redesign 2026-10-25
def erros_da_sessao(con: sqlite3.Connection, session_id: int,
                    reveal: bool = False) -> list[dict]:
    """Os `error_events` de uma sessão, para ficarem ao lado da transcrição.

    O trecho e a correção são alemão; cegos sem `reveal`, como o resto.
    """
    linhas = _dicts(con, "SELECT * FROM v_erros_da_sessao WHERE session_id=? "
                         "ORDER BY category, id", session_id)
    if not reveal:
        for l in linhas:
            l["evidence_de"] = OCULTO
            l["correction_de"] = OCULTO if l["correction_de"] else None
    return linhas


def dossie_versoes(con: sqlite3.Connection, reveal: bool = False) -> list[dict]:
    """Uma versão do dossiê por sessão resumida, da mais nova à mais velha."""
    linhas = _dicts(con, "SELECT * FROM v_dossie_versoes "
                         "ORDER BY session_id DESC")
    if not reveal:
        for l in linhas:
            l["texto_de"] = OCULTO
    return linhas




def resumo_da_sessao(con: sqlite3.Connection, session_id: int,
                     reveal: bool = False) -> dict | None:
    """A linha do resumo da sessão, ou None se a memória dela não foi gravada."""
    linhas = _dicts(con, "SELECT * FROM v_resumo_da_sessao WHERE session_id=?",
                    session_id)
    if not linhas:
        return None
    r = linhas[0]
    if not reveal:
        r["linha_de"] = OCULTO
    return r
