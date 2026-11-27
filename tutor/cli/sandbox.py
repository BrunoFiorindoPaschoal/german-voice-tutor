"""`tutor sandbox` — o aluno simulado conversa em alemão com a tutora, turno a turno.

### Para que serve

A tutora só é exercitada por uma pessoa: o Bruno, tentando aprender. Quem está
aprendendo **não sonda o instrumento de propósito** — não pede a regra de
gramática em alemão só para ver se ela recusa, não fala português no meio, não
produz um erro de caso específico para ver se sai recast ou explicação. E os
defeitos desse tipo custaram uma sessão real cada até hoje.

Estes comandos deixam o aluno simulado fazer isso, contra a **mesma** tutora.

### O que é a mesma coisa, e o que não é

**Igual:** a Live API, o `GEMINI_MODEL_LIVE`, a `system_instruction` montada por
`build_system_prompt`, as ferramentas, a voz, a modalidade de saída (áudio
nativo). Ela fala exatamente como fala para ele.

**Diferente:** o aluno digita em vez de falar. Portanto **nada acústico está ao
alcance** — prosódia, hesitação, barge-in, VAD, corte de fala, latência
voz-a-voz. E como a persona é uma SONDA ADVERSARIAL, quota de fala,
palavras/turno e composição de bloco destas sessões **não significam nada como
pedagogia**: foram produzidas por um interlocutor tentando quebrar as regras,
não aprender.

### O isolamento é de CAMINHO, e não de disciplina

Tudo aqui roda contra `data/sandbox/tutor.db`, uma cópia. O `data/tutor.db` do
Bruno **não é aberto para escrita por nenhum comando deste módulo**, e a razão é
medida: `persist.create_session` escreve `production_events('targeted')` **antes
de qualquer turno** (`persist.py:81-86`), movendo o `ORDER BY targeted ASC` que
o planner usa — uma sessão minha, mesmo abortada no primeiro segundo, empurraria
itens reais para fora da próxima pauta dele. E `production_state`/`v_eixo_vivos`
não fazem join com `sessions`, então nenhuma coluna poderia protegê-los.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

import typer
from rich.console import Console

from tutor.config import ROOT, get_settings
from tutor.session import turno
from tutor.state import db

app = typer.Typer(no_args_is_help=True,
                  help="O aluno simulado conversando com a tutora (banco separado).")
console = Console()

#: Onde vive o sandbox inteiro. Sobrescritível por env var para que um teste
#: nunca precise chegar perto do diretório de verdade.
def _raiz() -> pathlib.Path:
    return pathlib.Path(
        os.environ.get("TUTOR_SANDBOX_DIR", str(ROOT / "data" / "sandbox")))


def _db_path() -> pathlib.Path:
    return _raiz() / "tutor.db"


def _sessions_dir() -> pathlib.Path:
    return _raiz() / "sessions"


def _pid_path() -> pathlib.Path:
    return _raiz() / "sandbox.pid"


def _con():
    """Abre a CÓPIA. **Nunca** cai para o banco do Bruno.

    Ausência do banco de sandbox é ERRO, não fallback: um fallback silencioso
    para `settings.db_path` é exatamente o acidente que este módulo inteiro
    existe para tornar impossível.

    `model_copy` em vez de env var no processo pai porque `get_settings()` é
    `lru_cache`d (`config.py:338`) — uma env var posta tarde não venceria um
    singleton já construído. O processo FILHO recebe as env vars, onde o
    singleton nasce limpo.
    """
    if not _db_path().exists():
        console.print(
            f"[bold red]não há banco de sandbox em {_db_path()}[/]\n"
            "Rode primeiro: [bold]tutor sandbox seed[/]")
        raise typer.Exit(1)
    settings = get_settings().model_copy(update={
        "db_path": _db_path(), "sessions_dir": _sessions_dir()})
    con = db.connect(settings.db_path)
    db.migrate(con, settings.migrations_dir)
    return settings, con


# ------------------------------------------------------------------- seed
@app.command("seed")
def seed(force: bool = typer.Option(False, "--force",
                                    help="sobrescreve a cópia existente")) -> None:
    """Copia o banco do Bruno para `data/sandbox/`. Não escreve no original.

    A cópia dá ao planner o perfil, o histórico de gramática e a memória
    (dossiê + resumos) REAIS do Bruno.
    """
    origem = get_settings().db_path
    destino = _db_path()

    if not origem.exists():
        console.print(f"[bold red]não achei o banco do Bruno em {origem}[/]")
        raise typer.Exit(1)

    if destino.exists() and not force:
        console.print(
            f"[yellow]já existe {destino}[/]\n"
            "Use [bold]--force[/] para refazer a cópia. A atual é movida para "
            "o lado, não apagada.")
        raise typer.Exit(1)

    _raiz().mkdir(parents=True, exist_ok=True)
    _sessions_dir().mkdir(parents=True, exist_ok=True)

    if destino.exists():
        # Mover para o lado, nunca apagar: uma conversa de sandbox pode ter
        # achado alguma coisa que ainda não foi lida.
        antigo = destino.with_name(f"tutor.db.antes-{int(time.time())}")
        shutil.move(str(destino), str(antigo))
        console.print(f"[dim]a cópia anterior foi para {antigo.name}[/]")

    # `sqlite3.backup` em vez de copiar o arquivo: com WAL ligado, um `cp` pode
    # pegar o banco no meio de uma transação e produzir uma cópia coerente com
    # nada. O backup da própria biblioteca é consistente por construção.
    origem_con = db.connect(origem)
    destino_con = db.connect(destino)
    with destino_con:
        origem_con.backup(destino_con)
    db.migrate(destino_con, get_settings().migrations_dir)

    n_ses = destino_con.execute("SELECT count(*) FROM sessions").fetchone()[0]
    n_prod = destino_con.execute(
        "SELECT count(*) FROM production_events").fetchone()[0]

    console.print(f"\n[bold green]cópia feita[/]: {destino}")
    console.print(f"  sessões herdadas ...... {n_ses}")
    console.print(f"  production_events ..... {n_prod}")
    console.print(f"  sessões de sandbox .... {_sessions_dir()}")
    console.print(
        "\n[bold]A partir daqui, nenhum comando `sandbox` abre "
        f"{origem} para escrita.[/]\n"
        "[dim]As sessões de sandbox saem com `backend='gemini_live_texto'`, e a "
        "migration 0060 as exclui de qualquer braço do experimento — inclusive "
        "aqui dentro, onde as sessões reais dele também estão.[/]")


# ------------------------------------------------------------------ status
def _processo() -> dict:
    """O que se sabe do processo da sessão. Três estados distinguíveis."""
    p = _pid_path()
    if not p.exists():
        return {"estado": "nunca_iniciado"}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"estado": "pid_ilegivel"}

    pid = int(d.get("pid", -1))
    vivo = False
    try:
        import psutil                                    # type: ignore
        proc = psutil.Process(pid)
        # Confere o instante de criação: um pid nu casaria com um pid
        # RECICLADO, e o comando diria "vivo" sobre outro programa qualquer.
        vivo = abs(proc.create_time() - float(d.get("create_time", 0))) < 1.0
    except Exception:                                    # noqa: BLE001
        # Sem psutil, o melhor disponível no Windows é perguntar ao SO. E
        # `psutil` NÃO está instalado neste ambiente (medido em 2026-09-08),
        # então este é o caminho VIVO, não o de emergência — a conferência de
        # `create_time` contra pid reciclado não roda na prática.
        #
        # **`text=True` aqui era o F5.19 outra vez, e desta vez fui eu que
        # escrevi.** O `tasklist` responde no codepage do console (850 aqui) e
        # `text=True` manda decodificar com a locale (cp1252): a linha
        # «INFORMATION: Es werden keine Aufgaben ... ausgeführt.» traz `\x81`,
        # que cp1252 não tem, e o `UnicodeDecodeError` sobe de uma thread
        # interna do `subprocess` — `r.stdout` volta `None` e o `except`
        # engole. Lá o preço foi `tutor anki sync` impossível por seis dias;
        # aqui seria `say` recusando no meio de uma sessão paga.
        #
        # O conserto não é escolher o codepage certo: é **não decodificar**.
        # A pergunta é «este número aparece na saída?», e ela se responde em
        # bytes, sem opinião sobre língua nenhuma.
        try:
            saida = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                capture_output=True, timeout=10).stdout or b""
            vivo = str(pid).encode("ascii") in saida
        except Exception:                                # noqa: BLE001
            vivo = False
    d["estado"] = "vivo" if vivo else "morto"
    return d


def _vivo() -> bool:
    return _processo().get("estado") == "vivo"


def _log_do_processo(n: int = 15) -> list[str]:
    log = _raiz() / "sandbox.log"
    if not log.exists():
        return []
    return log.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]


def _explicar_processo_morto() -> None:
    """Diz o que aconteceu, lendo o banco e o disco — nunca afirmando.

    É a lição do F6.16: a mensagem antiga da CLI dizia «não havia turnos para
    gravar» e «a sessão foi marcada aborted», e as duas metades eram falsas.
    Quem sabe é o banco.
    """
    info = _processo()
    console.print(f"[bold red]o processo da sessão TERMINOU[/] ({info['estado']})")
    if _db_path().exists():
        con = db.connect(_db_path())
        r = con.execute(
            "SELECT id, status, ended_by, abort_reason FROM sessions "
            "WHERE backend='gemini_live_texto' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if r:
            n = con.execute(
                "SELECT count(*) FROM session_turns WHERE session_id=?",
                (r["id"],)).fetchone()[0]
            console.print(
                f"  última sessão de sandbox: [bold]{r['id']}[/] · "
                f"status={r['status']} · ended_by={r['ended_by']} · {n} turnos")
            if r["abort_reason"]:
                console.print(f"  motivo: {r['abort_reason'][:300]}")
    linhas = _log_do_processo()
    if linhas:
        console.print("\n[dim]últimas linhas do log:[/]")
        for l in linhas:
            console.print(f"  [dim]{l[:160]}[/]")


@app.command("status")
def status() -> None:
    """Onde a conversa está. Mostra o par pedido/resposta, não só «rodando»."""
    info = _processo()
    console.print(f"processo ......... [bold]{info['estado']}[/]")
    if not _db_path().exists():
        console.print("[yellow]sem banco de sandbox — rode `tutor sandbox seed`[/]")
        raise typer.Exit(0)

    con = db.connect(_db_path())
    r = con.execute(
        "SELECT id, status, started_at, duration_s, ended_by, formato "
        "FROM sessions WHERE backend='gemini_live_texto' "
        "ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        console.print("[dim]nenhuma sessão de sandbox ainda.[/]")
        raise typer.Exit(0)

    sid = r["id"]
    console.print(f"sessão ........... [bold]{sid}[/] · {r['formato']} · "
                  f"status={r['status']} · ended_by={r['ended_by']}")
    for quem in ("user", "tutor"):
        n = con.execute(
            "SELECT count(*) FROM session_turns WHERE session_id=? AND speaker=?",
            (sid, quem)).fetchone()[0]
        console.print(f"turnos {quem:<6} .... {n}")

    sdir = _sessions_dir() / f"{sid:05d}"
    pedido = turno.ler_pedido(turno.caminho_controle(sdir))
    resposta = turno.ler_resposta(turno.caminho_resposta(sdir))
    sp = pedido.seq if pedido else "—"
    sr = resposta.seq if resposta else "—"
    console.print(f"seq pedido/resp .. {sp} / {sr}")
    if pedido and resposta and pedido.seq != resposta.seq:
        # É este PAR que distingue «ela está pensando» de «o laço morreu». Um
        # número só faria as duas coisas parecerem iguais — mesmo raciocínio de
        # `barge_in_vistos` × `barge_in_efetivos`.
        console.print("[yellow]  há um pedido sem resposta: ela está falando, "
                      "ou o condutor morreu.[/]")


def pratica_ativa() -> bool:
    """Para a página de prática da GUI: há conversa de sandbox viva agora?"""
    return _db_path().exists() and _vivo()


# ------------------------------------------------------------------- start
_CUSTO = """
[bold yellow]Isto gasta a MESMA cota da Live API das sessões do Bruno.[/]

  modelo .............. {modelo}
  modalidade .......... AUDIO nativo (a dele, exata)
  por turno da tutora   1 inferência com áudio de saída — idêntica à dela

  [dim]Referência MEDIDA: as sessões dele têm 36–45 turnos em 700–850 s.
  O que o sandbox NÃO gasta é o áudio de entrada do aluno, que é o lado
  barato; o caro — a saída de áudio dela — custa exatamente o mesmo.

  NÃO MEDIDO: a divisão exata de tokens. A Live API não expõe `countTokens`
  (live_backend.py:136) e o teto de TPM só se descobre batendo nele. Por isso
  o orçamento aqui é em TURNOS, que é a unidade que dá para contar e parar.[/]

  teto desta sessão ... [bold]{teto}[/] turnos meus

  [bold red]Se a cota estourar no meio, quem perde a sessão SEGUINTE é o Bruno.[/]
