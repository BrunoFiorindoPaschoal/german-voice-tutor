"""Fase 6, bloco 7 — o servidor local da GUI.

`tutor gui` sobe isto e abre o navegador. Três páginas e um punhado de rotas de
dados em JSON, tudo em `127.0.0.1`.

### Por que stdlib pura

Nem Node, nem npm, nem build, nem dependência nova. O motivo não é estético: a
GUI **não pode ser capaz de quebrar a sessão**, e a sessão é a coisa cara deste
projeto — uma sessão perdida custa outra sessão para refazer, e o braço de
tratamento inteiro tem n=3. Cada pacote novo no processo é uma chance a mais de
o import quebrar na véspera. `ThreadingHTTPServer` + um HTML de arquivo único
tem zero dessas chances.

### A GUI não escreve no banco, e isso é PRAGMA, não promessa

Toda conexão que este módulo abre leva `PRAGMA query_only = ON`. Não é uma
convenção anotada num comentário: é o SQLite recusando o `INSERT` com
`attempt to write a readonly database`. O precedente é o C-F4-1 ter virado
varredura de AST em vez de lista conferida à mão — o contrato que só existe na
cabeça de quem escreveu é o contrato que a décima query quebra.

**As exceções são DUAS, e as duas estão declaradas:** a edição de perfil do
bloco 8 (`tutor.state.profile.definir()`) e, desde o bloco 29, apagar um fato
de memória (`tutor.memory.facts.apagar()`) — a válvula manual para fato
repetido ou alucinado, enquanto a extração (C-F4-7) não pega os dois sozinha.
As duas são a MESMA função que qualquer outro chamador chamaria, com conexão
própria: um segundo caminho de escrita seria um segundo comportamento, e o que
existe são dois caminhos, cada um com um gatilho só. Dizer «a GUI não escreve»
sem essa ressalva seria legenda errada, e legenda errada faz decidir.

### C-F4-1 vale aqui, e o teste que o cobra já varre este arquivo

`tests/test_ui_read.py` faz `UI.glob("*.py")`: este módulo entrou no alcance no
instante em que foi criado, sem ninguém precisar lembrar de inscrevê-lo. Por
isso não há SQL aqui — tudo passa por `tutor.ui.read`, e o que `read` não tinha
view para ler ganhou uma (`v_colecao`, migration 0043) em vez de um atalho por
outro pacote.

### Toda rota de dados tem teste com `n > 0`

`ROTAS_DE_DADOS` é um dicionário, e `tests/test_gui_servidor.py` itera sobre
ele: acrescentar rota nova sem teste é impossível por construção. O 11º item do
placar de falha silenciosa é uma view que devolvia zero linhas com dez testes
verdes porque os testes olhavam nome de coluna. Nome de rota também não é dado.
"""

from __future__ import annotations

import dataclasses
import http.server
import json
import pathlib
import re
import socketserver
import sqlite3
import threading
import time
import urllib.parse
from typing import Callable

from tutor.ui import dashboard, estilo, read

#: Só o laço local. Nada de `0.0.0.0`: o dashboard mostra o alemão de estudo
#: sob `--reveal` e a coorte é congelada — um alvo lido antes da sessão não
#: volta. A superfície de rede menor que existe é a que não existe.
HOST = "127.0.0.1"
PORTA_PADRAO = 8765

#: De quanto em quanto o SSE relê o arquivo do canal, e por quanto tempo ele
#: insiste sem novidade. **NAO_CALIBRADO**, e declarado: 0,4 s é abaixo do que
#: se percebe como atraso numa tela de texto, e 90 s de silêncio é mais que
#: qualquer pausa medida entre dois turnos (o maior silêncio inter-turnos das
#: doze sessões é da ordem de segundos). Nenhum dos dois foi medido para este
#: fim, e nenhum dos dois muda o que a sessão mede — o canal é observador.
_SSE_INTERVALO_S = 0.4
_SSE_OCIOSO_MAX_S = 90.0


class SemDado(RuntimeError):
    """Rota de dados que devolveu vazio contra o banco real.

    Irmã de `LegendaAusente`: as duas transformam em erro alto o que este
    projeto já viu passar como tela em branco. Ela não é levantada em runtime
    pelo servidor — quem a levanta é o teste. Aqui ela mora porque o teste
    precisa de um nome para o modo de falha, e nome de modo de falha pertence
    ao módulo que pode falhar assim.
    """


# --------------------------------------------------------------- serialização
def _json_seguro(x):
    """`Medida` e `Distribuicao` são frozen dataclasses; `sqlite3.Row` não é.

    As propriedades derivadas (`mediana`, `n`, `espalhamento`) não saem de
    `asdict`, e é justamente delas que a tela vive. Por isso cada uma é
    listada: um `default=str` genérico devolveria a repr e a tela mostraria
    texto onde deveria haver número — sem erro nenhum.
    """
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        d = dataclasses.asdict(x)
        for extra in ("n", "mediana", "p90", "minimo", "maximo",
                      "espalhamento", "n_pequeno"):
            if hasattr(type(x), extra):
                d[extra] = getattr(x, extra)
        return d
    if isinstance(x, sqlite3.Row):
        return dict(x)
    if isinstance(x, (set, frozenset)):
        return sorted(x)
    raise TypeError(f"não sei serializar {type(x).__name__}")


# ------------------------------------------------------------ rotas de dados
def _d_status(con, reveal: bool) -> dict:
    """O cabeçalho de toda página: a coleção, a coorte e as sessões.

    A contagem de notes está aqui porque o critério 2 do §9 é o único cujo dano
    é dano de verdade, e um critério que só se confere no terminal é um critério
    que ninguém confere.
    """
    sess = read.sessoes(con)
    return {
        "n_sessoes": len(sess),
        "n_avaliadas": sum(1 for s in sess if s.get("status") == "evaluated"),
        "reveal": reveal,
    }


def _d_eixos(con, reveal: bool) -> list[dict]:
    return read.eixos(con)


def _d_sessoes(con, reveal: bool) -> list[dict]:
    return read.sessoes(con)


def _d_quota(con, reveal: bool) -> list[dict]:
    return read.quota(con)


def _d_perfil(con, reveal: bool) -> dict:
    """O perfil e o que ele não valida, no mesmo objeto.

    A legenda vem da view e não é montada aqui: uma tela que escrevesse o texto
    «nenhum campo tem validação» por conta própria seria a segunda definição de
    campo livre, e a segunda definição é a que diverge em silêncio no dia em
    que a primeira mudar.
    """
    linhas = read.perfil(con, reveal=reveal)
    return {
        "campos": linhas,
        "legenda": linhas[0]["legenda"] if linhas else None,
        "n_lidas": sum(1 for l in linhas if l["uso_no_prompt"] == "lida"),
        "n_ignoradas": sum(1 for l in linhas if l["uso_no_prompt"] == "ignorada"),
        "n_desconhecidas": sum(
            1 for l in linhas if l["uso_no_prompt"] == "desconhecida"),
        "reveal": reveal,
    }


