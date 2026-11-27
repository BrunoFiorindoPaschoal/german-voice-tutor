"""Sandbox — o protocolo de turno entre o aluno simulado e o processo da sessão.

Molde: `tests/test_legenda_ao_vivo.py`. As invariantes são as mesmas do
interruptor de legenda, mais uma que só existe aqui: a resposta é **pareada com
o pedido**, porque este canal é request/response e o de lá é mão única.
"""

from __future__ import annotations

import asyncio

import pytest

from tutor.session import turno as T


@pytest.fixture()
def sdir(tmp_path):
    d = tmp_path / "00023"
    d.mkdir()
    return d


# ------------------------------------------------------------------ o `seq`
def test_o_seq_e_monotonico_e_nunca_reinicia(sdir):
    c = T.caminho_controle(sdir)
    assert [T.pedir(c, "eins"), T.pedir(c, "zwei"), T.pedir(c, "drei")] == [1, 2, 3]


def test_o_seq_de_abertura_nunca_colide_com_um_pedido(sdir):
    """A abertura não responde a pedido nenhum, então vai com 0 — e `pedir()`
    começa em 1 justamente para que 0 não possa ser produzido por engano."""
    c = T.caminho_controle(sdir)
    assert T.SEQ_ABERTURA == 0
    assert T.pedir(c, "x") == 1


def test_releitura_do_mesmo_seq_NAO_injeta_o_turno_duas_vezes(sdir):
    """Na legenda, agir duas vezes daria um span a mais. Aqui dá **um turno a
    mais para a tutora e cota gasta em dobro** — o erro é caro, não estético."""
    ditos = []

    async def _falar(texto):
        ditos.append(texto)
        return T.Resposta(seq=-1, texto=f"antwort auf {texto}")

    cond = T.Condutor(sdir, max_turnos=10, falar=_falar)
    T.pedir(T.caminho_controle(sdir), "Guten Tag")

    asyncio.run(_tres_voltas(cond))
    assert ditos == ["Guten Tag"], "o mesmo pedido foi atendido mais de uma vez"


async def _tres_voltas(cond):
    for _ in range(3):
        await cond.sincronizar()


# ------------------------------------------------- o pareamento da resposta
def test_uma_resposta_do_turno_ANTERIOR_nao_satisfaz_o_say_corrente(sdir):
    """A invariante que este módulo tem e a legenda não.

    Sem ela, uma resposta atrasada do turno anterior satisfaria o `say`
    seguinte, e o aluno simulado leria a fala errada como se fosse a resposta à sua —
    sem erro nenhum, e com a conversa inteira deslocada de um turno a partir
    dali.
    """
    r = T.caminho_resposta(sdir)
    T.responder(r, T.Resposta(seq=4, texto="a resposta do turno 4"))

    # o `say` do turno 5 não pode aceitá-la
    assert T.esperar_resposta(r, 5, timeout_s=0.25, poll_s=0.05) is None
    # e o do turno 4 aceita
    assert T.esperar_resposta(r, 4, timeout_s=0.25, poll_s=0.05).texto \
        == "a resposta do turno 4"


def test_o_condutor_carimba_a_resposta_com_o_seq_do_pedido(sdir):
    async def _falar(texto):
        return T.Resposta(seq=-999, texto="Und dann?")   # seq errado de propósito

    cond = T.Condutor(sdir, max_turnos=10, falar=_falar)
    seq = T.pedir(T.caminho_controle(sdir), "Ich war im Büro")
    asyncio.run(cond.sincronizar())

    r = T.ler_resposta(T.caminho_resposta(sdir))
    assert r.seq == seq, "quem carimba o pareamento é o Condutor, não o backend"
    assert r.texto == "Und dann?"


# ------------------------------------------------------- leitura ilegível
def test_controle_ilegivel_e_CONTADO_e_nao_para_o_laco(sdir):
    """Um `except: pass` aqui faria o protocolo parar em silêncio — o 12º item
    do placar com outra roupa."""
    c = T.caminho_controle(sdir)
    c.write_text("{isto não é json", encoding="utf-8")

    cond = T.Condutor(sdir, max_turnos=10, falar=None)
    assert asyncio.run(cond.sincronizar()) is False
    assert cond.n_ilegiveis == 1
    assert "não é um pedido legível" in cond.primeiro_motivo
    assert cond.resumo()["ilegiveis"] == 1

    # e o laço segue funcionando quando o arquivo volta a ser legível
    ditos = []

    async def _falar(texto):
        ditos.append(texto)
        return T.Resposta(seq=-1, texto="ok")

    cond._falar = _falar
    T.pedir(c, "Guten Tag")
    asyncio.run(cond.sincronizar())
    assert ditos == ["Guten Tag"]


def test_ausencia_de_arquivo_nao_e_ilegivel(sdir):
    """Ausência de pedido não é pedido — nem é falha de leitura."""
    cond = T.Condutor(sdir, max_turnos=10, falar=None)
    assert asyncio.run(cond.sincronizar()) is False
    assert cond.n_ilegiveis == 0


def test_acao_desconhecida_vira_RESPOSTA_de_erro_e_nao_silencio(sdir):
    c = T.caminho_controle(sdir)
    c.write_text('{"texto": "x", "seq": 1, "acao": "explodir"}', encoding="utf-8")

    cond = T.Condutor(sdir, max_turnos=10, falar=None)
    asyncio.run(cond.sincronizar())

    r = T.ler_resposta(T.caminho_resposta(sdir))
    assert r.estado == "erro" and "explodir" in r.detalhe


