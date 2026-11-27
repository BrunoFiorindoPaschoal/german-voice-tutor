"""Pré-voo: cada instrumento vai MESMO gravar na próxima sessão?

Zero chamadas de API. Roda contra o banco real, e cada linha é uma verificação
executada, não um item de lista.

### Por que ele existe assim

O pré-voo da sessão 10 funcionou — todos os instrumentos gravaram, o que foi a
primeira vez neste projeto. Mas ele foi feito à mão, e à mão ninguém repete a
mesma conferência duas vezes do mesmo jeito. O que este arquivo faz é a mesma
conferência, executável.

A regra que ele segue é a do 11º item do placar: **não basta a coluna existir.**
Onde dá, ele roda o caminho e exige resultado; onde não dá sem uma sessão, ele
diz o que está faltando em vez de marcar um `ok` que não verificou nada.

Uso:

    .venv\\Scripts\\python scripts\\preflight_sessao.py
"""

from __future__ import annotations

import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tutor.config import get_settings                       # noqa: E402
from tutor.memory import resumo                             # noqa: E402
from tutor.planner.prompt import build_system_prompt        # noqa: E402
from tutor.session import fronteira, pos, runner            # noqa: E402
from tutor.state import db                                  # noqa: E402

OK, FALHA, AVISO = "  OK  ", " FALHA", " AVISO"
_placar = {"ok": 0, "falha": 0, "aviso": 0}

#: Bloco 12 (GUI). Os mesmos itens, em estrutura, para a tela poder mostrá-los
#: um a um. **A tela não roda uma segunda versão do pré-voo** — ela roda este,
#: e lê o que ele foi acumulando. Um pré-voo reimplementado na GUI seria um
#: pré-voo que passa quando o de verdade reprova, e o botão de rodar sessão
#: depende dele.
ITENS: list[dict] = []


def diz(estado: str, titulo: str, detalhe: str = "") -> None:
    chave = {OK: "ok", FALHA: "falha", AVISO: "aviso"}[estado]
    _placar[chave] += 1
    ITENS.append({"estado": chave, "titulo": titulo, "detalhe": detalhe})
    print(f"[{estado}] {titulo}")
    if detalhe:
        for linha in detalhe.splitlines():
            print(f"         {linha}")


# --------------------------------------------------------------------------- #

