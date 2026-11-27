"""Memória de continuidade: resumo por sessão + dossiê vivo (migration 0069).

No fim de cada sessão, UMA chamada ao Gemini lê o transcript ao vivo
(`session_turns.text_live`, os dois lados) e o dossiê anterior, e devolve:

- `detalhado`: o que a próxima sessão precisa saber da última — temas, o que
  ele contou (nomes, datas, planos), erros corrigidos, ganchos em aberto;
- `kurz`: a mesma sessão em 2-3 frases (vira o resumo da penúltima);
- `linha`: uma linha (vira o resumo da antepenúltima);
- `dossie`: o dossiê anterior reescrito com o que esta sessão trouxe.

`contexto()` monta o que o prompt da sessão seguinte recebe.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
import sqlite3

from pydantic import BaseModel

from tutor.state.db import now

#: Abaixo disto a sessão não tem conteúdo que valha um resumo (e uma chamada).
MIN_FALAS_DO_ALUNO = 3

INSTRUCAO = """\
Du bist das Gedächtnis einer Deutschlehrerin. Unten steht das Transkript \
einer Unterrichtsstunde mit ihrem Schüler (Bruno, Brasilianer, B2→C1). \
"Er" sind Brunos Beiträge, "Sie" die der Lehrerin. Das Transkript kommt aus \
automatischer Spracherkennung: kleine Erkennungsfehler sind möglich.

Schreib auf Deutsch, knapp und sachlich, in der dritten Person über Bruno. \
Nimm NUR auf, was im Transkript steht — nichts erfinden, nichts ergänzen. \
Was die Lehrerin über ihn behauptet und er nicht bestätigt, ist KEIN Fakt. \
Was er nur FRAGT («Weißt du noch, mein Projekt bei X?») und die Lehrerin \
nicht kennt, ist ebenfalls KEIN Fakt — es sei denn, er erzählt es danach \
selbst als Tatsache. Keine Ursache, kein Zusammenhang und kein Zeitraum, den \
er nicht selbst genannt hat; «am Wochenende» bleibt «am Wochenende». \
Erzählt er etwas, worauf die Lehrerin nicht geantwortet hat, nimmst du es \
nur auf, wenn er es später wiederholt. \
Zeitangaben machst du absolut, mit dem Datum der Stunde (unten): nicht \
"nächsten Freitag", sondern "Fr., 24.10.2026"; Vergangenes formulierst du \
als vergangen. Daten schreibst du als TT.MM.JJJJ OHNE Wochentag, mit dem \
Jahr der Stunde (oder einem späteren). Wörter wie "heute", "morgen", \
"nächste Woche", "am Montag" stehen NIE allein in deinem Text. Ein Datum \
schreibst du NUR, wenn er den Tag genannt hat oder er sich eindeutig ergibt; \
sonst mit Bezug auf die Stunde: „am Sonntag nach der Stunde vom 05.11.2026", \
„am Wochenende vor der Stunde vom 05.11.2026".Rubriken ohne Inhalt lässt du ganz weg, \
statt "keine" zu schreiben.

Gab es eine Mission (ein Rollenspiel), steht sie NICHT im Transkript, \
sondern unten in einem eigenen Block mit seinen Übungssätzen. Diese Sätze \
sind Fiktion: NICHTS daraus ist Brunos Leben — keine Wohnung, kein Haustier, \
kein Handwerker, keine Einigung. Daraus nimmst du nur seine Fehler.

Offene Fäden: Ein Termin vor dem Datum der Stunde ist VORBEI — dann ist \
nicht der Termin offen, sondern die Frage, wie er gelaufen ist (falls er es \
nicht schon erzählt hat). Hat er das Ergebnis erzählt, ist der Faden \
erledigt.

