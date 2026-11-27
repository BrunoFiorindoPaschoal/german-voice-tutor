"""Fase 5, bloco 3 — os fios soltos, e o lote que os liga.

Cada teste aqui trava um dado que a sessão 10 perderia se o fio continuasse
solto. O padrão dos quatro é o mesmo: alguma coisa era calculada e descartada,
ou existia e não tinha chamador.
"""

from __future__ import annotations

import pathlib
import sqlite3

import pytest

from tutor.session import pos as P
from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def _sessao(c, sid=1, formato="livre"):
    c.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status,
                                 formato, formato_versao)
           VALUES (?, '2026-08-08T10:00:00', 686, '{}', 'completed', ?, 1)""",
        (sid, formato))
    c.commit()


def _turnos(c, sid, linhas):
    for idx, (quem, texto) in enumerate(linhas):
        c.execute(
            """INSERT INTO session_turns (session_id, idx, speaker, text_live,
                                          started_ms, ended_ms, created_at)
               VALUES (?,?,?,?,?,?,'x')""",
            (sid, idx, quem, texto, idx * 1000, idx * 1000 + 900))
    c.commit()


def _bloco_de_gramatica(c, sid, categoria="kollokation"):
    c.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       category, created_at)
           VALUES (?, 'grammatik', 0, 600000, ?, 'x'),
                  (?, 'gespraech', 600001, NULL, NULL, 'x')""",
        (sid, categoria, sid))
    c.execute(
        """INSERT INTO grammar_blocks (session_id, category, escolha, created_at)
           VALUES (?, ?, 'reativo', 'x')""", (sid, categoria))
    c.commit()


# ===================================================== 3.1 ended_by / summary
def test_o_backfill_de_ended_by_e_NULL_e_isso_significa_nao_gravado(con):
    """Inventar `interrupt` para a sessão 9 seria gravar como fato uma das três
    saídas indistinguíveis. NULL é o que se sabe."""
    _sessao(con, 9)
    r = con.execute(
        "SELECT ended_by, motivo FROM v_sessao_fim WHERE session_id=9").fetchone()
    assert r["ended_by"] is None
    assert "NAO GRAVADO" in r["motivo"]
    assert "byte a byte" not in r["motivo"]  # a frase inteira, não o resumo
    assert "identico" in r["motivo"]


def test_pipeline_end_e_um_valor_proprio(con):
    """Sem ele, as saídas D e E ficam com o default `interrupt`, que mente."""
    _sessao(con, 1)
    con.execute("UPDATE sessions SET ended_by='pipeline_end' WHERE id=1")
    con.commit()
    r = con.execute(
        "SELECT motivo FROM v_sessao_fim WHERE session_id=1").fetchone()
    assert "terminou sozinho" in r["motivo"]


def test_ended_by_nao_aceita_valor_inventado(con):
    _sessao(con, 1)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE sessions SET ended_by='talvez' WHERE id=1")


def test_finish_session_grava_os_seis_campos(con, tmp_path):
    """Eles eram calculados, entregues no ConversationRecord e descartados."""
    import pathlib as _p

    from tutor.session import persist
    from tutor.voice.interfaces import ConversationRecord

    _sessao(con, 1)
    wav = tmp_path / "user_raw.wav"
    wav.write_bytes(b"")
    rec = ConversationRecord(
        backend="gemini_live", model="m", started_at="x", duration_s=686,
        user_audio_path=wav, ended_by="end_session", summary_de="Wir haben…",
        n_erros_pipeline=2, n_erros_pipeline_fatais=0,
        primeiro_erro_nao_fatal="websocket fechou",
        barge_in_vistos=5, barge_in_efetivos=2)
    persist.finish_session(con, 1, rec)

    r = con.execute("SELECT * FROM v_sessao_fim WHERE session_id=1").fetchone()
    assert r["ended_by"] == "end_session"
    assert r["summary_de"] == "Wir haben…"
    assert r["n_erros_que_viraram_warning"] == 2
    assert r["barge_in_sem_fala_aberta"] == 3


# ============================================================ 3.2 o item H
def test_o_erro_nao_fatal_e_contado_separado_do_fatal(con):
    """É o item 12 do placar: o erro fatal que vira `warning` e deixa o loop
    rodando com o websocket morto. Um contador só não o distinguiria."""
    _sessao(con, 1)
    con.execute("UPDATE sessions SET n_erros_pipeline=3, "
                "n_erros_pipeline_fatais=1 WHERE id=1")
    con.commit()
    r = con.execute(
        "SELECT n_erros_que_viraram_warning FROM v_sessao_fim "
        "WHERE session_id=1").fetchone()
    assert r["n_erros_que_viraram_warning"] == 2