def checar_tarefas(con) -> None:
    """`session_tasks` com o pareamento novo ativo."""
    gatilhos = {r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='trigger' "
        "AND name LIKE 'trg_tarefa_resposta%'")}
    esperados = {"trg_tarefa_resposta_nao_retroativa_ins",
                 "trg_tarefa_resposta_nao_retroativa_upd"}
    if esperados <= gatilhos:
        diz(OK, "gatilho de pareamento instalado (INSERT e UPDATE)")
    else:
        diz(FALHA, "gatilho de pareamento AUSENTE",
            f"faltam: {sorted(esperados - gatilhos)}")

    cols = {r[1] for r in con.execute("PRAGMA table_info(session_tasks)")}
    faltando = {"turn_fechamento", "turn_ultima_emissao", "reemissoes"} - cols
    if faltando:
        diz(FALHA, "colunas de tarefa ausentes", str(sorted(faltando)))
    else:
        diz(OK, "session_tasks tem turn_fechamento, turn_ultima_emissao, "
                "reemissoes")

    # O caminho rodado, não só a coluna conferida: os turnos 29-33 da sessão 10
    # são o caso que contaminou a tarefa 5, e ele tem de sair certo aqui.
    class _T(dict):
        pass
    turnos = [_T(idx=i, speaker=s, text_live=t, started_ms=0, ended_ms=0)
              for i, s, t in [
                  (29, "tutor", "Aufgabe 4: kaufen / bei / der / Bäcker"),
                  (30, "tutor", "Richtig: Ich kaufe frische Brötchen.  "
                                "Aufgabe 5: sprechen / über / das / Problem"),
                  (31, "user", "bei den Bäcker frischen Brötchen"),
                  (32, "user", "Ich spreche über das Problem."),
              ]]
    t4, t5 = pos.extrair_tarefas(turnos)
    if t5["turn_resposta"] == 32 and t4["fechada_as_cegas"]:
        diz(OK, "pareamento rodado no caso real da sessão 10",
            "a resposta atrasada da tarefa 4 não vaza para a 5")
    else:
        diz(FALHA, "o pareamento devolveu o resultado velho",
            f"t5.turn_resposta={t5['turn_resposta']} (esperado 32)")

    # F5.26 — o caso da sessão 11, que o guarda da 10 não pegava: ela emitiu a
    # tarefa 8 enquanto a resposta da 7 estava no ar, e o relógio é quem
    # decide. Carimbos reais.
    sobre = [_T(idx=i, speaker=sp, text_live=t, started_ms=a, ended_ms=b)
             for i, sp, t, a, b in [
                 (54, "tutor", "Korrekt. Aufgabe 7: zusammenpassen.", 802279, 805376),
                 (58, "user", "zusammenpassen", 856500, 856500),
                 (59, "tutor", "Korrekt. Aufgabe 8: ausgeglichen.", 864116, 867271),
                 (60, "user", "dem zusammenpassen", 864560, 864560),
                 (61, "tutor", "Korrekt. Und wie lautet dein Satz?", 874240, 877094),
                 (62, "user", "das ausgeglichen", 874720, 874720),
             ]]
    _, t8 = pos.extrair_tarefas(sobre)
    if t8["resposta_anterior_a_emissao"] and t8["turn_resposta"] == 62:
        diz(OK, "guarda de sobreposição rodado no caso real da sessão 11",
            "a fala que terminou antes da emissão não vira resposta dela")
    else:
        diz(FALHA, "o guarda de sobreposição não está ativo (F5.26)",
            f"t8.turn_resposta={t8['turn_resposta']} (esperado 62)")

    # F5.27 — a autoavaliação sobrevive a um turno atrasado no meio.
    auto = [_T(idx=i, speaker=sp, text_live=t, started_ms=a, ended_ms=a)
            for i, sp, t, a in [
                (71, "tutor", "Wie sicher fühlst du dich? Sicher oder unsicher?",
                 966984),
                (72, "user", "den Missverstehen", 967220),
                (73, "tutor", "Soweit der Grammatikblock.", 978656),
                (74, "user", "unsicher", 978702),
            ]]
    if pos.extrair_autoavaliacao(auto) == ("unsicher", 74, 1):
        diz(OK, "autoavaliação atravessa o turno atrasado (F5.27)")
    else:
        diz(FALHA, "a janela da autoavaliação voltou a ser de um turno",
            "a sessão 11 gravaria NULL com o `unsicher` dois turnos abaixo")


def checar_autoavaliacao(con) -> None:
    r = con.execute(
        "SELECT session_id, category, self_assessment FROM grammar_blocks "
        "WHERE self_assessment IS NOT NULL ORDER BY session_id DESC").fetchall()
    if r:
        diz(OK, f"`self_assessment` já gravou ({len(r)} bloco(s))",
            ", ".join(f"s{x['session_id']}/{x['category']}={x['self_assessment']}"
                      for x in r))
    elif con.execute("SELECT 1 FROM grammar_blocks LIMIT 1").fetchone():
        diz(FALHA, "`self_assessment` nunca gravou: o fio pode estar solto")
    else:
        diz(AVISO, "nenhum bloco de gramática ainda: autoavaliação sem dado")


