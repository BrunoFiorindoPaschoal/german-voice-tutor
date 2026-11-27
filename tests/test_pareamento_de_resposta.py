"""F5.20 — a tarefa 5 da sessão 10 tinha a resposta da tarefa 4.

Os dados de `session_tasks` da sessão 10 são os primeiros da história do projeto,
e a auditoria à mão contra o transcript achou uma linha contaminada:

    29 tutora  Aufgabe 4: kaufen / bei / der / Bäcker / frisch / Brötchen
    30 tutora  Richtig: Ich kaufe bei dem Bäcker frische Brötchen.
               Aufgabe 5: sprechen / über / das / Problem / mit / der / Kollege
    31 Bruno   bei den Bäcker frischen Brötchen        <- resposta da 4
    32 Bruno   Ich spreche über das Probleme mit der Kollege.   <- da 5

O turno 31 foi gravado como resposta da tarefa **5**. A regra posicional só
perguntava «veio depois da emissão?», e 31 > 30.

O que este arquivo trava não é o conteúdo — dizer que o 31 fala de padaria é ler
alemão, e ler alemão não mora neste caminho. É o fato mecânico atrás dele: a
tarefa 4 foi **fechada sem que o Bruno tivesse falado desde a emissão**, e por
isso o turno seguinte é ambíguo e não pode ser atribuído a ninguém.

Os turnos abaixo são os literais da sessão 10.
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.session import pos
from tutor.state import db
from tutor.state.db import now

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"

A4 = ("Aufgabe 4: kaufen / bei / der / Bäcker / frisch / Brötchen "
      "Bilde bitte einen vollständigen Satz damit.")
A5 = ("Aufgabe 5: sprechen / über / das / Problem / mit / der / Kollege "
      "Bilde bitte einen vollständigen Satz damit.")
A6 = ("Aufgabe 6: fahren / mit / der / Zug / durch / der / Wald "
      "Bilde bitte einen vollständigen Satz damit.")

#: Turnos 29–33 da sessão 10, literais.
SESSAO_10 = [
    (29, "tutor", A4),
    (30, "tutor", "Richtig: Ich kaufe bei dem Bäcker frische Brötchen.  " + A5),
    (31, "user", "bei den Bäcker frischen Brötchen"),
    (32, "user", "Ich spreche über das Probleme mit der Kollege."),
    (33, "tutor", "Richtig: Ich spreche über das Problem mit dem Kollegen.  " + A6),
]


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


class _T(dict):
    def __getitem__(self, k):
        return dict.__getitem__(self, k)


def _turnos(linhas):
    return [_T(idx=i, speaker=s, text_live=t, started_ms=i * 1000,
               ended_ms=i * 1000 + 900) for i, s, t in linhas]


# --------------------------------------------------------------------------- #

def test_a_tarefa_5_NAO_fica_com_a_resposta_da_4():
    """O defeito, na forma em que ele apareceu."""
    t4, t5, _ = pos.extrair_tarefas(_turnos(SESSAO_10))
    assert t5["turn_resposta"] == 32
    assert "Kollege" in t5["resposta_de"]
    assert "Bäcker" not in (t5["resposta_de"] or "")


def test_a_tarefa_fechada_sem_ele_falar_e_MARCADA_e_nao_so_vazia():
    """«O Bruno ficou calado» e «a tutora não esperou» são o aluno e o desenho.

    Antes, os dois davam `sem_resposta` — o mesmo número para dois consertos
    diferentes, que é o defeito que o `motivo_sem_acerto` existe para não ter.
    """
    t4, _, _ = pos.extrair_tarefas(_turnos(SESSAO_10))
    assert t4["fechada_as_cegas"] is True
    assert t4["turn_fechamento"] == 30
    assert t4["turn_resposta"] is None
    assert pos._acerto(t4) == (None, "fechada_antes_da_resposta")


def test_o_turno_descartado_e_contado_mesmo_quando_ninguem_fica_sem_resposta():
    """Na sessão 10 o descarte FUNCIONOU: a tarefa 5 achou o turno 32.

    Contar o descarte só quando sobra buraco o tornaria invisível justamente
    nos casos em que ele salvou o dado.
    """
    tarefas = pos.extrair_tarefas(_turnos(SESSAO_10))
    assert [t["resposta_descartada"] for t in tarefas] == [False, True, False]
    assert pos._acerto(tarefas[1])[1] is None   # a 5 respondeu, e bem


def test_quando_NAO_ha_segundo_turno_a_tarefa_fica_ambigua_e_diz_isso():
    """A fronteira do caso anterior: um turno só na janela, e ele é o ambíguo.

    A resposta certa não é atribuí-lo nem fingir que o Bruno ficou calado — é
    dizer que havia turno e que não dá para saber de quem era.
    """
    linhas = [l for l in SESSAO_10 if l[0] != 32]
    _, t5, _ = pos.extrair_tarefas(_turnos(linhas))
    assert t5["turn_resposta"] is None
    assert t5["resposta_descartada"] is True
    assert pos._acerto(t5) == (None, "resposta_ambigua")


def test_a_tarefa_que_ELE_respondeu_antes_do_fechamento_nao_e_afetada():
    """O caso normal, que é a maioria: ele fala, ela fecha depois.

    Se o conserto marcasse estas como fechadas às cegas, o número novo diria
    que o bloco inteiro é defeituoso — e aí ele não distinguiria nada.
    """
    linhas = [
        (10, "tutor", A4),
        (11, "user", "Ich kaufe bei dem Bäcker frische Brötchen."),
        (12, "tutor", "Richtig: Ich kaufe bei dem Bäcker frische Brötchen.  " + A5),
        (13, "user", "Ich spreche über das Problem mit dem Kollegen."),
    ]
    t4, t5 = pos.extrair_tarefas(_turnos(linhas))
    assert t4["fechada_as_cegas"] is False
    assert t4["turn_resposta"] == 11
    assert t5["resposta_descartada"] is False
    assert t5["turn_resposta"] == 13


def test_o_pedido_de_repeticao_nao_conta_como_ele_ter_falado():
    """Fronteira que decide o número: «Kannst du das wiederholen?» é turno dele.

    E depois da reemissão a janela recomeça, então o pedido fica FORA dela — se
    contasse, a tarefa 9 da sessão 10 deixaria de ser fechada às cegas por causa
    de um turno que não é resposta de nada.
    """
    a9 = "Aufgabe 9: spielen / mit / das / Kind / im / Garten Bilde bitte einen vollständigen Satz damit."
    linhas = [
        (41, "tutor", a9),
        (42, "user", "Kannst du das wiederholen?"),
        (44, "tutor", a9),
        (45, "tutor", "Korrekt.  Aufgabe 10: erzählen / von / die / Reise "
                      "Bilde bitte einen vollständigen Satz damit."),
        (46, "user", "Ich spiele mit dem Kind in dem Garten."),
    ]
    t9, t10 = pos.extrair_tarefas(_turnos(linhas))
    assert t9["reemissoes"] == 1 and t9["turn_ultima_emissao"] == 44
    assert t9["fechada_as_cegas"] is True, "o pedido de repetição não é resposta"
    assert t9["turn_resposta"] is None
    assert t10["turn_resposta"] is None, "o 46 é ambíguo, e a 10 não o herda"


def test_o_banco_RECUSA_resposta_anterior_a_emissao(con):
    """O gatilho. A regra já era do `pos.py`; o banco não a exigia, e código que
    segue uma regra que o banco não exige é a regra durando até a próxima
    reescrita — que foi anteontem."""
    import sqlite3
    con.execute("INSERT INTO sessions (id, started_at, agenda, status) "
                "VALUES (10, '2026-08-09T05:09:44', '{}', 'evaluated')")
    con.commit()
    with pytest.raises(sqlite3.IntegrityError, match="pergunta que ainda"):
        con.execute(
            """INSERT INTO session_tasks (session_id, idx, turn_emitida,
                 turn_ultima_emissao, prompt_de, turn_resposta, acertou,
                 motivo_sem_acerto, created_at)
               VALUES (10, 1, 29, 29, 'x', 28, NULL, 'sem_resposta', ?)""",
            (now(),))
        con.commit()


def test_o_gatilho_tambem_vale_no_UPDATE(con):
    import sqlite3
    con.execute("INSERT INTO sessions (id, started_at, agenda, status) "
                "VALUES (10, '2026-08-09T05:09:44', '{}', 'evaluated')")
    con.execute(
        """INSERT INTO session_tasks (session_id, idx, turn_emitida,
             turn_ultima_emissao, prompt_de, acertou, motivo_sem_acerto,
             created_at)
           VALUES (10, 1, 29, 29, 'x', NULL, 'sem_resposta', ?)""", (now(),))
    con.commit()
    with pytest.raises(sqlite3.IntegrityError, match="pergunta que ainda"):
        con.execute("UPDATE session_tasks SET turn_resposta=20 WHERE idx=1")
        con.commit()


def test_a_view_de_orcamento_expoe_os_dois_numeros_novos(con):
    """View que alimenta tela precisa de teste que a rode e exija linha."""
    con.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status,
                                 formato, formato_versao)
           VALUES (10, '2026-08-09T05:09:44', 1056, '{}', 'evaluated',
                   'dois_blocos', 3)""")
    con.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms,
             t_end_ms, category, tarefas_alvo, created_at)
           VALUES (10, 'grammatik', 0, 462563, 'adjektivdeklination', 10, ?)""",
        (now(),))
    bid = con.execute("SELECT id FROM session_blocks").fetchone()[0]
    for i, motivo in ((1, "fechada_antes_da_resposta"), (2, "resposta_ambigua")):
        con.execute(
            """INSERT INTO session_tasks (session_id, block_id, idx,
                 turn_emitida, turn_ultima_emissao, prompt_de, acertou,
                 motivo_sem_acerto, created_at)
               VALUES (10, ?, ?, ?, ?, 'x', NULL, ?, ?)""",
            (bid, i, i * 10, i * 10, motivo, now()))
    con.commit()
    r = con.execute("SELECT * FROM v_orcamento_de_tarefas "
                    "WHERE session_id=10").fetchone()
    assert r is not None, "a view devolveu ZERO linhas — o 11º item do placar"
    assert r["n_fechada_antes_da_resposta"] == 1
    assert r["n_resposta_ambigua"] == 1
    assert r["n_sem_resposta"] == 0, \
        "o motivo novo não pode continuar contando no antigo: seria o mesmo " \
        "número para o aluno calado e para a tutora apressada"
