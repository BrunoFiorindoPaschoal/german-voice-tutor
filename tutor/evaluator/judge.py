"""A engine 2 e o avaliador são a MESMA chamada. Isso é o I-1, não economia.

O §10 mediu, com o mesmo modelo e o mesmo áudio, 21 unidades de erro:

- obrigado a **emitir a transcrição verbatim** antes de julgar → **81,0%**;
- julgando direto do áudio, sem transcrever (a C5) → **14,3%**.

Então não faz sentido separar "transcrever" de "julgar" em duas chamadas: o que
ancora o juízo é a emissão da transcrição **no mesmo turno**. Separar em duas
chamadas produziria exatamente a C5 na segunda — o modelo julgaria sem ter
acabado de transcrever — e ainda gastaria o dobro da cota.

Por isso `transcript_verbatim` é o primeiro campo do schema: o modelo preenche
na ordem em que gera.

### Sobre a saída estruturada

Pedimos `response_schema=Veredito`. Isso reduz o JSON malformado, mas **não**
substitui a validação: o schema garante forma, não garante que
`transcript_verbatim` seja não-vazio nem que `evidence_de` exista de fato no
transcript. Quem recusa é `contract.parse`, e a tentativa recusada vai para
`evaluations` com `valid=0` e o motivo — falha de contrato é dado.
"""

from __future__ import annotations

import json
import pathlib
import time
from dataclasses import dataclass

from tutor.evaluator.contract import ContratoViolado, Veredito, parse
from tutor.evaluator.engines import EngineIndisponivel, e_cota

#: Instrução do avaliador. Em alemão porque o objeto é alemão — e porque pedir
#: em alemão que se preserve um erro alemão é menos ambíguo do que pedir em
#: português. A ordem das seções espelha a ordem dos campos do schema.
INSTRUCAO_BASE = """\
Du bekommst eine Audioaufnahme eines brasilianischen Deutschlernenden (B2, Ziel C1).

SCHRITT 1 — TRANSKRIBIEREN. Schreibe zuerst `transcript_verbatim`: WÖRTLICH, auf
Deutsch, ohne jede Korrektur. Übernimm jeden grammatikalischen Fehler exakt so,
wie er gesprochen wurde — falsche Artikel, falsche Kasusendungen, falsche
Adjektivdeklination, falsche Wortstellung, falsche Präpositionen. Schreibe
Häsitationen (ähm, äh), Wiederholungen und Selbstkorrekturen mit. Wenn du nichts
Verständliches hörst, schreibe trotzdem, was du hörst — niemals leer.

SCHRITT 2 — ERST DANN BEURTEILEN. Alle weiteren Felder beziehen sich
ausschließlich auf den Text, den du gerade geschrieben hast. `evidence_de` MUSS
ein wörtlicher Ausschnitt aus `transcript_verbatim` sein, nicht deine korrigierte
Fassung. Ohne Ausschnitt keinen Fehler melden.

Kategorien (geschlossene Liste, nichts anderes ist erlaubt):
- Präzision: adjektivdeklination, genus, kasus_rektion, wechselpraeposition,
  praepositionalverb, verbstellung, konjunktiv, genitiv
- Natürlichkeit: kollokation, modalpartikel, konnektor, register, nominalstil,
  wortstellung_information
- Flüssigkeit: lexikalische_luecke, umschreibung, lusismus

`lusismus` ist für Interferenz aus dem Portugiesischen. `modalpartikel` hat hohe
Priorität: fehlende Modalpartikeln (doch, ja, mal, halt, eben, wohl, eigentlich,
denn) sind für C1 ein echter Befund, kein Detail.

Beurteile NICHT die Aussprache. Was wie ein Aussprachefehler aussieht, ist an
dieser Stelle nicht entscheidbar und wird woanders behandelt.

SO SCHNEIDEST DU `evidence_de` ZU. Der Ausschnitt muss alles enthalten, was die
korrigierte Form BESTIMMT — sonst ist der Fehler nicht nachprüfbar.
- Bei adjektivdeklination, genus, kasus_rektion, wechselpraeposition und
  genitiv: das SUBSTANTIV gehört dazu, auch wenn der Fehler am Artikel oder am
  Adjektiv sitzt. «ich versuche diese» ist KEIN gültiger Ausschnitt für eine
  Endung an `dies-`: welche Endung richtig ist, hängt an dem Substantiv, das
  danach kommt, und das steht da nicht.
- Bei praepositionalverb und kasus_rektion: das regierende VERB gehört dazu.
- Weniger als vier Wörter reicht fast nie. Nimm lieber den ganzen Satz.

`correction_de` ist die richtige deutsche FORM, sonst nichts. Keine Erklärung,
keine Klammer, kein Kommentar, kein «(Hals is masculine, correct)». Wenn nach
dem Transkribieren gar kein Fehler übrig bleibt, dann melde den Fehler NICHT —
ein Eintrag, dessen Korrektur mit dem Ausschnitt identisch ist, ist kein Fehler.
"""

