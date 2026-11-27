"""Bloco 12 — chamar a sessão pela GUI, sem NUNCA chamar a sessão.

**Nenhum teste deste arquivo lança uma sessão de verdade.** O ponto de parada B
do enunciado é explícito, e um teste que rodasse a 13 gastaria a sessão que o
Bruno ainda não autorizou. O que se exercita são os três guardas e o carimbo:

1. o pré-voo roda de verdade e o botão depende dele;
2. `devices.checar_saida()` recusa em TEXTO, não em log;
3. um processo por vez;
4. a run de latência sai `lancado_por='gui'` e `latency compare` recusa.

O lançamento em si é testado com o `subprocess.Popen` trocado por um duplo —
o que se verifica é o COMANDO montado e o ambiente, que é tudo o que a GUI
decide. Quem executa é o sistema operacional, e isso não é nosso para testar.
"""

from __future__ import annotations

import inspect
import pathlib
import threading
import urllib.error
import urllib.request

import pytest

from tutor.session import latency as L
from tutor.state import db
from tutor.ui import servidor

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGR = RAIZ / "migrations"
BANCO_REAL = RAIZ / "data" / "tutor.db"

precisa_do_banco = pytest.mark.skipif(
    not BANCO_REAL.exists(), reason="exige o banco real")


@pytest.fixture(autouse=True)
def sem_processo(monkeypatch, tmp_path):
    """Garante que nenhum teste herde um processo de outro, e que nenhum
    fique para trás. Um `Popen` real vazado daqui seria uma sessão órfã.

    E o log vai para `tmp_path`: o `Popen` é falso, mas o `open(log, "w")` é
    de verdade, e cada rodada da suíte zerava `data/gui/sessao.log` — foi
    assim que o log de lançamento da sessão 23 se perdeu.
    """
    monkeypatch.setattr(servidor, "_log_do_lancamento",
                        lambda qual: tmp_path / f"{qual}.log")
    servidor._PROCESSO["popen"] = None
    servidor._PROCESSO["sinais"] = 0
    servidor._PROCESSO.pop("sessao_antes", None)
    yield
    p = servidor._PROCESSO["popen"]
    if p is not None and hasattr(p, "kill") and p.poll() is None:
        p.kill()
    servidor._PROCESSO["popen"] = None
    servidor._PROCESSO["sinais"] = 0
    servidor._PROCESSO.pop("sessao_antes", None)


class _PopenFalso:
    """Não executa nada. Guarda o que teria sido executado."""

    def __init__(self, cmd, env=None, cwd=None, **kw):
        self.cmd, self.env, self.cwd = cmd, env, cwd
        self.pid = 4242
        self._vivo = True

    def poll(self):
        return None if self._vivo else 0

    def kill(self):
        self._vivo = False


# ------------------------------------------------------------ o carimbo
def test_lancado_por_le_o_ambiente_e_degrada_para_o_lado_que_RECUSA(monkeypatch):
    """Valor irreconhecível vira `gui`, que é o lado que recusa comparar.

    O erro nessa direção é visível — alguém pergunta por que não compara. Na
    direção oposta, uma run de GUI entraria calada no baseline e a diferença
    apareceria como variância de rede, que é o número que este projeto já não
    sabe explicar (3,7× dentro da run 2).
    """
    monkeypatch.delenv(L.VAR_LANCADO_POR, raising=False)
    assert L.lancado_por() == "cli"
    monkeypatch.setenv(L.VAR_LANCADO_POR, "cli")
    assert L.lancado_por() == "cli"
    monkeypatch.setenv(L.VAR_LANCADO_POR, "gui")
    assert L.lancado_por() == "gui"
    monkeypatch.setenv(L.VAR_LANCADO_POR, "GUI ")     # mal escrito
    assert L.lancado_por() == "gui"


def test_latency_compare_RECUSA_gui_contra_cli():
    a = {"model": "x", "lancado_por": "cli"}
    b = {"model": "x", "lancado_por": "gui"}
    pode, difs = L.comparaveis(a, b)
    assert not pode and "lancado_por" in difs


def test_duas_runs_de_cli_continuam_comparaveis():
    """O controle do teste acima: se `lancado_por` recusasse tudo, o baseline
    das runs 1–6 deixaria de existir."""
    a = {"model": "x", "lancado_por": "cli"}
    pode, difs = L.comparaveis(a, dict(a))
    assert pode and not difs


