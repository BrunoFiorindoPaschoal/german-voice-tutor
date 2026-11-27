"""F5.16 — a reemissão de tarefa, e o que ela quase mediu errado.

A sessão 10 foi a primeira a emitir tarefas de verdade, e derrubou
`tutor session pos 10` com `UNIQUE constraint failed`. O bug era barato; o que
ele escondia não era. Sem a regra de repetição verbatim, a sessão 10 teria
gravado:

- **16 tarefas para um bloco de 10** — orçamento «cumprido» a 160 %, na direção
  que ABSOLVE o desenho do bloco;
- a resposta errada na tarefa 1 (o «Okay.» do turno 18 em vez do turno 20);
- e a forma correta da tarefa 2 gravada dentro da tarefa 3.

O terceiro é o pior dos três, e é o motivo de este arquivo existir: seria a
versão de laboratório de «legenda errada é pior que legenda ausente», com
rótulo de forma correta apontando para outro item.
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.session import pos as P
from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    c.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status,
                                 formato, formato_versao)
           VALUES (1, '2026-08-09T05:09:44', 1056, '{}', 'completed',
                   'dois_blocos', 3)""")
    c.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       category, tarefas_alvo, created_at)
           VALUES (1, 'grammatik', 0, 600000, 'adjektivdeklination', 10, 'x')""")
    c.execute(
        """INSERT INTO grammar_blocks (session_id, category, escolha, created_at)
           VALUES (1, 'adjektivdeklination', 'reativo', 'x')""")
    c.commit()
    return c


def _turnos(c, linhas, sid=1):
    for idx, (quem, texto) in enumerate(linhas):
        c.execute(
            """INSERT INTO session_turns (session_id, idx, speaker, text_live,
                                          started_ms, ended_ms, created_at)
               VALUES (?,?,?,?,?,?,'x')""",
            (sid, idx, quem, texto, idx * 1000, idx * 1000 + 900))
    c.commit()


# --------------------------------------------------------------------------- #
# O caso literal da sessão 10
# --------------------------------------------------------------------------- #

#: Os turnos 21 a 28 da sessão 10, palavra por palavra. O Bruno pede repetição
#: no 22; no 26 ele repete a resposta da tarefa 2 já corrigida, e a tutora
#: repete a correção dela — enquanto a tarefa 3 está aberta.
SESSAO_10 = [
    ("tutor", "Richtig: Ein Kunde bietet für den Kunden einen Rabatt.\n\n"
              "Aufgabe 2:\nschreiben / an / der / Chef / ein / Nachricht\n"
              "Bilde bitte einen vollständigen Satz damit."),
    ("user", "Kannst du das wiederholen, bitte?"),
    ("tutor", "Aufgabe 2: schreiben / an / der / Chef / ein / Nachricht\n"
              "Bilde bitte einen vollständigen Satz damit."),
    ("user", "Ich schreibe der Chef eine Nachricht an."),
    ("tutor", "Richtig: Ich schreibe an den Chef eine Nachricht.\n\n"
              "Aufgabe 3:\nwarten / auf / der / Bus / ein / Minute\n"
              "Bilde bitte einen vollständigen Satz damit."),
    ("user", "Ich schreibe an der Chef eine Nachricht."),
    ("tutor", "Richtig: Ich schreibe an den Chef eine Nachricht.\n\n"
              "Aufgabe 3:\nwarten / auf / der / Bus / ein / Minute\n"
              "Bilde bitte einen vollständigen Satz damit."),
    ("user", "Ich warte auf der Bus für eine Minute."),
]


def test_a_reemissao_verbatim_nao_e_tarefa_nova(con):
    """10 itens não podem virar 16 linhas. O UNIQUE não foi relaxado."""
    _turnos(con, SESSAO_10)
    r = P.rodar(con, 1)
    assert r.n_tarefas == 2, "a tutora disse `Aufgabe 2` e `Aufgabe 3` duas vezes"
    assert r.n_reemitidas == 2 and r.n_reemissoes == 2


def test_a_correcao_repetida_NAO_fecha_a_tarefa_seguinte(con):
    """O achado mais caro deste bloco.

    No turno 26 o Bruno repete a resposta da tarefa 2 e a tutora repete a
    correção — mas a tarefa 3 já está aberta. Sem a regra de repetição, a
    tarefa 3 fica com `forma_certa_de = 'Ich schreibe an den Chef eine
    Nachricht'`, que é a forma correta de OUTRO item, e com `acertou = 0`, que
    é veredito sobre uma resposta que ninguém julgou.
    """
    _turnos(con, SESSAO_10)
    P.rodar(con, 1)
    t3 = con.execute(
        "SELECT * FROM v_tarefas WHERE idx=3").fetchone()
    assert t3["forma_certa_de"] is None
    assert t3["acertou"] is None
    assert t3["motivo_sem_acerto"] == "sem_forma_certa"


def test_a_resposta_e_ancorada_na_ULTIMA_emissao(con):
    """Depois de reemitir, a tutora considera a tarefa aberta: o que ele disse
    antes da reemissão não era a resposta dela. Aqui é «Kannst du das
    wiederholen, bitte?» — que gravado como resposta viraria erro de alemão
    numa frase que é um pedido."""
    _turnos(con, SESSAO_10)
    P.rodar(con, 1)
    t2 = con.execute("SELECT * FROM v_tarefas WHERE idx=2").fetchone()
    assert t2["turn_emitida"] == 0 and t2["turn_ultima_emissao"] == 2
    assert t2["resposta_de"] == "Ich schreibe der Chef eine Nachricht an."


# --------------------------------------------------------------------------- #
# A direção do erro
# --------------------------------------------------------------------------- #

def test_parafrasear_ao_repetir_volta_a_contar_dobrado_e_isso_e_declarado(con):
    """A regra casa texto NORMALIZADO idêntico e nada além disso.

    Se a tutora reformular o item ao repeti-lo, a reemissão não é reconhecida:
    o número da tarefa colide, a segunda é descartada e o aviso diz isso. É
    falhar em medir — o lado certo para errar —, e este teste existe para que
    o limite seja escolhido e não descoberto.
    """
    _turnos(con, [
        ("tutor", "Aufgabe 1: warten / auf / der / Bus"),
        ("user", "Wie bitte?"),
        ("tutor", "Aufgabe 1: Bilde einen Satz mit warten und Bus."),
        ("user", "Ich warte auf den Bus."),
    ])
    r = P.rodar(con, 1)
    assert r.n_tarefas == 1 and r.n_reemitidas == 0
    assert r.n_idx_colidido == 1
    assert any("DESCARTADA" in a for a in r.avisos)


def test_numero_reusado_para_item_diferente_e_contado_nunca_silencioso(con):
    """`idx` é a numeração da tutora, e a decisão de usá-la como chave
    (`pos.py:49-51`) só se sustenta enquanto ela não reusar número. O dia em
    que reusar, o número do descarte é o que reabre a decisão."""
    _turnos(con, [
        ("tutor", "Aufgabe 1: Antrag"),
        ("user", "stellen"),
        ("tutor", "Richtig: stellen. Aufgabe 1: Bescheid"),
        ("user", "geben"),
    ])
    r = P.rodar(con, 1)
    assert r.n_idx_colidido == 1
    assert con.execute(
        "SELECT count(*) FROM session_tasks").fetchone()[0] == 1


def test_a_tarefa_fechada_com_Korrekt_nao_ganha_forma_certa_por_repeticao(con):
    """A regra de repetição vale para `Richtig:`, que tem conteúdo. `Korrekt.`
    não tem, e fechar duas vezes com ela é inofensivo — mas a tarefa seguinte
    não pode herdar a forma da anterior por causa disso."""
    _turnos(con, [
        ("tutor", "Aufgabe 1: spielen / mit / das / Kind"),
        ("user", "Ich spiele mit dem Kind."),
        ("tutor", "Korrekt.\n\nAufgabe 2: erzählen / von / die / Reise"),
        ("user", "Ich erzähle von der Reise."),
    ])
    P.rodar(con, 1)
    linhas = list(con.execute("SELECT * FROM v_tarefas ORDER BY idx"))
    assert linhas[0]["forma_certa_de"] is None
    assert linhas[1]["forma_certa_de"] is None
    # «Korrekt.» fecha, mas NÃO vira acerto: julgar alemão é do avaliador.
    assert [l["acertou"] for l in linhas] == [None, None]


# --------------------------------------------------------------------------- #
# A view, contra o banco, com n > 0 (regra do 11º item do placar)
# --------------------------------------------------------------------------- #

def test_a_view_de_orcamento_conta_a_reemissao(con):
    """Achado que mora só em relatório envelhece separado do que descreve —
    é o mecanismo do §1 do handoff. Por isso ele é coluna."""
    _turnos(con, SESSAO_10)
    P.rodar(con, 1)
    r = con.execute(
        "SELECT n_emitidas, n_reemitidas, n_reemissoes, tarefas_alvo, "
        "pct_do_orcamento FROM v_orcamento_de_tarefas "
        "WHERE session_id=1").fetchone()
    assert r["n_emitidas"] == 2 and r["n_reemitidas"] == 2
    assert r["n_reemissoes"] == 2
    # 2 de 10: o orçamento NÃO foi cumprido, e contar 4 diria que quase foi.
    assert r["pct_do_orcamento"] == 20.0


def test_o_lote_continua_idempotente_com_reemissao(con):
    _turnos(con, SESSAO_10)
    P.rodar(con, 1)
    P.rodar(con, 1)
    r = con.execute(
        "SELECT count(*) c, sum(reemissoes) s FROM session_tasks").fetchone()
    assert r["c"] == 2, "repetir o lote não pode duplicar"
    assert r["s"] == 2, "nem acumular reemissão"