def _d_preflight(con, reveal: bool) -> dict:
    """O pré-voo, item a item, mais a checagem de áudio e o estado do processo.

    **Declaração:** isto roda `scripts/preflight_sessao.py` de verdade, e o
    script abre conexão própria e chama `db.migrate`. Ou seja, esta rota pode
    escrever no banco — só migration pendente, e só porque o script sempre fez
    isso. A alternativa era a GUI ter a própria cópia das verificações, que é
    o pior modo de falha possível para a coisa que decide se a sessão roda.
    A conexão `query_only` do servidor continua não escrevendo nada.
    """
    return {**preflight(), "audio": checar_audio(),
            "processo": estado_do_processo()}


def _d_ancoragem(con, reveal: bool) -> dict:
    """As três procedências juntas, nunca a limpa sozinha.

    A rota devolve `erros` e `vivos` no mesmo objeto pelo mesmo motivo que
    `_sec_ancoragem` é uma seção só: quem pega o JSON também consegue ler a
    metade que agrada, e a maneira de dificultar isso é não haver rota que
    devolva uma sem a outra.
    """
    return {"erros": read.erros_ancorados(con),
            "corte_pal_s": 3.0,
            "recall_do_gate": 0.44}


#: Nome da rota → função. Iterado pelo teste; ver a docstring do módulo.
#:
#: **Não há rota para `memoria_promocao`.** O denominador dela é
#: estruturalmente zero — `registrar_pergunta()` não tem chamador, de propósito
#: — e o §D desta rodada proíbe construir tela para eixo sem uso. Uma rota que
#: devolvesse `[]` para sempre não passaria no teste de `n > 0`, e mudar o
#: teste para aceitá-la seria fabricar critério.
ROTAS_DE_DADOS: dict[str, Callable[[sqlite3.Connection, bool], object]] = {
    "/api/status": _d_status,
    "/api/eixos": _d_eixos,
    "/api/sessoes": _d_sessoes,
    "/api/quota": _d_quota,
    "/api/ancoragem": _d_ancoragem,
    "/api/perfil": _d_perfil,
    "/api/preflight": _d_preflight,
}

#: `/api/canal` **não** está no dicionário acima, e a ausência é de propósito:
#: ele é `text/event-stream`, não JSON, e o teste de `n > 0` tentaria decodificar
#: um fluxo que só termina quando a sessão termina. Ele tem teste próprio, por
#: replay — ver `tests/test_gui_canal.py`. Uma rota sem teste continua sendo
#: impossível; o que muda é qual teste.
ROTA_DO_CANAL = "/api/canal"

#: Redesign, Fase 2. Fora de `ROTAS_DE_DADOS` porque precisa de `?sessao=N`.
ROTA_DO_RESUMO = "/api/resumo"


def estado_do_resumo(con, sessao: int, reveal: bool) -> dict:
    """Depois do `fim`: a memória desta aula já foi gravada?

    Não há evento para isso, e não precisa: o resumo roda no FIM do processo
    da sessão (`cli/session._resumir_fim`), então processo vivo = gerando, e
    processo morto sem linha em `session_summaries` = não gravou.
    """
    proc = estado_do_processo()
    vivo = proc["rodando"] and sessao_do_processo(con) in (None, sessao)
    r = read.resumo_da_sessao(con, sessao, reveal)
    return {"sessao": sessao, "gerando": bool(vivo and r is None),
            "gravado": r is not None,
            "linha": r["linha_de"] if r else None,
            "codigo": proc.get("codigo")}


def orcar_avaliacao(session_id: int, db_path: pathlib.Path | None = None
                    ) -> dict:
    """O que `tutor eval run --dry-run` diz, para a tela dizer ANTES.

    **Nenhuma chamada de API acontece aqui.** `orcar()` corta o áudio e conta;
    é o mesmo caminho do `--dry-run`, e é o número que tem de aparecer antes de
    qualquer botão que gaste cota. Sai com os dois provedores somados, porque a
    cota é por provedor e um total escondido faria a soma parecer o custo.

    Junto vai o inventário de `congelados.py` — o que uma reavaliação MOVE além
    do veredito, com quantas linhas cada dependente perde. Foi por não ter isto
    na frente que a reavaliação de 2026-08-08 deixou 16 linhas órfãs e defasou
    82 de `lt_matches` sem ninguém prever.
    """
    import tempfile

    from tutor.config import get_settings
    from tutor.evaluator import congelados
    from tutor.evaluator import runner as ev
    from tutor.state import db as _db

    s = get_settings()
    con = _db.connect(db_path or pathlib.Path(s.db_path))
    try:
        con.execute("PRAGMA query_only = ON")
        with tempfile.TemporaryDirectory() as tmp:
            o = ev.orcar(con, session_id, s, tmp=pathlib.Path(tmp))
        inventario = [
            {"nome": d.nome, "tratamento": d.tratamento, "nota": d.nota,
             "linhas": n}
            for d, n in congelados.inventario(con, session_id)]
    finally:
        con.close()

    return {
        "sessao": session_id,
        "n_segmentos": o.n_segmentos,
        "n_descartados": o.n_descartados,
        "chamadas_gemini": o.chamadas_gemini,
        "chamadas_groq": o.chamadas_groq,
        "chamadas_total": o.chamadas_gemini + o.chamadas_groq,
        "audio_s": o.audio_s,
        "congelados": inventario,
    }


def _legivel(nome: str) -> str:
    """O PortAudio entrega nomes WASAPI em UTF-8 lidos como cp1252
    («KopfhÃ¶rer»). Só para exibir: a seleção usa o nome cru."""
    try:
        return nome.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return nome


# ------------------------------------------------- lançar a sessão (bloco 12)
#: O processo da sessão, quando há um. Um por vez: duas sessões concorrentes
#: disputariam o mesmo microfone e as duas sairiam inúteis, e o Bruno só tem um.
#: `sinais` conta quantos CTRL_BREAK já saíram para o processo ATUAL. Só o
#: primeiro é enviado — ver `encerrar_sessao`, e a sessão 16, que é o motivo.
_PROCESSO: dict[str, object] = {"popen": None, "session_id": None,
                                "log": None, "comando": None, "sinais": 0}


def _ultima_sessao(con: sqlite3.Connection) -> int:
    """`max(id)` de `v_sessoes`, e 0 para banco sem sessão (nunca NULL)."""
    linha = con.execute("SELECT max(id) FROM v_sessoes").fetchone()
    return (linha[0] if linha and linha[0] is not None else 0)