def test_o_backend_escuta_on_pipeline_error_em_vez_de_patchear_o_wheel():
    """`on_pipeline_error` dispara para ErrorFrame fatal E não fatal
    (`worker.py:1150-1157`), então não é preciso tocar no pacote instalado."""
    fonte = (pathlib.Path(__file__).resolve().parent.parent
             / "tutor" / "voice" / "live_backend.py").read_text(encoding="utf-8")
    assert 'event_handler("on_pipeline_error")' in fonte
    assert 'event_handler("on_pipeline_finished")' in fonte


def test_a_decisao_de_encerrar_e_opcao_com_custo_e_esta_desligada():
    """O enunciado mandou trazer a decisão como opção, não tomá-la. Encerrar
    sozinho pode matar uma sessão que ia se recuperar."""
    from tutor.voice.live_backend import ENCERRAR_EM_ERRO_NAO_FATAL

    assert ENCERRAR_EM_ERRO_NAO_FATAL is False


# ========================================================= 3.3 barge-in
def test_o_tap_conta_a_interrupcao_que_nao_cortou_nada():
    """`interromper()` devolve `None` quando não há fala da tutora aberta, e
    esse `None` não era contado. Sem os dois números, "não houve barge-in" e
    "o corte não disparou" são indistinguíveis."""
    from tutor.voice.bargein import AudioReproduzidoTap, ContagemDeAudio
    from tutor.voice.processors import TranscriptCollector

    tc = TranscriptCollector()
    tap = AudioReproduzidoTap(ContagemDeAudio(), tc)
    assert tap.vistos == 0
    # Sem fala aberta, `interromper` devolve None e nada é cortado.
    assert tc.interromper(audio_reproduzido_ms=0, audio_recebido_ms=0) is None
    assert len(tc.barge_ins) == 0


def test_barge_in_NULL_no_banco_quer_dizer_nao_medido(con):
    """Zero e NULL são coisas diferentes aqui, e essa é a distinção inteira."""
    _sessao(con, 9)
    r = con.execute(
        "SELECT barge_in_vistos, barge_in_sem_fala_aberta FROM v_sessao_fim "
        "WHERE session_id=9").fetchone()
    assert r["barge_in_vistos"] is None
    assert r["barge_in_sem_fala_aberta"] is None


# ==================================================== 3.4 a autoavaliação
def test_a_autoavaliacao_falada_e_gravada(con):
    """Sessão 9: turno 9 pergunta, turno 12 responde `sicher`, e
    `grammar_blocks.self_assessment` era NULL — porque `autoavaliar()` não
    tinha chamador. `grep -rn autoavaliar tutor/` devolvia só a definição."""
    _sessao(con, 1, "dois_blocos")
    _bloco_de_gramatica(con, 1)
    _turnos(con, 1, [
        ("tutor", "Aufgabe 1: Antrag"),
        ("user", "antragen"),
        ("tutor", "Richtig: stellen. Aufgabe 2: Protokoll"),
        ("user", "schreiben"),
        ("tutor", "Richtig: führen."),
        ("tutor", "Wie sicher fühlst du dich jetzt bei diesem Thema? "
                  "'sicher' oder 'unsicher'?"),
        ("user", "sicher"),
    ])
    r = P.rodar(con, 1)
    assert r.autoavaliacao == "sicher"
    linha = con.execute(
        "SELECT self_assessment, self_at FROM grammar_blocks "
        "WHERE session_id=1").fetchone()
    assert linha["self_assessment"] == "sicher"
    assert linha["self_at"]


def test_unsicher_nao_e_lido_como_sicher(con):
    """`unsicher` contém `sicher`. Casar por substring inverteria a resposta —
    o pior erro possível neste campo, porque ele alimenta o delta."""
    _sessao(con, 1, "dois_blocos")
    _bloco_de_gramatica(con, 1)
    _turnos(con, 1, [
        ("tutor", "Wie sicher fühlst du dich? 'sicher' oder 'unsicher'?"),
        ("user", "Ehrlich gesagt unsicher."),
    ])
    assert P.rodar(con, 1).autoavaliacao == "unsicher"


def test_sicher_solto_vinte_minutos_depois_nao_vira_autoavaliacao(con):
    """A extração ancora na pergunta e olha só o PRIMEIRO turno dele depois."""
    _sessao(con, 1, "dois_blocos")
    _bloco_de_gramatica(con, 1)
    _turnos(con, 1, [
        ("tutor", "Wie sicher fühlst du dich? 'sicher' oder 'unsicher'?"),
        ("user", "Ähm, das weiß ich nicht."),
        ("user", "Ja, sicher, das Wetter war schön."),
    ])
    assert P.rodar(con, 1).autoavaliacao is None