def checar_veredito(con, ultima: int) -> None:
    """O veredito de gramática vem da sessão SEGUINTE e exige `evaluated`.

    F5.29: até 2026-08-09 este caminho estava DESLIGADO — `gramatica.julgar()`
    não tinha chamador nenhum, e a varredura de fios soltos não a via porque
    `judge.julgar()` é homônima. Aqui a verificação é de resultado, não de
    existência: exige que os blocos anteriores tenham veredito.
    """
    r = con.execute("SELECT status FROM sessions WHERE id=?", (ultima,)).fetchone()
    if r and r["status"] == "evaluated":
        diz(OK, f"sessão {ultima} está `evaluated` — a próxima pode julgar o "
                f"tópico dela")
    else:
        diz(FALHA, f"sessão {ultima} NÃO está `evaluated`",
            f"status={r['status'] if r else 'inexistente'}; o gatilho de "
            f"veredito aborta, e o bloco dela nunca será julgado")

    fechados = list(con.execute(
        "SELECT session_id, category, verdict, n_erros_depois FROM grammar_blocks "
        "WHERE verdict IS NOT NULL ORDER BY session_id"))
    if fechados:
        diz(OK, f"{len(fechados)} veredito(s) já fechado(s) — o fio do F5.29 "
                f"está ligado",
            "\n".join(f"s{f['session_id']}/{f['category']}: {f['verdict']} "
                      f"({f['n_erros_depois']} erro(s) depois)"
                      for f in fechados)
            + "\nPROCEDÊNCIA: nenhum error_event passa pelo gate de 3,0 pal/s. "
              "Ver scripts/ancoragem_pal_s.py antes de ler isto como retenção.")
    elif con.execute(
            "SELECT 1 FROM grammar_blocks g JOIN sessions s "
            "ON s.id > g.session_id AND s.status = 'evaluated' LIMIT 1").fetchone():
        diz(FALHA, "nenhum veredito fechado",
            "`gramatica.julgar()` voltou a ficar sem chamador (F5.29)")
    else:
        # Fresh start (2026-10-16): sem bloco de gramática seguido de sessão
        # avaliada não há o que julgar — não é o fio solto do F5.29.
        diz(AVISO, "nenhum veredito fechado: ainda não há bloco de gramática "
                   "seguido de sessão avaliada")

    pend = list(con.execute(
        "SELECT category, verdict FROM grammar_blocks WHERE session_id=?",
        (ultima,)))
    for p in pend:
        diz(OK if p["verdict"] is None else AVISO,
            f"tópico `{p['category']}` da sessão {ultima}: veredito "
            f"{p['verdict'] or 'pendente'}",
            "pendente é o esperado — ele vem da sessão seguinte"
            if p["verdict"] is None else "")


def checar_marcas(con, settings) -> None:
    """As frases têm de estar no prompt MONTADO, não só na constante."""
    from tutor.planner import gramatica
    escolhidos, avisos_g = gramatica.escolher(con, db.now(), classes_da_agenda=None)
    topico = escolhidos[0][0]
    for a in avisos_g:
        diz(AVISO, "escolha de tópico", a)
    ctx = resumo.contexto(con)
    prompt = build_system_prompt(con, contexto=ctx, topico_gramatica=topico)
    print(f"         (prompt montado com topico_gramatica={topico!r})")
    for nome, frase in (("fim do aquecimento", fronteira.MARCA_AQUECIMENTO_DE),
                        ("fim da gramática", fronteira.MARCA_DE)):
        if frase in prompt:
            diz(OK, f"marca de {nome} está no prompt montado", f"«{frase}»")
        else:
            diz(FALHA, f"marca de {nome} NÃO está no prompt",
                "a fronteira ficaria `alvo` e a quota do bloco, NULL")
    if not ctx["sessoes"]:
        diz(AVISO, "memória vazia: a próxima sessão abre como a primeira")
    elif "Dein Gedächtnis" in prompt:
        diz(OK, f"memória no prompt ({len(ctx['sessoes'])} sessão(ões) resumida(s))")
    else:
        diz(FALHA, "seção de memória ausente do prompt montado")


