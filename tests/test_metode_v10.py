"""Refactor 2026-10-16 (livre v2, dois_blocos v10): professora que corrige.

Trava o TEXTO: correção explícita fora da missão, simulação dentro dela,
sem agenda do Anki. Se a tutora obedece é o swarm que mede, não isto.
"""

from __future__ import annotations

import pathlib
from types import SimpleNamespace

import pytest

from tutor.planner import prompt as P
from tutor.session import runner as SR
from tutor.state import db

MIGRATIONS = pathlib.Path(__file__).resolve().parents[1] / "migrations"


@pytest.fixture()
def conn(tmp_path):
    con = db.connect(tmp_path / "t.db")
    db.migrate(con, MIGRATIONS)
    return con


def _cenario():
    return SimpleNamespace(
        nome="x", foco_categoria="konjunktiv", papel_de="Vermieterin",
        problema_de="Die Heizung ist kaputt.",
        milestones_de=["Problem schildern", "Termin vereinbaren", "Kosten klären"])


def test_livre_e_drill_corrigem_explicitamente(conn):
    for kw in ({}, {"topico_gramatica": "genus"}):
        texto = P.build_system_prompt(conn, **kw)
        assert "Kleine Korrektur:" in texto
        assert "HÖCHSTENS DREI Korrekturen" in texto
        assert P._KORREKTUR_SIMULATION not in texto


def test_missao_e_simulacao_sem_correcao_explicita_e_com_debriefing(conn):
    texto = P.build_system_prompt(conn, cenario_missao=_cenario())
    assert P._KORREKTUR_SIMULATION in texto
    # Swarm r3: sem as regras ativas, nada era corrigido antes/depois da missão.
    assert P._KORREKTUR_AKTIV in texto
    assert "NUR während der" in texto
    assert "SIMULATION" in texto and "korrigierst NICHT ausdrücklich" in texto
    # Depois da marca de fim ela volta a ser professora.
    assert "ZUERST kurz die zwei, drei wichtigsten Fehler" in texto


def test_correcao_nao_inventa_erro_nem_grita():
    k = P._KORREKTUR_AKTIV
    assert "erfindest keinen Fehler" in k
    assert "Keine GROSSBUCHSTABEN" in k
    assert "Das hatten wir schon" in k


def test_sem_agenda_nem_alvo_no_prompt(conn):
    texto = P.build_system_prompt(conn, topico_gramatica="genus")
    for proibido in ("Zielwort", "Zielwörter", "Agenda für heute", "ELICITIEREN",
                     "KEINE METASPRACHE"):
        assert proibido not in texto, proibido


def test_sem_memoria_nao_inventa_passado():
    """Smoke 2026-10-16: com memória vazia e «ihr kennt euch» no `_PAPEL`, a
    tutora abriu a 1ª sessão perguntando de uma «Präsentation» que nunca houve."""
    assert "ihr kennt euch" not in P._PAPEL
    assert "erfindest du keine gemeinsame Geschichte" in P._PAPEL


def test_correcao_so_do_que_ele_disse_e_em_tres_partes():
    k = P._KORREKTUR_AKTIV
    assert "WÖRTLICH in seinem letzten Beitrag" in k
    assert "eine Aussage, KEINE Frage" in k
    assert "Sag es bitte noch einmal richtig." in k
    assert "erst jetzt geht das Gespräch weiter" in k
    assert "kein Zeilenumbruch" in k


def test_regras_que_sobreviveram():
    assert "Verständnisfrage:" in P._METODE
    assert "KEINE SCHMEICHELEI" in P._METODE
    assert "HÖCHSTENS EINE echte Rückfrage" in P._METODE
    assert "Privatlehrerin" in P._PAPEL


def test_livre_nao_tem_objectives_met_e_ninguem_encerra(conn):
    livre = P.build_system_prompt(conn)
    assert "objectives_met" not in livre
    assert "Du beendest die Stunde NIE" in livre
    drill = P.build_system_prompt(conn, topico_gramatica="genus")
    assert "objectives_met" in drill and "Du beendest die Stunde NIE" in drill


def test_versoes_subiram_e_tem_changelog(conn):
    assert SR.FORMATO_VERSAO == {"livre": 3, "dois_blocos": 11}
    for f, v in SR.FORMATO_VERSAO.items():
        assert conn.execute("SELECT 1 FROM formato_versoes WHERE formato=? "
                            "AND versao=?", (f, v)).fetchone()


def test_o_portao_de_objectives_met_e_injetado_pelo_runner():
    import inspect
    fonte = inspect.getsource(SR.run_session)
    assert "portao=aovivo.portao_objectives_met" in fonte
    assert "resumo.contexto(con)" in fonte


def test_swarm_r1_correcao_falsa_e_abertura_sem_passado(conn):
    """Swarm de memória r1 (2026-10-16): «nicht „X", sondern „X"», Dativ
    inventado em «in ein Restaurant gegangen», e abertura da 1ª aula com
    «Du hast mir ja neulich erzählt» sem memória nenhuma."""
    k = P._KORREKTUR_AKTIV
    assert "FALSCHE Korrektur ist schlimmer als keine" in k
    assert "IMMER anders als seine" in k
    assert "in ein Restaurant gegangen" in k
    # r2: a forma certa vem PRIMEIRO; citar a dele antes abria o «X→X».
    assert "ZUERST die" in k and "RICHTIGE Form" in k
    assert "sondern" not in k
    assert "Im Zweifel lässt du es weg" in k
    texto = P.build_system_prompt(conn)
    assert "noch nie miteinander gesprochen" in texto