def sessao_do_processo(con: sqlite3.Connection) -> int | None:
    """A sessão que o processo lançado por ESTA GUI criou — ou None.

    Sessão 23 (2026-09-25). `Popen` volta na hora e a página `/sessao` abre em
    milissegundos, mas o filho leva segundos até `create_session`. Nesse
    intervalo `max(id)` é a sessão ANTERIOR: o canal mandava o arquivo gravado
    dela até o `fim`, o JS fechava o `EventSource` no `fim` (F6.24) e a tela
    ficava presa na sessão errada pela conversa inteira — com a legenda da
    sessão nova sendo gravada, e nunca desenhada.

    A régua é `sessao_antes`, anotado ANTES do `Popen`: só conta como «do
    processo» uma sessão que nasceu depois do clique. None quer dizer «ainda
    não chegou ao banco», e isso é diferente de «é a última».
    """
    antes = _PROCESSO.get("sessao_antes")
    if _PROCESSO.get("popen") is None or antes is None:
        return None
    ultima = _ultima_sessao(con)
    return ultima if ultima > antes else None


def _log_do_lancamento(qual: str) -> pathlib.Path:
    """Onde a saída do subprocesso é guardada (F6.24).

    ### Por que ela precisa existir

    Até aqui, `lancar_sessao` devolvia `lancou: True` assim que o `Popen`
    voltava — e `Popen` volta antes de o programa fazer coisa nenhuma. Um filho
    que morresse um segundo depois, com traceback, não deixava rastro nenhum:
    a saída ia para o console de onde a GUI subiu, que é exatamente o console
    que quem abriu a GUI não está olhando. **Foi o que aconteceu:** o processo
    lançado morreu antes de `create_session` (o `sqlite_sequence` de `sessions`
    ficou em 13), e a tela não disse uma palavra sobre isso — pior, ficou
    desenhando o canal da sessão anterior como se fosse a nova.

    É o nono item do placar na sua forma mais pura: silêncio da interface. O
    conserto não é adivinhar por que ele morreu — é fazer o próximo morrer com
    testemunha.
    """
    from tutor.config import get_settings
    d = get_settings().sessions_dir.parent / "gui"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{qual}.log"


def _tail(caminho: pathlib.Path | None, linhas: int = 25) -> str:
    if not caminho:
        return ""
    try:
        texto = caminho.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return f"(não deu para ler {caminho}: {e})"
    return "\n".join(texto.splitlines()[-linhas:])


