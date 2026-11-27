"""Bloco 15 — a legenda sai com o ÁUDIO, e o alemão não sai sem span.

### As duas coisas que estes testes guardam

**1. Legenda adiantada é roteiro, não legenda.** O texto chega do servidor
~1,2 s antes do som (é a mediana de `rede_e_modelo` na run 1). Uma tela que o
mostrasse na chegada faria o Bruno ler a frase antes de ela ser dita — e aí a
sessão mede leitura, não audição, sem que ninguém tenha ligado legenda nenhuma.

**2. O alemão não sai do processo sem span.** Até o bloco 14, o canal mandava o
texto de todo turno **sempre**, e o `?reveal=1` da GUI só decidia se o
JavaScript o desenhava. Uma aba aberta com reveal durante a conversa já era
legenda ao vivo, com a sessão gravada `legenda_ao_vivo = 0`. Cegar no navegador
é cegar tarde.

Nenhum destes testes toca em áudio de verdade: o `ContagemDeAudio` é um
contador de bytes, e é ele que a liberação consulta. Isso é o ponto — a
sincronia é aritmética sobre um número que o pipeline já mantinha desde o
C-F3-7, e não um relógio novo que alguém teve de ancorar.
"""

from __future__ import annotations

import pytest

from tutor.session import aovivo
from tutor.voice import bargein as bi
from tutor.voice.processors import TranscriptCollector


class _Canal:
    """Um canal de mentira que guarda o que recebeu. Não escreve arquivo."""

    def __init__(self):
        self.eventos: list[tuple[str, dict]] = []

    def __call__(self, tipo: str, **campos):
        self.eventos.append((tipo, campos))

    def de(self, tipo: str) -> list[dict]:
        return [c for t, c in self.eventos if t == tipo]


def _coletor(canal, *, ligada=False, sinais=None):
    return TranscriptCollector(canal=canal, legenda_ligada=lambda: ligada,
                               sinais=sinais)


# ======================================================= a legenda e o áudio
def test_o_texto_NAO_sai_antes_do_audio_que_o_carrega():
    """O teste central. Três fragmentos chegam de uma vez (é o que o servidor
    faz); só sai o que o áudio já tocou, e o resto espera."""
    canal = _Canal()
    c = _coletor(canal, ligada=True)
    c.add_bot_fragment("Guten ", 0)
    c.add_bot_fragment("Morgen ", 500)
    c.add_bot_fragment("Bruno", 1200)

    assert canal.de("legenda") == [], "saiu texto sem áudio nenhum ter tocado"

    c.liberar_ate(0)
    assert [e["texto"] for e in canal.de("legenda")] == ["Guten "]

    c.liberar_ate(600)
    assert [e["texto"] for e in canal.de("legenda")] == ["Guten ", "Morgen "]

    c.liberar_ate(5000)
    assert [e["texto"] for e in canal.de("legenda")] == \
        ["Guten ", "Morgen ", "Bruno"]


def test_a_liberacao_usa_a_MESMA_comparacao_do_truncamento():
    """`bi.truncar` sobrevive o fragmento carimbado EM `reproduzido_ms`
    (`<=`, não `<`) — o argumento está em `bargein.py:114-117`. A legenda tem
    de usar a mesma, senão a última palavra falada some da tela."""
    canal = _Canal()
    c = _coletor(canal, ligada=True)
    c.add_bot_fragment("exato", 1000)
    c.liberar_ate(1000)
    assert [e["texto"] for e in canal.de("legenda")] == ["exato"]


def test_o_primeiro_fragmento_NAO_continua_e_os_seguintes_SIM():
    """`continua` é o que faz a linha CRESCER em vez de piscar linha nova. Foi
    o medo de piscar que fez a legenda esperar o turno fechar — e esperar o
    fecho é o que a fazia chegar depois do som."""
    canal = _Canal()
    c = _coletor(canal, ligada=True)
    c.add_bot_fragment("a", 0)
    c.add_bot_fragment("b", 0)
    c.liberar_ate(0)
    assert [e["continua"] for e in canal.de("legenda")] == [False, True]