def checar_formato(con) -> None:
    """A versão de formato, e por que isto deixou de ser FALHA.

    A checagem comparava com o literal `3` e reprovava qualquer outro valor. A
    intenção era certa — subir o formato zera o braço, e ninguém deve descobrir
    isso depois da sessão — mas o veredito era errado: um bump **deliberado**,
    com linha em `formato_versoes` e migration, não é uma falha a resolver
    antes de rodar. Como está escrito no rodapé do pré-voo, «NÃO rode a sessão
    antes de resolver as falhas» — e aqui não há o que resolver.

    É a terceira vez que esta forma aparece (F6.24 nas runs de latência, bloco
    25 nos spans da legenda): **um teste que congela um valor transforma uma
    mudança intencional em defeito.** O conserto é o mesmo — separar as duas
    perguntas.

    A pergunta que continua sendo FALHA é a que importa de verdade: o formato
    declarado no código tem de ter linha em `formato_versoes`, senão o gatilho
    recusa o INSERT e a sessão **não nasce** — descoberto na hora de falar
    alemão, que é a pior hora possível.
    """
    v = runner.FORMATO_VERSAO["dois_blocos"]

    linha = con.execute(
        "SELECT mudou FROM formato_versoes WHERE formato='dois_blocos' "
        "AND versao=?", (v,)).fetchone()
    if linha is None:
        diz(FALHA, f"`dois_blocos/v{v}` não tem linha em `formato_versoes`",
            "há gatilho que recusa o INSERT da sessão sem ela: a sessão NÃO "
            "vai nascer, e você descobre isso no meio da abertura")
        return
    diz(OK, f"`dois_blocos/v{v}` tem linha em `formato_versoes`")

    n_mesma = con.execute(
        "SELECT count(*) FROM sessions WHERE formato='dois_blocos' "
        "AND formato_versao=?", (v,)).fetchone()[0]
    if n_mesma:
        diz(OK, f"uma sessão `--dois-blocos` nova nasce em v{v} — "
                f"comparável com as {n_mesma} que já existem")
    else:
        # Aviso, não falha: é a consequência declarada de um bump, e ela é
        # informação que o Bruno tem de ler ANTES de gastar uma sessão — mas
        # não é impedimento.
        diz(AVISO, f"a próxima sessão vai INAUGURAR `dois_blocos/v{v}`",
            f"o braço de tratamento recomeça em n=0. As 4 sessões de v3 (10, "
            f"11, 12, 13) não se comparam com ela. Motivo do bump: "
            f"{linha['mudou'][:160]}…")
    for r in con.execute("SELECT id, formato, formato_versao FROM sessions "
                         "WHERE formato='dois_blocos' ORDER BY id"):
        diz(OK, f"sessão {r['id']} é {r['formato']}/v{r['formato_versao']}")


def checar_sessao_pendurada(con) -> None:
    """Sessão parada em `running`. **Nasceu da sessão 16, em 2026-08-12.**

    Ela rodou 15 min, fechou os dois WAV com cabeçalho válido, gravou 45 turnos
    no `live.jsonl` — e ficou `running` no banco: sem `ended_at`, sem
    `duration_s`, sem turno em `session_turns`, e **sem `abort_reason`**. Nem
    gravada, nem abortada. O Bruno descobriu porque o processo travou e ele veio
    perguntar por que o botão não fechava; se ele tivesse morrido limpo, o banco
    teria ficado assim em silêncio até alguém reparar.

    `running` é o estado de «está acontecendo agora». Fora de uma sessão viva
    ele **não é um estado, é um resto**, e nenhum lugar do projeto olhava para
    ele: `session list` mostra, `v_*` filtram por `evaluated`, e o pré-voo
    perguntava por tudo menos por isto.

    É FALHA e não AVISO por uma razão prática: a rota do canal da GUI segue
    `max(id)` (F6.24), então uma sessão pendurada é a que a tela vai desenhar
    como «agora» na próxima vez. Erro que fica no caminho da próxima medição é
    erro que se propaga.

    Não conserta sozinho de propósito. Marcar `aborted` daqui seria o pré-voo
    escrevendo no banco, e o motivo verdadeiro (o que aconteceu com aquela
    sessão) é coisa que só quem estava lá sabe.
    """
    penduradas = con.execute(
        "SELECT id, started_at FROM sessions WHERE status='running' "
        "ORDER BY id").fetchall()
    if not penduradas:
        diz(OK, "nenhuma sessão pendurada em `running`")
        return
    ids = ", ".join(str(r["id"]) for r in penduradas)
    diz(FALHA, f"sessão(ões) pendurada(s) em `running`: {ids}",
        "`running` fora de uma sessão viva não é estado, é resto: ela não foi "
        "gravada nem abortada. A rota do canal da GUI segue `max(id)`, então "
        "a tela vai desenhar esta como «agora».\n"
        "Confira o que sobrou em disco (`user_raw.wav`, `live.jsonl`) ANTES de "
        "resolver — a conversa pode estar inteira lá — e então marque a mão, "
        "com o motivo de verdade:\n"
        "  persist.abort_session(con, <id>, \"<o que aconteceu>\")")