def test_pedir_recusa_acao_desconhecida_do_lado_de_ca(sdir):
    with pytest.raises(ValueError):
        T.pedir(T.caminho_controle(sdir), "x", acao="explodir")


# ------------------------------------------------------------ o teto e o fim
def test_o_teto_de_turnos_RECUSA_de_verdade_e_diz_por_que(sdir):
    """Orçamento que só existe num aviso impresso não é orçamento.

    E a recusa é resposta, não silêncio: o aluno simulado precisa saber por que parou
    para encerrar em vez de insistir — insistir custa cota.
    """
    async def _falar(texto):
        return T.Resposta(seq=-1, texto="ja")

    cond = T.Condutor(sdir, max_turnos=2, falar=_falar)
    c, rc = T.caminho_controle(sdir), T.caminho_resposta(sdir)

    for i in range(3):
        seq = T.pedir(c, f"turno {i}")
        asyncio.run(cond.sincronizar())
        r = T.ler_resposta(rc)
        assert r.seq == seq
        if i < 2:
            assert r.estado == "ok"
        else:
            assert r.estado == "erro"
            assert "teto de 2 turnos" in r.detalhe
            assert "sandbox end" in r.detalhe
    assert cond.turnos_usados == 2, "o turno recusado não pode ser cobrado"


def test_o_fim_vai_pelo_MESMO_arquivo_e_pelo_mesmo_seq(sdir):
    """Não é sinal: `parada` é estado de processo e `pedir_fim()` só funciona de
    dentro. E usar o mesmo `seq` é o que impede o `end` de correr com um `say`
    em voo."""
    chamou = []
    cond = T.Condutor(sdir, max_turnos=10, falar=None,
                      encerrar=lambda: chamou.append(True))

    seq = T.pedir(T.caminho_controle(sdir), "", acao="encerrar")
    asyncio.run(cond.sincronizar())

    assert chamou == [True]
    assert cond.fim_pedido is True
    assert T.ler_resposta(T.caminho_resposta(sdir)).seq == seq


def test_descartar_obsoletos_impede_o_encerrar_de_outra_sessao(sdir):
    """`sandbox seed --force` reusa `sessions/00023/`, e o `turno.control` que
    sobrou lá diz `{"acao": "encerrar", "seq": 11}`. Sem apagar, a primeira
    `sincronizar()` executa o `encerrar` velho — matou a abertura de duas sondas
    do swarm de 2026-09-08, uma cota de kickoff cada.
    """
    chamou = []
    T.pedir(T.caminho_controle(sdir), "", acao="encerrar")
    for _ in range(10):
        T.pedir(T.caminho_controle(sdir), "x")
    T.responder(T.caminho_resposta(sdir), T.Resposta(seq=11, texto="velho"))

    T.descartar_obsoletos(sdir)

    assert not T.caminho_controle(sdir).exists()
    assert not T.caminho_resposta(sdir).exists()

    cond = T.Condutor(sdir, max_turnos=10, falar=None,
                      encerrar=lambda: chamou.append(True))
    asyncio.run(cond.sincronizar())        # nada para atender
    assert chamou == [] and cond.fim_pedido is False

    # idempotente — chamar sem arquivo nenhum não levanta
    T.descartar_obsoletos(sdir)


def test_falha_de_UM_turno_nao_derruba_a_sessao(sdir):
    """A conversa inteira vale mais que um turno perdido."""
    async def _falar(texto):
        raise RuntimeError("o websocket caiu")

    cond = T.Condutor(sdir, max_turnos=10, falar=_falar)
    T.pedir(T.caminho_controle(sdir), "x")
    asyncio.run(cond.sincronizar())

    r = T.ler_resposta(T.caminho_resposta(sdir))
    assert r.estado == "erro" and "websocket caiu" in r.detalhe


# ------------------------------------------------------------ a espera do say
def test_esperar_para_na_hora_quando_o_processo_MORRE(sdir):
    """«Morreu» e «demorou» são a mesma tela e exigem ações opostas.

    Sem o predicado, o `say` queimaria os 90 s inteiros contra um processo que
    já não existe.
    """
    import time
    t0 = time.monotonic()
    r = T.esperar_resposta(T.caminho_resposta(sdir), 1,
                           timeout_s=30.0, vivo=lambda: False, poll_s=0.05)
    assert r is None
    assert time.monotonic() - t0 < 2.0, "esperou o timeout inteiro"


def test_a_escrita_e_atomica(sdir):
    """`os.replace`, porque o outro lado lê a cada 100 ms e meio JSON viraria
    «ilegível» — o protocolo falhando exatamente quando foi usado."""
    fonte = (T.__file__ and open(T.__file__, encoding="utf-8").read())
    assert "os.replace(temp, caminho)" in fonte
    # e nada escreve direto no destino
    assert "caminho.write_text(" not in fonte


def test_os_numeros_nao_calibrados_estao_declarados():
    """Constante sem medição tem de dizer que não foi medida."""
    fonte = open(T.__file__, encoding="utf-8").read()
    for nome in ("POLL_S", "TIMEOUT_RESPOSTA_S"):
        i = fonte.index(f"{nome} = ")
        assert "NAO_CALIBRADO" in fonte[max(0, i - 1400):i], (
            f"{nome} não declara que não é calibrado")
