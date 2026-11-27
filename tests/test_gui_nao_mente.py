"""Bloco 19 — que a tela não vire o 13º item do placar.

### O que separa este arquivo dos outros

Os outros testam que a tela **funciona**. Este testa que ela **não mente**, que
é outra coisa e é a que este projeto já pagou caro para aprender: o 11º item do
placar é uma view que devolvia zero linhas sem erro, com dez testes verdes,
porque os dez olhavam nome de coluna.

As quatro afirmações aqui:

1. **toda rota de dados devolve DADO** contra o banco real, iterada do
   dicionário — nunca de uma lista escrita à mão que envelhece;
2. **todo número renderizado tem legenda ao lado**, varrendo o template;
3. **falha do canal vira NÚMERO na tela**, nunca `warning` engolido;
4. **os três estados existem em cada componente**, e nenhum deles é a tela em
   branco.

Nenhuma delas passa por acaso: cada uma tem um controle que falharia se o teste
estivesse medindo outra coisa.
"""

from __future__ import annotations

import json
import pathlib
import re
import threading
import urllib.request

import pytest

from tutor.session import canal as canal_mod
from tutor.state import db
from tutor.ui import app, dashboard, estilo, servidor

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGR = RAIZ / "migrations"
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


# ============================================ 1. toda rota devolve DADO
@precisa_do_banco
@pytest.mark.parametrize("rota", sorted(servidor.ROTAS_DE_DADOS))
def test_toda_rota_de_dados_devolve_conteudo(rota):
    """Iterada do dicionário: rota nova sem cobertura é impossível por
    construção. (O gêmeo deste teste mora em `test_gui_servidor.py` e faz a
    requisição por HTTP; aqui a chamada é direta, para que uma falha de rede
    local não se disfarce de falha de dado.)"""
    con = db.connect(BANCO_REAL)
    con.execute("PRAGMA query_only = ON")
    try:
        dado = servidor.ROTAS_DE_DADOS[rota](con, False)
    finally:
        con.close()
    assert dado, f"{rota} devolveu vazio"
    if isinstance(dado, list):
        assert len(dado) > 0
    else:
        assert any(v not in (None, [], {}, "") for v in dado.values())


@precisa_do_banco
@pytest.mark.parametrize("caminho", [p for p, _ in app.PAGINAS])
def test_toda_pagina_renderiza_contra_o_banco_real(con, caminho):
    html = servidor._pagina_html(caminho, con, False, {})
    assert html and "<html" in html.lower()
    # Uma página que renderiza um traço em tudo passaria no teste acima. O que
    # ela não pode é sair sem nenhum conteúdo próprio além do esqueleto.
    corpo = html.split("</style>")[-1]
    assert len(corpo) > 800, f"{caminho} saiu com esqueleto e quase nada"


# ==================================== 2. todo número tem legenda ao lado
#: As classes que marcam «isto é um número que alguém vai citar». `.num` é a
#: única que o sistema visual define para número grande; se aparecer uma
#: segunda, ela entra aqui — e o teste abaixo é o que faz alguém lembrar.
_NUMERO = re.compile(r'class="num[ "]')

#: O que conta como legenda ao lado: a caixa amarela (`.legenda`), a linha de
#: denominador (`.den`) ou o selo de `n`. Não é qualquer texto próximo — é uma
#: das três formas que o projeto já usa para dizer «leia antes de citar».
_LEGENDA = re.compile(r'class="(legenda|den|n1)[ "]|class="den mono"')


@precisa_do_banco
@pytest.mark.parametrize("caminho", [p for p, _ in app.PAGINAS])
def test_todo_numero_renderizado_tem_legenda_ao_lado(con, caminho):
    """C-F4-3 estendido à GUI inteira, e varrido do template.

    O contrato original derruba a página quando um dos SEIS eixos vem sem
    legenda. Este teste é mais largo e mais burro de propósito: ele exige que
    **todo cartão que carrega um `.num`** tenha, dentro dele, uma das formas de
    legenda. Um número solto numa tela é a coisa que este projeto passou cinco
    fases descobrindo que envelhece separada do que descreve.
    """
    html = servidor._pagina_html(caminho, con, False, {})
    # Cada `<div class="cartao">…</div>` é uma unidade. O recorte é grosseiro
    # (não há parser de HTML aqui de propósito: um parser esconderia o
    # problema atrás de uma dependência) e por isso o teste olha a janela de
    # texto ao redor de cada número.
    for m in _NUMERO.finditer(html):
        janela = html[m.start():m.start() + 1200]
        assert _LEGENDA.search(janela), (
            f"{caminho}: número sem legenda ao lado em "
            f"…{html[max(0, m.start() - 120):m.start() + 200]}…")