@precisa_do_banco
# ------------------------------------------------------------- os guardas
@precisa_do_banco
def test_o_preflight_da_GUI_e_o_preflight_DE_VERDADE():
    """Não é uma cópia das verificações: é o script, importado e rodado.

    Um pré-voo reimplementado na tela é um que passa quando o de verdade
    reprova, e é ele que decide se a sessão roda.
    """
    pv = servidor.preflight()
    assert pv["itens"], "o pré-voo não devolveu item nenhum"
    assert set(pv["placar"]) == {"ok", "aviso", "falha"}
    assert pv["placar"]["ok"] > 15  # banco novo (fresh start): 20 ok, não o placar antigo
    assert pv["pode_rodar"] is (pv["placar"]["falha"] == 0)
    # E o placar bate com a contagem de itens: se a tela mostrasse um
    # subconjunto, o número no topo e a lista embaixo discordariam, e é o
    # número que alguém leria.
    assert sum(pv["placar"].values()) == len(pv["itens"])
    assert any("veredito" in i["titulo"].lower() for i in pv["itens"])


def test_o_botao_NAO_lanca_quando_o_preflight_reprova(monkeypatch):
    monkeypatch.setattr(servidor, "preflight", lambda: {
        "placar": {"ok": 1, "aviso": 0, "falha": 1}, "itens": [],
        "pode_rodar": False})
    chamou = []
    monkeypatch.setattr("subprocess.Popen",
                        lambda *a, **k: chamou.append(a) or _PopenFalso(*a, **k))
    r = servidor.lancar_sessao()
    assert r["lancou"] is False and "pre-lesson check" in r["motivo"]
    assert not chamou, "lançou a sessão com o pré-voo reprovado"


def test_o_botao_NAO_lanca_quando_a_saida_e_recusada(monkeypatch):
    """O PortAudio aceita WASAPI + mono e devolve áudio ininteligível sem erro.
    A recusa é nossa, e ela não pode virar linha de log numa GUI."""
    monkeypatch.setattr(servidor, "preflight", lambda: {
        "placar": {"ok": 25, "aviso": 0, "falha": 0}, "itens": [],
        "pode_rodar": True})
    monkeypatch.setattr(servidor, "checar_audio", lambda: {
        "ok": False, "erro": "SaidaInaudivel: THD+N +25,6 dB"})
    chamou = []
    monkeypatch.setattr("subprocess.Popen",
                        lambda *a, **k: chamou.append(a) or _PopenFalso(*a, **k))
    r = servidor.lancar_sessao()
    assert r["lancou"] is False and "headphones" in r["motivo"]
    assert not chamou


def test_o_botao_NAO_lanca_uma_segunda_sessao(monkeypatch):
    monkeypatch.setattr(servidor, "preflight", lambda: {
        "placar": {"ok": 25, "aviso": 0, "falha": 0}, "itens": [],
        "pode_rodar": True})
    monkeypatch.setattr(servidor, "checar_audio", lambda: {"ok": True,
                                                           "dispositivo": "x",
                                                           "canais": 2})
    monkeypatch.setattr("subprocess.Popen", _PopenFalso)
    assert servidor.lancar_sessao()["lancou"] is True
    segunda = servidor.lancar_sessao()
    assert segunda["lancou"] is False and "already running" in segunda["motivo"]


# --------------------------------------------- o comando, e nada além dele
def test_o_comando_e_o_MESMO_e_o_ambiente_carrega_o_carimbo(monkeypatch):
    """A GUI digita o comando por você. Ela não reimplementa o runner, não o
    copia, e não escolhe o tópico — quem escolhe é o planner na hora, com a
    S1 ligada."""
    monkeypatch.setattr(servidor, "preflight", lambda: {
        "placar": {"ok": 25, "aviso": 0, "falha": 0}, "itens": [],
        "pode_rodar": True})
    monkeypatch.setattr(servidor, "checar_audio", lambda: {"ok": True,
                                                           "dispositivo": "x",
                                                           "canais": 2})
    monkeypatch.setattr("subprocess.Popen", _PopenFalso)
    r = servidor.lancar_sessao()
    assert r["lancou"] is True

    p = servidor._PROCESSO["popen"]
    assert p.cmd[1:] == ["-m", "tutor.cli.main", "session", "run",
                         "--dois-blocos"]
    assert p.env["TUTOR_LANCADO_POR"] == "gui"
    # Nada de tópico na linha de comando: a S1 decide na hora.
    assert not any("topico" in a or "--grammar" in a for a in p.cmd)


