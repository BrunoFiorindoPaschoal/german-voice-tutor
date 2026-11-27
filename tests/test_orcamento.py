"""Fase 5, bloco 5 — o orçamento do bloco de gramática.

O que estes testes travam não é o número 10. É o que o número 10 substituiu:
uma janela de dez minutos que ninguém tinha como cumprir, com uma lista de
cinco itens que acabava em um.
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.planner import orcamento as O
from tutor.planner.prompt import _ITENS_PRIMEIRA_RODADA, _TAREFAS_DE, _grammatik_de
from tutor.session import pos
from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"

#: Os numerais alemães que aparecem escritos nas tarefas. O teste os usa para
#: conferir `_ITENS_PRIMEIRA_RODADA` contra o texto que o modelo vai ler.
_NUMERAL = {"drei": 3, "vier": 4, "fünf": 5}


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def _sessao(c, sid=10, formato="dois_blocos", versao=2):
    c.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status,
                                 formato, formato_versao)
           VALUES (?, '2026-08-08T10:00:00', 700, '{}', 'completed', ?, ?)""",
        (sid, formato, versao))
    c.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms,
               t_end_ms, category, tarefas_alvo, created_at)
           VALUES (?, 'grammatik', 0, ?, 'kollokation', ?, 'x')""",
        (sid, O.TETO_MS, O.TAREFAS_ALVO))
    c.commit()


def _turno(c, sid, idx, quem, texto, ms):
    c.execute(
        """INSERT INTO session_turns (session_id, idx, speaker, text_live,
               started_ms, ended_ms, created_at) VALUES (?,?,?,?,?,?,'x')""",
        (sid, idx, quem, texto, ms, ms + 900))
    c.commit()


# ============================================== 5.1 o orçamento é de tarefas
def test_a_faixa_por_tarefa_e_larga_demais_para_virar_alvo_de_tempo():
    """A justificativa inteira do bloco 5 depende disto, e depende de números
    medidos: 5,25× entre o piso e o teto da faixa."""
    lo, hi = O.FAIXA_SEG_POR_TAREFA
    assert hi / lo > 5


def test_nenhum_candidato_cabe_no_teto_com_certeza():
    """Se algum candidato desse `sempre` **e** enchesse a janela, o tempo ainda
    serviria de alvo e este bloco não precisaria existir."""
    veredito = {c["n_tarefas"]: c["cabe_no_teto"] for c in O.configuracoes()}
    assert veredito[5] == "sempre" and veredito[8] == "sempre"
    assert veredito[O.TAREFAS_ALVO] == "talvez"


def test_o_escolhido_e_o_menor_que_alcanca_a_janela():
    cruzam = [c["n_tarefas"] for c in O.configuracoes()
              if c["cabe_no_teto"] == "talvez"]
    assert min(cruzam) == O.TAREFAS_ALVO


def test_nenhuma_categoria_fecha_o_orcamento_em_uma_rodada():
    """É a causa da sessão 9 escrita como asserção: a primeira rodada dava de 3
    a 5 tarefas, e a primeira rodada ERA o bloco."""
    for cat, itens in _ITENS_PRIMEIRA_RODADA.items():
        assert itens < O.TAREFAS_ALVO, cat


def test_os_itens_declarados_batem_com_o_numeral_alemao_da_tarefa():
    """Se alguém editar «vier» para «sechs» no texto e esquecer do mapa, o
    prompt e a calibração passam a dizer coisas diferentes — em silêncio."""
    for cat, texto in _TAREFAS_DE.items():
        achados = [v for k, v in _NUMERAL.items() if k in texto.lower()]
        assert achados, f"{cat}: nenhum numeral no texto da tarefa"
        assert _ITENS_PRIMEIRA_RODADA[cat] == achados[0], cat


def test_o_prompt_manda_continuar_depois_da_lista():
    texto = _grammatik_de("kollokation")
    assert f"{O.TAREFAS_ALVO} Aufgaben" in texto
    assert "ERSTE RUNDE" in texto
    assert "NEUEN" in texto
    # O título não promete mais dez minutos: o bloco não é medido em minutos.
    assert "~10 Minuten" not in texto


# ================================== 5.2 a tarefa não fechada é falha do desenho
def test_korrekt_fecha_a_tarefa_e_NAO_vira_acerto(con):
    """Quem julga alemão é o avaliador (I-1). «Korrekt.» diz uma coisa só, e é
    a que o bloco 5 pediu: a tarefa foi fechada."""
    _sessao(con)
    _turno(con, 10, 0, "tutor", "Aufgabe 1: Frage", 1000)
    _turno(con, 10, 1, "user", "stellen", 5000)
    _turno(con, 10, 2, "tutor", "Korrekt. Aufgabe 2: Antrag", 9000)
    _turno(con, 10, 3, "user", "stellen", 12000)
    _turno(con, 10, 4, "tutor", "Richtig: einen Antrag stellen.", 15000)

    r = pos.rodar(con, 10)
    assert r.n_tarefas == 2 and r.n_sem_fechamento == 0
    linhas = {l["idx"]: l for l in con.execute(
        "SELECT idx, fechamento, acertou FROM session_tasks")}
    assert linhas[1]["fechamento"] == "korrekt"
    assert linhas[1]["acertou"] is None      # ninguém julgou: não é acerto
    assert linhas[2]["fechamento"] == "richtig"
    assert linhas[2]["acertou"] == 0


def test_a_tarefa_nunca_fechada_e_contada_e_o_aviso_fala_de_RITMO(con):
    """O caso literal da sessão 9: `Frage` emitida, respondida e nunca fechada,
    porque o item seguinte saiu antes."""
    _sessao(con)
    _turno(con, 10, 0, "tutor", "Aufgabe 1: Frage", 1000)
    _turno(con, 10, 1, "user", "fragen", 5000)
    _turno(con, 10, 2, "tutor", "Aufgabe 2: Antrag", 9000)
    _turno(con, 10, 3, "user", "antragen", 12000)
    _turno(con, 10, 4, "tutor", "Richtig: stellen.", 15000)

    r = pos.rodar(con, 10)
    assert r.n_sem_fechamento == 1
    assert any("RITMO" in a.upper() for a in r.avisos)


def test_korrekt_como_adjetivo_no_meio_da_frase_NAO_fecha_nada(con):
    """A direção do erro é declarada: falhar em achar a marca deixa a tarefa
    aberta, que é o lado que ACUSA o desenho. O contrário a absolveria."""
    _sessao(con)
    _turno(con, 10, 0, "tutor", "Aufgabe 1: Frage", 1000)
    _turno(con, 10, 1, "user", "fragen", 5000)
    _turno(con, 10, 2, "tutor", "Das ist korrekt formuliert, weiter so", 9000)
    r = pos.rodar(con, 10)
    assert r.n_sem_fechamento == 1


# ======================================= 5.3 0 de 5 é resultado sobre a tarefa
def test_o_bloco_que_nao_cumpre_o_orcamento_avisa_com_o_alvo(con):
    _sessao(con)
    _turno(con, 10, 0, "tutor", "Aufgabe 1: Frage", 1000)
    _turno(con, 10, 1, "user", "fragen", 5000)
    _turno(con, 10, 2, "tutor", "Richtig: stellen.", 9000)
    r = pos.rodar(con, 10)
    assert r.tarefas_alvo == O.TAREFAS_ALVO
    assert any("orçamento do bloco NÃO cumprido" in a for a in r.avisos)


def test_a_view_do_orcamento_devolve_LINHA_para_bloco_sem_tarefa_nenhuma(con):
    """A regra do 11º item do placar. Bloco vazio some da view se ela for
    montada a partir das tarefas — e sumir é indistinguível de «não houve
    bloco», a leitura oposta."""
    _sessao(con)
    linhas = list(con.execute("SELECT * FROM v_orcamento_de_tarefas"))
    assert len(linhas) == 1
    assert linhas[0]["n_emitidas"] == 0
    assert linhas[0]["tarefas_alvo"] == O.TAREFAS_ALVO
    assert linhas[0]["pct_do_orcamento"] == 0.0


def test_bloco_sem_orcamento_nao_vira_zero_por_cento(con):
    """O bloco da sessão 9 não tinha orçamento. `NULL` com motivo, nunca 0 %."""
    _sessao(con)
    con.execute("UPDATE session_blocks SET tarefas_alvo = NULL")
    con.commit()
    l = con.execute("SELECT * FROM v_orcamento_de_tarefas").fetchone()
    assert l["pct_do_orcamento"] is None
    assert l["motivo_sem_pct"] == "bloco_sem_orcamento"


def test_a_legenda_diz_que_o_zero_de_cinco_e_sobre_a_tarefa(con):
    leg = con.execute(
        "SELECT legenda FROM metric_axes WHERE axis='orcamento_de_tarefas'"
    ).fetchone()[0]
    assert "resultado sobre a tarefa" in leg
    assert "n = 1 bloco" in leg


# ======================================================= a versão do formato
def test_dois_blocos_subiu_para_v2_com_a_linha_que_diz_o_que_mudou(con):
    """A v2 é do bloco 5. O bloco 6 subiu para v3 no mesmo dia, e é por isso
    que a asserção aqui é sobre a LINHA da v2 e não sobre a versão corrente:
    cada versão declara o que mudou nela, e nenhuma reescreve a anterior."""
    from tutor.session.runner import FORMATO_VERSAO
    assert FORMATO_VERSAO["dois_blocos"] >= 2
    r = con.execute("SELECT mudou FROM formato_versoes WHERE formato="
                    "'dois_blocos' AND versao=2").fetchone()
    assert r is not None and "Orcamento de TAREFAS" in r["mudou"]


def test_a_sessao_9_continua_na_v1_e_nao_e_comparavel(con):
    """Nada aqui reescreve a sessão 9: ela rodou com outro desenho, e o C-F5-1
    é justamente o que impede o 5 dela de entrar numa média com o 10 novo."""
    from tutor.session import experimento
    _sessao(con, sid=9, versao=1)
    _sessao(con, sid=10, versao=2)
    for sid in (9, 10):                       # o corte de instrumentação
        for i in range(5):
            con.execute(
                "INSERT INTO session_turns (session_id, idx, speaker, "
                "text_live, started_ms, created_at) VALUES (?,?,'user','ja',?,'x')",
                (sid, i, 1000 * i))
    con.commit()
    sessoes = experimento.sessoes(con, braco="tratamento")
    assert {s.session_id for s in sessoes} == {9, 10}
    with pytest.raises(experimento.VersoesMisturadas):
        experimento.exigir_versao_unica(con, sessoes)
