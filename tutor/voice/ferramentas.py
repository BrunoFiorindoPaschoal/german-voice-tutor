"""As ferramentas expostas ao modelo. **Uma definição, dois backends.**

### Por que este módulo existe

`objectives_met` nasceu dentro de `live_backend.converse`, e enquanto havia um
backend só isso estava certo. Com o backend de texto (sandbox) passa a haver
dois caminhos de conversa, e a exigência do Bruno para o sandbox é literal: «o
mesmo mecanismo, pra que as mudanças que você sentir façam sentido pra mim
também».

Duas cópias desta declaração cumpririam isso no dia em que fossem escritas e
deixariam de cumprir no primeiro dia em que uma mudasse. E a divergência seria
**silenciosa e do pior tipo**: o sandbox continuaria rodando, continuaria
achando defeitos, e os defeitos não valeriam mais para as sessões dele — sem
nenhum sintoma, porque nada quebra quando duas strings alemãs discordam.

É o mesmo argumento de `MARCA_DE` viver em `session/fronteira.py` e o prompt
importá-la em vez de reescrevê-la: *«Duas grafias da mesma frase em dois
arquivos é como o detector passa a procurar o que ninguém mandou dizer — e a
falha seria silenciosa: fronteira nunca achada.»* (`planner/prompt.py:46-48`)

### O que este módulo NÃO faz

Não escreve no estado. As outras três ferramentas do desenho original do
`ARCHITECTURE.md` §6 — `mark_item_produced`, `log_error`, `log_lexical_gap` —
**não existem**, e a razão é D-2/D-3: escrever no estado a partir do caminho ao
vivo é exatamente o que elas proíbem. Veredito vem do avaliador batch, depois,
sobre o áudio bruto.
"""

from __future__ import annotations

from collections.abc import Callable

from pipecat.adapters.schemas.function_schema import FunctionSchema
from pipecat.adapters.schemas.tools_schema import ToolsSchema

#: As chaves que `montar()` lê e escreve no dicionário de estado do backend.
#: Ficam nomeadas para que um backend novo não invente uma terceira grafia de
#: `objetivos_relatados` e descubra tarde que a idempotência parou de valer.
CHAVES_DE_ESTADO = ("summary_de", "objetivos_relatados")

#: A instrução que volta ao modelo. Ela é *instrução*, não confirmação: o modelo
#: tem de saber que a chamada NÃO encerrou nada, senão ele fica esperando um fim
#: que não vem e para de conduzir a conversa.
NOTA_DE = "Der Lernende beendet die Stunde selbst. Sprich weiter."

#: A instrução que volta quando o portão observável recusa a chamada. Ela é
#: *instrução* também: diz por que a chamada não pegou e o que fazer (seguir
#: conversando), para o modelo não insistir nem ficar esperando um fim.
NOTA_CEDO_DEMAIS_DE = (
    "(Interne Systemnotiz — NICHT vorlesen, NICHT erwähnen.) Noch zu früh:entweder fehlt die wörtliche Schlussmarke des "
    "Grammatikblocks bzw. der Mission, oder seit der Marke habt ihr noch "
    "keine fünf freien Redebeiträge lang weitergesprochen. Das Tagesziel "
    "wird nach der Stunde ausgewertet, nicht jetzt. Sprich ganz normal "
    "weiter und stell die nächste Frage."
)

DESCRICAO_DE = (
    "Melde, dass das Abbruchkriterium erfüllt ist. Das beendet "
    "die Stunde NICHT — der Lernende entscheidet selbst, wann "
    "Schluss ist. Danach sprichst du normal weiter."
)