def test_o_adiantamento_e_MEDIDO_e_nao_estimado():
    """O número que a legenda sincronizada produz de graça: quanto o texto
    chegou antes do som. É a primeira medida direta do que o baseline de
    latência atribui a `rede_e_modelo`."""
    import time

    canal = _Canal()
    c = _coletor(canal, ligada=True)
    c.add_bot_fragment("Hallo", 0)
    time.sleep(0.02)
    c.liberar_ate(0)
    assert c.adiantamentos_ms and c.adiantamentos_ms[0] >= 15
    assert canal.de("legenda")[0]["adiantou_ms"] == c.adiantamentos_ms[0]


def test_cada_turno_novo_comeca_com_nada_liberado():
    canal = _Canal()
    c = _coletor(canal, ligada=True)
    c.add_bot_fragment("primeiro", 0)
    c.liberar_ate(0)
    c.flush_bot()
    c.add_bot_fragment("segundo", 0)
    c.liberar_ate(0)
    assert [e["texto"] for e in canal.de("legenda")] == ["primeiro", "segundo"]


# ================================================== o portão do alemão
def test_SEM_span_o_texto_do_turno_NAO_sai_do_processo():
    """O achado A desta rodada, fechado na origem. Antes, o texto ia sempre e o
    navegador é que cegava — ou seja, `/sessao?reveal=1` durante a conversa já
    era legenda ao vivo, com a sessão gravada `legenda_ao_vivo = 0`."""
    canal = _Canal()
    c = _coletor(canal, ligada=False)
    c.add_user("Ich habe gestern gearbeitet", raw=None)
    (evento,) = canal.de("turno")
    assert evento["texto"] is None
    assert evento["cego"] is True
    assert evento["n_palavras"] == 4, "a contagem continua saindo"


def test_COM_span_o_texto_sai():
    canal = _Canal()
    c = _coletor(canal, ligada=True)
    c.add_user("Ich habe gestern gearbeitet", raw=None)
    (evento,) = canal.de("turno")
    assert evento["texto"] == "Ich habe gestern gearbeitet"
    assert "cego" not in evento


def test_o_default_e_CEGO():
    """`legenda_ligada=None` é o caso das 13 sessões, e o caso seguro. Um
    default que deixasse passar faria toda sessão futura vazar alemão até
    alguém lembrar de ligar o portão."""
    canal = _Canal()
    c = TranscriptCollector(canal=canal)
    c.add_user("Guten Tag", raw=None)
    assert canal.de("turno")[0]["texto"] is None


def test_se_o_interruptor_LEVANTAR_o_portao_fecha():
    """Não dá para saber se a legenda está ligada = o alemão não sai. Engolir
    para o lado permissivo faria um erro no interruptor virar vazamento."""
    def _explode():
        raise RuntimeError("interruptor quebrado")

    canal = _Canal()
    c = TranscriptCollector(canal=canal, legenda_ligada=_explode)
    c.add_user("Guten Tag", raw=None)
    assert canal.de("turno")[0]["texto"] is None


# ============================================ os três emissores que faltavam
def test_a_marca_de_aquecimento_e_a_de_gramatica_sao_INDEPENDENTES():
    """Como em `fronteira.detectar`: achar uma e não a outra move uma fronteira
    só, e a que não foi achada continua `alvo`."""
    (tipo, campos), = aovivo.sinais_de("So, jetzt zum Grammatikblock. Aufgabe…")
    assert tipo == "marca" and campos["bloco"] == "aquecimento"
    (tipo, campos), = aovivo.sinais_de("Soweit der Grammatikblock.")
    assert tipo == "marca" and campos["bloco"] == "grammatik"
    assert aovivo.sinais_de("Wie geht es dir heute?") == []


def test_a_marca_e_achada_com_a_MESMA_normalizacao_do_lote_pos_sessao():
    """Importada, não copiada: duas grafias da mesma frase em dois arquivos é a
    maneira conhecida de o detector procurar o que ninguém mandou dizer."""
    assert aovivo.sinais_de("soweit der grammatikblock")
    assert aovivo.sinais_de("Soweit, der Grammatikblock!")


def test_a_tarefa_sai_com_o_IDX_e_o_texto_vai_pelo_portao():
    (tipo, campos), = aovivo.sinais_de("Aufgabe 3: Antrag. Welchen Artikel?")
    assert tipo == "tarefa"
    assert campos["idx"] == 3
    assert campos["texto"] == "Antrag"
    assert campos["ao_vivo"] is True