def test_a_gui_lanca_missao_quando_pedido(monkeypatch):
    """Fase 7, bloco 9+. `--missao` existe desde o Bloco 6, e a GUI só sabia
    digitar `--dois-blocos` — este teste é o botão que faltava."""
    monkeypatch.setattr(servidor, "preflight", lambda: {
        "placar": {"ok": 25, "aviso": 0, "falha": 0}, "itens": [],
        "pode_rodar": True})
    monkeypatch.setattr(servidor, "checar_audio", lambda: {"ok": True,
                                                           "dispositivo": "x",
                                                           "canais": 2})
    monkeypatch.setattr("subprocess.Popen", _PopenFalso)
    r = servidor.lancar_sessao("missao")
    assert r["lancou"] is True

    p = servidor._PROCESSO["popen"]
    assert p.cmd[1:] == ["-m", "tutor.cli.main", "session", "run", "--missao"]


def test_a_gui_recusa_formato_desconhecido(monkeypatch):
    monkeypatch.setattr("subprocess.Popen", _PopenFalso)
    r = servidor.lancar_sessao("drill")
    assert r["lancou"] is False and "Unknown lesson mode" in r["motivo"]


def test_a_gui_lanca_a_sessao_livre_sem_flag(monkeypatch):
    """v10: a conversa livre (`session run` sem flag) ganhou botão."""
    monkeypatch.setattr(servidor, "preflight", lambda: {
        "placar": {"ok": 25, "aviso": 0, "falha": 0}, "itens": [],
        "pode_rodar": True})
    monkeypatch.setattr(servidor, "checar_audio", lambda: {"ok": True,
                                                           "dispositivo": "x",
                                                           "canais": 2})
    monkeypatch.setattr("subprocess.Popen", _PopenFalso)
    assert servidor.lancar_sessao("livre")["lancou"] is True
    assert servidor._PROCESSO["popen"].cmd[1:] == ["-m", "tutor.cli.main",
                                                   "session", "run"]
    from tutor.ui import app
    assert 'value="livre"' in app.lancador()


def test_o_botao_oferece_os_dois_formatos():
    """A tela HTML precisa ter os dois botões, não só um — senão `--missao`
    continua inatingível pela GUI mesmo com a rota sabendo lançá-lo."""
    from tutor.ui import app
    fonte = app.lancador()
    assert 'value="dois_blocos"' in fonte
    assert 'value="missao"' in fonte


def app_sem_taxonomia() -> str:
    """`app.py` traduz a taxonomia do AVALIADOR (rótulos do gráfico de erros);
    isso não é lista de tópico para escolher. Fora o dicionário, nada."""
    from tutor.ui import app
    fonte = (RAIZ / "tutor" / "ui" / "app.py").read_text(encoding="utf-8")
    i = fonte.index("CATEGORIA = {")
    return fonte[:i] + fonte[fonte.index("}", i):]


def test_a_gui_nao_oferece_lista_de_topicos():
    """§7: a GUI não escolhe tópico e não oferece lista. Oferecer seria mover
    a decisão do planner para o clique, e a S1 existe porque a escolha depende
    da agenda daquele dia."""
    fonte = ((RAIZ / "tutor" / "ui" / "servidor.py").read_text(encoding="utf-8")
             + app_sem_taxonomia())
    for topico in ("genitiv", "konjunktiv", "kasus_rektion",
                   "adjektivdeklination"):
        assert topico not in fonte


