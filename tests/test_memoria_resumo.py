"""Memória 0069: resumo por sessão + dossiê, e o que chega ao prompt."""

from __future__ import annotations

import datetime as dt
import pathlib

import pytest

from tutor.memory import resumo
from tutor.planner import prompt as P
from tutor.state import db

MIGRATIONS = pathlib.Path(__file__).resolve().parents[1] / "migrations"


@pytest.fixture()
def conn(tmp_path):
    con = db.connect(tmp_path / "t.db")
    db.migrate(con, MIGRATIONS)
    return con


def _sessao(con, dia: str, falas: list[tuple[str, str]]) -> int:
    sid = con.execute(
        "INSERT INTO sessions (started_at, agenda, status) VALUES (?, '{}', 'completed')",
        (dia,)).lastrowid
    for i, (quem, texto) in enumerate(falas):
        con.execute("INSERT INTO session_turns (session_id, idx, speaker, text_live, "
                    "created_at) VALUES (?,?,?,?,?)", (sid, i, quem, texto, dia))
    con.commit()
    return sid


def _r(n: int) -> resumo.Resumo:
    return resumo.Resumo(detalhado=f"det{n}", kurz=f"kurz{n}", linha=f"linha{n}",
                         dossie=f"dossie{n}")


def test_transcript_rotula_os_dois_lados_e_conta_o_aluno(conn):
    sid = _sessao(conn, "2026-10-01T10:00:00",
                  [("tutor", "Hallo"), ("user", "Ich habe gegangen"), ("tutor", " ")])
    texto, n = resumo.transcript_de(conn, sid)
    assert texto == "Sie: Hallo\nEr: Ich habe gegangen"
    assert n == 1


def test_sessao_curta_nao_chama_a_api(conn, monkeypatch):
    sid = _sessao(conn, "2026-10-01T10:00:00", [("user", "Hallo")])
    monkeypatch.setattr(resumo, "chamar", lambda *a, **k: pytest.fail("chamou"))
    assert resumo.resumir(conn, sid, api_key="k", models=["m"]) is None


def test_resumir_passa_o_dossie_ANTERIOR_e_grava(conn, monkeypatch, tmp_path):
    falas = [("user", "Satz")] * resumo.MIN_FALAS_DO_ALUNO
    s1 = _sessao(conn, "2026-10-01T10:00:00", falas)
    s2 = _sessao(conn, "2026-10-03T10:00:00", falas)
    resumo.gravar(conn, s1, _r(1), "m")
    vistos = []

    def falso(transcript, dossie, key, *, models, data=""):
        assert data.endswith(".10.2026") and "," in data
        vistos.append(dossie)
        return _r(2), "m"

    monkeypatch.setattr(resumo, "chamar", falso)
    resumo.resumir(conn, s2, api_key="k", models=["m"], sdir=tmp_path)
    assert vistos == ["dossie1"]
    assert resumo.dossie_atual(conn) == "dossie2"
    assert "det2" in (tmp_path / "memoria.md").read_text(encoding="utf-8")
    # Refazer a sessão 1 depois NÃO lê o dossiê da 2 (que é posterior).
    resumo.resumir(conn, s1, api_key="k", models=["m"])
    assert vistos[-1] == ""


def test_contexto_tres_niveis_do_mais_novo_ao_mais_velho(conn):
    for i, dia in enumerate(("2026-10-01", "2026-10-05", "2026-10-08", "2026-10-09"), 1):
        sid = _sessao(conn, dia + "T10:00:00", [])
        resumo.gravar(conn, sid, _r(i), "m")
    ctx = resumo.contexto(conn, hoje=dt.date(2026, 10, 10))
    assert ctx["dossie"] == "dossie4"
    assert [s["texto"] for s in ctx["sessoes"]] == ["det4", "kurz3", "linha2"]
    assert [s["quando"] for s in ctx["sessoes"]] == ["gestern", "vor 2 Tagen", "vor 5 Tagen"]


def test_prompt_com_memoria_retoma_a_ultima_sessao(conn):
    sid = _sessao(conn, "2026-10-01T10:00:00", [])
    resumo.gravar(conn, sid, _r(1), "m")
    texto = P.build_system_prompt(conn, contexto=resumo.contexto(conn))
    assert "## Dein Gedächtnis" in texto and "det1" in texto and "dossie1" in texto
    assert "anknüpfst" in texto
    assert "Erfinde keine gemeinsame" in texto