def montar(estado: dict, canal: Callable[..., None] | None,
           portao: Callable[[], bool] | None = None) -> ToolsSchema:
    """As ferramentas do tutor. `estado` é o dicionário do backend, mutado aqui.

    ### `objectives_met` — a ferramenta que ENCERRAVA a sessão, e não encerra mais

    A sessão 15 terminou aos 706 s porque o modelo chamou `end_session` — 11 min
    46 s, no meio de uma conversa que estava boa, logo depois de cruzar o piso de
    `exit_min_duration_s = 600`. A sessão 12 tem **exatamente os mesmos 706 s** e
    o mesmo `ended_by`. Não era timer: `idle_timeout_secs` é `None` e sempre foi.
    Era o modelo obedecendo a um prompt que mandava encerrar.

    Apagar a ferramenta consertaria isso e custaria o sinal junto: o modelo
    ficaria sem nenhuma forma de dizer «acho que terminamos», e o aviso na tela
    viraria um cronômetro chutado do lado do servidor. O que se tira é o **poder
    de encerrar**, não a fala.

    Então: nada de `encerrada.set()`. Quem encerra a sessão é o Bruno, pelo botão
    da GUI ou por Ctrl+C — e é por isso que o caminho `interrupt` teve de ser
    endurecido no mesmo bloco (`session/runner.py`): ele deixou de ser exceção e
    virou o caminho normal.

    **É dica, nunca autoridade.** `objectives_met=true` é o modelo achando; o
    `exit_met` que vale é calculado por código depois do batch, porque produção
    só é conhecida lá.

    Idempotente: chamar duas vezes emite **um** evento. O modelo insistir não é
    erro, e não é motivo para a tela apitar de novo.

    ### O portão observável — rodada r7 do swarm

    `portao` é o checador injetado (`session/aovivo.portao_objectives_met`,
    amarrado ao coletor pelo backend). Devolve `False` enquanto a marca de fim
    não foi dita OU não houve 5 Redebeiträge livres do aluno depois dela — as
    MESMAS duas condições que `_abbruch_de` descreve em prosa. A prosa sozinha
    falhou 3 rodadas de swarm (v7 r6 2/2, v8 r7 disparando após UM Redebeitrag):
    o modelo julga «beides erreicht» errado ao vivo. Aqui a chamada prematura é
    **recusada** — nada é relatado, a tela não apita, `objetivos_relatados`
    continua `False` — e o modelo recebe `NOTA_CEDO_DEMAIS_DE` mandando seguir.
    Quando o portão abrir, o modelo chama de novo e aí sim relata (com o
    `summary_de` da chamada que pegou).

    `portao=None` (backend sem sessão, ou testes antigos): sem recusa, o
    comportamento é o de antes.
    """

    async def _objectives_met(fcp):
        args = fcp.arguments or {}

        # Portão observável: chamada prematura é recusada e NADA é tocado no
        # estado — nem `summary_de` (ele vem com a chamada que pegar), nem
        # `objetivos_relatados` (senão a retentativa legítima não apitaria).
        if portao is not None and not portao():
            # Sem este evento, «o portão nunca recusou» e «recusou e ninguém
            # viu» são o mesmo `live.jsonl`. Tipo próprio: a tela não apita.
            if canal is not None:
                canal("objetivos_recusado", fonte="portao")
            await fcp.result_callback({
                "ok": False,
                "session_continues": True,
                "note": NOTA_CEDO_DEMAIS_DE,
            })
            return

        # O resumo é gravado mesmo que o modelo chame isto e a sessão siga mais
        # dez minutos. Ele se perdia quando `ended_by` saía `pipeline_end` — a
        # sessão 13 tem `summary_de` NULL exatamente por isso, e agora o campo
        # tem escritor num caminho que acontece.
        if args.get("summary_de"):
            estado["summary_de"] = args["summary_de"]

        if not estado["objetivos_relatados"]:
            estado["objetivos_relatados"] = True
            if canal is not None:
                canal(
                    "objetivos",
                    atingido=bool(args.get("objectives_met", True)),
                    summary_de=args.get("summary_de"),
                    # A tela precisa dizer de quem é a afirmação. Sem isto o
                    # aviso pareceria veredito do sistema.
                    fonte="tutora",
                    vale="dica: quem decide é o cálculo pós-sessão sobre "
                         "production_events",
                )
        await fcp.result_callback({
            "ok": True,
            "session_continues": True,
            "note": NOTA_DE,
        })

    return ToolsSchema(standard_tools=[
        FunctionSchema(
            name="objectives_met",
            description=DESCRICAO_DE,
            properties={
                "objectives_met": {
                    "type": "boolean",
                    "description": "Wurde das Abbruchkriterium erreicht?",
                },
                "summary_de": {
                    "type": "string",
                    "description": "Zwei Sätze auf Deutsch: was heute passiert ist.",
                },
            },
            required=["objectives_met"],
            handler=_objectives_met,
        )
    ])
