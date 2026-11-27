"""Bloco 6 — quota de fala por bloco, e o formato de duas partes.

O que precisa ter teste: o piso está no lugar certo, a leitura abaixo do piso é
LITERAL, a instrumentação roda igual nos dois formatos, e o controle não pode
virar tratamento por descuido.
"""

from __future__ import annotations

import pathlib
import sqlite3

import pytest

from tutor.session import quota as Q
from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def _sessao(c, sid, formato="livre"):
    c.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status, formato)
           VALUES (?, '2026-08-07T10:00:00', 600, '{}', 'completed', ?)""",
        (sid, formato))
    c.commit()


def _turno(c, sid, idx, speaker, texto, ms=None):
    c.execute(
        """INSERT INTO session_turns (session_id, idx, speaker, text_live,
                                      started_ms, created_at)
           VALUES (?, ?, ?, ?, ?, '2026-08-07T10:00:00')""",
        (sid, idx, speaker, texto, ms))
    c.commit()


# ------------------------------------------------------------- o piso
def test_o_piso_do_modulo_e_o_da_view():
    # A UI lê a view; o código lê a constante. Divergir é o jeito silencioso de
    # a tela dizer 60 e o veredito usar outro número.
    sql = (MIGR / "0022_blocos_e_quota.sql").read_text(encoding="utf-8")
    assert "60   AS piso_pct" in sql
    assert Q.PISO_PCT == 60.0


def test_abaixo_do_piso_a_leitura_e_literal_e_nao_parafraseada(con):
    _sessao(con, 1)
    _turno(con, 1, 0, "tutor", " ".join(["wort"] * 90))
    _turno(con, 1, 1, "user", " ".join(["wort"] * 10))
    q = Q.da_sessao(con, 1)
    assert q.pct == pytest.approx(10.0)
    assert q.aprovado is False
    assert "falha do bloco, não do aluno" in q.veredito


def test_a_view_carrega_as_palavras_exatas(con):
    """A legenda viaja AO LADO do dado, não num segundo SELECT.

    Desde o bloco 9 a view devolve uma linha por bloco em vez de uma linha
    constante, então é preciso haver uma sessão para haver linha — e é assim
    que a UI a encontra: junto do número que ela qualifica.
    """
    _sessao(con, 1)
    _turno(con, 1, 0, "tutor", "eins zwei")
    legenda = con.execute("SELECT legenda FROM v_quota_fala").fetchone()[0]
    assert "FALHA DO BLOCO, NÃO DO ALUNO" in legenda.upper()
    assert "Denominador" in legenda


def test_a_legenda_existe_mesmo_sem_sessao_nenhuma(con):
    """Banco vazio ainda tem de saber dizer o que a quota significa: a legenda
    é da métrica, não da linha. Vive em `metric_axes` e a view a copia."""
    legenda = con.execute(
        "SELECT legenda FROM v_eixos WHERE axis = 'quota_de_fala'").fetchone()[0]
    assert "FALHA DO BLOCO, NÃO DO ALUNO" in legenda.upper()


def test_acima_do_piso_aprova(con):
    _sessao(con, 1)
    _turno(con, 1, 0, "tutor", "eins zwei drei")
    _turno(con, 1, 1, "user", " ".join(["wort"] * 7))
    assert Q.da_sessao(con, 1).aprovado is True


def test_bloco_sem_fala_nao_e_zero_por_cento(con):
    """Zero palavras é ausência de denominador. A distinção é a mesma que
    separa a taxa de promoção de fato (0/0) de um fracasso medido."""
    _sessao(con, 1)
    q = Q.da_sessao(con, 1)
    assert q.pct is None and q.aprovado is None
    assert "sem denominador" in q.veredito


# ------------------------------------ a mesma instrumentação nos dois formatos
def test_sessao_sem_blocos_e_um_bloco_livre(con):
    _sessao(con, 1)
    _turno(con, 1, 0, "user", "a b c")
    partes = Q.por_bloco(con, 1)
    assert len(partes) == 1 and partes[0].kind == "livre"


def test_o_formato_de_dois_blocos_separa_a_quota(con):
    # Fase 5, bloco 1.2: a quota de bloco só é apresentada quando a fronteira é
    # MARCA. Com `alvo` ela sai `None` com motivo — e o caso está coberto em
    # `tests/test_fronteira.py`. Aqui o que se testa é a SEPARAÇÃO por bloco,
    # então os blocos entram já com a fronteira medida.
    _sessao(con, 1, formato="dois_blocos")
    con.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       category, fronteira, created_at)
           VALUES (1, 'grammatik', 0, 600000, 'genus', 'marca', '2026-08-07T10:00:00'),
                  (1, 'gespraech', 600001, NULL, NULL, 'marca', '2026-08-07T10:00:00')""")
    con.commit()
    _turno(con, 1, 0, "tutor", "eins", ms=1000)
    _turno(con, 1, 1, "user", "a b c d e f g h i", ms=2000)     # gramática
    _turno(con, 1, 2, "tutor", " ".join(["w"] * 90), ms=700000)  # conversa
    _turno(con, 1, 3, "user", "a b", ms=800000)

    g, c = Q.por_bloco(con, 1)
    assert g.kind == "grammatik" and g.category == "genus"
    # Fase 6, decisão 2: o bloco de drill tem piso PRÓPRIO e ele nasce sem
    # número. O que sai é a quota; o veredito, não. `aprovado is None` aqui não
    # é ausência de dado — o dado está em `pct` — é ausência de critério, e
    # `motivo_sem_veredito` separa os dois casos.
    assert g.pct == pytest.approx(90.0)
    assert g.aprovado is None and g.piso is None
    assert g.motivo_sem_veredito == "piso_nao_calibrado"
    assert "SEM VEREDITO" in g.veredito
    assert Q.VEREDITO_ABAIXO not in g.veredito
    assert c.kind == "gespraech" and c.aprovado is False
    # E a sessão inteira esconderia isso: 11 de 103 palavras.
    assert Q.da_sessao(con, 1).aprovado is False