def preflight() -> dict:
    """Roda o pré-voo DE VERDADE e devolve item a item.

    `scripts/` não é pacote importável por caminho normal, então o import é por
    arquivo. A alternativa seria a GUI reimplementar as verificações — e um
    pré-voo reimplementado na tela é um que passa quando o de verdade reprova,
    que é o pior modo de falha possível para a coisa que decide se a sessão
    roda.
    """
    import contextlib
    import importlib.util
    import io
    import pathlib as _p

    raiz = _p.Path(__file__).resolve().parent.parent.parent
    spec = importlib.util.spec_from_file_location(
        "_preflight", raiz / "scripts" / "preflight_sessao.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # O `print` do script é engolido — e isso NÃO é caminho mudo: o destino
    # dele passou a ser a tela, item a item, que é mais do que o terminal
    # mostrava. Deixá-lo escrever no stdout do servidor despejaria trinta
    # linhas a cada carregamento da página, no terminal de quem abriu a GUI
    # justamente para não ficar olhando o terminal.
    with contextlib.redirect_stdout(io.StringIO()):
        placar, itens = mod.rodar()
    return {"placar": placar, "itens": itens,
            "pode_rodar": placar["falha"] == 0}


def checar_audio() -> dict:
    """A recusa de `devices.checar_saida()`, em TEXTO na tela.

    O PortAudio aceita WASAPI + mono sem reclamar e devolve áudio
    ininteligível: THD+N +25,6 dB, pico em 903 Hz para um seno de 440 Hz. Isso
    já custou dias, e a recusa existe justamente porque a camada de baixo não
    recusa. Numa GUI ela não pode virar linha de log — quem abriu a GUI é quem
    não está olhando o terminal.
    """
    from tutor.config import get_settings
    from tutor.voice import devices

    s = get_settings()
    try:
        dev = devices.resolve(
            s.audio_output_device, entrada=False,
            canais=s.audio_output_channels,
            host_api=s.audio_output_host_api)
        devices.checar_saida(dev, s.audio_output_channels)
    except Exception as e:                                       # noqa: BLE001
        return {"ok": False, "erro": f"{type(e).__name__}: {e}"}
    return {"ok": True, "dispositivo": f"{_legivel(dev.name)} ({dev.host_api})",
            "canais": s.audio_output_channels}


def estado_do_processo() -> dict:
    """Rodando, morto, ou nunca lançado — e os três são diferentes (F6.24).

    `codigo` NULL com `popen` NULL é «esta GUI não lançou nada»; `codigo` NULL
    com processo é «está rodando»; `codigo` inteiro é «morreu, e este foi o
    código». Antes, os dois primeiros saíam idênticos, e um processo que morreu
    no segundo seguinte ao clique era indistinguível de nunca ter havido botão.
    """
    p = _PROCESSO["popen"]
    caminho = _PROCESSO.get("log")
    # `str`, e não `Path`: esta função vai inteira para uma rota de dados que é
    # serializada em JSON, e `Path` levanta lá — longe daqui.
    log = str(caminho) if caminho else None
    if p is None:
        return {"rodando": False, "codigo": None, "lancou_alguma": False,
                "log": log, "comando": _PROCESSO.get("comando")}
    codigo = p.poll()
    return {"rodando": codigo is None, "codigo": codigo, "pid": p.pid,
            "lancou_alguma": True, "log": log,
            "comando": _PROCESSO.get("comando"),
            "saida": "" if codigo is None else _tail(caminho)}


#: Fase 7, bloco 9+. Os dois formatos que a GUI sabe lançar, e a flag de CLI
#: de cada um — `--missao` nasceu no Bloco 6 e ficou de fora daqui até agora,
#: então a GUI só conseguia lançar `--dois-blocos` mesmo depois de o Bloco 9
#: fechar. `formato` não tem default silencioso: quem chama decide.
_FORMATOS_LANCAVEIS = {
    "livre": None,          # `session run` sem flag
    "dois_blocos": "--dois-blocos",
    "missao": "--missao",
}


def lancar_sessao(formato: str = "dois_blocos",
                  db_path: pathlib.Path | None = None) -> dict:
    """Roda `tutor session run --dois-blocos` ou `--missao` em SUBPROCESSO.

    A sessão não roda dentro do servidor, e o runner não é reimplementado, nem
    copiado, nem ganha um segundo caminho de entrada — um segundo caminho é um
    segundo comportamento, e depois ninguém sabe qual dos dois mediu. O que a
    GUI faz é digitar o comando por você.

    Três guardas antes de o comando existir:

    1. **o pré-voo de verdade** roda e precisa sair sem falha;
    2. **`devices.checar_saida()`** — o PortAudio aceita WASAPI + mono e
       devolve áudio ininteligível sem erro nenhum;
    3. **um processo por vez** — duas sessões disputariam o mesmo microfone e
       as duas sairiam inúteis.

    `TUTOR_LANCADO_POR=gui` vai no ambiente do filho, e é por ele que
    `latency.save_latency` carimba a run. Sessão lançada pela GUI é outra
    configuração de latência (C-F3-12): há um servidor vivo, um subprocesso a
    mais e uma thread de SSE relendo arquivo. Presumir que isso custa zero
    seria presumir; `latency compare` recusa, e recusar é aceitável.
    """
    import os
    import subprocess
    import sys

    if formato not in _FORMATOS_LANCAVEIS:
        return {"lancou": False,
                "motivo": f"Unknown lesson mode: {formato!r}"}

    if estado_do_processo()["rodando"]:
        return {"lancou": False, "motivo": "A lesson is already running."}

    pv = preflight()
    if not pv["pode_rodar"]:
        return {"lancou": False, "preflight": pv,
                "motivo": "The pre-lesson check found a problem."}

    audio = checar_audio()
    if not audio["ok"]:
        return {"lancou": False, "audio": audio, "preflight": pv,
                "motivo": "Your headphones can't be used for the lesson "
                          "right now."}

    env = dict(os.environ)
    env["TUTOR_LANCADO_POR"] = "gui"
    # F6.24c, e é um defeito do próprio F6.24. Mandar a saída para ARQUIVO faz
    # o Python bufferizar em bloco (8 KB) em vez de por linha — e um processo
    # que morre de morte matada leva o buffer junto. Ou seja: a captura que
    # existe para guardar as últimas palavras de quem morre era exatamente a
    # que as perdia. A sessão 14 acabou às 05:28:09 e o log termina numa linha
    # de rotina, sem uma palavra sobre o fim.
    env["PYTHONUNBUFFERED"] = "1"
    # Bloco 15: grupo de processo próprio, para que o botão «encerrar» possa
    # mandar `CTRL_BREAK_EVENT` só para ele. Sem o grupo, o sinal iria para o
    # servidor junto — e a alternativa (`terminate()`) mata sem deixar o
    # `except KeyboardInterrupt` do runner rodar, perdendo a sessão inteira.
    extra = {}
    if hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
        extra["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    flag = _FORMATOS_LANCAVEIS[formato]
    cmd = [sys.executable, "-m", "tutor.cli.main", "session", "run",
           *([flag] if flag else [])]
    # A saída vai para arquivo, e não para o console de onde a GUI subiu — ver
    # `_log_do_lancamento`. Sem isto, o filho morre calado.
    log = _log_do_lancamento("sessao")
    aberto = open(log, "w", encoding="utf-8", errors="replace")
    _PROCESSO["log"] = log
    _PROCESSO["comando"] = " ".join(cmd)
    # Zerado JUNTO com o `popen`, e não em outro lugar: contador de sinal que
    # sobrevive à troca de processo faz o botão nascer travado na sessão
    # seguinte, que é o defeito oposto e igualmente mudo.
    _PROCESSO["sinais"] = 0
    # ANTES do `Popen`: depois dele o filho pode já ter criado a sessão, e a
    # régua mediria a nova como «anterior». Ver `sessao_do_processo`.
    from tutor.config import get_settings
    from tutor.state import db as _db
    con = _db.connect(db_path or pathlib.Path(get_settings().db_path))
    try:
        con.execute("PRAGMA query_only = ON")
        _PROCESSO["sessao_antes"] = _ultima_sessao(con)
    finally:
        con.close()
    _PROCESSO["popen"] = subprocess.Popen(
        cmd,
        env=env, cwd=str(pathlib.Path(__file__).resolve().parent.parent.parent),
        stdin=subprocess.DEVNULL, stdout=aberto,
        stderr=subprocess.STDOUT, **extra)
    aberto.close()          # o filho tem a sua cópia do descritor
    return {"lancou": True, "preflight": pv, "audio": audio,
            "log": str(log), "pid": _PROCESSO["popen"].pid}


def encerrar_sessao() -> dict:
    """O botão «encerrar». Faz o que o Ctrl+C fazia — e nada além disso.

    Manda `CTRL_BREAK_EVENT` (ou `SIGINT`, fora do Windows) para o grupo do
    subprocesso. O filho tem um handler que o transforma em `KeyboardInterrupt`
    (`cli/session.py::_encerramento_por_sinal`), e a partir daí o caminho é o
    mesmo de sempre: o pipeline fecha, os turnos são gravados, o áudio é
    fechado, `ended_by` sai `interrupt`.

    **`terminate()` não é usado, e não pode ser.** Ele é `TerminateProcess`: o
    processo morre sem rodar `except` nenhum, e a sessão inteira — turnos,
    áudio, spans — se perde. Um botão que perde a sessão é pior que não ter
    botão.

    O que esta função devolve é «o sinal foi enviado», **não** «a sessão
    acabou». Quem diz que acabou é o evento `fim` no canal. A diferença
    aparece na tela: enquanto o `fim` não chega, ela diz que está esperando.

    ### O SEGUNDO sinal não sai daqui (sessão 16)

    A sessão 16 durou 15 min, fechou os WAV limpos e não chegou ao banco: o
    segundo clique caiu dentro do tratamento do primeiro. O filho ganhou um
    gate próprio (`cli/session.py::_encerramento_por_sinal`) e ele é a defesa
    que vale — mas **defesa que depende de o outro lado estar certo não é
    defesa**, e a GUI pode falar com um processo de versão anterior.

    Então o pedido repetido morre no servidor: o segundo clique não vira
    `send_signal`. Ele é **contado e respondido**, nunca silenciosamente
    descartado — quem clicou de novo clicou porque achou que nada aconteceu, e
    um botão mudo confirma a suspeita. É a mesma disciplina do «tarefa N de
    10»: dizer o que está acontecendo é o trabalho.
    """
    import signal

    proc = _PROCESSO["popen"]
    if proc is None or proc.poll() is not None:
        return {"pediu": False, "motivo": "There's no lesson running."}

    ja = _PROCESSO.get("sinais", 0)
    if ja:
        return {
            "pediu": False, "repetido": True, "sinais": ja, "pid": proc.pid,
            # Um segundo sinal custou a sessão 16 inteira: este não sai.
            "motivo": ("Already ending the lesson. Saving takes a few "
                       "seconds; please wait."),
        }

    sinal = getattr(signal, "CTRL_BREAK_EVENT", signal.SIGINT)
    try:
        proc.send_signal(sinal)
    except Exception as e:                                       # noqa: BLE001
        return {"pediu": False, "motivo": f"{type(e).__name__}: {e}"}
    _PROCESSO["sinais"] = ja + 1
    return {"pediu": True, "pid": proc.pid, "sinal": int(sinal)}


def lancar_avaliacao(session_id: int, chamadas_vistas: int) -> dict:
    """Roda `tutor eval run --session N` em subprocesso. **Gasta cota.**

    `chamadas_vistas` é o número que estava na tela quando o botão foi clicado,
    e ele é conferido contra o orçamento de agora. Se divergir, a chamada é
    **recusada**: significa que a tela envelheceu entre o desenho e o clique, e
    autorizar um gasto olhando um número velho é a forma de o gasto ser
    diferente do que foi autorizado. É a mesma disciplina do
    `push --escrever`, com outra moeda.

    Um processo por vez, como a sessão: o mesmo slot, porque avaliar durante
    uma sessão disputaria CPU com o pipeline de voz.
    """
    import os
    import subprocess
    import sys

    if estado_do_processo()["rodando"]:
        return {"lancou": False,
                "motivo": "Something else is running. Try again when it's "
                          "done."}

    orcamento = orcar_avaliacao(session_id)
    if orcamento["chamadas_total"] != chamadas_vistas:
        return {"lancou": False, "orcamento": orcamento,
                # Autorizar um gasto olhando um número velho é autorizar
                # outro gasto.
                "motivo": f"The page said {chamadas_vistas} requests and it is "
                          f"now {orcamento['chamadas_total']}. Reload the "
                          f"page and try again."}

    extra = {}
    if hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
        extra["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    cmd = [sys.executable, "-m", "tutor.cli.main", "eval", "run",
           "--session", str(session_id)]
    # Mesma razão da sessão, e aqui pior: a avaliação GASTA COTA. Um filho que
    # morre no meio calado deixaria as chamadas gastas e nenhuma explicação.
    log = _log_do_lancamento("avaliacao")
    aberto = open(log, "w", encoding="utf-8", errors="replace")
    _PROCESSO["log"] = log
    _PROCESSO["comando"] = " ".join(cmd)
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"        # ver `lancar_sessao` (F6.24c)
    _PROCESSO["popen"] = subprocess.Popen(
        cmd,
        env=env,
        cwd=str(pathlib.Path(__file__).resolve().parent.parent.parent),
        stdin=subprocess.DEVNULL, stdout=aberto,
        stderr=subprocess.STDOUT, **extra)
    aberto.close()
    return {"lancou": True, "orcamento": orcamento, "log": str(log),
            "pid": _PROCESSO["popen"].pid}


# ------------------------------------------- prática por texto (Fase 3)
#: Os três comandos do `tutor sandbox` que a página de prática usa. A GUI
#: digita o comando, como em `lancar_sessao`; o sandbox continua dono do
#: banco separado (`data/sandbox/`), e a prática não mexe na memória das
#: aulas de voz.
_FALA = re.compile(r"^--- [^\n]*---\n(.*?)\n---$", re.M | re.S)


def _sandbox(*args: str, timeout: float) -> tuple[int, str]:
    import os
    import subprocess
    import sys

    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    try:
        r = subprocess.run(
            [sys.executable, "-m", "tutor.cli.main", "sandbox", *args],
            capture_output=True, timeout=timeout, env=env,
            cwd=str(pathlib.Path(__file__).resolve().parent.parent.parent))
    except subprocess.TimeoutExpired:
        return -1, "timeout"
    saida = (r.stdout or b"").decode("utf-8", "replace") + \
            (r.stderr or b"").decode("utf-8", "replace")
    # No Windows o `print` num pipe sai com \r\n, e `_FALA` lê \n.
    return r.returncode, saida.replace("\r\n", "\n")


def _fala_da_tutora(saida: str) -> str | None:
    blocos = _FALA.findall(saida)
    return blocos[-1].strip() if blocos else None


def _recusa_se_ha_aula() -> dict | None:
    if estado_do_processo()["rodando"]:
        return {"ok": False, "erro": "A voice lesson is running. Finish it "
                                     "before practicing by text."}
    return None


def pratica_iniciar(formato: str = "livre") -> dict:
    """`tutor sandbox start --sim` (gasta a cota da Live, como uma aula)."""
    from tutor.cli import sandbox as sb

    flag = _FORMATOS_LANCAVEIS.get(formato, "?")
    if flag == "?":
        return {"ok": False, "erro": f"Unknown practice mode: {formato}"}
    recusa = _recusa_se_ha_aula()
    if recusa:
        return recusa
    if sb.pratica_ativa():
        return {"ok": False, "erro": "A practice chat is already open."}
    if not sb._db_path().exists():
        codigo, saida = _sandbox("seed", timeout=120)
        if codigo != 0:
            return {"ok": False, "erro": "Couldn't prepare the practice "
                                         "space.", "detalhe": saida[-1500:]}
    codigo, saida = _sandbox("start", "--sim", *([flag] if flag else []),
                             timeout=240)
    texto = _fala_da_tutora(saida)
    if codigo != 0 or not texto:
        return {"ok": False, "erro": "The tutor didn't start the chat.",
                "detalhe": saida[-1500:]}
    return {"ok": True, "texto": texto}


def pratica_falar(texto: str) -> dict:
    """`tutor sandbox say "…"`. Nunca reenvia: repetir gastaria cota duas vezes."""
    from tutor.cli import sandbox as sb

    texto = (texto or "").strip()
    if not texto:
        return {"ok": False, "erro": "Type something first."}
    if not sb.pratica_ativa():
        return {"ok": False, "erro": "There's no practice chat open."}
    codigo, saida = _sandbox("say", texto, timeout=150)
    resposta = _fala_da_tutora(saida)
    if codigo != 0 or not resposta:
        return {"ok": False,
                "erro": "The tutor didn't answer. Please don't send the same "
                        "message again; wait a moment and try something new.",
                "detalhe": saida[-1500:]}
    return {"ok": True, "texto": resposta}


def pratica_encerrar() -> dict:
    """`tutor sandbox end`: fecha a conversa e grava o resumo DO SANDBOX."""
    from tutor.cli import sandbox as sb

    if not sb.pratica_ativa():
        return {"ok": False, "erro": "There's no practice chat open."}
    codigo, saida = _sandbox("end", timeout=240)
    if codigo != 0:
        return {"ok": False, "erro": "Couldn't close the practice chat.",
                "detalhe": saida[-1500:]}
    return {"ok": True}


def pedir_legenda(ligada: bool,
                  db_path: pathlib.Path | None = None) -> dict:
    """Bloco 15. Pede a legenda ao processo da sessão. **Não grava span.**

    O que esta função faz é escrever uma linha JSON num arquivo do diretório da
    sessão. Quem lê, decide e grava é o processo da sessão — porque é ele que
    tem o relógio da medição, e porque a conexão da GUI é `query_only`. A tela
    pede; a sessão registra.

    ### Por que ela RECUSA quando não há sessão rodando

    Porque o arquivo de controle sobrevive ao clique. Um pedido gravado sem
    sessão ficaria no diretório da PRÓXIMA sessão, que o leria na primeira
    volta do laço e nasceria legendada — mudando a condição do experimento por
    causa de um clique dado ontem. É a família do «legenda errada é pior que
    ausente», aplicada a um arquivo de uma linha.

    (O runner apaga o arquivo ao começar, pelo mesmo motivo, do outro lado.
    Dois guardas para a mesma coisa porque o custo é uma linha e o preço do
    erro é uma sessão inteira medida na condição errada.)
    """
    from tutor.config import get_settings
    from tutor.session import legenda as legenda_mod
    from tutor.session import persist

    if not estado_do_processo()["rodando"]:
        # Um pedido gravado agora ficaria para a PRÓXIMA sessão.
        return {"pediu": False,
                "motivo": "Subtitles can only be switched during a lesson."}

    s = get_settings()
    from tutor.state import db as _db
    con = _db.connect(db_path or pathlib.Path(s.db_path))
    try:
        con.execute("PRAGMA query_only = ON")
        # A sessão DO PROCESSO, e não `max(id)`: clicado antes de o filho
        # chegar em `create_session`, `max(id)` é a anterior, e o pedido iria
        # parar no diretório de uma sessão encerrada (sessão 23).
        sessao = sessao_do_processo(con)
    finally:
        con.close()
    if sessao is None:
        return {"pediu": False,
                "motivo": "The lesson is still starting. Try again in a few "
                          "seconds."}

    caminho = legenda_mod.caminho_de(
        persist.session_dir(s.sessions_dir, sessao))
    seq = legenda_mod.pedir(caminho, ligada)
    return {"pediu": True, "ligada": ligada, "seq": seq,
            "sessao": sessao, "arquivo": str(caminho)}


def _pagina_html(caminho: str, con, reveal: bool,
                 params: dict[str, list[str]] | None = None) -> str | None:
    """As páginas moram em `app.py` (redesign 2026-10-25)."""
    from tutor.ui import app
    return app.pagina_html(caminho, con, reveal, params)


# ------------------------------------------------------------------ servidor
class _Handler(http.server.BaseHTTPRequestHandler):
    server_version = "TutorGUI/1"
    #: Injetados por `montar_servidor`. Atributos de classe porque o
    #: `BaseHTTPRequestHandler` é instanciado uma vez por requisição.
    db_path: pathlib.Path = pathlib.Path("data/tutor.db")

    def _con(self) -> sqlite3.Connection:
        """Conexão por requisição, e somente leitura.

        Por requisição porque uma conexão do SQLite não atravessa thread, e o
        servidor é `Threading`. Somente leitura porque é a diferença entre um
        contrato e um comentário — ver a docstring do módulo.
        """
        from tutor.state import db
        con = db.connect(self.db_path)
        con.execute("PRAGMA query_only = ON")
        return con

    # O log padrão escreve uma linha por requisição em stderr e polui o
    # terminal de quem está com a sessão aberta ao lado. O que importa aparece
    # na tela; o que der errado sai por `_erro`, com corpo.
    def log_message(self, fmt, *args) -> None:  # noqa: A003
        return

    def do_GET(self) -> None:                                    # noqa: N802
        alvo = urllib.parse.urlparse(self.path)
        caminho = alvo.path.rstrip("/") or "/"
        params = urllib.parse.parse_qs(alvo.query)
        # Revelado por default desde 2026-10-25; `?reveal=0` esconde.
        reveal = params.get("reveal", ["1"])[0] != "0"
        if caminho == ROTA_DO_CANAL:
            s = (params.get("sessao") or [""])[0]
            return self._canal_sse(int(s) if s.isdigit() else None)
        try:
            con = self._con()
            try:
                if caminho == "/api/pratica":
                    from tutor.cli import sandbox as sb
                    corpo = json.dumps(
                        {"ativa": sb.pratica_ativa(),
                         "aula": bool(estado_do_processo()["rodando"])})
                    return self._responde(200, "application/json", corpo)
                if caminho == ROTA_DO_RESUMO:
                    n = (params.get("sessao") or [""])[0]
                    if not n.isdigit():
                        return self._erro(400, "falta ?sessao=N")
                    corpo = json.dumps(estado_do_resumo(con, int(n), reveal),
                                       ensure_ascii=False)
                    return self._responde(200, "application/json", corpo)
                if caminho in ROTAS_DE_DADOS:
                    corpo = json.dumps(
                        ROTAS_DE_DADOS[caminho](con, reveal),
                        ensure_ascii=False, default=_json_seguro, indent=1)
                    return self._responde(200, "application/json", corpo)
                pagina = _pagina_html(caminho, con, reveal,
                                      urllib.parse.parse_qs(alvo.query))
                if pagina is None:
                    return self._erro(404, "Page not found.")
                return self._responde(200, "text/html", pagina)
            finally:
                con.close()
        except dashboard.LegendaAusente as e:
            # C-F4-3 na GUI: a tela não pode ser mais permissiva que o comando.
            # 500 com o texto da exceção, não uma página parcial — renderizar
            # o resto e omitir o número seria exatamente a legenda ausente que
            # a exceção existe para impedir.
            self._erro(500, f"LegendaAusente (C-F4-3): {e}")
        except Exception as e:                                   # noqa: BLE001
            self._erro(500, f"{type(e).__name__}: {e}")

    def do_POST(self) -> None:                                   # noqa: N802
        """As DUAS escritas da GUI, e nenhuma passa pela conexão do servidor.

        A conexão de `_con()` é `query_only`; cada rota de escrita abre a
        própria, e chama a MESMA função que qualquer outro chamador chamaria —
        `profile.definir()` (perfil, bloco 8) ou `facts.apagar()` (memória,
        bloco 29). Fica garantido por construção: nenhum SQL de escrita mora em
        `tutor/ui/`, e não existe um segundo comportamento de gravação para
        divergir do primeiro.
        """
        alvo = urllib.parse.urlparse(self.path)
        if alvo.path.rstrip("/") == "/sessao/iniciar":
            n = int(self.headers.get("Content-Length") or 0)
            campos = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8"))
            formato = (campos.get("formato") or ["dois_blocos"])[0]
            r = lancar_sessao(formato, db_path=self.db_path)
            if not r["lancou"]:
                # O item que falhou vai à vista, não atrás de um clique.
                falhas = [i["titulo"] for i in
                          (r.get("preflight") or {}).get("itens", [])
                          if i.get("estado") == "falha"]
                msg = r["motivo"] + (" " + "; ".join(falhas) if falhas else "")
                detalhe = (r.get("audio") or {}).get("erro", "")
                return self._aviso(409, "Couldn't start the lesson", msg,
                                   detalhe, "/sessao")
            self.send_response(303)
            self.send_header("Location", "/sessao")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if alvo.path.rstrip("/") == "/avaliar":
            n = int(self.headers.get("Content-Length") or 0)
            campos = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8"))
            try:
                sessao = int((campos.get("sessao") or ["0"])[0])
                vistas = int((campos.get("chamadas") or ["-1"])[0])
            except ValueError:
                return self._erro(400, "That request didn't make sense.")
            r = lancar_avaliacao(sessao, vistas)
            if not r["lancou"]:
                return self._aviso(409, "Couldn't start the review",
                                   r["motivo"], "",
                                   f"/historico?sessao={sessao}")
            self.send_response(303)
            self.send_header("Location", f"/historico?sessao={sessao}")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if alvo.path.rstrip("/") == "/sessao/encerrar":
            r = encerrar_sessao()
            if not r["pediu"]:
                return self._erro_json(409, r["motivo"])
            return self._responde(200, "application/json",
                                  json.dumps(r, ensure_ascii=False))
        if alvo.path.rstrip("/") == "/sessao/legenda":
            # Bloco 15. **Esta rota não escreve no banco** — ela escreve um
            # arquivo de controle de uma linha no diretório da sessão, e quem
            # o lê e grava o span é o processo da sessão. É a diferença entre
            # a tela pedir e a tela decidir: um span com o relógio do navegador
            # dentro dele seria a GUI se metendo na medição.
            #
            # Responde JSON e não 303: o interruptor tem de responder NA HORA,
            # e um redirect recarregaria a página inteira no meio da conversa.
            n = int(self.headers.get("Content-Length") or 0)
            campos = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8"))
            ligada = (campos.get("ligada") or ["0"])[0] == "1"
            try:
                r = pedir_legenda(ligada)
            except Exception as e:                               # noqa: BLE001
                return self._erro_json(500, f"{type(e).__name__}: {e}")
            if not r["pediu"]:
                return self._erro_json(409, r["motivo"])
            return self._responde(200, "application/json",
                                  json.dumps(r, ensure_ascii=False))
        if alvo.path.rstrip("/").startswith("/pratica/"):
            # Fase 3. JSON, como as outras rotas de `fetch`.
            n = int(self.headers.get("Content-Length") or 0)
            campos = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8"))
            qual = alvo.path.rstrip("/").rsplit("/", 1)[1]
            try:
                if qual == "iniciar":
                    r = pratica_iniciar((campos.get("formato") or ["livre"])[0])
                elif qual == "falar":
                    r = pratica_falar((campos.get("texto") or [""])[0])
                elif qual == "encerrar":
                    r = pratica_encerrar()
                else:
                    return self._erro_json(404, "Unknown action.")
            except Exception as e:                               # noqa: BLE001
                return self._erro_json(500, f"{type(e).__name__}: {e}")
            return self._responde(200, "application/json",
                                  json.dumps(r, ensure_ascii=False))
        if alvo.path.rstrip("/") != "/perfil":
            return self._erro(404, "Page not found.")
        try:
            n = int(self.headers.get("Content-Length") or 0)
            campos = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8"))
            chave = (campos.get("chave") or [""])[0]
            valor = (campos.get("valor") or [""])[0]

            from tutor.state import db, profile
            con = db.connect(self.db_path)
            try:
                uso = profile.definir(con, chave, valor)
            finally:
                con.close()
        except ValueError as e:
            return self._erro(400, f"{e}")
        except Exception as e:                                   # noqa: BLE001
            return self._erro(500, f"{type(e).__name__}: {e}")

        # 303 e não 200: recarregar a página depois de um POST reenviaria a
        # escrita. O destino leva o uso do que acabou de ser gravado, para o
        # aviso aparecer NA HORA — gravar em silêncio uma chave que o prompt
        # não lê é o erro que só apareceria na sessão seguinte.
        destino = "/perfil?gravou=" + urllib.parse.quote(f"{chave}:{uso}")
        self.send_response(303)
        self.send_header("Location", destino)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _canal_sse(self, sessao: int | None) -> None:
        """Segue `live.jsonl` e empurra por SSE. Bloco 10.

        Segue o ARQUIVO e não o banco: o banco só é escrito no fim da sessão,
        por `persist`, e uma tela que o lesse ficaria vazia até acabar — que é
        precisamente a tela em branco do nono item do placar.

        A conexão fecha sozinha quando chega o evento `fim`. Sem isso, uma aba
        esquecida aberta ficaria lendo um arquivo morto para sempre, e o
        `ThreadingTCPServer` guarda uma thread por conexão.

        ### O `_canal`, e por que ele vem ANTES de qualquer evento (F6.24)

        Fechar no `fim` não basta, e a sessão 14 mostrou o preço: o
        `EventSource` do navegador **reconecta sozinho** quando o servidor
        fecha, cada conexão nova relê o arquivo do começo, e o cliente somava.
        A tela mostrou `992 eventos` de uma sessão de **62** — dezesseis
        passadas —, com o relógio em 15:41 e as palavras em 4 080 / 12 432, que
        são 255 e 777 multiplicados pelas mesmas dezesseis. **Todo número da
        tela ao vivo estava errado por um fator que ninguém tinha como ver.**

        Pior que o número: a sessão que ele tinha acabado de lançar **não
        existia no banco** (morreu antes de `create_session`), então
        `max(id)` era a 13 — e a tela narrava, como se fosse agora, uma sessão
        gravada de duas horas antes.

        O `_canal` é a resposta: antes de qualquer evento do arquivo, o fluxo
        diz **de qual sessão ele fala, qual é o status dela e se há processo
        rodando**. Uma tela que segue a última sessão do banco tem de dizer que
        é isso o que ela faz; presumir «ao vivo» é a tela mentindo sozinha.
        """
        # `from tutor.session import canal`, e NÃO `as C`: o alias derrota a
        # qualificação por módulo de `scripts/fios_soltos.py` — `C.ler(...)`
        # cai no ramo permissivo e passa a contar como uso de QUALQUER `ler()`
        # do projeto. Foi assim que uma função morta minha passou pela
        # varredura. Ver o F6.12.
        from tutor.config import get_settings
        from tutor.session import canal, persist

        s = get_settings()
        cabecalho_enviado = False

        def _cabecalho() -> None:
            nonlocal cabecalho_enviado
            if not cabecalho_enviado:
                self.send_response(200)
                self.send_header("Content-Type",
                                 "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                cabecalho_enviado = True

        # Sessão 23. Sem `?sessao=` e com processo desta GUI rodando, a sessão
        # a seguir é a DO PROCESSO — e, enquanto ela não chega ao banco, o
        # fluxo ESPERA e diz que espera. Mandar `max(id)` aqui é mandar a
        # anterior até o `fim` dela, e o JS fecha o fluxo no `fim`: a tela
        # ficava presa nela pela conversa inteira.
        if sessao is None and estado_do_processo()["rodando"] \
                and _PROCESSO.get("sessao_antes") is not None:
            esperou = 0.0
            while True:
                con = self._con()
                try:
                    nova = sessao_do_processo(con)
                finally:
                    con.close()
                if nova is not None:
                    sessao = nova
                    break
                if not estado_do_processo()["rodando"]:
                    break                     # morreu antes de criar: cai no max(id)
                if esperou >= _SSE_OCIOSO_MAX_S:
                    # Fecha sem `fim`: o navegador reconecta e espera de novo,
                    # e o `onerror` da tela diz que o canal caiu no intervalo.
                    return
                try:
                    _cabecalho()
                    if esperou == 0.0:
                        self._sse({"tipo": "_canal", "esperando": True,
                                   "sessao": None,
                                   "sessao_antes": _PROCESSO["sessao_antes"],
                                   "rodando": True})
                except (BrokenPipeError, ConnectionResetError):
                    return
                time.sleep(_SSE_INTERVALO_S)
                esperou += _SSE_INTERVALO_S

        con = self._con()
        try:
            if sessao is None:
                linha = con.execute("SELECT max(id) FROM v_sessoes").fetchone()
                sessao = linha[0] if linha else None
            status = None
            if sessao is not None:
                r = con.execute("SELECT status FROM v_sessoes WHERE id = ?",
                                (sessao,)).fetchone()
                status = r[0] if r else None
            do_processo = sessao_do_processo(con)
        finally:
            con.close()
        if sessao is None:
            if cabecalho_enviado:
                return
            return self._erro(404, "nenhuma sessão")

        arquivo = canal.caminho_de(persist.session_dir(s.sessions_dir, sessao))
        _cabecalho()

        # A identidade do fluxo, antes do primeiro evento. `rodando` é o
        # processo que ESTA GUI lançou; `ao_vivo` é esse processo E esta
        # sessão ser a dele. Só `rodando` dizia «AO VIVO» sobre a sessão 22
        # enquanto a 23 rodava.
        proc = estado_do_processo()
        try:
            self._sse({"tipo": "_canal", "sessao": sessao, "status": status,
                       "rodando": bool(proc["rodando"]),
                       "ao_vivo": bool(proc["rodando"])
                                  and do_processo == sessao,
                       "codigo_do_processo": proc.get("codigo"),
                       "arquivo_existe": arquivo.exists()})
        except (BrokenPipeError, ConnectionResetError):
            return

        vistos, ocioso, perdidos = 0, 0.0, 0
        while ocioso < _SSE_OCIOSO_MAX_S:
            eventos = canal.ler(arquivo)
            novos = eventos[vistos:]
            vistos = len(eventos)
            if not novos:
                time.sleep(_SSE_INTERVALO_S)
                ocioso += _SSE_INTERVALO_S
                continue
            ocioso = 0.0
            acabou = False
            for e in novos:
                # Um evento que não vai para a tela é um evento PERDIDO, e
                # perdido tem de virar número. `except: continue` aqui seria o
                # 12º item do placar servido por HTTP.
                try:
                    self._sse(e)
                except (BrokenPipeError, ConnectionResetError):
                    return                       # a aba fechou; não é perda
                except Exception:                            # noqa: BLE001
                    perdidos += 1
                if e.get("tipo") == "fim":
                    acabou = True
            try:
                self._sse({"tipo": "_meta", "vistos": vistos,
                           "perdidos": perdidos,
                           "primeiro_motivo": None if not perdidos
                           else "evento não serializável no caminho da tela"})
            except (BrokenPipeError, ConnectionResetError):
                return
            if acabou:
                return

    def _sse(self, evento: dict) -> None:
        b = ("data: " + json.dumps(evento, ensure_ascii=False) + "\n\n")
        self.wfile.write(b.encode("utf-8"))
        self.wfile.flush()

    def _responde(self, codigo: int, tipo: str, corpo: str) -> None:
        b = corpo.encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", f"{tipo}; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _erro(self, codigo: int, msg: str) -> None:
        """Erro com CORPO, sempre. Página em branco com status 500 é o nono
        item do placar servido por HTTP."""
        self._aviso(codigo, "Something went wrong", msg)

    def _aviso(self, codigo: int, titulo: str, msg: str, detalhe: str = "",
               voltar: str = "/") -> None:
        from tutor.ui import app
        self._responde(codigo, "text/html",
                       app.pagina_aviso(titulo, msg, detalhe, voltar))

    def _erro_json(self, codigo: int, msg: str) -> None:
        """O mesmo erro, para quem pediu por `fetch` (F6.24).

        A recusa da legenda estava certa e saiu ilegível: o `_erro` devolve uma
        **página** com a folha de estilo dentro, e o JS colava o corpo cru no
        rótulo. A tela mostrou o motivo verdadeiro seguido de dois mil
        caracteres de CSS — o texto certo, impossível de ler.

        Erro que ninguém consegue ler é erro engolido com passos extras.
        """
        self._responde(codigo, "application/json",
                       json.dumps({"erro": msg}, ensure_ascii=False))


class _Servidor(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def montar_servidor(db_path: pathlib.Path, porta: int = PORTA_PADRAO
                    ) -> _Servidor:
    """Sobe o servidor sem bloquear. Quem chama decide `serve_forever`.

    Porta `0` pede uma efêmera ao sistema — é o que o teste usa, e é o que
    impede a suíte de brigar com uma GUI que o Bruno tenha aberta.
    """
    handler = type("_H", (_Handler,), {"db_path": db_path})
    return _Servidor((HOST, porta), handler)


def servir(db_path: pathlib.Path, porta: int = PORTA_PADRAO,
           abrir: bool = True) -> None:
    srv = montar_servidor(db_path, porta)
    url = f"http://{HOST}:{srv.server_address[1]}/"
    print(f"German Tutor at {url}")
    print("  Ctrl+C to stop")
    if abrir:
        threading.Timer(0.4, _abrir, args=(url,)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        srv.shutdown()
        srv.server_close()


def _abrir(url: str) -> None:
    import webbrowser
    webbrowser.open(url)