def test_o_controle_do_teste_acima_PEGA_um_numero_pelado():
    """Se o teste de cima passasse com qualquer HTML, ele não testaria nada."""
    pelado = '<div class="cartao"><div class="num">42</div></div>'
    m = _NUMERO.search(pelado)
    assert m and not _LEGENDA.search(pelado[m.start():])


# ================================= 3. falha do canal vira NÚMERO na tela
def test_o_canal_conta_a_propria_falha_e_NAO_levanta(tmp_path):
    """Injeta a falha: o destino vira um diretório, e escrever nele é `OSError`.

    O canal não pode levantar (derrubaria a sessão que ele só narra) e não pode
    engolir (seria o 12º item do placar). Ele conta, guarda o motivo do
    primeiro, e os dois aparecem no `resumo()` que vai para a tela.
    """
    destino = tmp_path / "live.jsonl"
    destino.mkdir()                      # agora é diretório: escrever falha
    c = canal_mod.Canal(destino)
    for _ in range(3):
        c.emitir("turno", quem="tutor", texto="x", n_palavras=1)
    r = c.resumo()
    assert r["escritos"] == 0
    assert r["perdidos"] == 3
    assert r["primeiro_motivo"], "contou a perda e não disse o motivo"


def test_a_tela_da_sessao_sabe_DESENHAR_o_perdido():
    """Contar não basta: o número tem de chegar à tela. O `_meta` do SSE é o
    que carrega, e a tela distingue as coisas que se parecem — canal caído,
    «perdi N», gravado e replay."""
    js = app.JS_AULA
    meta = js.split("e.tipo === '_meta'")[1][:400]
    assert "e.perdidos" in meta and "live updates were" in meta
    assert "'Connection lost'" in js
    assert "'Replay'" in js
    assert "'Recorded'" in js


def test_a_falha_do_canal_NAO_derruba_o_turno(tmp_path):
    """O turno é o produto; o canal é o observador. Um canal quebrado não pode
    custar a conversa — e o teste prova isso pelo caminho de verdade, com o
    coletor chamando um canal que levanta."""
    from tutor.voice.processors import TranscriptCollector

    def _explode(*a, **k):
        raise OSError("disco cheio")

    c = TranscriptCollector(canal=_explode, legenda_ligada=lambda: True)
    c.add_user("Guten Tag", raw=None)
    assert len(c.user_utterances) == 1


# ==================================== 4. os três estados, em cada componente
@pytest.mark.parametrize("tipo", estilo.ESTADOS)
def test_cada_estado_tem_desenho_texto_e_papel(tipo):
    html = estilo.estado(tipo)
    assert f"estado-{tipo}" in html
    assert 'role="status"' in html
    assert "<svg" in html, "estado sem ícone: vira parágrafo perdido na página"
    assert len(estilo.TEXTO_DO_ESTADO[tipo]) > 20


@precisa_do_banco
def test_as_telas_que_podem_ficar_VAZIAS_desenham_o_vazio(con):
    """As três que dependem de dado que pode não existir. «Não apareceu nada»
    não pode ser indistinguível de «não há nada»."""
    for caminho in ("/sessao", "/memoria", "/transcript"):
        html = servidor._pagina_html(caminho, con, False, {})
        assert "estado-vazio" in html or "estado-carregando" in html, caminho


def test_a_tela_de_sessao_desenha_o_ERRO_de_orcamento(monkeypatch):
    """O estado de erro não é decorativo: `orcar()` corta áudio e pode falhar
    (arquivo movido, disco). Sem o desenho, o painel sumiria da página."""
    def _explode(*a, **k):
        raise FileNotFoundError("bot_raw.wav sumiu")

    monkeypatch.setattr(servidor, "orcar_avaliacao", _explode)
    monkeypatch.setattr(app.read, "sessoes", lambda con: [
        {"id": 7, "status": "completed", "duration_s": 600}])
    painel = app.painel_de_avaliacao(None, 7)
    assert "estado-erro" in painel
    assert "FileNotFoundError" in painel


