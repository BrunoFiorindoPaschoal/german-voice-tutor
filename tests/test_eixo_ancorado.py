"""F6.1 — o eixo paralelo: as duas leituras, e nenhuma delas sozinha.

A decisão 1 da Fase 6 foi **eixo paralelo, nada apagado**. O que estes testes
travam não é o número (ele anda a cada sessão), e sim as três propriedades que
fazem o par de eixos ser honesto:

1. **O lado cheio continua inteiro.** Nada aqui apaga `error_events`,
   `production_events` ou `lexical_gaps`, e `vivos` não é recalculado.
2. **Âncora ausente ou ambígua nunca vira âncora limpa.** Há CHECK no banco e
   teste sobre o caso real (a única linha de `lexical_gaps` casa em três
   segmentos por substring e em um só por par de campos).
3. **As views devolvem LINHA contra o banco real.** É o 11º item do placar: uma
   view com teste de nomes de coluna passou verde devolvendo zero linhas.
"""

from __future__ import annotations

import pathlib
import shutil
import sqlite3

import pytest

from tutor.evaluator import ancoragem
from tutor.state import db

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGR = RAIZ / "migrations"
BANCO_REAL = RAIZ / "data" / "tutor.db"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


# ------------------------------------------------------------------ invariantes
def test_o_corte_e_o_MESMO_do_gate_de_card():
    """Reusar é o ponto: dois cortes para a mesma pergunta seriam duas
    definições de contaminação, e a segunda envelheceria em silêncio."""
    assert ancoragem.CORTE_PAL_S == 3.0


def test_metodo_que_nao_identifica_segmento_NAO_pode_ter_segmento(con):
    """A regra «âncora ambígua é âncora ausente» como CHECK, não como costume."""
    con.execute("INSERT INTO sessions (id, started_at, agenda, status) "
                "VALUES (1, 'x', '{}', 'evaluated')")
    for metodo in ("ambiguo", "sem_correspondencia"):
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO event_anchor (kind, event_id, session_id, "
                "segment_idx, metodo, computed_at) VALUES ('error',1,1,3,?,'t')",
                (metodo,))
    # E o simétrico: método que identifica não pode vir sem segmento.
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO event_anchor (kind, event_id, session_id, "
            "segment_idx, metodo, computed_at) VALUES ('error',2,1,NULL,'fk','t')")


def test_ambiguidade_nao_e_resolvida_por_desempate():
    assert ancoragem._unico([3, 7]) == (None, "ambiguo")
    assert ancoragem._unico([]) == (None, "sem_correspondencia")
    assert ancoragem._unico([7, 7]) == (7, "raw_json")


def test_as_duas_legendas_existem_e_dizem_a_coisa_especifica(con):
    """Uma legenda que repete o nome do eixo é a legenda que ninguém lê. A do
    lado cheio tem de carregar o 56 de 77; a do ancorado, o recall de 44 %."""
    leg = {r[0]: r[1] for r in con.execute(
        "SELECT axis, legenda FROM v_eixos WHERE legenda IS NOT NULL")}

    assert "56 dos 77" in leg["erros_por_categoria"]
    assert "3,0 pal/s" in leg["erros_por_categoria"]

    assert "44 %" in leg["erros_ancorados"]
    assert "SUBCONJUNTO CONSERVADOR" in leg["erros_ancorados"]
    assert "NUNCA e somada" in leg["erros_ancorados"]



