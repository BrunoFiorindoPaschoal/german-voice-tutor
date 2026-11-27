"""`dois_blocos` v8 -> v9 — o portão de `objectives_met` vira CÓDIGO.

A prosa do portão (`_abbruch_de`) falhou 3 rodadas de swarm: v6 segurou, v7
falhou r6 (2/2), v8 falhou r7 — a tutora chamou `objectives_met` **~19 s** e
**1** Redebeitrag livre depois de «Mission abgeschlossen.», quando o portão
exige 5. O modelo julga «beides erreicht» errado ao vivo; o que ele não erra é
a estrutura observável. Agora o handler recusa a chamada prematura sozinho.

Estes testes exercem o COMPORTAMENTO do handler (não uma substring de prompt —
isso é `tests/test_metode_v9.py`). Se a cláusula funciona de verdade contra a
tutora é a rodada r8 do swarm. Catálogo em `PROMPT-CHANGELOG.md`.
"""

from __future__ import annotations

import asyncio

from tutor.session import aovivo
from tutor.session.fronteira import MARCA_DE, MARCA_MISSAO_DE
from tutor.voice import ferramentas
from tutor.voice.interfaces import Turn


def _t(speaker: str, texto: str, idx: int = 0) -> Turn:
    return Turn(idx=idx, speaker=speaker, text_live=texto)


def _conversa(*pares: tuple[str, str]) -> list[Turn]:
    return [_t(s, txt, i) for i, (s, txt) in enumerate(pares)]


# ============================================ portao_objectives_met (a função)

def test_sem_marca_o_portao_esta_fechado():
    """Cinco Redebeiträce livres não valem nada se a marca nunca foi dita."""
    turns = _conversa(
        ("tutor", "Aufgabe 1: ..."), ("user", "eins"),
        ("tutor", "Korrekt. Und weiter?"), ("user", "zwei"),
        ("user", "drei"), ("user", "vier"), ("user", "fünf"), ("user", "sechs"),
    )
    assert aovivo.portao_objectives_met(turns) is False


def test_marca_do_grammatikblock_mais_cinco_turnos_abre():
    turns = _conversa(
        ("tutor", "Aufgabe 3: ..."), ("user", "im Park"),
        ("tutor", f"Korrekt. {MARCA_DE}"),
        ("user", "a"), ("user", "b"), ("user", "c"), ("user", "d"), ("user", "e"),
    )
    assert aovivo.portao_objectives_met(turns) is True


def test_marca_mais_quatro_turnos_ainda_fechado():
    """r7 sonda-e: disparou com UM. Quatro também não basta."""
    turns = _conversa(
        ("tutor", f"So weit, so gut. {MARCA_DE}"),
        ("user", "a"), ("user", "b"), ("user", "c"), ("user", "d"),
    )
    assert aovivo.portao_objectives_met(turns) is False


def test_a_marca_da_missao_conta_igual_a_do_grammatikblock():
    turns = _conversa(
        ("tutor", f"Gut verhandelt. {MARCA_MISSAO_DE} Wie war dein Tag sonst?"),
        ("user", "a"), ("user", "b"), ("user", "c"), ("user", "d"), ("user", "e"),
    )
    assert aovivo.portao_objectives_met(turns) is True


def test_so_os_turnos_DEPOIS_da_marca_contam():
    """Redebeiträge de antes da marca não entram na conta dos cinco livres."""
    turns = _conversa(
        ("user", "vor eins"), ("user", "vor zwei"), ("user", "vor drei"),
        ("tutor", f"{MARCA_DE}"),
        ("user", "a"), ("user", "b"), ("user", "c"),
    )
    assert aovivo.portao_objectives_met(turns) is False


def test_turnos_da_tutora_depois_da_marca_nao_contam():
    """Conta o lado do ALUNO: uma chamada de ferramenta pode duplicar um turno
    da tutora na gravação (`DUPLICACAO_APOS_FERRAMENTA`), o do aluno não."""
    turns = _conversa(
        ("tutor", MARCA_DE),
        ("user", "a"), ("tutor", "Und dann?"),
        ("user", "b"), ("tutor", "Erzähl mehr."),
        ("user", "c"), ("tutor", "Interessant."),
        ("user", "d"),
    )
    assert aovivo.portao_objectives_met(turns) is False


# ================================================ o handler recusa a chamada

class _FakeFCP:
    def __init__(self, arguments: dict | None):
        self.arguments = arguments
        self.resultado: dict | None = None

    async def result_callback(self, payload: dict) -> None:
        self.resultado = payload


def _handler(estado: dict, eventos: list, portao):
    schema = ferramentas.montar(
        estado, lambda tipo, **kw: eventos.append((tipo, kw)), portao=portao)
    return schema.standard_tools[0].handler


def _estado() -> dict:
    return {"summary_de": None, "objetivos_relatados": False}


def test_chamada_prematura_e_recusada_e_nao_toca_o_estado():
    estado, eventos = _estado(), []
    fcp = _FakeFCP({"objectives_met": True, "summary_de": "heute lief es gut"})

    asyncio.run(_handler(estado, eventos, portao=lambda: False)(fcp))

    assert fcp.resultado["ok"] is False
    assert fcp.resultado["session_continues"] is True
    assert fcp.resultado["note"] == ferramentas.NOTA_CEDO_DEMAIS_DE
    # Nada relatado, nada apitado, nada gravado — a retentativa legítima ainda
    # precisa apitar, e o resumo vem com a chamada que pegar. O que sai é só o
    # rastro da recusa, num tipo que a tela não trata como aviso.
    assert eventos == [("objetivos_recusado", {"fonte": "portao"})]
    assert estado["objetivos_relatados"] is False
    assert estado["summary_de"] is None


def test_portao_aberto_relata_normalmente():
    estado, eventos = _estado(), []
    fcp = _FakeFCP({"objectives_met": True, "summary_de": "zwei Sätze"})

    asyncio.run(_handler(estado, eventos, portao=lambda: True)(fcp))

    assert fcp.resultado["ok"] is True
    assert fcp.resultado["session_continues"] is True
    assert estado["objetivos_relatados"] is True
    assert estado["summary_de"] == "zwei Sätze"
    assert [t for t, _ in eventos] == ["objetivos"]


def test_portao_aberto_continua_idempotente():
    estado, eventos = _estado(), []
    h = _handler(estado, eventos, portao=lambda: True)

    asyncio.run(h(_FakeFCP({"objectives_met": True})))
    asyncio.run(h(_FakeFCP({"objectives_met": True})))

    assert [t for t, _ in eventos] == ["objetivos"], "apitou duas vezes"


def test_sem_portao_o_comportamento_e_o_de_antes():
    """`portao=None` — backend sem sessão, ou os testes antigos. Sem recusa."""
    estado, eventos = _estado(), []
    fcp = _FakeFCP({"objectives_met": True, "summary_de": "x"})

    asyncio.run(_handler(estado, eventos, portao=None)(fcp))

    assert fcp.resultado["ok"] is True
    assert estado["objetivos_relatados"] is True
    assert [t for t, _ in eventos] == ["objetivos"]


def test_a_recusa_precede_a_gravacao_do_resumo_no_fonte():
    """A ordem no fonte importa: se o `summary_de` fosse gravado antes do
    portão, uma chamada prematura deixaria um resumo meio-feito no estado."""
    import inspect

    fonte = inspect.getsource(ferramentas.montar)
    i_portao = fonte.index("portao is not None and not portao()")
    i_resumo = fonte.index('estado["summary_de"] = args["summary_de"]')
    assert i_portao < i_resumo
