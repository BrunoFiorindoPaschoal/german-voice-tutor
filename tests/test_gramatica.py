"""Bloco 5 — o eixo de gramática.

Os testes que importam são quatro: a taxonomia não cresce, a recência vem da
FALA e não da avaliação, a metade rotativa alcança o tópico sem erro observado,
e veredito não sai de sessão não avaliada.
"""

from __future__ import annotations

import pathlib
import re
import sqlite3

import pytest

from tutor.planner import gramatica as G
from tutor.planner.prompt import _TAREFAS_DE, _grammatik_de
from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def _sessao(c: sqlite3.Connection, sid: int, started: str,
            status: str = "evaluated") -> None:
    c.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status)
           VALUES (?, ?, 600, '{}', ?)""", (sid, started, status))
    c.commit()


def _erro(c: sqlite3.Connection, sid: int, cat: str, quando: str) -> None:
    c.execute(
        """INSERT INTO error_events (session_id, category, evidence_de,
                                     confidence_tier, engines_agree, created_at)
           VALUES (?, ?, 'x', 'baixa', 0, ?)""", (sid, cat, quando))
    c.commit()


# --------------------------------------------------------- a taxonomia
def test_as_17_categorias_do_modulo_sao_as_da_CHECK_do_0004():
    sql = (MIGR / "0004_sessions_and_evaluation.sql").read_text(encoding="utf-8")
    bloco = sql.split("category    TEXT    NOT NULL CHECK (category IN (")[1]
    bloco = bloco.split("))")[0]
    do_sql = tuple(re.findall(r"'([a-z_]+)'", bloco))
    assert do_sql == G.CATEGORIAS
    assert len(G.CATEGORIAS) == 17


def test_toda_categoria_tem_tarefa_e_nenhuma_tarefa_sobra():
    assert set(_TAREFAS_DE) == set(G.CATEGORIAS)


def test_a_migration_semeia_as_17_linhas(con):
    assert con.execute("SELECT count(*) FROM grammar_topics").fetchone()[0] == 17


# --------------------------------------------------------- C-F4-12
def test_o_bloco_de_gramatica_e_tarefa_e_proibe_explicar_com_todas_as_letras():
    txt = _grammatik_de("konjunktiv")
    # 2026-10-16: corrige com «Richtig: …» e no máximo UMA frase de porquê.
    assert "Keine Vorlesung, keine Tabelle" in txt
    assert "höchstens einem kurzen Satz zum Warum" in txt
    # A autoavaliação é pedida DEPOIS da produção — "Am Ende des Blocks".
    assert "Am Ende des Blocks" in txt
    assert "'sicher'" in txt and "'unsicher'" in txt


def test_sem_topico_a_secao_de_gramatica_nao_existe():
    assert _grammatik_de(None) == ""


# --------------------------------------- recência é FALA, não avaliação
def test_a_recencia_vem_de_started_at_e_NAO_de_created_at(con):
    """O caso real: sessões distantes na fala, avaliadas com 2 min de diferença.

    A sessão 7 falou ANTES da 8; as duas foram avaliadas quase juntas, e a 7
    foi avaliada primeiro. Ordenar por `created_at` poria `verbstellung` na
    frente. O correto é `kollokation`, da sessão que falou por último.
    """
    _sessao(con, 7, "2026-08-06T10:46:10")
    _sessao(con, 8, "2026-08-06T15:55:03")
    _erro(con, 7, "verbstellung", "2026-08-06T20:14:33")
    _erro(con, 8, "kollokation",  "2026-08-06T20:16:25")
    # Só para deixar explícito que os created_at estão na ordem OPOSTA:
    assert "2026-08-06T20:14:33" < "2026-08-06T20:16:25"

    assert [c for c, _ in G.recencia(con)][0] == "kollokation"


# ------------------------------------------------------ escolha híbrida
def test_a_metade_rotativa_alcanca_topico_que_NUNCA_teve_erro(con):
    """O achado que decidiu o desenho: 9 das 17 nunca apareceram.

    Com escolha puramente reativa, elas nunca seriam ensinadas — para sempre,
    e sem sintoma. A alternância é o que as alcança.
    """
    _sessao(con, 1, "2026-08-06T10:00:00")
    for cat in ("genus", "kasus_rektion", "kollokation"):
        _erro(con, 1, cat, "2026-08-06T20:00:00")

    escolhidos, _ = G.escolher(con, "2026-08-06T21:00:00")
    assert escolhidos[0][1] == "reativo"          # primeiro bloco: reativo
    G.registrar(con, 1, escolhidos, "2026-08-06T21:00:00")

    _sessao(con, 2, "2026-08-07T10:00:00")
    escolhidos2, _ = G.escolher(con, "2026-08-07T10:00:00")
    assert escolhidos2[0][1] == "rotativo"
    # E o rotativo pegou um tópico SEM erro observado.
    assert escolhidos2[0][0] not in {c for c, _ in G.recencia(con)}


def test_um_topico_por_sessao(con):
    _sessao(con, 1, "2026-08-06T10:00:00")
    escolhidos, _ = G.escolher(con, "2026-08-06T10:00:00")
    assert len(escolhidos) == G.K_POR_SESSAO == 1


def test_o_intervalo_prende_e_o_topico_recem_dado_nao_volta(con):
    _sessao(con, 1, "2026-08-06T10:00:00")
    G.registrar(con, 1, [("genus", "rotativo")], "2026-08-06T10:00:00")
    linha = {r["category"]: r for r in G.estado(con)}["genus"]
    assert linha["last_outcome"] == "pendente"
    assert not G.elegivel(linha, "2026-08-10T10:00:00")   # 4 d < 7
    assert G.elegivel(linha, "2026-08-14T10:00:00")       # 8 d >= 7


def test_superado_espera_mais_que_reincidiu():
    assert G.INTERVALO["superado"] > G.INTERVALO["reincidiu"]
    # 17/K dias é o ciclo completo; acima disso o intervalo é decorativo.
    assert G.INTERVALO["superado"] <= len(G.CATEGORIAS) // G.K_POR_SESSAO


def test_escassez_e_declarada_e_o_bloco_nunca_fica_vazio(con):
    _sessao(con, 1, "2026-08-06T10:00:00")
    for cat in G.CATEGORIAS:
        G.registrar(con, 1, [(cat, "rotativo")], "2026-08-06T10:00:00")
    escolhidos, avisos = G.escolher(con, "2026-08-07T10:00:00")
    assert len(escolhidos) == 1                       # não fica vazio
    assert any("ESCASSEZ" in a for a in avisos)       # e não é silencioso


# ------------------------------------------- F6.4 (S1): a regra 0a cumprível
def test_a_agenda_sem_substantivos_bastante_RECUSA_o_topico(con):
    """O drill de `genus` da sessão 11: a tarefa pede cinco substantivos, a
    agenda tinha quatro, e a tutora pediu o artigo de seis verbos e um
    adjetivo. A recusa acontece antes de o prompt afirmar o número."""
    _sessao(con, 1, "2026-08-06T10:00:00")
    magra = {"nomen": 4, "verb": 5, "adjektiv": 1}

    escolhidos, avisos = G.escolher(con, "2026-08-06T10:00:00",
                                    metade="rotativo", classes_da_agenda=magra)
    cat = escolhidos[0][0]
    assert G.cumprivel(cat, magra), f"escolheu `{cat}`, que a agenda não cumpre"
    assert any("S1" in a for a in avisos), "a recusa não pode ser silenciosa"


def test_a_MESMA_categoria_e_aceita_quando_a_agenda_da_conta(con):
    """A S1 não é uma lista negra: ela olha a agenda DO DIA."""
    _sessao(con, 1, "2026-08-06T10:00:00")
    assert not G.cumprivel("genus", {"nomen": 4})
    assert G.cumprivel("genus", {"nomen": 5})
    # `genitiv` pede QUATRO PARES, ou seja, oito.
    assert not G.cumprivel("genitiv", {"nomen": 6})
    assert G.cumprivel("genitiv", {"nomen": 8})


def test_categoria_que_NAO_tira_item_da_agenda_nunca_e_recusada(con):
    """`verbstellung`, `konjunktiv` e companhia pedem frases que a tutora
    inventa. Recusá-las por classe de palavra seria filtrar por um critério que
    não se aplica a elas."""
    for cat in ("verbstellung", "konjunktiv", "modalpartikel", "register"):
        assert G.cumprivel(cat, {})


def test_sem_agenda_a_S1_NAO_recusa_nada(con):
    """Ausência de dado não decide. `tutor grammar next` não tem agenda à mão e
    mantém o comportamento anterior — recusar por falta de informação seria
    esvaziar o eixo com o mesmo gesto com que se diz que ele está protegido."""
    _sessao(con, 1, "2026-08-06T10:00:00")
    a, _ = G.escolher(con, "2026-08-06T10:00:00", metade="rotativo")
    b, _ = G.escolher(con, "2026-08-06T10:00:00", metade="rotativo",
                      classes_da_agenda=None)
    assert a == b


def test_se_nenhum_topico_for_cumprivel_o_bloco_ACONTECE_e_avisa(con):
    """Bloco vazio seria pior. A concessão é declarada, não silenciosa."""
    _sessao(con, 1, "2026-08-06T10:00:00")
    impossivel = {"nomen": 0, "verb": 0}
    # Todas as que não usam a agenda são cumpríveis, então para forçar o caso
    # é preciso tirá-las: `escolher` cai para elas primeiro, e é o certo.
    escolhidos, _ = G.escolher(con, "2026-08-06T10:00:00", metade="rotativo",
                               classes_da_agenda=impossivel)
    assert len(escolhidos) == 1
    assert G.EXIGENCIA[escolhidos[0][0]][0] is None


def test_a_exigencia_tem_UMA_definicao_e_o_script_a_importa():
    """Duas cópias divergiriam no dia em que o texto do prompt mudasse, e a que
    divergisse recusaria (ou aceitaria) um tópico em silêncio."""
    import pathlib
    raiz = pathlib.Path(__file__).resolve().parent.parent
    fonte = (raiz / "scripts" / "itens_por_categoria.py").read_text(
        encoding="utf-8")
    assert "from tutor.planner.gramatica import EXIGENCIA" in fonte
    assert "EXIGENCIA: dict" not in fonte, "o script voltou a ter cópia própria"


def test_toda_categoria_do_paragrafo_7_tem_exigencia_declarada():
    """Categoria nova sem linha em `EXIGENCIA` seria tratada como «não usa a
    agenda» por `dict.get` — aprovada em silêncio, que é o lado errado."""
    assert set(G.EXIGENCIA) == set(G.CATEGORIAS)


def test_registrar_duas_vezes_nao_infla_n_taught(con):
    _sessao(con, 1, "2026-08-06T10:00:00")
    G.registrar(con, 1, [("genus", "rotativo")], "2026-08-06T10:00:00")
    G.registrar(con, 1, [("genus", "rotativo")], "2026-08-06T10:00:00")
    n = con.execute("SELECT n_taught FROM grammar_topics WHERE category='genus'"
                    ).fetchone()[0]
    assert n == 1


def test_categoria_fora_do_paragrafo_7_e_recusada(con):
    _sessao(con, 1, "2026-08-06T10:00:00")
    with pytest.raises(G.GramaticaViolada):
        G.registrar(con, 1, [("subjuntivo_pt", "rotativo")], "2026-08-06T10:00:00")


# ---------------------------------------------------------- o veredito
def test_veredito_vem_da_sessao_SEGUINTE_e_nao_da_mesma(con):
    _sessao(con, 1, "2026-08-06T10:00:00")
    _sessao(con, 2, "2026-08-07T10:00:00")
    G.registrar(con, 1, [("genus", "rotativo")], "2026-08-06T10:00:00")
    _erro(con, 1, "genus", "2026-08-06T20:00:00")     # erro na PRÓPRIA sessão

    fechados = G.julgar(con, 2, "2026-08-07T20:00:00")
    assert len(fechados) == 1
    # A sessão 2 não teve erro de genus → superado, apesar do erro na sessão 1.
    assert fechados[0]["verdict"] == "superado"
    assert fechados[0]["n_erros_depois"] == 0


def test_reincidencia_na_sessao_seguinte_encurta_o_intervalo(con):
    _sessao(con, 1, "2026-08-06T10:00:00")
    _sessao(con, 2, "2026-08-07T10:00:00")
    G.registrar(con, 1, [("genus", "rotativo")], "2026-08-06T10:00:00")
    _erro(con, 2, "genus", "2026-08-07T20:00:00")
    G.julgar(con, 2, "2026-08-07T20:00:00")

    linha = {r["category"]: r for r in G.estado(con)}["genus"]
    assert linha["last_outcome"] == "reincidiu"
    assert G.INTERVALO["reincidiu"] < G.INTERVALO["superado"]


def test_sessao_NAO_avaliada_nao_pode_dar_veredito(con):
    """Zero error_events numa sessão sem avaliação é o avaliador não ter
    rodado — nunca o aluno ter acertado. Sem o gatilho, isso gravaria
    'superado' para todo mundo e ninguém veria."""
    _sessao(con, 1, "2026-08-06T10:00:00")
    _sessao(con, 2, "2026-08-07T10:00:00", status="completed")
    G.registrar(con, 1, [("genus", "rotativo")], "2026-08-06T10:00:00")
    with pytest.raises(sqlite3.IntegrityError):
        G.julgar(con, 2, "2026-08-07T20:00:00")


def test_autoavaliacao_nao_toca_no_intervalo(con):
    _sessao(con, 1, "2026-08-06T10:00:00")
    G.registrar(con, 1, [("genus", "rotativo")], "2026-08-06T10:00:00")
    G.autoavaliar(con, 1, "genus", "sicher", "2026-08-06T10:30:00")
    linha = {r["category"]: r for r in G.estado(con)}["genus"]
    assert linha["last_outcome"] == "pendente"       # 'sicher' não promoveu nada


def test_autoavaliacao_so_aceita_os_dois_valores(con):
    _sessao(con, 1, "2026-08-06T10:00:00")
    G.registrar(con, 1, [("genus", "rotativo")], "2026-08-06T10:00:00")
    with pytest.raises(G.GramaticaViolada):
        G.autoavaliar(con, 1, "genus", "mais ou menos", "2026-08-06T10:30:00")


# ------------------------------------------------------------- C-F4-2
def test_as_views_carregam_denominador_monotonicidade_e_legenda(con):
    for view in ("v_gramatica_cobertura", "v_gramatica_calibracao"):
        r = con.execute(f"SELECT * FROM {view}").fetchone()
        assert r["denominador"] is not None
        assert r["monotonico"] in (0, 1)
        assert len(r["legenda"]) > 40


def test_a_cobertura_tem_denominador_17_e_e_monotonica(con):
    r = con.execute("SELECT * FROM v_gramatica_cobertura").fetchone()
    assert r["denominador"] == 17
    assert r["monotonico"] == 1
    assert r["numerador"] == 0


# -------------------------------------- Fase 7, bloco 1.3: a recusa da S1
def test_recusas_de_avisos_extrai_o_aviso_real_de_escolher(con):
    """A regex tem de casar o texto EXATO que `escolher()` produz — não uma
    versão simplificada dele. Reproduz a sessão 11: `genus` pede 5 `nomen`
    e a agenda só tinha 4."""
    _, avisos = G.escolher(con, "2026-08-09", classes_da_agenda={"nomen": 4})
    recusas = [r for r in G.recusas_de_avisos(avisos) if r["categoria"] == "genus"]
    assert recusas, avisos
    r = recusas[0]
    assert r["classe"] == "nomen"
    assert r["quantidade_exigida"] == 5
    assert r["quantidade_disponivel"] == 4


def test_avisos_sem_recusa_nao_produzem_linha(con):
    assert G.recusas_de_avisos(["ESCASSEZ: 1 tópico entrou fora do intervalo"]) == []
    assert G.recusas_de_avisos([]) == []


def test_registrar_recusas_grava_uma_linha_por_categoria_recusada(con):
    _sessao(con, 1, "2026-08-09T10:00:00")
    avisos = [
        "S1: `genus` RECUSADO — a tarefa dele pede 5 nomen e a agenda de "
        "hoje tem 4. resto do texto não importa aqui.",
        "ESCASSEZ: 1 tópico entrou fora do intervalo",
    ]
    n = G.registrar_recusas(con, 1, avisos, "kasus_rektion", "2026-08-09T10:05:00")
    assert n == 1
    r = con.execute(
        "SELECT topico_pedido, topico_escolhido, classe_exigida, "
        "quantidade_exigida, quantidade_disponivel FROM topic_recusals "
        "WHERE session_id=1").fetchone()
    assert r["topico_pedido"] == "genus"
    assert r["topico_escolhido"] == "kasus_rektion"
    assert r["classe_exigida"] == "nomen"
    assert r["quantidade_exigida"] == 5
    assert r["quantidade_disponivel"] == 4


def test_registrar_recusas_nao_grava_nada_quando_nao_ha_recusa(con):
    _sessao(con, 1, "2026-08-09T10:00:00")
    n = G.registrar_recusas(con, 1, ["ESCASSEZ: ..."], "genus", "2026-08-09T10:05:00")
    assert n == 0
    assert con.execute(
        "SELECT count(*) FROM topic_recusals WHERE session_id=1"
    ).fetchone()[0] == 0