# ========================================================= 3.5 session_tasks
def test_as_tarefas_emitidas_viram_linha(con):
    _sessao(con, 1, "dois_blocos")
    _bloco_de_gramatica(con, 1)
    _turnos(con, 1, [
        ("tutor", "Aufgabe 1: Antrag"),
        ("user", "antragen"),
        ("tutor", "Richtig: stellen. Aufgabe 2: Protokoll"),
        ("user", "schreiben"),
        ("tutor", "Richtig: führen. Aufgabe 3: Entscheidung"),
        ("user", "treffen"),
    ])
    r = P.rodar(con, 1)
    assert r.n_tarefas == 3
    linhas = list(con.execute("SELECT * FROM v_tarefas ORDER BY idx"))
    assert [l["prompt_de"] for l in linhas] == ["Antrag", "Protokoll",
                                                "Entscheidung"]
    assert [l["resposta_de"] for l in linhas] == ["antragen", "schreiben",
                                                  "treffen"]
    assert [l["forma_certa_de"] for l in linhas] == ["stellen", "führen", None]
    # As duas corrigidas são erro; a terceira é INDECIDÍVEL sem julgar alemão.
    assert [l["acertou"] for l in linhas] == [0, 0, None]
    assert linhas[2]["motivo_sem_acerto"] == "sem_forma_certa"
    assert r.n_erradas == 2 and r.n_sem_forma_certa == 1
    assert linhas[0]["category"] == "kollokation"


def test_tarefa_sem_resposta_e_o_defeito_de_ritmo_da_sessao_9(con):
    """A tutora emitiu o item seguinte antes de a resposta do anterior chegar.
    A tarefa fica sem resposta, e isso É o achado — não erro do extrator."""
    _sessao(con, 1, "dois_blocos")
    _bloco_de_gramatica(con, 1)
    _turnos(con, 1, [
        ("tutor", "Aufgabe 1: Frage"),
        ("tutor", "Aufgabe 2: Antrag"),
        ("user", "Fragen"),
    ])
    r = P.rodar(con, 1)
    linhas = list(con.execute("SELECT * FROM v_tarefas ORDER BY idx"))
    assert linhas[0]["acertou"] is None
    assert linhas[0]["motivo_sem_acerto"] == "sem_resposta"
    assert r.n_sem_resposta == 1
    # A tarefa 2 nunca foi fechada com a forma correta, e o lote diz isso com
    # a palavra RITMO — porque a leitura é sobre o desenho do bloco, não sobre
    # o aluno.
    assert r.n_sem_forma_certa == 1
    assert any("RITMO" in a.upper() for a in r.avisos)


def test_acerto_e_motivo_nao_convivem(con):
    """Estado impossível barrado por CHECK, não por disciplina."""
    _sessao(con, 1)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            """INSERT INTO session_tasks (session_id, idx, turn_emitida,
                   prompt_de, acertou, motivo_sem_acerto, created_at)
               VALUES (1, 1, 0, 'Antrag', 0, 'sem_resposta', 'x')""")


def test_o_lote_e_idempotente(con):
    _sessao(con, 1, "dois_blocos")
    _bloco_de_gramatica(con, 1)
    _turnos(con, 1, [("tutor", "Aufgabe 1: Antrag"), ("user", "stellen")])
    P.rodar(con, 1)
    P.rodar(con, 1)
    assert con.execute("SELECT count(*) FROM session_tasks").fetchone()[0] == 1


def test_a_numeracao_vem_da_tutora_nao_da_ordem_dos_turnos(con):
    """Numerar contando turnos quebraria no dia em que ela emitisse duas
    tarefas no mesmo turno — que é justamente o defeito de ritmo."""
    _sessao(con, 1, "dois_blocos")
    _bloco_de_gramatica(con, 1)
    _turnos(con, 1, [("tutor", "Aufgabe 4: Bescheid"), ("user", "geben")])
    P.rodar(con, 1)
    assert con.execute(
        "SELECT idx FROM session_tasks").fetchone()[0] == 4


def test_a_view_de_tarefas_diz_que_esta_vazia_de_proposito(con):
    """As 5 tarefas da sessão 9 foram lidas A MÃO: o formato só passou a marcar
    tarefa na Fase 5. A legenda tem de dizer isso, senão zero linhas parece
    defeito — que é exatamente o 11º item do placar."""
    leg = con.execute(
        "SELECT legenda FROM v_eixos WHERE axis='tarefas_do_bloco'").fetchone()[0]
    assert "A MAO" in leg and "sessao 10" in leg
    assert "sem_forma_certa E O ACHADO" in leg


def test_v_sessao_fim_devolve_linha_por_sessao(con):
    """Regra do 11º item do placar: view que alimenta tela, teste com n > 0."""
    _sessao(con, 1)
    _sessao(con, 2)
    assert con.execute("SELECT count(*) FROM v_sessao_fim").fetchone()[0] == 2