# ============================================== o que o replay NÃO prova
def test_o_replay_NAO_prova_que_o_runner_emite_nos_pontos_certos():
    """Escrito de novo, e agora com nome.

    O replay lê o banco **depois**; o runner escreve **durante**. Isso já
    estava declarado no handoff da rodada passada — e a rodada passada mostrou
    exatamente o custo de não fechar: `marca`, `tarefa` e `bargein` estavam na
    lista fechada de `canal.TIPOS`, apareciam no replay, e **nenhum tinha
    emissor em produção**. A sessão 13 escreveu 62 eventos e nem um deles era
    dos três.

    Este teste não conserta isso — os emissores foram ligados no F6.18. Ele
    guarda a lição: todo tipo declarado precisa de um emissor de PRODUÇÃO, e
    aparecer no replay não conta.
    """
    import inspect

    from tutor.session import aovivo
    from tutor.voice import bargein, ferramentas, live_backend, processors

    # `live_backend` entra porque é ele quem emite `erro` — e foi este teste
    # que mostrou isso: a primeira versão dele varria só os três primeiros e
    # acusou `erro` de não ter emissor. A acusação estava errada e o
    # denominador é que estava incompleto, que é o modo de falha que o próprio
    # teste existe para pegar, aplicado a ele mesmo.
    #
    # `ferramentas` entrou pela MESMA razão, e o teste pegou de novo: o emissor
    # de `objetivos` saiu de `live_backend` quando a declaração de
    # `objectives_met` foi extraída para o módulo único que os dois backends
    # importam. O tipo continuava com emissor de produção; o denominador é que
    # tinha ficado para trás outra vez.
    fontes = "\n".join(inspect.getsource(m)
                       for m in (processors, bargein, aovivo, live_backend,
                                 ferramentas))
    for tipo in canal_mod.TIPOS:
        if tipo in ("inicio", "fim", "span"):
            continue          # emitidos pelo runner, não pelo caminho de voz
        assert f'"{tipo}"' in fontes, (
            f"`{tipo}` está em canal.TIPOS e nenhum emissor de produção o "
            f"escreve. Aparecer no replay não conta: o replay lê o banco "
            f"depois, e o runner escreve durante.")


# ============================ F6.24 — a tela ao vivo estava mentindo em quatro
# Achado com a GUI aberta durante a sessão 14: a tela mostrou `992 eventos` e
# `15:41` de uma sessão que **não existia**. Os quatro defeitos, e o teste de
# cada um. Os números são os medidos, não ilustrativos: 992 = 62 × 16, e as
# palavras 4 080 / 12 432 são 255 / 777 × 16.
def test_o_fluxo_FECHA_no_fim_para_o_navegador_NAO_reconectar_e_somar():
    """A causa raiz dos números multiplicados.

    O servidor fecha o fluxo quando chega o `fim`; o `EventSource` **reconecta
    sozinho** quando o servidor fecha, e cada conexão nova relê o arquivo do
    começo. Sem `src.close()`, o laço é infinito e cada volta soma de novo — e
    não aparece como erro em lugar nenhum, porque nada falhou.
    """
    js = app.JS_AULA
    depois_do_fim = js.split("e.tipo === 'fim'")[1][:600]
    assert "src.close()" in depois_do_fim, (
        "sem fechar o fluxo no `fim`, o navegador reconecta para sempre e a "
        "tela soma o mesmo arquivo a cada volta")


def test_a_tela_ZERA_as_contagens_quando_o_fluxo_ABRE():
    """O cinto, além do suspensório: o servidor manda o arquivo inteiro em toda
    conexão, então uma passada tem de ser sempre uma passada — inclusive numa
    reconexão que o `close()` não cobriu (recarregar a aba, por exemplo)."""
    js = app.JS_AULA
    assert "function zerarContagens()" in js
    abertura = js.split("e.tipo === '_canal'")[1][:400]
    assert "zerarContagens()" in abertura
    for zerado in ("n = 0", "ultimoMs = 0", "conversa.innerHTML = ''",
                   "objetivosVistos = false"):
        assert zerado in js.split("function zerarContagens()")[1][:400], zerado


def test_a_tela_diz_QUAL_sessao_ela_segue_e_se_ha_processo_rodando():
    """A sessão só entra no banco quando o runner chega em `create_session`.

    Enquanto isso, «a última sessão do banco» é a ANTERIOR — e foi isso que a
    tela desenhou como se fosse agora, por duas horas de canal gravado. Uma
    tela que segue a última sessão gravada tem de dizer que é isso o que ela
    faz.
    """
    fonte = inspect_fonte()
    assert '"tipo": "_canal"' in fonte
    js = app.JS_AULA
    ramo = js.split("e.tipo === '_canal'")[1][:900]
    assert "'Live'" in ramo
    assert "'Recorded'" in ramo, (
        "sem esta palavra, seguir a sessão anterior é indistinguível de estar "
        "ao vivo")


def inspect_fonte() -> str:
    import inspect
    return inspect.getsource(servidor)


