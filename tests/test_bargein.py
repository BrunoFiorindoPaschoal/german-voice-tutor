"""F3.4 — barge-in e o C-F3-7. Sem hardware, sem rede, sem cota.

O que estes testes guardam é uma afirmação sobre o produto, não sobre código:
**o Bruno nunca é avaliado por uma frase que não ouviu.** Os dois caminhos que
a quebram são silenciosos — um é a ordem dos processors no pipeline, o outro é
o texto adiantado do servidor — e nenhum dos dois levanta exceção.
"""

from __future__ import annotations

import inspect

from tutor.voice import bargein as bi
from tutor.voice.processors import TranscriptCollector

TAXA = 24000


def _ms_para_bytes(ms: int, taxa: int = TAXA) -> int:
    return int(ms * taxa / 1000) * 2


# ------------------------------------------------------------ a conta de duração

def test_duracao_de_pcm_mono_16bit():
    assert bi.duracao_ms(_ms_para_bytes(1000), TAXA) == 1000
    assert bi.duracao_ms(_ms_para_bytes(250), TAXA) == 250


def test_taxa_zero_NAO_divide_por_zero():
    """Acontece antes do primeiro frame de áudio: ninguém sabe a taxa ainda."""
    assert bi.duracao_ms(9999, 0) == 0


# ------------------------------------------------------------------ o corte em si

def _frags(*pares: tuple[str, int]) -> list[bi.Fragmento]:
    return [bi.Fragmento(texto=t, audio_recebido_ms=ms) for t, ms in pares]


def test_o_texto_depois_do_ponto_de_corte_NAO_e_falado():
    frags = _frags(("Guten ", 0), ("Tag, ", 200), ("wie ", 600), ("geht's?", 900))
    c = bi.truncar(frags, audio_reproduzido_ms=600, audio_recebido_ms=1200)
    assert c.falado == "Guten Tag, wie "
    assert c.nao_falado == "geht's?"
    assert c.houve_corte


def test_fala_NAO_interrompida_nao_perde_o_ultimo_fragmento():
    """O corte é `>`, não `>=`. Com `>=` toda fala perderia a última palavra.

    O caso é real: numa fala que termina sozinha os dois relógios convergem, e
    o último fragmento tem carimbo exatamente igual ao reproduzido.
    """
    frags = _frags(("Alles ", 0), ("klar", 800))
    c = bi.truncar(frags, audio_reproduzido_ms=800, audio_recebido_ms=800)
    assert c.falado == "Alles klar"
    assert c.nao_falado == ""
    assert not c.houve_corte


def test_interrupcao_no_comeco_deixa_o_texto_TODO_como_nao_falado():
    frags = _frags(("Ich ", 50), ("wollte ", 300))
    c = bi.truncar(frags, audio_reproduzido_ms=0, audio_recebido_ms=500)
    assert c.falado == ""
    assert c.nao_falado == "Ich wollte "


def test_o_ponto_do_corte_VIAJA_no_resultado():
    """C-F3-7 pede o ponto registrado. Um corte sem o ponto não é auditável."""
    c = bi.truncar(_frags(("a", 0)), audio_reproduzido_ms=120, audio_recebido_ms=900)
    assert c.audio_reproduzido_ms == 120
    assert c.audio_recebido_ms == 900


# ------------------------------------------------- o coletor, ponta a ponta

def test_o_turno_gravado_e_o_FALADO_e_o_resto_fica_ao_lado():
    c = TranscriptCollector(t0=0.0)
    c.add_bot_fragment("Und ", 0)
    c.add_bot_fragment("was ", 400)
    c.add_bot_fragment("meinst du damit?", 1500)

    ev = c.interromper(audio_reproduzido_ms=400, audio_recebido_ms=2000)

    turnos = c.turns()
    assert len(turnos) == 1
    t = turnos[0]
    assert t.speaker == "tutor"
    assert t.text_live == "Und was "
    assert t.texto_nao_falado == "meinst du damit?"
    assert t.interrompida
    assert t.audio_reproduzido_ms == 400
    assert t.audio_recebido_ms == 2000
    assert ev is not None and ev.palavras_nao_faladas == 3


def test_interrupcao_com_a_tutora_CALADA_nao_e_anomalia():
    """O servidor a emite quando o Bruno fala sobre o silêncio. Não vira turno."""
    c = TranscriptCollector(t0=0.0)
    assert c.interromper(audio_reproduzido_ms=0, audio_recebido_ms=0) is None
    assert c.turns() == []
    assert c.barge_ins == []


def test_sem_relogio_de_audio_NADA_e_truncado():
    """O default de `audio_recebido_ms` é 0, e o efeito tem de ser inércia.

    É o que mantém as Fases 1 e 2 e um `AssembledBackend` futuro funcionando
    sem contagem: sem relógio, nenhum fragmento fica depois do ponto de corte.
    """
    c = TranscriptCollector(t0=0.0)
    c.add_bot_fragment("Hallo")
    c.add_bot_fragment(" Bruno")
    c.interromper(audio_reproduzido_ms=0, audio_recebido_ms=0)
    assert c.turns()[0].text_live == "Hallo Bruno"
    assert c.turns()[0].texto_nao_falado == ""