INSTRUCAO_ALVOS = """\

ZIELWÖRTER dieser Stunde. Sag mir, welche davon der Lernende SELBST benutzt hat.
Deutsch flektiert: `Krankenkasse` zählt auch als `Krankenkassen` oder `der
Krankenkasse`. Was du nicht im Transkript findest, meldest du nicht.

`evidence_de` ist der GANZE SATZ aus `transcript_verbatim`, in dem das Wort
vorkommt — wörtlich abgeschrieben, mit allen Fehlern und Häsitationen, nicht nur
das Zielwort allein. Gibt es keinen ganzen Satz (der Lernende zählt die Wörter
nur auf, oder er bricht ab), dann schreibe genau die Wortfolge ab, die um das
Zielwort herum tatsächlich dasteht. Ein Ausschnitt, der nur aus dem Zielwort
besteht, beweist nichts: er könnte auch bloß das Wort sein, das in dieser Liste
steht:
{alvos}
"""

#: Reforço na 2ª tentativa. Só se a 1ª violar o contrato — o §9 pede retry, e
#: retry com a MESMA instrução é repetir o experimento esperando outro resultado.
REFORCO = """\

ACHTUNG: Der vorherige Versuch war ungültig ({motivo}).
`transcript_verbatim` ist PFLICHT und darf nicht leer sein. Schreibe es zuerst,
bevor du irgendetwas beurteilst.
"""


@dataclass(frozen=True)
class Julgamento:
    veredito: Veredito | None
    model: str
    raw_json: str
    valid: bool
    retries: int
    validation_error: str | None


def montar_instrucao(alvos: list[str], motivo: str | None = None) -> str:
    texto = INSTRUCAO_BASE
    if alvos:
        texto += INSTRUCAO_ALVOS.format(alvos="\n".join(f"- {a}" for a in alvos))
    if motivo:
        texto += REFORCO.format(motivo=motivo)
    return texto


def julgar(
    audio: pathlib.Path,
    key: str,
    *,
    models: list[str],
    alvos: list[str],
    max_tentativas: int = 2,
) -> Julgamento:
    """Uma chamada por segmento: transcreve verbatim E julga, no mesmo turno.

    `models` é [primário, fallback]. A degradação acontece por **cota**, que é
    por modelo — não por qualidade. Os dois são `*-flash-lite` e mediram o mesmo
    81,0%.
    """
    from google import genai
    from google.genai import types

    cliente = genai.Client(api_key=key)
    bruto = audio.read_bytes()
    parte = types.Part.from_bytes(data=bruto, mime_type="audio/wav")

    motivo: str | None = None
    ultimo_raw = ""
    ultimo_model = models[0]
    ultimo_erro: str | None = None

    for tentativa in range(max_tentativas):
        instrucao = montar_instrucao(alvos, motivo)
        resposta = None

        for i, model in enumerate(models):
            try:
                resposta = cliente.models.generate_content(
                    model=model,
                    contents=[instrucao, parte],
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        response_mime_type="application/json",
                        response_schema=Veredito,
                    ),
                )
                ultimo_model = model
                break
            except BaseException as exc:  # noqa: BLE001
                if e_cota(exc) and i + 1 < len(models):
                    continue      # cota é POR MODELO: degrada e segue
                if i + 1 < len(models):
                    continue
                raise EngineIndisponivel(f"Gemini: {type(exc).__name__}") from exc

        ultimo_raw = (resposta.text or "").strip() if resposta else ""
        try:
            veredito = parse(json.loads(ultimo_raw))
        except (ContratoViolado, json.JSONDecodeError, ValueError) as exc:
            ultimo_erro = str(exc)[:500]
            motivo = ultimo_erro
            # Pausa curta antes do retry: o §9 pede nova tentativa, não rajada.
            if tentativa + 1 < max_tentativas:
                time.sleep(2)
            continue
        else:
            return Julgamento(
                veredito=veredito, model=ultimo_model, raw_json=ultimo_raw,
                valid=True, retries=tentativa, validation_error=None,
            )

    # Esgotou. Vai para `evaluations` com valid=0 e o motivo — e nenhuma linha
    # de `error_events` nasce dele. Um JSON sem transcrição não é um veredito
    # ruim: não é um veredito.
    return Julgamento(
        veredito=None, model=ultimo_model, raw_json=ultimo_raw,
        valid=False, retries=max_tentativas - 1, validation_error=ultimo_erro,
    )