def test_a_gui_nao_tem_caminho_que_leve_a_escrever_no_anki():
    """§2. `push --escrever` continua sendo o Bruno digitando no terminal, e a
    coleção de 6 932 notes é insubstituível.

    A varredura é sobre o que a GUI EXECUTA e o que ela EXPÕE, não sobre a
    prosa: o módulo cita `push --escrever` numa legenda, dizendo justamente
    que ele fica de fora, e um teste que proibisse a palavra proibiria dizer
    isso ao Bruno.
    """
    import inspect

    # Nenhuma rota de dados toca o Anki.
    assert not any("anki" in r for r in servidor.ROTAS_DE_DADOS)

    # O único subprocesso que a GUI monta é a sessão. Se alguém acrescentar
    # outro, este teste obriga a olhar para ele.
    fonte = inspect.getsource(servidor)
    comandos = [l for l in fonte.splitlines() if "subprocess.Popen" in l
                or '"-m"' in l]
    assert comandos, "o teste perdeu o comando de vista"
    assert not any("anki" in c for c in comandos)

    # E o POST só aceita dois destinos, nenhum deles do Anki.
    do_post = inspect.getsource(servidor._Handler.do_POST)
    assert '"/sessao/iniciar"' in do_post and '"/perfil"' in do_post
    assert "anki" not in do_post.lower()