def test_o_erro_das_rotas_de_fetch_e_JSON_e_NAO_uma_pagina_inteira():
    """A recusa da legenda estava CERTA e saiu ilegível.

    `_erro` devolve uma página com a folha de estilo dentro, e o JS colava o
    corpo cru num rótulo: a tela mostrou o motivo verdadeiro seguido de dois
    mil caracteres de CSS. Erro que ninguém consegue ler é erro engolido com
    passos extras.
    """
    import inspect

    fonte = inspect.getsource(servidor._Handler.do_POST)
    for rota in ("/sessao/legenda", "/sessao/encerrar"):
        # Só o ramo DESTA rota: o corte vai até o `if` da rota seguinte, senão
        # a janela pega o 404 genérico do fim e acusa o vizinho.
        trecho = fonte.split(rota)[1].split("if alvo.path.rstrip")[0]
        assert "_erro_json" in trecho, f"{rota} responde com página ao fetch"
        assert "self._erro(" not in trecho, rota
    # E o cliente sabe ler o JSON — sem isto, o corpo certo continuaria saindo
    # com aspas e chaves no meio do rótulo.
    assert "function motivoDe(" in app.JS_AULA
    assert "motivoDe(t)" in app.JS_AULA


@precisa_do_banco
def test_sem_aula_a_tela_NAO_oferece_controle_que_a_rota_recusaria(con):
    """Oferecer um controle que a rota já sabe que vai recusar é a tela
    convidando para o erro: sem aula, nem legenda nem encerrar — o lançador."""
    servidor._PROCESSO["popen"] = None
    html = servidor._pagina_html("/sessao", con, False, {})
    assert 'id="btn-legenda"' not in html
    assert 'id="btn-encerrar"' not in html
    assert 'action="/sessao/iniciar"' in html
    assert "No lesson in progress" in html


@precisa_do_banco
def test_um_processo_que_MORREU_nao_sai_igual_a_NUNCA_ter_havido(con):
    """O nono item do placar na forma mais pura: silêncio da interface. Um
    filho que morre com erro tem de aparecer na tela, com a saída dele."""
    class _Morto:
        pid = 4242
        def poll(self):
            return 1

    servidor._PROCESSO["popen"] = _Morto()
    servidor._PROCESSO["comando"] = "python -m tutor.cli.main session run"
    try:
        estado = servidor.estado_do_processo()
        assert estado["rodando"] is False
        assert estado["codigo"] == 1
        assert estado["lancou_alguma"] is True, (
            "«morreu» e «nunca lançamos nada» não podem sair iguais")
        html = servidor._pagina_html("/sessao", con, False, {})
        assert "stopped unexpectedly" in html and "estado-erro" in html
    finally:
        servidor._PROCESSO["popen"] = None
        servidor._PROCESSO["comando"] = None


def test_o_item_que_FALHOU_no_pre_voo_aparece_A_VISTA(monkeypatch, tmp_path):
    """Quem lê «1 falha» quer exatamente uma informação: qual. Aconteceu: o
    item ficou dentro de um `<details>` fechado. A recusa do lançamento diz o
    item que falhou no corpo da mensagem."""
    import urllib.error

    caminho = tmp_path / "t.db"
    c = db.connect(caminho)
    db.migrate(c, MIGR)
    c.close()
    monkeypatch.setattr(servidor, "preflight", lambda: {
        "pode_rodar": False, "placar": {"ok": 28, "aviso": 2, "falha": 1},
        "itens": [{"estado": "falha", "titulo": "o item que falhou",
                   "detalhe": "o motivo"}]})
    srv = servidor.montar_servidor(caminho, porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://{servidor.HOST}:{srv.server_address[1]}"
    try:
        req = urllib.request.Request(base + "/sessao/iniciar", data=b"",
                                     method="POST")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=60)
        corpo = e.value.read().decode("utf-8")
    finally:
        srv.shutdown()
        srv.server_close()
    assert e.value.code == 409
    antes_do_detalhe = corpo.split("<details>")[0]
    assert "o item que falhou" in antes_do_detalhe


def test_o_processo_e_lancado_com_a_SAIDA_capturada():
    """Sem isto, o próximo filho morre calado do mesmo jeito."""
    import inspect

    for fn in (servidor.lancar_sessao, servidor.lancar_avaliacao):
        fonte = inspect.getsource(fn)
        assert "_log_do_lancamento(" in fonte, fn.__name__
        assert "stderr=subprocess.STDOUT" in fonte, fn.__name__
        assert "stdout=aberto" in fonte, fn.__name__
        # F6.24c. Sem isto o Python bufferiza em bloco quando a saída é
        # arquivo, e um processo que morre matado leva o buffer junto — a
        # captura perderia exatamente as últimas palavras de quem morreu, que
        # são a única razão de ela existir.
        assert 'PYTHONUNBUFFERED' in fonte, fn.__name__


def test_o_runner_emite_inicio_fim_e_span():
    import inspect

    from tutor.session import runner

    fonte = inspect.getsource(runner)
    for tipo in ("inicio", "fim", "span"):
        assert f'"{tipo}"' in fonte, tipo
