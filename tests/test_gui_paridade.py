"""Bloco 18 — paridade: a GUI não ganha comportamento que o CLI não tenha.

### A regra deste arquivo

Toda ação da tela é um comando que já existe, e o CLI continua inteiro. O que
se testa aqui não é «a página responde» — é que ela **não decide sozinha**:

- a fila é somente leitura, e a decisão continua no terminal;
- o botão que gasta cota carrega o número no rótulo e é recusado se a tela
  envelheceu;
- o inventário de `congelados.py` aparece ANTES, com as linhas de cada
  dependente;
- o transcript continua cego por default.
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.state import db
from tutor.ui import read, servidor

RAIZ = pathlib.Path(__file__).resolve().parent.parent
BANCO_REAL = RAIZ / "data" / "tutor.db"

precisa_do_banco = pytest.mark.skipif(
    not BANCO_REAL.exists(), reason="exige o banco real")


@pytest.fixture()
def con():
    if not BANCO_REAL.exists():
        pytest.skip("sem banco real")
    c = db.connect(BANCO_REAL)
    c.execute("PRAGMA query_only = ON")
    yield c
    c.close()


@pytest.fixture(autouse=True)
def sem_processo(monkeypatch, tmp_path):
    # O `Popen` é falso, mas o `open(log, "w")` é de verdade: sem isto, cada
    # rodada da suíte zerava `data/gui/avaliacao.log` (sessão 23).
    monkeypatch.setattr(servidor, "_log_do_lancamento",
                        lambda qual: tmp_path / f"{qual}.log")
    servidor._PROCESSO["popen"] = None
    yield
    servidor._PROCESSO["popen"] = None


# ------------------------------------------------------------------ a fila
@precisa_do_banco
# ------------------------------------------------------------- o transcript
@precisa_do_banco
def test_o_historico_com_alemao_ESCONDIDO_nao_mostra_o_texto(con):
    """`?reveal=0` esconde o alemão de verdade: a página diz que escondeu e
    nenhuma fala sai no HTML."""
    sid = read.sessoes(con)[-1]["id"]
    linhas = [l for l in read.transcript(con, sid, True)
              if len(l["text_live"]) > 30]
    if not linhas:
        pytest.skip("sessão sem fala longa")
    html = servidor._pagina_html("/historico", con, False,
                                 {"sessao": [str(sid)]})
    assert "German hidden" in html
    assert linhas[0]["text_live"] not in html


@precisa_do_banco
def test_o_transcript_mostra_o_que_ela_IA_dizer_quando_cortou(con):
    """Sem o descartado ao lado, um turno truncado é indistinguível de um bug
    de transcrição — foi assim que o C-F3-7 nasceu."""
    sess = [s["id"] for s in read.sessoes(con)]
    for sid in reversed(sess):
        linhas = read.transcript(con, sid, True)
        if any(l["interrompida"] for l in linhas):
            html = servidor._pagina_html("/transcript", con, True,
                                         {"sessao": [str(sid)]})
            assert "she was going to say" in html
            return
    pytest.skip("nenhuma sessão com barge-in efetivo no banco")


# ------------------------------------------------- o botão que gasta cota
@precisa_do_banco
def test_o_orcamento_NAO_chama_API_e_traz_os_dois_provedores(con):
    """`orcar()` corta o áudio e conta. É o mesmo caminho do `--dry-run`, e é o
    número que tem de aparecer antes de qualquer botão que gaste."""
    # A sessão precisa ter `vad_segments`: é deles que `segments.cortar()` tira
    # os cortes, e é o número de cortes que vira chamada de Groq. As 16 e 17,
    # reconstruídas do canal, NÃO têm — o Silero rodava ao vivo (D-4) e morreu
    # com o processo. Ver o teste logo abaixo, que fixa esse fato.
    com_vad = {r[0] for r in con.execute(
        "SELECT DISTINCT session_id FROM vad_segments")}
    sess = [s for s in read.sessoes(con)
            if (s["duration_s"] or 0) > 60 and s["id"] in com_vad]
    o = servidor.orcar_avaliacao(sess[-1]["id"])
    assert o["chamadas_gemini"] > 0 and o["chamadas_groq"] > 0
    assert o["chamadas_total"] == o["chamadas_gemini"] + o["chamadas_groq"]
    assert o["congelados"], "o inventário de congelados.py não veio"
    nomes = {c["nome"] for c in o["congelados"]}
    assert "anki_write_queue" in nomes and "lt_matches" in nomes


@precisa_do_banco
def test_o_botao_de_avaliar_e_RECUSADO_se_a_tela_envelheceu(con):
    """Autorizar um gasto olhando um número velho é autorizar outro gasto."""
    sid = con.execute("SELECT max(session_id) FROM vad_segments").fetchone()[0]
    if sid is None:
        pytest.skip("nenhuma sessão com vad_segments")
    r = servidor.lancar_avaliacao(sid, chamadas_vistas=1)
    assert r["lancou"] is False
    assert "Reload the page" in r["motivo"]


@precisa_do_banco
def test_o_numero_de_chamadas_vai_DENTRO_do_botao(con):
    """§E: anunciada antes, com os dois provedores somados. Dentro do botão, e
    não numa nota de rodapé que ninguém lê antes de clicar."""
    from tutor.ui import app
    pend = [s["id"] for s in read.sessoes(con)
            if s["status"] == "completed" and (s["duration_s"] or 0) > 60]
    if not pend:
        pytest.skip("nada pendente de avaliação")
    painel = app.painel_de_avaliacao(con, pend[-1])

    # F6.28 — duas afirmações, porque o painel tem dois estados legítimos e
    # antes só um estava testado. A sessão pendente pode ser NÃO avaliável (sem
    # `vad_segments`: reconstruída do canal, ou o Silero não rodou). Aí o
    # invariante muda de sinal e fica mais importante: **não pode haver botão
    # nenhum**. Foi um botão oferecido sobre «0 chamadas» que marcou as sessões
    # 16 e 17 como `evaluated` sem medir nada.
    if "be reviewed" in painel:
        assert "<button" not in painel, (
            "a tela ofereceu avaliar uma sessão que não tem o que medir")
        assert "no recorded speech" in painel, "e não disse por quê"
        return

    n = servidor.orcar_avaliacao(pend[-1])["chamadas_total"]
    botao = painel.split("<button")[1].split("</button>")[0]
    assert f"({n} requests)" in botao
    assert f'name="chamadas" value="{n}"' in painel


def test_avaliar_NAO_roda_com_outro_processo_vivo(monkeypatch):
    """Um processo por vez: avaliar durante uma sessão disputaria CPU com o
    pipeline de voz."""
    class _P:
        pid = 1
        def poll(self):
            return None
        def kill(self):
            pass

    servidor._PROCESSO["popen"] = _P()
    r = servidor.lancar_avaliacao(13, chamadas_vistas=66)
    assert r["lancou"] is False and "Something else is running" in r["motivo"]