def checar_avaliacao_vazia(con) -> None:
    """`evaluated` sem uma linha de `evaluations` não é estado, é resto. F6.28.

    Irmão do item de `running` pendurado, e nasceu do mesmo jeito: um estado
    declarado que ninguém confere contra a evidência. Em 2026-08-13 as sessões
    16 e 17 — reconstruídas do canal, logo **sem** `vad_segments` — passaram por
    `avaliar()` sem erro nenhum: corte vazio, laço que não roda, e o UPDATE de
    `evaluated` no fim como se tudo tivesse acontecido. Logo depois,
    `gramatica.julgar()` contou zero `error_events` e fechou dois blocos como
    **`superado`**.

    `status` é declaração; `evaluations` é o que foi medido. Este item compara
    as duas coisas, que é o que o gatilho de veredito não podia fazer — ele
    exige `evaluated` e a sessão estava `evaluated`.

    É **FALHA** e não aviso porque a próxima sessão é justamente a que julga: se
    houver uma dessas pendurada, ela vira juíza ou ré do eixo de calibração de
    gramática antes de qualquer coisa que o Bruno faça.
    """
    ruins = []
    for s in con.execute("SELECT id FROM sessions WHERE status='evaluated' "
                         "ORDER BY id"):
        n = con.execute("SELECT count(*) FROM evaluations WHERE session_id=?",
                        (s["id"],)).fetchone()[0]
        if not n:
            ruins.append(s["id"])
    if not ruins:
        diz(OK, "nenhuma sessão `evaluated` sem linhas em `evaluations`")
        return
    diz(FALHA,
        f"sessão(ões) `evaluated` sem NENHUMA avaliação: "
        f"{', '.join(str(i) for i in ruins)}",
        "Elas foram marcadas como avaliadas por uma execução que não mediu "
        "nada — o caso conhecido é sessão sem `vad_segments`, em que o corte "
        "sai vazio e o laço não roda uma vez. O preço não é o rótulo: é que "
        "`gramatica.julgar()` roda depois do UPDATE e lê zero `error_events` "
        "como `superado`, fabricando veredito no eixo de calibração.\n"
        "  .venv\\Scripts\\python scripts\\desfazer_avaliacao_sem_medida.py")


def checar_instrumentos(con, sid: int) -> None:
    """O que a última gravou, a próxima grava — se nada foi tocado."""
    r = con.execute(
        "SELECT ended_by, duration_s FROM sessions WHERE id=?", (sid,)).fetchone()
    diz(OK if r["ended_by"] else FALHA,
        f"`ended_by` da sessão {sid}: {r['ended_by']!r}")
    n_bi = con.execute(
        "SELECT count(*) FROM session_turns WHERE session_id=? "
        "AND interrompida=1", (sid,)).fetchone()[0]
    diz(OK, f"barge-in instrumentado ({n_bi} turno(s) truncado(s) na {sid})")
    n_lat = con.execute(
        "SELECT count(*) FROM latency_marks m JOIN latency_runs r "
        "ON r.id = m.run_id WHERE r.session_id = ?", (sid,)).fetchone()[0]
    diz(OK if n_lat else AVISO, f"latência: {n_lat} marca(s) na sessão {sid}")
    n_seg = con.execute("SELECT count(*) FROM vad_segments "
                        "WHERE session_id=?", (sid,)).fetchone()[0]
    diz(OK if n_seg else FALHA, f"VAD: {n_seg} segmento(s) na sessão {sid}")