def test_fala_normal_nao_e_marcada_como_interrompida():
    c = TranscriptCollector(t0=0.0)
    c.add_bot_fragment("Genau.", 0)
    c.flush_bot()
    t = c.turns()[0]
    assert not t.interrompida
    assert t.texto_nao_falado is None
    assert t.audio_reproduzido_ms is None


def test_a_contagem_e_ZERADA_na_interrupcao():
    """Sem zerar, o áudio descartado desalinharia os dois relógios PARA SEMPRE.

    `reproduzido` ficaria atrás de `recebido` pelo tamanho do descarte, e todo
    turno seguinte seria truncado por um corte que já aconteceu.
    """
    cont = bi.ContagemDeAudio(sample_rate=TAXA)
    cont.recebido_bytes = _ms_para_bytes(2000)
    cont.reproduzido_bytes = _ms_para_bytes(500)
    assert cont.recebido_ms() == 2000 and cont.reproduzido_ms() == 500
    cont.zerar()
    assert cont.recebido_ms() == 0 and cont.reproduzido_ms() == 0


# ------------------------------------------------- a ORDEM do pipeline (C-F3-7)

def _ordem_do_pipeline() -> list[str]:
    """Os elementos do `Pipeline([...])`, na ordem, SEM os comentários.

    Ler o texto cru não serve: os comentários deste pipeline citam os nomes dos
    processors (é metade do valor deles), e um `str.index` acharia a citação
    antes do elemento. Aqui cada linha é reduzida ao identificador.
    """
    from tutor.voice import live_backend

    fonte = inspect.getsource(live_backend.LiveApiBackend.converse)
    corpo = fonte[fonte.index("pipeline = Pipeline(["):]
    corpo = corpo[: corpo.index("])")]
    ordem = []
    for linha in corpo.splitlines()[1:]:
        linha = linha.split("#")[0].strip()
        if not linha:
            continue
        ordem.append(linha.rstrip(","))
    return ordem


def test_o_audio_buffer_fica_DEPOIS_do_transport_output():
    """A garantia do C-F3-7 no lado do áudio é POSIÇÃO, não código.

    O `BaseOutputTransport` só empurra adiante o frame que o
    `write_audio_frame` aceitou (`base_output.py:906-915`), e numa interrupção
    a fila é esvaziada antes de ser escrita (`:551-571`). Com o `audio_buffer`
    depois dele, o `bot_raw.wav` só tem o que tocou.

    Mover o `audio_buffer` para cima é a coisa mais natural do mundo a fazer
    ("quero gravar o que o modelo gerou") e grava a resposta interrompida
    inteira, sem erro nenhum. Este teste é o que impede.
    """
    ordem = _ordem_do_pipeline()
    assert ordem.index("transport.output()") < ordem.index("audio_buffer")


def test_o_tap_do_audio_REPRODUZIDO_fica_depois_do_transport_output():
    """Antes dele, o tap contaria a intenção — e a diferença é o corte inteiro."""
    ordem = _ordem_do_pipeline()
    assert ordem.index("transport.output()") < ordem.index("audio_reproduzido")


def test_o_tap_do_audio_RECEBIDO_fica_antes_do_tap_de_texto():
    """É o que dá sentido ao carimbo do fragmento.

    Se o texto fosse carimbado antes de o áudio que o precede ser contado, o
    carimbo ficaria sistematicamente baixo demais e o corte preservaria texto
    não falado — justo o que o C-F3-7 proíbe.
    """
    ordem = _ordem_do_pipeline()
    assert ordem.index("audio_recebido") < ordem.index("bot_tap")


# ------------------------------------------------------ ida e volta no banco

def test_o_corte_sobrevive_ao_banco(tmp_path):
    """A coluna existe e o texto não falado NÃO vai para `text_live`."""
    import pathlib

    from tutor.session import persist
    from tutor.state.db import connect, migrate
    from tutor.voice.interfaces import ConversationRecord, Turn

    con = connect(tmp_path / "t.db")
    migrate(con, pathlib.Path("migrations"))
    sid = persist.create_session(
        con, backend="gemini_live", model="m")

    rec = ConversationRecord(
        backend="gemini_live", model="m", started_at="2026-08-06T00:00:00",
        duration_s=10, user_audio_path=tmp_path / "u.wav",
        turns=[Turn(idx=0, speaker="tutor", text_live="Und was ",
                    started_ms=0, ended_ms=400, interrompida=True,
                    audio_reproduzido_ms=400, audio_recebido_ms=2000,
                    texto_nao_falado="meinst du damit?")],
    )
    persist.save_turns_and_segments(con, sid, rec)
    con.commit()

    r = con.execute(
        "SELECT text_live, interrompida, audio_reproduzido_ms, "
        "audio_recebido_ms, texto_nao_falado FROM session_turns "
        "WHERE session_id=?", (sid,)).fetchone()
    assert r["text_live"] == "Und was "
    assert "meinst" not in r["text_live"]
    assert r["interrompida"] == 1
    assert r["audio_reproduzido_ms"] == 400
    assert r["texto_nao_falado"] == "meinst du damit?"