def test_prompt_sem_memoria_e_primeira_stunde(conn):
    texto = P.build_system_prompt(conn, contexto=resumo.contexto(conn))
    assert "## Dein Gedächtnis" not in texto
    assert "erste Stunde" in texto


def test_missao_sai_do_transcript_e_so_as_frases_dele_ficam_a_parte(conn):
    """Swarm r2/r5: o role-play virou biografia, mesmo marcado [Rollenspiel]."""
    from tutor.session.fronteira import MARCA_AQUECIMENTO_MISSAO_DE, MARCA_MISSAO_DE
    sid = _sessao(conn, "2026-10-01T10:00:00", [
        ("user", "Ich war joggen"), ("tutor", MARCA_AQUECIMENTO_MISSAO_DE),
        ("tutor", "Ich bin Ihr Vermieter."),
        ("user", "Die Heizung ist kaputt"), ("tutor", MARCA_MISSAO_DE + " Danke."),
        ("tutor", "Kleine Korrektur: …"), ("user", "Gut")])
    texto, n = resumo.transcript_de(conn, sid)
    assert n == 3 and "Vermieter" not in texto
    corpo, bloco = texto.split("## Seine Übungssätze")
    assert corpo.splitlines()[:4] == [
        "Er: Ich war joggen", resumo.MISSAO_NO_TRANSCRIPT,
        "Sie: Kleine Korrektur: …", "Er: Gut"]
    assert "Heizung" not in corpo and "- Die Heizung ist kaputt" in bloco


def test_erro_so_fica_se_ele_disse_o_falsch(conn):
    """Swarm r5: a correção falsa «hilft mich» (ele disse «hilft mir») virou erro dele."""
    r = resumo.Resumo(
        detalhado="Themen.", kurz="k", linha="l",
        dossie="- Wohnt in München\n- Wiederkehrende Fehler: inventado",
        fehler=[resumo.Fehler(falsch="hilft mich", richtig="hilft mir"),
                resumo.Fehler(falsch="mit uns", richtig="mit uns"),
                resumo.Fehler(falsch="Gestern ich habe", richtig="Gestern habe ich")],
        wiederkehrend=[resumo.Muster(muster="Verb 2", beispiel="gestern ich habe"),
                       resumo.Muster(muster="Kasus", beispiel="mit die Kollegen"),
                       resumo.Muster(muster="erfunden", beispiel="ich bin gegangen worden")])
    v = resumo.verificar(r, "Das hilft mir. Gestern, ich habe mit uns gearbeitet.",
                         "- Wiederkehrende Fehler: Kasus („mit die Kollegen“)")
    assert [f.falsch for f in v.fehler] == ["Gestern ich habe"]
    assert [m.muster for m in v.wiederkehrend] == ["Verb 2", "Kasus"]
    assert "hilft mich" not in v.detalhado and "„Gestern ich habe“" in v.detalhado
    assert "inventado" not in v.dossie and "Kasus („mit die Kollegen“)" in v.dossie


def test_escrita_de_palavra_composta_nao_e_erro():
    """Sessões 1 e 2: «Lösungsräume Theorie» → «Lösungsräumetheorie» virou erro
    corrigido e voltou como «das hatten wir schon». Escrita não se ouve."""
    r = resumo.Resumo(
        detalhado="Themen.", kurz="k", linha="l", dossie="",
        fehler=[resumo.Fehler(falsch="mit Lösungsräume Theorie",
                              richtig="mit Lösungsräumetheorie"),
                resumo.Fehler(falsch="in der Lernstuhl", richtig="am Lehrstuhl")],
        wiederkehrend=[])
    v = resumo.verificar(r, "Ich arbeite mit Lösungsräume Theorie in der Lernstuhl.", "")
    assert [f.falsch for f in v.fehler] == ["in der Lernstuhl"]


def test_prompt_sabe_a_data_de_hoje(conn):
    sid = _sessao(conn, "2026-10-01T10:00:00", [])
    resumo.gravar(conn, sid, _r(1), "m")
    ctx = resumo.contexto(conn, hoje=dt.date(2026, 10, 21))
    texto = P.build_system_prompt(conn, contexto=ctx)
    assert "Heute ist Mittwoch, 21.10.2026." in texto