def checar_ancoragem(con, sid: int) -> None:
    """F5.30 — quanto do que a última sessão gravou o áudio não comporta.

    Não é `FALHA`: o pré-voo não bloqueia sessão por causa de procedência do
    passado, e o número não é acionável antes de a sessão rodar. É `AVISO`
    porque a alternativa é o Bruno ler `reincidiu` e `vivos` sem saber em que
    eles se apoiam — e legenda ausente aqui vira decisão errada de estudo.
    """
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "ancoragem_pal_s", RAIZ / "scripts" / "ancoragem_pal_s.py")
    anc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(anc)

    pals = anc.pal_s_por_segmento(con, sid)
    if not pals:
        diz(AVISO, f"sessão {sid} sem transcrição C4: nada a medir")
        return
    acima = {i for i, p in pals.items() if p > anc.CORTE_PAL_S}
    erros = list(con.execute(
        "SELECT a.segment_idx FROM error_events e "
        "JOIN evaluations v ON v.id = e.evaluation_id "
        "JOIN asr_transcripts a ON a.id = v.transcript_id "
        "WHERE e.session_id = ?", (sid,)))
    n_alto = sum(1 for e in erros if e["segment_idx"] in acima)
    diz(AVISO if acima else OK,
        f"sessão {sid}: {len(acima)} de {len(pals)} segmentos acima de "
        f"{anc.CORTE_PAL_S} pal/s (máx {max(pals.values()):.1f})",
        f"{n_alto} de {len(erros)} error_events ancorados aí. O gate de "
        f"{anc.CORTE_PAL_S} pal/s existe só no caminho do card; erro, produção "
        f"e veredito nunca passaram por ele. Isto NÃO impede a próxima sessão "
        f"— impede ler os eixos como se fossem limpos.")


def checar_gui(con) -> None:
    """Bloco 13. O que a GUI acrescentou ao caminho, e continua ZERO API.

    Não roda servidor: subir socket dentro do pré-voo faria o pré-voo falhar
    por porta ocupada, que é uma falha sobre o pré-voo e não sobre a sessão. O
    que ele verifica é o que a próxima sessão vai de fato usar — o canal e o
    carimbo de latência —, que é a regra deste arquivo: rodar o caminho, não
    conferir coluna.
    """
    from tutor.session import canal, latency, persist

    settings = get_settings()

    # 1. O canal escreve mesmo? Testado no disco de verdade, num arquivo
    #    descartável dentro do diretório da PRÓXIMA sessão — que é onde ele vai
    #    escrever. Um canal que só falha na hora seria uma sessão narrada em
    #    silêncio, e é o nono item do placar.
    proxima = con.execute("SELECT coalesce(max(id), 0) + 1 FROM sessions").fetchone()[0]
    alvo = persist.session_dir(settings.sessions_dir, proxima) / "_preflight.jsonl"
    try:
        c = canal.Canal(alvo)
        c.emitir("inicio", teste=True)
        lidos = canal.ler(alvo)
        alvo.unlink(missing_ok=True)
        if len(lidos) == 1 and not c.n_perdidos:
            diz(OK, f"canal ao vivo grava em {alvo.parent}")
        else:
            diz(FALHA, "o canal ao vivo não gravou o que escreveu",
                f"escritos={c.n_escritos} perdidos={c.n_perdidos} "
                f"lidos={len(lidos)} — {c.primeiro_motivo}")
    except Exception as e:                                       # noqa: BLE001
        diz(FALHA, "o canal ao vivo levantou no pré-voo", f"{type(e).__name__}: {e}")

    # 2. O carimbo de latência. Se `TUTOR_LANCADO_POR` estiver suja no
    #    ambiente do Bruno, a run sairia marcada `gui` numa sessão de terminal
    #    e deixaria de ser comparável com as runs 1–6 — em silêncio.
    quem = latency.lancado_por()
    diz(OK if quem == "cli" else AVISO,
        f"latência vai ser carimbada `lancado_por={quem}`",
        "" if quem == "cli" else
        f"a variável {latency.VAR_LANCADO_POR} está setada neste terminal. Uma "
        f"run marcada `gui` NÃO é comparável com as runs 1–6 (C-F3-12). Se "
        f"você não está lançando pela GUI, limpe a variável.")

    # 3. As views que a GUI lê existem? Ela levanta 500 sem elas, e o 500 só
    #    apareceria com o Bruno já com o fone na cabeça.
    faltando = [v for v in ("v_profile",)
                if not con.execute("SELECT 1 FROM sqlite_master WHERE "
                                   "type='view' AND name=?", (v,)).fetchone()]
    diz(OK if not faltando else FALHA,
        "views da GUI presentes" if not faltando
        else f"views da GUI FALTANDO: {faltando}",
        "" if not faltando else "rode `tutor session list` para aplicar as migrations")