def test_resumo_nao_grava_correcao_errada_nem_data_inventada():
    from tutor.memory import resumo
    assert "Die Lehrerin irrt sich manchmal" in resumo.INSTRUCAO
    assert "Jahr der Stunde" in resumo.INSTRUCAO


def test_swarm_r2_estilo_nao_e_correcao_e_debrief_sem_pedir(conn):
    assert "Stilvorschläge gibt es" in P._KORREKTUR_AKTIV
    assert "ohne dass er fragt" in P.build_system_prompt(conn, cenario_missao=_cenario())
    assert "ohne dass er fragt" not in P.build_system_prompt(conn, topico_gramatica="genus")


def test_swarm_r3_lista_fechada_e_nada_de_lembrar_o_que_nao_esta(conn):
    k = P._KORREKTUR_AKTIV
    assert "Du korrigierst NUR diese Fehlerarten" in k
    assert "korrigierst du NICHT" in k
    # Bruno 2026-10-16: tempo verbal entra, com certeza alta.
    assert "eindeutig falsche Zeit" in k and "KEIN Fehler" in k
    # v10.4 (r7: «Natürlicher» trocava sinônimo em colocação certa): o canal
    # sai; Nomen-Verb vira item da lista fechada.
    assert "Natürlicher" not in k and "festen Verbindung von Nomen und Verb" in k
    assert "auch kein Synonym" in k and "nie «natürlicher»" in k
    from tutor.config import Settings
    assert Settings.model_fields["gemini_live_thinking"].default == "LOW"
    from tutor.memory import resumo
    sid = conn.execute("INSERT INTO sessions (started_at, agenda, status) "
                       "VALUES ('2026-10-01T10:00:00', '{}', 'completed')").lastrowid
    resumo.gravar(conn, sid, resumo.Resumo(detalhado="d", kurz="k", linha="l",
                                           dossie="x"), "m")
    texto = P.build_system_prompt(conn, contexto=resumo.contexto(conn))
    assert "Davon" in texto and "jetzt erinnere ich mich" in texto


def test_thinking_da_live_vazio_nao_muda_nada(monkeypatch):
    from tutor.voice import live_backend as LB
    for nivel, esperado in (("", None), ("low", "LOW")):
        monkeypatch.setattr(LB, "get_settings",
                            lambda n=nivel: SimpleNamespace(gemini_live_thinking=n))
        r = LB.thinking_da_live()
        assert (r == {}) if esperado is None else r.thinking_level.value == esperado


def test_swarm_r4_natuerlicher_estreito_debrief_inteiro_e_resumidor(conn):
    k = P._KORREKTUR_AKTIV
    # v10.3 só Nomen-Verb; v10.4 sem o canal (ver o teste da r3).
    assert "Rechtschreibung" in k and "Portugiesischen" not in k
    texto = P.build_system_prompt(conn, cenario_missao=_cenario())
    assert "GANZEN Mission" in texto and "kennst du ihn NICHT" in texto
    assert "nie für eine Bitte" in P.build_system_prompt(conn, topico_gramatica="genus")
    from tutor.memory import resumo
    assert "nur FRAGT" in resumo.INSTRUCAO and "WÖRTLICH so, wie ER" in resumo.INSTRUCAO


def test_v10_2_debriefing_recebe_as_frases_dele_da_missao(conn):
    """Swarm r4/r5: o debriefing só cobria o último turno (3/3 sondas)."""
    from tutor.session import aovivo
    from tutor.session.fronteira import MARCA_AQUECIMENTO_MISSAO_DE, MARCA_MISSAO_DE
    T = lambda s, x: SimpleNamespace(speaker=s, text_live=x)  # noqa: E731
    turns = [T("user", "Hallo"), T("tutor", MARCA_AQUECIMENTO_MISSAO_DE),
             T("user", "Ich habe gewartet für Sie"), T("tutor", "Aha."),
             T("user", "Gestern ich war da"), T("tutor", MARCA_MISSAO_DE + " Danke.")]
    nota = aovivo.nota_de_debriefing(turns)
    assert "1. „Ich habe gewartet für Sie“" in nota and "2. „Gestern ich war da“" in nota
    assert "Hallo" not in nota and "nicht vorlesen" in nota
    # v10.3 (r6: debriefing duplo 3/3): a nota complementa, sem nova pergunta.
    assert "NICHT besprochen" in nota and "keine neue Frage" in nota
    # Uma vez só: depois da resposta dela, ou numa reemissão da fala da marca.
    assert aovivo.nota_de_debriefing(turns + [T("tutor", "Kleine Korrektur")]) is None
    assert aovivo.nota_de_debriefing(turns + [T("tutor", MARCA_MISSAO_DE)]) is None
    assert aovivo.nota_de_debriefing(turns[:4]) is None
    texto = P.build_system_prompt(conn, cenario_missao=_cenario())
    assert "Notiz für die Lehrerin" in texto