Fehler: Die Lehrerin irrt sich manchmal. Du nimmst eine Korrektur NUR auf, \
wenn Brunos Form wirklich falsch war und die Korrektur wirklich richtig ist \
— prüf das selbst. Korrekturen, die selbst falsch sind, bei denen falsch \
und richtig gleich lauten oder die sie zurückgenommen hat, lässt du weg. \
Ebenso weg: Rechtschreibung, Groß-/Kleinschreibung, Getrennt- und \
Zusammenschreibung («Lösungsräume Theorie» → «Lösungsräumetheorie» ist \
KEIN Fehler: er spricht, das Transkript schreibt), Stil, eine andere Zeit \
oder ein anderes Verb, wenn Brunos Satz auch so richtig war — als Fehler \
zählen nur Verbstellung, Kasus/Artikel/Genus/Adjektivendung, \
Perfekt/Partizip/Konjugation, Präposition, falsches oder nicht existierendes \
Wort, eindeutig falsche Zeit, falsche Nomen-Verb-Verbindung. \
Fehler stehen NUR in den Feldern "fehler" und "wiederkehrend", nie in \
"detalhado", "kurz", "linha" oder "dossie". "falsch" ist das falsche Stück \
WÖRTLICH so, wie ER es gesagt hat (2–6 Wörter, aus seiner Zeile kopiert) — \
nie eine Form, die nur die Lehrerin gesagt hat.