def rodar() -> tuple[dict, list[dict]]:
    """O pré-voo inteiro, em estrutura. Bloco 12 (GUI).

    Chama `main()`, que imprime como sempre — a saída no terminal é o produto
    principal e não muda. O que esta função acrescenta é a leitura da mesma
    passada, para a GUI mostrar item a item em vez de despejar o texto.

    Zero API, como o resto. E é `main()` de verdade, não uma cópia: um pré-voo
    reimplementado na tela seria um que passa quando o de verdade reprova.
    """
    ITENS.clear()
    for k in _placar:
        _placar[k] = 0
    main()
    return dict(_placar), list(ITENS)


def main() -> int:
    settings = get_settings()
    con = db.connect(settings.db_path)
    db.migrate(con, settings.migrations_dir)

    # A sessão de referência deixou de ser fixa. Ela era `10` escrita em sete
    # lugares, e na véspera da 12 isso teria conferido instrumento da sessão
    # errada dizendo `ok` — que é a forma deste script falhar em silêncio.
    row = con.execute(
        "SELECT id FROM sessions WHERE status='evaluated' "
        "ORDER BY started_at DESC LIMIT 1").fetchone()
    ultima = row[0] if row else None
    proxima = con.execute("SELECT coalesce(max(id), 0) + 1 FROM sessions").fetchone()[0]

    print(f"PRÉ-VOO DA SESSÃO {proxima} — zero chamadas de API")
    print(f"referência: a última sessão avaliada é a {ultima}\n")
    print("-- tarefas e pareamento")
    checar_tarefas(con)
    print("\n-- autoavaliação")
    checar_autoavaliacao(con)
    if ultima is not None:
        print("\n-- veredito de gramática")
        checar_veredito(con, ultima)
    print("\n-- marcas de fronteira e prompt")
    checar_marcas(con, settings)
    print("\n-- versão de formato")
    checar_formato(con)
    print("\n-- sessão pendurada")
    checar_sessao_pendurada(con)
    print("\n-- avaliação que não mediu nada")
    checar_avaliacao_vazia(con)
    if ultima is not None:
        print(f"\n-- instrumentos que a sessão {ultima} já exercitou")
        checar_instrumentos(con, ultima)
        print("\n-- procedência do que a próxima vai gravar")
        checar_ancoragem(con, ultima)
    print("\n-- GUI (Fase 6)")
    checar_gui(con)

    print(f"\n{_placar['ok']} ok · {_placar['aviso']} aviso · "
          f"{_placar['falha']} falha")
    if _placar["falha"]:
        print(f"\nNÃO rode a sessão {proxima} antes de resolver as falhas: o "
              f"que ela medir vai ficar, e refazer exige outra sessão.")
        return 1
    print(f"\nPronto para a sessão {proxima}:")
    print("  .venv\\Scripts\\tutor session run --dois-blocos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