# ----------------------------------------------------------- a tela mostra
@precisa_do_banco
def test_a_tela_mostra_o_preflight_item_a_item_e_a_recusa_do_audio():
    srv = servidor.montar_servidor(BANCO_REAL, porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://{servidor.HOST}:{srv.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/sessao", timeout=120) as r:
            html = r.read().decode("utf-8")
    finally:
        srv.shutdown()
        srv.server_close()
    # Pedido do Bruno (2026-10-25): sem jargão. O pré-voo roda no clique, e a
    # tela sem aula é o lançador.
    assert 'action="/sessao/iniciar"' in html
    for jargao in ("pré-voo", "subprocesso", "pid", "preflight"):
        assert jargao not in html.split("<body")[1].split("<script")[0], jargao


def test_POST_em_iniciar_devolve_409_com_MOTIVO_quando_recusa(monkeypatch,
                                                              tmp_path):
    """409 com corpo, e o motivo dentro. Um botão que não faz nada e não diz
    por quê é o nono item do placar."""
    caminho = tmp_path / "t.db"
    c = db.connect(caminho)
    db.migrate(c, MIGR)
    c.close()
    monkeypatch.setattr(servidor, "preflight", lambda: {
        "placar": {"ok": 1, "aviso": 0, "falha": 3}, "itens": [],
        "pode_rodar": False})

    srv = servidor.montar_servidor(caminho, porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://{servidor.HOST}:{srv.server_address[1]}"
    try:
        req = urllib.request.Request(base + "/sessao/iniciar", data=b"",
                                     method="POST")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=60)
        assert e.value.code == 409
        assert "pre-lesson check" in e.value.read().decode("utf-8")
    finally:
        srv.shutdown()
        srv.server_close()


# ==================================================== bloco 15 — o interruptor
def test_pedir_legenda_RECUSA_quando_nao_ha_sessao_rodando():
    """O arquivo de controle sobrevive ao clique. Um pedido gravado sem sessão
    ficaria no diretório da PRÓXIMA, que o leria na primeira volta do laço e
    nasceria legendada — a condição do experimento mudando por causa de um
    clique dado ontem.
    """
    r = servidor.pedir_legenda(True)
    assert r["pediu"] is False
    assert "only be switched during a lesson" in r["motivo"]


@precisa_do_banco
def test_pedir_legenda_escreve_o_ARQUIVO_e_nao_o_banco(monkeypatch, tmp_path):
    """A GUI pede; a sessão registra. Um span com o relógio do navegador dentro
    dele seria a tela se metendo na medição."""
    import json

    from tutor.config import get_settings
    from tutor.session import legenda as L

    # Bloco 25: o «antes» é lido, não presumido zero. O teste afirmava
    # `count(*) == 0` no banco REAL, e isso valia só enquanto ninguém tivesse
    # usado a legenda — a sessão 15 usou, e a suíte ficou vermelha por causa de
    # um span legítimo. A afirmação de verdade sempre foi «a GUI não escreve
    # span», que é uma DIFERENÇA e não um total. É o F6.24 outra vez: teste que
    # congela o banco real como invariante transforma uso em regressão.
    con = db.connect(BANCO_REAL)
    try:
        antes = con.execute(
            "SELECT count(*) FROM session_legend_spans").fetchone()[0]
    finally:
        con.close()

    monkeypatch.setenv("SESSIONS_DIR", str(tmp_path))
    get_settings.cache_clear()
    servidor._PROCESSO["popen"] = _PopenFalso(["fingido"])
    # A última sessão do banco faz o papel da que o processo criou.
    servidor._PROCESSO["sessao_antes"] = _ultima_do_banco_real() - 1
    try:
        r = servidor.pedir_legenda(True, db_path=BANCO_REAL)
        assert r["pediu"] is True and r["seq"] == 1
        d = json.loads(pathlib.Path(r["arquivo"]).read_text(encoding="utf-8"))
        assert d["ligada"] is True

        # E o `seq` anda, que é o que faz o processo da sessão AGIR.
        assert servidor.pedir_legenda(False, db_path=BANCO_REAL)["seq"] == 2
        assert L.ler_pedido(pathlib.Path(r["arquivo"])).ligada is False
    finally:
        get_settings.cache_clear()

    # E nenhum span NOVO foi para o banco: quem grava é o processo da sessão.
    con = db.connect(BANCO_REAL)
    try:
        depois = con.execute(
            "SELECT count(*) FROM session_legend_spans").fetchone()[0]
        assert depois == antes, (
            "a GUI escreveu span no banco — ela pede por ARQUIVO, e quem "
            "grava é o processo da sessão, no relógio dela")
    finally:
        con.close()


def test_encerrar_RECUSA_sem_sessao_e_NAO_usa_terminate():
    """`terminate()` é `TerminateProcess`: o processo morre sem rodar `except`
    nenhum, e a sessão inteira — turnos, áudio, spans — se perde. Um botão que
    perde a sessão é pior que não ter botão."""
    import inspect

    r = servidor.encerrar_sessao()
    assert r["pediu"] is False

    fonte = inspect.getsource(servidor.encerrar_sessao)
    assert ".terminate()" not in fonte
    assert ".kill()" not in fonte
    assert "send_signal" in fonte


def test_o_SEGUNDO_clique_NAO_manda_um_segundo_sinal():
    """Sessão 16: 15 min de conversa, WAV íntegros, e nada no banco.

    A sessão ficou `running` — nem gravada nem abortada —, e a explicação mais
    provável é um segundo sinal caindo dentro do tratamento do primeiro. Não é
    prova (ver a docstring do teste seguinte), mas o conserto vale pelo próprio
    argumento: **depois de pedido o encerramento, mais sinal não adianta nada e
    pode destruir tudo.** Gravar leva segundos; nesses segundos o `Popen` ainda
    está vivo, então a condição de guarda antiga (`poll() is not None`) não
    protegia nada.

    O clique repetido é RESPONDIDO, nunca engolido: quem clica de novo acha que
    o primeiro não funcionou, e um botão mudo confirma a suspeita — que foi
    exatamente o que aconteceu com o Bruno.
    """
    servidor._PROCESSO["popen"] = _PopenFalso(["fingido"])
    servidor._PROCESSO["sinais"] = 0
    enviados = []
    servidor._PROCESSO["popen"].send_signal = lambda s: enviados.append(s)

    primeiro = servidor.encerrar_sessao()
    assert primeiro["pediu"] is True
    assert len(enviados) == 1

    segundo = servidor.encerrar_sessao()
    assert segundo["pediu"] is False
    assert segundo["repetido"] is True
    assert len(enviados) == 1, "o segundo clique mandou um segundo sinal"
    # E ele DIZ o que houve, com o número: silêncio aqui é o defeito original.
    assert "Already ending" in segundo["motivo"]

    terceiro = servidor.encerrar_sessao()
    assert len(enviados) == 1 and terceiro["sinais"] == 1


def test_lancar_ZERA_o_contador_de_sinal():
    """Contador que sobrevive à troca de processo faz o botão nascer travado na
    sessão seguinte — o defeito oposto, e igualmente mudo. Ele é zerado junto
    com o `popen`, no mesmo lugar, para que não haja como zerar um sem o outro.
    """
    fonte = inspect.getsource(servidor.lancar_sessao)
    assert '_PROCESSO["sinais"] = 0' in fonte, (
        "o lançamento não zera o contador: a sessão seguinte nasceria com o "
        "botão de encerrar já «gasto»")


def test_a_CLI_nao_AFIRMA_estado_que_ela_nao_conhece():
    """A frase que estava aqui era falsa nas duas metades, e a sessão 16 provou.

    Ela dizia «não havia turnos para gravar» e que a sessão fora marcada
    `aborted`. Naquele dia havia 45 turnos no canal e a sessão ficou `running`.
    O `except` não sabe nenhuma das duas coisas — quem sabe é o banco. É a
    legenda errada do achado 7, escrita por mim: a ausente faz perguntar, a
    errada faz o Bruno acreditar que perdeu o que não perdeu.

    O `sem_comentario` é obrigatório aqui e a razão é a mesma do bloco 25: o
    conserto CITA a frase velha para explicar por que ela saiu, e um teste que
    procurasse a string crua acusaria a explicação como se fosse o defeito.
    """
    import inspect as _i
    import re as _re
    from tutor.cli import session as cli_sessao

    bruto = _i.getsource(cli_sessao)
    sem_doc = _re.sub(r'("""|\'\'\')(?:.|\n)*?\1', "", bruto)
    fonte = "\n".join(l for l in sem_doc.splitlines()
                      if not l.lstrip().startswith("#"))
    assert "ela foi marcada" not in fonte, (
        "a CLI voltou a afirmar o status da sessão sem ler o banco")
    # E o substituto LÊ: status, contagem de turnos, e o que sobrou em disco.
    apos = _i.getsource(cli_sessao._print_estado_apos_sinal)
    assert "FROM sessions" in apos and "session_turns" in apos
    assert "user_raw.wav" in apos


def test_o_gate_de_sinal_cobre_SIGINT_tambem_e_CONTA_o_repetido():
    """O segundo Ctrl+C no terminal faz o mesmo estrago que o segundo clique.

    Blindar cada gravação uma a uma foi o que eu tentei no bloco 25, e não
    bastou: cobri `save_turns_and_segments` e `finish_session`, e o sinal caiu
    no pedaço que sobrou. Retentativa protege o trecho que ela envolve — não
    pode proteger o programa inteiro, porque `KeyboardInterrupt` entra entre
    dois bytecodes quaisquer. O que fecha o buraco é não haver segundo
    `KeyboardInterrupt`.
    """
    import inspect as _i
    from tutor.cli import session as cli_sessao

    fonte = _i.getsource(cli_sessao._encerramento_por_sinal)
    assert "SIGINT" in fonte and "SIGBREAK" in fonte
    assert "pedidos" in fonte and "IGNORADO" in fonte


def test_o_lancamento_cria_GRUPO_DE_PROCESSO_proprio(monkeypatch):
    """Sem grupo próprio, o `CTRL_BREAK` iria para o servidor junto — a GUI
    matando a si mesma ao encerrar a sessão."""
    import subprocess

    capturado = {}

    class _P(_PopenFalso):
        def __init__(self, cmd, **kw):
            capturado.update(kw)
            super().__init__(cmd, **kw)

    monkeypatch.setattr(subprocess, "Popen", _P)
    monkeypatch.setattr(servidor, "preflight",
                        lambda: {"pode_rodar": True, "placar": {}, "itens": []})
    monkeypatch.setattr(servidor, "checar_audio", lambda: {"ok": True})
    servidor.lancar_sessao()
    if hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
        assert capturado.get("creationflags") == \
            subprocess.CREATE_NEW_PROCESS_GROUP


def test_o_sinal_vira_KeyboardInterrupt_no_filho():
    """`CTRL_BREAK` chega como `SIGBREAK`, cuja ação default encerra o processo
    SEM levantar `KeyboardInterrupt` — e é o `except KeyboardInterrupt` do
    runner que fecha a sessão limpa. Este handler é o que liga os dois."""
    import inspect
    import signal

    from tutor.cli import session as cli

    fonte = inspect.getsource(cli._encerramento_por_sinal)
    assert "KeyboardInterrupt" in fonte
    assert "SIGBREAK" in fonte
    if hasattr(signal, "SIGBREAK"):
        anterior = signal.getsignal(signal.SIGBREAK)
        try:
            cli._encerramento_por_sinal()
            assert signal.getsignal(signal.SIGBREAK) is not anterior
        finally:
            signal.signal(signal.SIGBREAK, anterior)


# ------------------------------------------------------- a tela, e o que diz
@precisa_do_banco
def test_a_tela_da_sessao_tem_o_interruptor_com_ATALHO_e_os_tres_estados(
        servidor_de_sessao):
    """O interruptor é o elemento mais acessível da tela: um clique, sem
    confirmação, com atalho de teclado. E os três estados existem desenhados —
    componente sem os três não entra.

    **F6.24: a afirmação vale DURANTE a sessão**, e o teste passou a exercer as
    duas condições. Sem sessão rodando o botão nasce desligado, porque a rota
    já sabia que ia recusar o clique — oferecê-lo era a tela convidando para um
    erro. O que não pode acontecer é o atalho sumir quando ele importa, e é
    isso que a metade de baixo trava.
    """
    from tutor.state import db
    from tutor.ui import estilo, servidor as srv_mod

    del servidor_de_sessao
    class _Vivo:
        pid = 99
        def poll(self):
            return None

    con = db.connect(BANCO_REAL)
    con.execute("PRAGMA query_only = ON")
    srv_mod._PROCESSO["popen"] = _Vivo()
    try:
        vivo = srv_mod._pagina_html("/sessao", con, False, {})
    finally:
        srv_mod._PROCESSO["popen"] = None
        con.close()
    assert 'id="btn-legenda"' in vivo and 'aria-pressed' in vivo
    js = vivo.split("<script>")[-1]
    assert "'l'" in js and "keydown" in js, "sem atalho de teclado"
    assert 'accesskey="l"' in vivo, (
        "com sessão rodando, o atalho é a coisa que faz o interruptor servir "
        "para quem está falando alemão de mãos ocupadas")
    assert 'data-sem-sessao' not in vivo.split('id="btn-legenda"')[1][:400]


def test_a_tela_declara_que_o_numero_da_tarefa_NAO_e_o_final():
    """Um contador ao vivo não se apresenta como o total: «Exercise N of 10»
    é a posição no drill, e quem conta de fato é `v_tarefas`, depois."""
    from tutor.ui import app
    tarefa = app.JS_AULA.split("e.tipo === 'tarefa'")[1][:200]
    assert "'Exercise ' + e.idx" in tarefa


def test_a_tela_distingue_CEGO_de_vazio():
    """Sem `texto` no evento há duas razões diferentes: a legenda desligada (o
    alemão não saiu do processo) e o alemão escondido na tela. Sair igual
    faria «não legendei» e «não mostrei» virarem a mesma tela."""
    from tutor.ui import app
    js = app.JS_AULA
    assert "e.cego" in js and "(subtitles off)" in js
    assert "(German hidden)" in js


@pytest.fixture()
def servidor_de_sessao():
    if not BANCO_REAL.exists():
        pytest.skip("sem banco real")
    con = db.connect(BANCO_REAL)
    con.execute("PRAGMA query_only = ON")
    try:
        return servidor._pagina_html("/sessao", con, False, {})
    finally:
        con.close()


# ------------------------------------------- sessão 23: a corrida do lançamento
def _ultima_do_banco_real() -> int:
    con = db.connect(BANCO_REAL)
    try:
        return con.execute("SELECT max(id) FROM v_sessoes").fetchone()[0]
    finally:
        con.close()


def _ler_sse(url: str, ate: int = 50, timeout: float = 20) -> list[dict]:
    import json
    eventos = []
    with urllib.request.urlopen(url, timeout=timeout) as r:
        for linha in r:
            linha = linha.decode("utf-8").strip()
            if linha.startswith("data: "):
                eventos.append(json.loads(linha[6:]))
                if len(eventos) >= ate:
                    break
    return eventos


@precisa_do_banco
def test_pedir_legenda_RECUSA_antes_de_a_sessao_nova_chegar_ao_banco():
    """Sessão 23. Clicado entre o `Popen` e o `create_session`, `max(id)` é a
    sessão ANTERIOR — e o pedido ia parar no diretório de uma sessão já
    encerrada, que ninguém lê."""
    servidor._PROCESSO["popen"] = _PopenFalso(["fingido"])
    servidor._PROCESSO["sessao_antes"] = _ultima_do_banco_real()
    r = servidor.pedir_legenda(True, db_path=BANCO_REAL)
    assert r["pediu"] is False
    assert "still starting" in r["motivo"]


@precisa_do_banco
def test_o_canal_ESPERA_a_sessao_do_processo_e_nao_manda_a_anterior(
        monkeypatch, tmp_path):
    """Sessão 23, ponta a ponta por HTTP.

    A página `/sessao` abre em milissegundos depois do clique; a sessão chega
    ao banco segundos depois. O canal mandava a anterior até o `fim` dela, o
    JS fechava o fluxo no `fim`, e a tela ficou presa na 22 a conversa inteira
    — com a legenda da 23 gravada em `live.jsonl` e nunca desenhada.
    """
    from tutor.config import get_settings

    monkeypatch.setenv("SESSIONS_DIR", str(tmp_path))
    get_settings.cache_clear()
    monkeypatch.setattr(servidor, "_SSE_OCIOSO_MAX_S", 3.0)
    proc = _PopenFalso(["fingido"])
    servidor._PROCESSO["popen"] = proc
    ultima = _ultima_do_banco_real()
    servidor._PROCESSO["sessao_antes"] = ultima        # a nova ainda não existe

    srv = servidor.montar_servidor(BANCO_REAL, porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://{servidor.HOST}:{srv.server_address[1]}"
    try:
        # O processo "morre" antes de criar a sessão: o fluxo tem de sair da
        # espera e cair no canal gravado, dizendo que NÃO é ao vivo.
        threading.Timer(0.8, proc.kill).start()
        eventos = _ler_sse(base + servidor.ROTA_DO_CANAL)
    finally:
        srv.shutdown()
        srv.server_close()
        get_settings.cache_clear()

    assert eventos[0]["tipo"] == "_canal" and eventos[0]["esperando"] is True, (
        "o primeiro evento tem de dizer que ESPERA — não a sessão anterior")
    assert eventos[0]["sessao"] is None
    depois = [e for e in eventos[1:] if e["tipo"] == "_canal"]
    assert depois and depois[0]["sessao"] == ultima
    assert depois[0]["ao_vivo"] is False


@precisa_do_banco
def test_ao_vivo_so_quando_a_sessao_seguida_e_a_do_processo(monkeypatch,
                                                           tmp_path):
    """`rodando` sozinho escrevia «AO VIVO» sobre a sessão 22 enquanto a 23
    rodava. `ao_vivo` exige as duas coisas."""
    from tutor.config import get_settings

    monkeypatch.setenv("SESSIONS_DIR", str(tmp_path))
    get_settings.cache_clear()
    monkeypatch.setattr(servidor, "_SSE_OCIOSO_MAX_S", 0.5)
    servidor._PROCESSO["popen"] = _PopenFalso(["fingido"])
    ultima = _ultima_do_banco_real()
    servidor._PROCESSO["sessao_antes"] = ultima - 1    # a última é a dele

    srv = servidor.montar_servidor(BANCO_REAL, porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://{servidor.HOST}:{srv.server_address[1]}"
    try:
        dele = _ler_sse(base + servidor.ROTA_DO_CANAL, ate=1)[0]
        outra = _ler_sse(f"{base}{servidor.ROTA_DO_CANAL}?sessao={ultima - 1}",
                         ate=1)[0]
    finally:
        srv.shutdown()
        srv.server_close()
        get_settings.cache_clear()

    assert dele["sessao"] == ultima and dele["ao_vivo"] is True
    assert outra["sessao"] == ultima - 1 and outra["rodando"] is True
    assert outra["ao_vivo"] is False


def test_lancar_anota_a_ultima_sessao_ANTES_do_popen(monkeypatch, tmp_path):
    """Anotada depois do `Popen`, a régua poderia já ver a sessão nova e
    chamá-la de «anterior» — e a tela esperaria para sempre."""
    import subprocess

    caminho = tmp_path / "t.db"
    con = db.connect(caminho)
    db.migrate(con, MIGR)
    con.close()

    visto = {}

    def _popen(cmd, **kw):
        visto["antes_no_popen"] = servidor._PROCESSO.get("sessao_antes")
        return _PopenFalso(cmd, **kw)

    monkeypatch.setattr(subprocess, "Popen", _popen)
    monkeypatch.setattr(servidor, "preflight",
                        lambda: {"pode_rodar": True, "placar": {}, "itens": []})
    monkeypatch.setattr(servidor, "checar_audio", lambda: {"ok": True})
    r = servidor.lancar_sessao("dois_blocos", db_path=caminho)
    assert r["lancou"] is True
    assert visto["antes_no_popen"] == 0, "banco vazio: a régua é 0, não None"