Felder:
- detalhado: Stichpunkte für die nächste Stunde. (1) Worüber ihr gesprochen \
habt. (2) Was er Neues aus seinem Leben erzählt hat — Namen, Orte, Termine, \
Pläne, konkret. (3) Offene Fäden: was er vorhat oder was noch aussteht und \
wonach man nächstes Mal fragen sollte. (4) Falls es einen Grammatikblock \
oder eine Mission gab: Thema und wie es lief. Höchstens ca. 150 Wörter.
- fehler: die wichtigsten Fehler dieser Stunde, die die Lehrerin korrigiert \
hat (höchstens 6), je {falsch, richtig}, nach den Regeln unter "Fehler".
- kurz: dieselbe Stunde in 2–3 Sätzen (Themen + wichtigster offener Faden).
- linha: dieselbe Stunde in EINER Zeile.
- dossie: das BISHERIGE Dossier (unten), aktualisiert: was er heute über sich \
erzählt hat, ergänzen; was er korrigiert oder widerrufen hat, ändern; \
Erledigtes (ein Termin, der vorbei ist) entsprechend umformulieren. Behalte \
alles Bisherige, was nicht widerlegt ist. Stichpunkte, höchstens ca. 180 \
Wörter. Kein Fakt ohne Grundlage im Transkript oder im bisherigen Dossier. \
OHNE die Zeile "Wiederkehrende Fehler" — die steht im Feld "wiederkehrend".
- wiederkehrend: die Fehlermuster für das Dossier, je {muster, beispiel} \
(«Verb an 2. Stelle nach Zeitangabe», „Gestern ich habe"): die bisherigen \
aus der Zeile "Wiederkehrende Fehler" des Dossiers plus die von heute; ein \
Muster fällt nur weg, wenn er es mehrere Stunden lang richtig gemacht hat. \
"beispiel" ist wörtlich ein falsches Stück von ihm (heute oder aus dem \
bisherigen Dossier).
"""


class Fehler(BaseModel):
    falsch: str
    richtig: str


class Muster(BaseModel):
    muster: str
    beispiel: str


class Resumo(BaseModel):
    detalhado: str
    kurz: str
    linha: str
    dossie: str
    fehler: list[Fehler] = []
    wiederkehrend: list[Muster] = []


MISSAO_NO_TRANSCRIPT = "(Hier lief die Mission — ein Rollenspiel; seine Sätze stehen unten.)"


def transcript_de(con: sqlite3.Connection, session_id: int) -> tuple[str, int]:
    """O transcript ao vivo como texto, e quantas falas do aluno ele tem.

    A missão (role-play) sai do corpo: só as frases DELE vão num bloco à parte,
    rotulado ficção. Swarm r5: com as linhas só marcadas `[Rollenspiel]`, o
    resumidor pôs «hat einen kleinen Hund» e o Handwerker no dossiê (2/3).
    """
    rows = con.execute(
        "SELECT speaker, text_live FROM session_turns WHERE session_id=? "
        "AND text_live IS NOT NULL AND trim(text_live) != '' ORDER BY idx",
        (session_id,)).fetchall()
    from tutor.session.fronteira import MARCA_AQUECIMENTO_MISSAO_DE, MARCA_MISSAO_DE
    linhas, missao, na_missao = [], [], False
    for r in rows:
        texto, dele = r["text_live"].strip(), r["speaker"] == "user"
        if not dele and MARCA_AQUECIMENTO_MISSAO_DE in texto:
            na_missao = True
            linhas.append(MISSAO_NO_TRANSCRIPT)
        if na_missao:
            if dele:
                missao.append(f"- {texto}")
        else:
            linhas.append(f"{'Er' if dele else 'Sie'}: {texto}")
        if not dele and MARCA_MISSAO_DE in texto:
            na_missao = False
    if missao:
        linhas += ["", "## Seine Übungssätze aus der Mission (Fiktion — nur für "
                       "Fehler, NICHTS davon ist sein Leben)", *missao]
    return "\n".join(linhas), sum(r["speaker"] == "user" for r in rows)


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^\wäöüß]+", " ", s.lower()).split())


def verificar(r: Resumo, falas_dele: str, dossie_antes: str) -> Resumo:
    """Só fica o erro cujo «falsch» ele DISSE, e que difere do «richtig».

    Swarm r5: correção falsa da tutora virou erro dele («hilft mich», que ele
    nunca disse). O que o modelo afirma sobre a fala dele, o código confere.
    """
    dele, antes = _norm(falas_dele), _norm(dossie_antes)
    # Sem espaço: «Lösungsräume Theorie» × «Lösungsräumetheorie» é só
    # escrita (sessão 1), e escrita não se ouve.
    fehler = [f for f in r.fehler
              if _norm(f.falsch) and _norm(f.falsch) in dele
              and _norm(f.falsch).replace(" ", "") != _norm(f.richtig).replace(" ", "")]
    muster = [m for m in r.wiederkehrend
              if _norm(m.beispiel) and (_norm(m.beispiel) in dele
                                        or _norm(m.beispiel) in antes)]
    detalhado, dossie = r.detalhado.strip(), "\n".join(
        l for l in r.dossie.strip().splitlines()
        if not l.lstrip("-* ").startswith("Wiederkehrende Fehler"))
    if fehler:
        detalhado += "\n- Korrigierte Fehler: " + "; ".join(
            f"„{f.falsch}“ → „{f.richtig}“" for f in fehler)
    if muster:
        dossie += "\n- Wiederkehrende Fehler: " + "; ".join(
            f"{m.muster} („{m.beispiel}“)" for m in muster)
    return r.model_copy(update={"detalhado": detalhado, "dossie": dossie,
                                "fehler": fehler, "wiederkehrend": muster})


def dossie_atual(con: sqlite3.Connection, antes_de: int | None = None) -> str:
    sql, args = "SELECT texto_de FROM dossie", ()
    if antes_de is not None:
        sql, args = sql + " WHERE session_id < ?", (antes_de,)
    row = con.execute(sql + " ORDER BY session_id DESC LIMIT 1", args).fetchone()
    return row["texto_de"] if row else ""


def chamar(transcript: str, dossie: str, key: str, *, models: list[str],
           data: str = "") -> tuple[Resumo, str]:
    """A chamada. Mesmo padrão de fallback de modelo do avaliador."""
    from google import genai
    from google.genai import types

    cliente = genai.Client(api_key=key)
    ultimo: BaseException | None = None
    for model in models:
        try:
            r = cliente.models.generate_content(
                model=model,
                contents=[INSTRUCAO, f"## Datum der Stunde\n{data or 'unbekannt'}",
                          "## Bisheriges Dossier\n" + (dossie or "(noch leer — erste Stunde)"),
                          "## Transkript\n" + transcript],
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_schema=Resumo,
                ),
            )
            return Resumo.model_validate(json.loads((r.text or "{}").strip())), model
        except BaseException as exc:  # noqa: BLE001
            ultimo = exc
            continue
    raise RuntimeError(f"resumo indisponível: {type(ultimo).__name__}: {ultimo}")


def gravar(con: sqlite3.Connection, session_id: int, r: Resumo, model: str | None,
           sdir: pathlib.Path | None = None) -> None:
    with con:
        con.execute(
            "INSERT OR REPLACE INTO session_summaries "
            "(session_id, detalhado_de, kurz_de, linha_de, model, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (session_id, r.detalhado, r.kurz, r.linha, model, now()))
        con.execute(
            "INSERT OR REPLACE INTO dossie (session_id, texto_de, created_at) "
            "VALUES (?,?,?)", (session_id, r.dossie, now()))
    if sdir is not None and sdir.is_dir():
        (sdir / "memoria.md").write_text(
            f"# Memória da sessão {session_id}\n\n## Detalhado\n{r.detalhado}\n\n"
            f"## Kurz\n{r.kurz}\n\n## Linha\n{r.linha}\n\n## Dossiê\n{r.dossie}\n",
            encoding="utf-8")


def resumir(con: sqlite3.Connection, session_id: int, *, api_key: str,
            models: list[str], sdir: pathlib.Path | None = None) -> Resumo | None:
    """Resume a sessão e atualiza o dossiê. **Gasta 1 chamada.**

    Devolve `None` (sem chamar a API) quando a sessão é curta demais.
    """
    texto, n_aluno = transcript_de(con, session_id)
    if n_aluno < MIN_FALAS_DO_ALUNO:
        return None
    row = con.execute("SELECT started_at FROM sessions WHERE id=?",
                      (session_id,)).fetchone()
    antes = dossie_atual(con, antes_de=session_id)
    r, model = chamar(texto, antes, api_key,
                      models=models, data=_data_de(row["started_at"]) if row else "")
    dele = "\n".join(t["text_live"] for t in con.execute(
        "SELECT text_live FROM session_turns WHERE session_id=? AND speaker='user' "
        "AND text_live IS NOT NULL", (session_id,)))
    r = verificar(r, dele, antes)
    gravar(con, session_id, r, model, sdir)
    return r


def resumir_com_settings(con: sqlite3.Connection, session_id: int, settings,
                         sdir: pathlib.Path | None = None) -> Resumo | None:
    """O que os fins de sessão chamam: chave e modelos vêm da config."""
    from tutor.evaluator.runner import _chave, _modelos
    return resumir(con, session_id,
                   api_key=_chave(settings.gemini_api_key, "GEMINI_API_KEY"),
                   models=_modelos(settings), sdir=sdir)


_WOCHENTAG = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag",
              "Samstag", "Sonntag")


def _data_de(started_at: str) -> str:
    """«Dienstag, 20.10.2026» — o modelo erra dia da semana se tiver de calcular."""
    try:
        d = dt.date.fromisoformat(started_at[:10])
    except ValueError:
        return started_at[:10]
    return f"{_WOCHENTAG[d.weekday()]}, {d:%d.%m.%Y}"


def _quando(started_at: str, hoje: dt.date) -> str:
    try:
        dias = (hoje - dt.date.fromisoformat(started_at[:10])).days
    except ValueError:
        return "Datum unbekannt"
    return {0: "heute", 1: "gestern"}.get(dias, f"vor {dias} Tagen")


def contexto(con: sqlite3.Connection, hoje: dt.date | None = None) -> dict:
    """Dossiê atual + as 3 últimas sessões resumidas, da mais nova à mais velha.

    `{"dossie": str, "sessoes": [{"quando", "texto"}, ...]}` — a 1ª traz o
    detalhado, a 2ª o kurz, a 3ª a linha.
    """
    # shortcut: `TUTOR_HOJE` só é posto pelo `sandbox start --hoje` (dias virtuais).
    hoje = hoje or dt.date.fromisoformat(os.environ.get("TUTOR_HOJE") or dt.date.today().isoformat())
    rows = con.execute(
        "SELECT s.started_at, m.detalhado_de, m.kurz_de, m.linha_de "
        "FROM session_summaries m JOIN sessions s ON s.id = m.session_id "
        "ORDER BY m.session_id DESC LIMIT 3").fetchall()
    campos = ("detalhado_de", "kurz_de", "linha_de")
    return {
        "hoje": _data_de(hoje.isoformat()),
        "dossie": dossie_atual(con),
        "sessoes": [{"quando": _quando(r["started_at"], hoje), "texto": r[c]}
                    for r, c in zip(rows, campos)],
    }