# ------------------------------------------- Fase 6, decisão 2: o piso do drill
def test_o_piso_de_60_continua_valendo_para_tudo_que_nao_e_drill(con):
    """A decisão 2 separou o drill; ela NÃO afrouxou o piso da sessão."""
    assert Q.PISO_PCT == 60.0
    for kind in ("livre", "gespraech", "aquecimento", "sessão"):
        assert Q.PISO_POR_KIND.get(kind, Q.PISO_PCT) == 60.0
    assert Q.PISO_POR_KIND["grammatik"] is None


def test_o_piso_do_drill_e_o_MESMO_no_python_e_na_view(con):
    """Duas definições do mesmo piso divergiriam em silêncio, e o lado que
    divergisse reprovaria um bloco em vez de sumir com ele."""
    _sessao(con, 1, formato="dois_blocos")
    con.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       category, fronteira, created_at)
           VALUES (1, 'grammatik', 0, 600000, 'genus', 'marca', 'x'),
                  (1, 'gespraech', 600001, NULL, NULL, 'marca', 'x')""")
    con.commit()
    _turno(con, 1, 0, "user", "a b c", ms=1000)
    _turno(con, 1, 1, "user", "a b c", ms=700000)

    for r in con.execute("SELECT kind, piso_pct FROM v_quota_fala"):
        esperado = Q.PISO_POR_KIND.get(r["kind"], Q.PISO_PCT)
        assert (r["piso_pct"] is None) == (esperado is None), r["kind"]
        if esperado is not None:
            assert float(r["piso_pct"]) == esperado, r["kind"]


def test_a_razao_do_piso_nao_calibrado_carrega_a_aritmetica(con):
    """Uma razão que não traz o número é a legenda que ninguém lê: 51,1 % é o
    teto do desenho atual, e 3,8× é o que faltaria ao Bruno."""
    assert "51,1 %" in Q.RAZAO_PISO_NAO_CALIBRADO
    assert "3,8×" in Q.RAZAO_PISO_NAO_CALIBRADO
    assert "define" not in Q.RAZAO_PISO_NAO_CALIBRADO.lower()


def test_o_melhor_bloco_medido_esta_registrado_e_NAO_esta_explicado(con):
    """O aquecimento da 11 (36,2 %) bate o drill (27,2 %), e o aquecimento não
    foi desenhado para elicitar nada. Registrar sem concluir é o pedido — n=2
    não é tendência, e a sessão 12 dá o terceiro ponto."""
    assert "36,2 %" in Q.MELHOR_BLOCO_MEDIDO
    assert "27,2 %" in Q.MELHOR_BLOCO_MEDIDO
    assert "n=2 não é tendência" in Q.MELHOR_BLOCO_MEDIDO


# --------------------------------------------- 0052: o turno-marca não conta
def test_o_turno_que_anuncia_a_fronteira_nao_conta_como_fala_do_bloco(con):
    """0052. O turno-marca cai sempre no bloco que ele fecha (por construção
    de `fronteira.aplicar`) — sem a exclusão, a frase-moldura infla
    `palavras_tutora` e deprime a quota do Bruno. Medido: delta mediano
    4,83 pp, máximo 15,22 pp (scripts/quota_por_fronteira.py)."""
    _sessao(con, 1, formato="dois_blocos")
    con.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       category, fronteira, marca_turn_idx,
                                       created_at)
           VALUES (1, 'grammatik', 0, 5000, 'genus', 'marca', 1, '2026-08-07T10:00:00'),
                  (1, 'gespraech', 5001, NULL, NULL, 'marca', 1, '2026-08-07T10:00:00')""")
    con.commit()
    _turno(con, 1, 0, "user", "a b c d e f g h i j", ms=1000)         # 10 palavras
    _turno(con, 1, 1, "tutor", " ".join(["wort"] * 20), ms=4000)      # a marca
    _turno(con, 1, 2, "user", "x y", ms=6000)                         # gespraech

    g, c = Q.por_bloco(con, 1)
    assert g.kind == "grammatik"
    # sem a marca (20 palavras) o denominador é só o turno do Bruno: 100 %
    assert g.pct == pytest.approx(100.0)
    assert g.palavras_tutora == 0