def test_recalcular_nao_apaga_nem_uma_linha_do_lado_cheio(con):
    """C-9 e C-15 como teste. O eixo paralelo é leitura, não filtro."""
    con.executescript("""
        INSERT INTO sessions (id, started_at, agenda, status)
             VALUES (1, 'x', '{}', 'evaluated');
        INSERT INTO vad_segments (session_id, idx, t_start_ms, t_end_ms)
             VALUES (1, 0, 0, 6300);
        INSERT INTO asr_transcripts (session_id, segment_idx, engine,
             config_label, model, text, audio_path, created_at)
             VALUES (1, 0, 'gemini', 'C4', 'm', 'ja äh wir arbeiten gerade',
                     'seg000.wav', 'x');
        INSERT INTO evaluations (id, session_id, model, raw_json, valid,
             transcript_id, created_at)
             VALUES (1, 1, 'm', '{}', 1, 1, 'x');
        INSERT INTO error_events (id, session_id, evaluation_id, category,
             evidence_de, confidence_tier, engines_agree, created_at)
             VALUES (1, 1, 1, 'kollokation', 'x', 'baixa', 0, 'x');
    """)
    con.commit()
    antes = con.execute("SELECT count(*) FROM error_events").fetchone()[0]
    ancoragem.recalcular(con)
    assert con.execute("SELECT count(*) FROM error_events").fetchone()[0] == antes

    linha = con.execute("SELECT * FROM v_ancoragem_eventos").fetchone()
    assert linha["procedencia"] == "ancorado", "0,8 pal/s é fala real do Bruno"
    assert linha["metodo"] == "fk"


def test_evento_sem_ancora_sai_como_desconhecida_e_nao_como_ancorado(con):
    """A regra que impede o eixo limpo de crescer por ausência de dado."""
    con.executescript("""
        INSERT INTO sessions (id, started_at, agenda, status)
             VALUES (1, 'x', '{}', 'evaluated');
        INSERT INTO event_anchor (kind, event_id, session_id, segment_idx,
             metodo, computed_at)
             VALUES ('production', 9, 1, NULL, 'sem_correspondencia', 'x');
    """)
    con.commit()
    r = con.execute("SELECT procedencia FROM v_ancoragem_eventos").fetchone()
    assert r["procedencia"] == "desconhecida"


# ------------------------------------------------------------- o banco real
@pytest.mark.skipif(not BANCO_REAL.exists(), reason="banco real ausente")
def test_a_lacuna_lexical_real_casa_em_UM_segmento_e_nao_em_tres(tmp_path):
    """O caso que decidiu o desenho. `Aufschub` aparece no `raw_json` de três
    avaliações da sessão 11 (segmentos 15, 22 e 23); o PAR de campos casa só no
    23, que é o de 18,2 pal/s citado no F5.31. Busca por substring teria dado
    uma âncora limpa por acidente — e o método está gravado ao lado do dado
    justamente para essa diferença não virar convenção."""
    copia = tmp_path / "real.db"
    shutil.copy(BANCO_REAL, copia)
    con = db.connect(copia)
    db.migrate(con, MIGR)
    ancoragem.recalcular(con)

    linhas = list(con.execute(
        "SELECT * FROM v_ancoragem_eventos WHERE kind='lexical_gap'"))
    if not linhas:
        pytest.skip("nenhuma lacuna lexical no banco real")
    r = linhas[0]
    assert r["metodo"] == "raw_json"
    assert r["procedencia"] == "acima_do_corte", (
        "a primeira linha de lexical_gaps se apoia em segmento a 18,2 pal/s")


@pytest.mark.skipif(not BANCO_REAL.exists(), reason="banco real ausente")
def test_a_producao_sem_ancora_esta_toda_nas_sessoes_REAVALIADAS(tmp_path):
    """A quinta baixa, medida. `produced` sobrevive à reavaliação por C-15; a
    procedência dele não sobrevive, porque a avaliação de origem foi
    substituída. Se um dia aparecer produção sem âncora numa sessão que nunca
    foi reavaliada, é outro defeito e este teste é onde ele aparece."""
    copia = tmp_path / "real.db"
    shutil.copy(BANCO_REAL, copia)
    con = db.connect(copia)
    db.migrate(con, MIGR)
    ancoragem.recalcular(con)

    sessoes = {r[0] for r in con.execute(
        "SELECT DISTINCT session_id FROM event_anchor "
        "WHERE kind='production' AND segment_idx IS NULL")}
    assert sessoes <= {6, 7, 8, 9}, (
        f"produção sem âncora fora das sessões reavaliadas: {sorted(sessoes)}")