def test_o_sinal_de_tarefa_passa_pelo_portao_do_alemao():
    """`texto` é alemão e cai no mesmo portão do turno; `idx` não é alemão e
    sai sempre — saber que a tarefa 7 foi emitida não revela alvo nenhum."""
    canal = _Canal()
    c = _coletor(canal, ligada=False, sinais=aovivo.sinais_de)
    c.add_bot_fragment("Aufgabe 3: Antrag.", 0)
    c.flush_bot()
    (t,) = canal.de("tarefa")
    assert t["idx"] == 3 and t["texto"] is None and t["cego"] is True


def test_a_marca_sai_no_canal_quando_a_tutora_a_diz():
    canal = _Canal()
    c = _coletor(canal, ligada=False, sinais=aovivo.sinais_de)
    c.add_bot_fragment("Soweit der Grammatikblock.", 0)
    c.flush_bot()
    assert canal.de("marca")[0]["bloco"] == "grammatik"


def test_sinal_que_LEVANTA_nao_derruba_o_turno():
    """O turno é o produto; o sinal é dica de tela. Um erro na varredura não
    pode custar a conversa."""
    def _explode(_texto):
        raise RuntimeError("regex quebrado")

    canal = _Canal()
    c = _coletor(canal, ligada=True, sinais=_explode)
    c.add_bot_fragment("Guten Tag", 0)
    c.flush_bot()
    assert canal.de("turno"), "o turno sumiu por causa de um sinal"


def test_a_marca_e_procurada_no_texto_TRUNCADO():
    """Uma marca que ela ia dizer e não disse porque foi interrompida não foi
    dita — contá-la moveria a fronteira do bloco para um instante em que
    ninguém ouviu nada."""
    canal = _Canal()
    c = _coletor(canal, ligada=True, sinais=aovivo.sinais_de)
    c.add_bot_fragment("Soweit ", 0)
    c.add_bot_fragment("der Grammatikblock.", 5000)
    c.interromper(audio_reproduzido_ms=100, audio_recebido_ms=5000)
    assert canal.de("marca") == [], (
        "a marca foi contada a partir de fala que não saiu do fone")


# ====================================================== o bargein ao vivo
def test_o_bargein_efetivo_e_o_NAO_efetivo_saem_diferentes():
    """A diferença `vistos − efetivos` do F5.3.3, agora ao vivo: 21 vistos e 0
    efetivos em 13 sessões, e sem os dois números «não houve barge-in» e «o
    corte não disparou» são a mesma tela."""
    from pipecat.frames.frames import InterruptionFrame
    from pipecat.processors.frame_processor import FrameDirection
    import asyncio

    canal = _Canal()
    c = _coletor(canal, ligada=True)
    contagem = bi.ContagemDeAudio(sample_rate=24000)
    tap = bi.AudioReproduzidoTap(contagem, c, canal=canal)
    tap.push_frame = lambda *a, **k: asyncio.sleep(0)

    async def _roda():
        await tap.process_frame(InterruptionFrame(), FrameDirection.DOWNSTREAM)

    # Sem fala aberta: visto e NÃO efetivo.
    asyncio.run(_roda())
    assert canal.de("bargein")[-1]["efetivo"] is False

    # Com fala aberta: efetivo.
    c.add_bot_fragment("das ist eine lange Antwort", 0)
    asyncio.run(_roda())
    assert canal.de("bargein")[-1]["efetivo"] is True


def test_todos_os_tipos_emitidos_estao_na_lista_FECHADA():
    """`canal.TIPOS` é fechada porque a tela tem de saber desenhar cada um. Um
    tipo emitido e não declarado seria contado como perdido pelo canal — a tela
    dizendo «recebi algo que não sei mostrar»."""
    from tutor.session import canal as canal_mod

    canal = _Canal()
    c = _coletor(canal, ligada=True, sinais=aovivo.sinais_de)
    c.add_user("ja", raw=None)
    c.add_bot_fragment("Aufgabe 1: Erbse. Soweit der Grammatikblock.", 0)
    c.liberar_ate(0)
    c.flush_bot()
    emitidos = {t for t, _ in canal.eventos}
    assert emitidos <= set(canal_mod.TIPOS), emitidos - set(canal_mod.TIPOS)
    assert {"turno", "legenda", "tarefa", "marca"} <= emitidos