def test_bloco_sem_marca_nao_e_afetado_pela_exclusao(con):
    """`marca_turn_idx` NULL não pode virar `t.idx != NULL`, que o SQLite trata
    como falso sempre e apagaria o bloco inteiro."""
    _sessao(con, 1, formato="dois_blocos")
    con.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       category, created_at)
           VALUES (1, 'grammatik', 0, 5000, 'genus', '2026-08-07T10:00:00'),
                  (1, 'gespraech', 5001, NULL, NULL, '2026-08-07T10:00:00')""")
    con.commit()
    _turno(con, 1, 0, "user", "a b c", ms=1000)
    _turno(con, 1, 1, "tutor", "x y", ms=2000)

    g, _c = Q.por_bloco(con, 1)
    assert g.total == 5


# ----------------------------------------------- o controle é intocável
def test_sessao_livre_NAO_pode_receber_bloco(con):
    _sessao(con, 1, formato="livre")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            """INSERT INTO session_blocks (session_id, kind, t_start_ms, created_at)
               VALUES (1, 'gespraech', 0, '2026-08-07T10:00:00')""")


def test_bloco_de_gramatica_exige_topico(con):
    _sessao(con, 1, formato="dois_blocos")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            """INSERT INTO session_blocks (session_id, kind, t_start_ms, created_at)
               VALUES (1, 'grammatik', 0, '2026-08-07T10:00:00')""")


def test_o_controle_ignora_sessao_sem_turnos_de_usuario(con):
    """As sessões 1-4 têm zero turnos de usuário e a 5 tem três. Incluí-las
    mediria a instrumentação incompleta daquele dia, não o formato."""
    _sessao(con, 1)                                   # nenhum turno
    _sessao(con, 2)
    for i in range(3):
        _turno(con, 2, i, "user", "a")                # poucos demais
    _sessao(con, 3)
    for i in range(6):
        _turno(con, 3, i, "user", "a")
    assert [q.session_id for q in Q.controle(con)] == [3]


def test_o_controle_nao_inclui_sessao_de_dois_blocos(con):
    _sessao(con, 1, formato="dois_blocos")
    for i in range(6):
        _turno(con, 1, i, "user", "a")
    assert Q.controle(con) == []


def test_o_backfill_marca_as_sessoes_existentes_como_livre(con):
    _sessao(con, 1)
    assert con.execute("SELECT formato FROM sessions WHERE id=1").fetchone()[0] \
        == "livre"


def test_bloco_menor_que_um_turno_da_tutora_avisa_ANTES_do_numero(con):
    """O `gespraech` da sessão 9: 100 % de 6 palavras. O aviso vem antes do
    número porque quem lê da esquerda para a direita já formou a impressão
    quando chega ao rodapé. 40 é o turno mediano da tutora, medido nas
    sessões 6–9 (p90 61); abaixo disso uma fala dela atravessa o piso sozinha.
    """
    _sessao(con, 1)
    _turno(con, 1, 0, "user", " ".join(["wort"] * 6))
    q = Q.da_sessao(con, 1)
    assert q.n_pequeno is True
    assert q.veredito.startswith("n=6 palavras")
    assert "descreve um turno" in q.veredito
    assert "100.0 %" in q.veredito


def test_bloco_grande_nao_carrega_o_aviso(con):
    _sessao(con, 1)
    _turno(con, 1, 0, "user", " ".join(["wort"] * 60))
    q = Q.da_sessao(con, 1)
    assert q.n_pequeno is False
    assert q.veredito.startswith("100.0 %")