"""


@app.command("start")
def start(
    dois_blocos: bool = typer.Option(False, "--dois-blocos"),
    missao: bool = typer.Option(False, "--missao"),
    sim: bool = typer.Option(False, "--sim", help="não perguntar antes de gastar"),
    max_turnos: int = typer.Option(None, "--max-turnos"),
    hoje: str = typer.Option(None, "--hoje",
                             help="dia VIRTUAL da sessão (AAAA-MM-DD): a memória "
                                  "vê as sessões espaçadas como dias reais"),
) -> None:
    """Sobe a sessão em subprocesso e imprime o turno de abertura da tutora."""
    from tutor.session.sandbox_runner import MAX_TURNOS

    teto = max_turnos or MAX_TURNOS
    settings, con = _con()

    if dois_blocos and missao:
        console.print("[bold red]--dois-blocos e --missao são exclusivos[/]")
        raise typer.Exit(1)
    if _vivo():
        console.print("[bold red]já há uma sessão de sandbox rodando.[/] "
                      "Rode `tutor sandbox end` antes.")
        raise typer.Exit(1)

    console.print(_CUSTO.format(modelo=settings.gemini_model_live or "(vazio!)",
                                teto=teto))
    if not sim and not typer.confirm("gastar?"):
        raise typer.Exit(1)

    env = dict(os.environ)
    # É AQUI que o isolamento chega ao filho: `Settings` não tem `env_prefix`
    # (config.py:238), então estas duas variáveis sobrescrevem os campos, e o
    # singleton do filho nasce já apontando para a cópia. Mesmo mecanismo de
    # `TUTOR_LANCADO_POR=gui` (ui/servidor.py:1707).
    env["DB_PATH"] = str(_db_path())
    env["SESSIONS_DIR"] = str(_sessions_dir())
    # F6.24c: sem isto o Python bufferiza em bloco e um processo que morre leva
    # as últimas palavras junto — que é justamente o que se quer ler.
    env["PYTHONUNBUFFERED"] = "1"
    if hoje:
        env["TUTOR_HOJE"] = dt.date.fromisoformat(hoje).isoformat()

    cmd = [sys.executable, "-m", "tutor.cli.main", "sandbox", "_run",
           "--max-turnos", str(teto)]
    if dois_blocos:
        cmd.append("--dois-blocos")
    if missao:
        cmd.append("--missao")

    extra = {}
    if hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
        extra["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

    log = _raiz() / "sandbox.log"
    fh = open(log, "w", encoding="utf-8")
    # A sessão nova é a de id MAIOR que este. Sem isto, com sessões anteriores
    # no mesmo banco, a espera achava o diretório da ANTERIOR (já existe) antes
    # de o filho criar a nova — e esperava a abertura no lugar errado.
    antes = con.execute("SELECT coalesce(max(id), 0) FROM sessions").fetchone()[0]
    proc = subprocess.Popen(cmd, env=env, stdout=fh, stderr=subprocess.STDOUT,
                            cwd=str(ROOT), **extra)

    criado = time.time()
    try:
        import psutil                                    # type: ignore
        criado = psutil.Process(proc.pid).create_time()
    except Exception:                                    # noqa: BLE001
        pass
    _pid_path().write_text(
        json.dumps({"pid": proc.pid, "create_time": criado,
                    "iniciado_em": time.time(), "teto": teto}),
        encoding="utf-8")

    console.print(f"[dim]processo {proc.pid} lançado; log em {log}[/]")
    console.print("[dim]esperando a tutora abrir a conversa…[/]")

    # A sessão precisa nascer no banco antes de o diretório dela existir.
    sdir = _esperar_diretorio(con, timeout_s=90.0, depois_de=antes)
    if sdir is None:
        _explicar_processo_morto()
        raise typer.Exit(1)

    from tutor.session.sandbox_runner import TIMEOUT_ABERTURA_S
    r = turno.esperar_resposta(turno.caminho_resposta(sdir),
                               turno.SEQ_ABERTURA,
                               timeout_s=TIMEOUT_ABERTURA_S, vivo=_vivo)
    if r is None or not r.texto:
        _explicar_processo_morto()
        raise typer.Exit(1)
    _imprimir(r, rotulo="abertura")


def _esperar_diretorio(con, *, timeout_s: float, depois_de: int = 0):
    """Espera a sessão nascer no banco e o diretório dela aparecer."""
    limite = time.monotonic() + timeout_s
    while time.monotonic() < limite:
        r = con.execute(
            "SELECT id FROM sessions WHERE backend='gemini_live_texto' "
            "AND id > ? ORDER BY id DESC LIMIT 1", (depois_de,)).fetchone()
        if r:
            sdir = _sessions_dir() / f"{r['id']:05d}"
            if turno.caminho_resposta(sdir).exists() or sdir.exists():
                return sdir
        if not _vivo():
            return None
        time.sleep(0.2)
    return None


def _sdir_atual(con):
    r = con.execute(
        "SELECT id FROM sessions WHERE backend='gemini_live_texto' "
        "ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return None
    return _sessions_dir() / f"{r['id']:05d}"


def _imprimir(r: turno.Resposta, rotulo: str = "tutora") -> None:
    # Texto puro, sem markup do Rich: quem lê isto sou eu, pelo stdout, e um
    # colchete no alemão dela viraria tag de cor.
    idx = f" (turno {r.turno_idx})" if r.turno_idx is not None else ""
    print(f"\n--- {rotulo}{idx} ---")
    print(r.texto)
    print("---")


# --------------------------------------------------------------------- say
@app.command("say")
def say(texto: str = typer.Argument(..., help="o seu turno, em alemão")) -> None:
    """Um turno do aluno. Bloqueia até a tutora responder."""
    _, con = _con()

    info = _processo()
    if info["estado"] == "nunca_iniciado":
        console.print("[bold red]nenhuma sessão de sandbox foi iniciada.[/] "
                      "Rode `tutor sandbox start`.")
        raise typer.Exit(1)
    if info["estado"] != "vivo":
        # E o pedido NÃO é escrito: um `turno.control` que ninguém vai ler é a
        # falha silenciosa que este protocolo existe para impedir.
        _explicar_processo_morto()
        raise typer.Exit(1)

    sdir = _sdir_atual(con)
    if sdir is None:
        console.print("[bold red]há processo vivo e nenhuma sessão no banco.[/]")
        raise typer.Exit(1)

    seq = turno.pedir(turno.caminho_controle(sdir), texto)
    r = turno.esperar_resposta(turno.caminho_resposta(sdir), seq,
                               timeout_s=turno.TIMEOUT_RESPOSTA_S, vivo=_vivo)
    if r is None:
        if not _vivo():
            _explicar_processo_morto()
        else:
            console.print(
                f"[bold red]a tutora não respondeu em "
                f"{turno.TIMEOUT_RESPOSTA_S:.0f} s.[/]\n"
                f"O pedido {seq} foi entregue e continua sem resposta. "
                f"[bold]Não repita este turno[/] — repetir manda um turno NOVO "
                f"para ela e gasta cota duas vezes. Veja `tutor sandbox status`.")
        raise typer.Exit(1)
    if r.estado != "ok":
        console.print(f"[bold yellow]{r.estado}[/]: {r.detalhe}")
        raise typer.Exit(1)
    _imprimir(r)


# --------------------------------------------------------------------- end
@app.command("end")
def end() -> None:
    """Encerra a conversa e roda o lote pós-sessão (zero API)."""
    settings, con = _con()
    sdir = _sdir_atual(con)
    if sdir is None:
        console.print("[dim]nenhuma sessão de sandbox para encerrar.[/]")
        raise typer.Exit(0)

    sid = int(sdir.name)
    if _vivo():
        seq = turno.pedir(turno.caminho_controle(sdir), "", acao="encerrar")
        turno.esperar_resposta(turno.caminho_resposta(sdir), seq,
                               timeout_s=30.0, vivo=_vivo)
        limite = time.monotonic() + 30.0
        while _vivo() and time.monotonic() < limite:
            time.sleep(0.3)
        console.print("[dim]processo encerrado.[/]" if not _vivo()
                      else "[yellow]o processo ainda está vivo depois de 30 s.[/]")

    con.close()
    _, con = _con()          # reabre: o processo escreveu no banco
    st = con.execute("SELECT status FROM sessions WHERE id=?", (sid,)).fetchone()
    console.print(f"sessão [bold]{sid}[/]: status={st['status'] if st else '?'}")

    from tutor.session import pos as P
    try:
        r = P.rodar(con, sid)
        console.print("\n[bold]lote pós-sessão[/] [dim](zero chamadas de API)[/]")
        if r.marca_de_fronteira:
            console.print(f"  fronteira de bloco: [green]MARCA[/] no turno "
                          f"{r.marca_de_fronteira.turn_idx}")
        else:
            console.print("  fronteira de bloco: [yellow]continua ALVO[/] "
                          "[dim]— ela não disse a marca[/]")
        console.print(f"  tarefas emitidas: {r.n_tarefas}"
                      f" (alvo {r.tarefas_alvo})" if r.tarefas_alvo
                      else f"  tarefas emitidas: {r.n_tarefas}")
        console.print(f"  marcos de missão: {r.n_marcos}")
        console.print(f"  autoavaliação: {r.autoavaliacao or '[dim]não extraída[/]'}")
        for a in r.avisos:
            console.print(f"  [yellow]{a}[/]")
    except Exception as e:                               # noqa: BLE001
        console.print(f"[yellow]o lote pós-sessão falhou: {e}[/]")

    # Memória (0069): o MESMO resumo do fim de `tutor session run`, contra o
    # banco do sandbox. É o que deixa testar continuidade entre sessões aqui.
    from tutor.cli.session import _resumir_fim
    _resumir_fim(con, settings, sid)

    console.print(
        "\n[bold]Esta sessão NÃO é avaliável, e isso é o desenho.[/]\n"
        "[dim]`sessions.audio_path` é NULL e `vad_segments` está vazio, então "
        "`tutor eval run` a recusa por DOIS portões independentes: "
        "`evaluator/runner._audio` (:186) e `_exige_avaliavel` (:235). "
        "Julgar o alemão dela exigiria um avaliador text-native, que não existe "
        "e não está no escopo — sem segunda engine, todo erro de morfologia "
        "sairia `confidence_tier='baixa'` em silêncio.[/]")
    console.print(
        "[dim]E quota de fala / palavras por turno desta sessão não significam "
        "nada como pedagogia: quem falou do lado do aluno estava tentando "
        "quebrar as regras, não aprender.[/]")


# -------------------------------------------------------------- transcript
@app.command("memoria")
def memoria(hoje: str = typer.Option(None, "--hoje")) -> None:
    """O que a PRÓXIMA sessão do sandbox recebe: dossiê + 3 últimas sessões."""
    from tutor.memory import resumo
    _, con = _con()
    ctx = resumo.contexto(con, hoje=dt.date.fromisoformat(hoje) if hoje else None)
    print("## Dossiê\n" + (ctx["dossie"] or "(vazio)"))
    for titulo, x in zip(("Última", "Penúltima", "Antepenúltima"), ctx["sessoes"]):
        print(f"\n## {titulo} sessão ({x['quando']})\n{x['texto']}")


@app.command("transcript")
def transcript(session_id: int = typer.Argument(None)) -> None:
    """A conversa inteira, SEMPRE revelada.

    A cegueira default (C-F4-4/F3.7) existe para o **Bruno** não estudar as
    respostas antes da sessão dele. Eu escrevi o alemão; não há do que proteger.
    """
    _, con = _con()
    if session_id is None:
        sdir = _sdir_atual(con)
        if sdir is None:
            console.print("[dim]nenhuma sessão de sandbox.[/]")
            raise typer.Exit(0)
        session_id = int(sdir.name)

    for r in con.execute(
            "SELECT idx, speaker, text_live FROM session_turns "
            "WHERE session_id=? ORDER BY idx", (session_id,)):
        quem = "EU " if r["speaker"] == "user" else "ELA"
        print(f"[{r['idx']:>3}] {quem} {r['text_live']}")


# ------------------------------------------------------------------- _run
@app.command("_run", hidden=True)
def _run(dois_blocos: bool = typer.Option(False, "--dois-blocos"),
         missao: bool = typer.Option(False, "--missao"),
         max_turnos: int = typer.Option(25, "--max-turnos")) -> None:
    """O processo da sessão. Lançado por `start`, não por mão humana."""
    import asyncio

    from tutor.planner import gramatica as G
    from tutor.planner import missao as M
    from tutor.session.sandbox_runner import run_sandbox_session

    settings, con = _con()

    topico = cenario = metade = None
    avisos_g = avisos_m = None
    if dois_blocos:
        # MESMO desempacotamento de `cli/session.py:198-200` — `escolher`
        # devolve `(lista_de_pares, avisos)`, não o par direto.
        escolhidos, avisos_g = G.escolher(con, db.now(), classes_da_agenda=None)
        topico, metade = escolhidos[0]
        for a in avisos_g:
            console.print(f"[yellow]{a}[/]")
    elif missao:
        cenario, avisos_m = M.escolher(con, classes_da_agenda=None)
        if cenario is None:
            console.print("[bold red]nenhum cenário de missão cumprível hoje[/]")
            raise typer.Exit(1)

    try:
        asyncio.run(run_sandbox_session(
            con, settings,
            topico_gramatica=topico,
            metade_gramatica=metade or "reativo",
            avisos_gramatica=avisos_g,
            cenario_missao=cenario, avisos_missao=avisos_m,
            max_turnos=max_turnos))
    finally:
        # `--hoje`: a sessão passa a ter acontecido no dia virtual, ANTES de o
        # `sandbox end` resumi-la (o resumo data os fatos por `started_at`).
        if os.environ.get("TUTOR_HOJE"):
            with con:
                con.execute(
                    "UPDATE sessions SET started_at = ? || substr(started_at, 11) "
                    "WHERE id = (SELECT max(id) FROM sessions)",
                    (os.environ["TUTOR_HOJE"],))

