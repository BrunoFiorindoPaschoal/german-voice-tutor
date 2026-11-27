"""F3.1 — grava e lê a latência. Deltas são DERIVADOS aqui, nunca gravados.

O banco guarda instante (migration 0014); a decomposição do C-F3-4 é calculada
na leitura. A razão é que a decomposição vai mudar: o barge-in do bloco 4 põe
uma etapa nova no meio, e com delta gravado as sessões de hoje virariam números
incomparáveis sem ninguém perceber. Com instante gravado, elas se recalculam.

### As parcelas, e a que não é medida

O alvo da fase é 1,2 s **voz a voz**: do instante em que o Bruno para de falar
até o instante em que ele OUVE a tutora. Deste processo dá para ver até a
entrega ao PortAudio. O que vem depois — buffer do driver, MME, A2DP do JBL —
aparece no orçamento como `buffer_do_dispositivo`, com a palavra NÃO MEDIDA, e
é o bloco 2 que a mede por captura de volta.

Uma parcela declarada como não medida é honesta. Uma parcela omitida faz o
total parecer menor do que é, e o total menor é exatamente o incentivo que esta
fase existe para neutralizar.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from tutor.state.db import now
from tutor.voice.interfaces import ConversationRecord

#: Alvo do §7.2 / da fase, em ms. Aparece no relatório como linha de
#: comparação, nunca como filtro: nada aqui rejeita uma medição por ser alta.
ALVO_VOZ_A_VOZ_MS = 1200

#: `(nome, marca_inicial, marca_final, explicação)`. A ordem é a do caminho.
#:
#: `piso_do_observador` não é uma parcela do caminho crítico e está aqui
#: justamente para poder ser vista como não sendo: é o atraso com que o Silero
#: percebe o fim da fala. Quem dispara a resposta é o VAD do servidor do
#: Gemini (ver a migration 0014), então cortar `stop_secs` não moveria o total.
ETAPAS = (
    ("piso_do_observador",
     "vad_user_stopped", "vad_user_stopped_decided",
     "quanto o Silero demora para PERCEBER o fim da fala (= stop_secs). "
     "NÃO está no caminho crítico: quem decide o turno é o VAD do servidor."),
    ("rede_e_modelo",
     "vad_user_stopped", "server_first_audio",
     "do fim de fala real até o 1º byte de áudio chegar pelo websocket. "
     "Inclui o VAD do servidor, a inferência e a rede — os três juntos, "
     "porque a Live API não expõe fronteira entre eles."),
    ("fila_de_saida",
     "server_first_audio", "device_first_audio",
     "do 1º byte recebido até o 1º chunk escrito no PortAudio. É aqui que "
     "moram o resampler de saída, o chunking e o KeepAliveMixer."),
    ("total_ate_o_dispositivo",
     "vad_user_stopped", "device_first_audio",
     "a soma das duas de cima. É o voz-a-voz MENOS o buffer do dispositivo."),
    ("texto_apos_audio",
     "server_first_audio", "server_first_text",
     "o transcript de saída chega antes ou depois do áudio? Não é latência "
     "percebida — é diagnóstico do bloco 5."),
    ("duracao_da_fala_da_tutora",
     "server_first_audio", "bot_stopped",
     "quanto tempo a tutora fala. Entra porque encurtar a resposta é uma das "
     "formas de melhorar latência PIORANDO o produto (C-F3-5)."),
)

#: As etapas que somam o voz-a-voz. `piso_do_observador` fica de fora de
#: propósito — ver acima.
ORCAMENTO = ("rede_e_modelo", "fila_de_saida")


#: Como a sessão foi lançada. Vem do ambiente, escrito por quem lançou —
#: `tutor/cli/gui.py` põe `TUTOR_LANCADO_POR=gui` no subprocesso. Ler do
#: ambiente e não de um parâmetro é o que impede a GUI de reimplementar o
#: runner para passar a flag: o caminho de entrada continua sendo um só.
VAR_LANCADO_POR = "TUTOR_LANCADO_POR"


def lancado_por() -> str:
    """`'cli'` se a variável está AUSENTE ou vale exatamente `cli`; `'gui'` em
    todo o resto.

    Não levanta: uma variável de ambiente mal escrita não pode derrubar uma
    sessão que já custou 12 minutos. Mas o lado para o qual ela degrada é
    escolhido, e não é o «default bonito».

    Valor presente e irreconhecível vira **`gui`**, que é o lado que RECUSA
    comparar. O erro nessa direção é visível — alguém pergunta por que a run
    não compara e descobre a variável errada. Na direção oposta, uma run de
    GUI entraria calada no baseline das runs 1–6 e a diferença apareceria como
    variância de rede, que é justamente o número que este projeto já não sabe
    explicar (3,7× dentro da run 2).
    """
    import os

    v = os.environ.get(VAR_LANCADO_POR)
    if v is None or v == "cli":
        return "cli"
    return "gui"


def save_latency(
    con: sqlite3.Connection, session_id: int, record: ConversationRecord
) -> int | None:
    """Grava a rodada e as marcas. Devolve o `run_id`, ou `None` se não houve.

    Chamada depois de `finish_session`: uma sessão abortada não tem latência
    gravada, e isso é deliberado — sem áudio bruto a sessão não é avaliável
    (D-1), e uma linha de latência órfã de sessão avaliável só serviria para
    engordar a mediana com um caso que ninguém pode auditar.
    """
    lr = record.latency
    if lr is None:
        return None
    with con:
        run_id = con.execute(
            """INSERT INTO latency_runs
               (session_id, git_commit, backend, model, voice, language,
                in_device, in_host_api, in_sample_rate,
                out_device, out_host_api, out_sample_rate, out_channels,
                pipeline_sample_rate, vad_start_secs, vad_stop_secs,
                vad_confidence, server_vad, keepalive_mixer, nota,
                lancado_por, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (session_id, lr.git_commit, record.backend, lr.model, lr.voice,
             lr.language, lr.in_device, lr.in_host_api, lr.in_sample_rate,
             lr.out_device, lr.out_host_api, lr.out_sample_rate, lr.out_channels,
             lr.pipeline_sample_rate, lr.vad_start_secs, lr.vad_stop_secs,
             lr.vad_confidence, int(lr.server_vad), int(lr.keepalive_mixer),
             lr.nota, lancado_por(), now()),
        ).lastrowid
        con.executemany(
            "INSERT INTO latency_marks (run_id, cycle_idx, stage, t_ms) "
            "VALUES (?,?,?,?)",
            [(run_id, c, s, t) for c, s, t in lr.marks],
        )
    return run_id


# --------------------------------------------------------------------- leitura

@dataclass(frozen=True)
class Distribuicao:
    """Mediana e p90 de uma etapa, com o n ao lado. O n não é opcional.

    Uma mediana sem n é a forma mais barata de fazer n=1 parecer resultado, e
    tudo nesta fase é n pequeno.
    """

    nome: str
    valores: list[int]

    @property
    def n(self) -> int:
        return len(self.valores)

    @property
    def mediana(self) -> float | None:
        return _quantil(self.valores, 0.5)

    @property
    def p90(self) -> float | None:
        return _quantil(self.valores, 0.9)

    @property
    def minimo(self) -> int | None:
        return min(self.valores) if self.valores else None

    @property
    def maximo(self) -> int | None:
        return max(self.valores) if self.valores else None


def _quantil(vals: list[int], q: float) -> float | None:
    """Interpolação linear entre os vizinhos, como o `numpy` default.

    Escrito à mão porque o projeto não depende de numpy e porque com n=4 a
    escolha do método muda o número — melhor que ela esteja visível aqui do que
    escondida numa dependência.
    """
    if not vals:
        return None
    xs = sorted(vals)
    if len(xs) == 1:
        return float(xs[0])
    pos = q * (len(xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def carregar_run(con: sqlite3.Connection, run_id: int) -> dict:
    r = con.execute("SELECT * FROM latency_runs WHERE id=?", (run_id,)).fetchone()
    if r is None:
        raise LookupError(f"latency_run {run_id} não existe")
    return dict(r)


def ultimo_run(con: sqlite3.Connection, session_id: int | None = None) -> dict | None:
    if session_id is None:
        r = con.execute(
            "SELECT * FROM latency_runs ORDER BY id DESC LIMIT 1").fetchone()
    else:
        r = con.execute(
            "SELECT * FROM latency_runs WHERE session_id=? ORDER BY id DESC "
            "LIMIT 1", (session_id,)).fetchone()
    return dict(r) if r else None


def ciclos(con: sqlite3.Connection, run_id: int) -> dict[int, dict[str, int]]:
    """`{cycle_idx: {stage: t_ms}}`. Ciclo sem marca não vira ciclo vazio."""
    saida: dict[int, dict[str, int]] = {}
    for r in con.execute(
        "SELECT cycle_idx, stage, t_ms FROM latency_marks WHERE run_id=? "
        "ORDER BY cycle_idx, t_ms", (run_id,)
    ):
        saida.setdefault(r["cycle_idx"], {})[r["stage"]] = r["t_ms"]
    return saida


def distribuicoes(cic: dict[int, dict[str, int]]) -> list[Distribuicao]:
    """Uma `Distribuicao` por etapa de `ETAPAS`, na ordem do caminho.

    Um ciclo que não tem as duas marcas simplesmente não contribui — e por isso
    cada etapa tem o **seu** n. Ciclos sem `vad_user_stopped` (a abertura da
    sessão, a tutora falando sozinha) somem das etapas ancoradas nele sem sumir
    das outras, que é exatamente o comportamento correto: eles existiram, mas
    não têm voz-a-voz para medir.
    """
    out = []
    for nome, ini, fim, _ in ETAPAS:
        vals = [c[fim] - c[ini] for c in cic.values() if ini in c and fim in c]
        out.append(Distribuicao(nome=nome, valores=vals))
    return out


def orcamento(dists: list[Distribuicao]) -> dict:
    """As parcelas somadas contra o alvo, com a não medida NOMEADA.

    `medido_ms` é a soma das medianas das parcelas de `ORCAMENTO`. Não é a
    mediana do total (que também sai, como `total_ate_o_dispositivo`), e as
    duas podem divergir: mediana não é aditiva. As duas aparecem no relatório
    lado a lado justamente para que a divergência seja visível em vez de
    escolhida.
    """
    por_nome = {d.nome: d for d in dists}
    parcelas = []
    soma = 0.0
    for nome in ORCAMENTO:
        d = por_nome.get(nome)
        m = d.mediana if d else None
        parcelas.append({"nome": nome, "mediana_ms": m, "n": d.n if d else 0})
        if m is not None:
            soma += m
    total = por_nome.get("total_ate_o_dispositivo")
    return {
        "parcelas": parcelas,
        "soma_das_medianas_ms": soma if parcelas else None,
        "mediana_do_total_ms": total.mediana if total else None,
        "n_total": total.n if total else 0,
        "alvo_ms": ALVO_VOZ_A_VOZ_MS,
        # C-F3-4 pede a etapa "1ª amostra audível" e ela não é observável de
        # dentro do processo. Fica aqui, nomeada, valendo `None`.
        "nao_medido": {
            "nome": "buffer_do_dispositivo",
            "o_que_e": "do write no PortAudio até o som sair no fone: driver, "
                       "MME e A2DP do JBL. Só se mede por captura de volta.",
            "onde_se_mede": "bloco 2 — harness de contra-regressão",
        },
    }


def proxy_pre_instrumentacao(
    con: sqlite3.Connection, session_id: int
) -> list[tuple[int, int, int]]:
    """Latência APROXIMADA de uma sessão anterior ao F3.1. Ler os limites.

    Devolve `(t_fim_de_fala_ms, t_primeiro_texto_da_tutora_ms, delta_ms)`.

    As sessões 1–6 não têm marcas: a instrumentação não existia. Mas têm
    `vad_segments` (Silero local, já descontado de `stop_secs`) e
    `session_turns` da tutora (o instante do **primeiro `TTSTextFrame`**). A
    diferença entre os dois é uma aproximação de `rede_e_modelo` — e é a única
    leitura possível antes de gastar uma sessão nova.

    ### Por que isto NÃO é a medida, e não pode ser citado como ela

    1. **O âncora do fim é o TEXTO, não o áudio.** O transcript de saída vem em
       mensagem separada do servidor (`llm.py:2022-2038`) e pode chegar antes
       ou depois do primeiro byte de áudio. O sinal do viés é desconhecido — e
       é justamente o que a etapa `texto_apos_audio` vai medir.
    2. **A fila de saída não está aqui**, e o buffer do dispositivo muito menos.
    3. **O casamento é heurístico.** Para cada turno da tutora se pega o último
       segmento de VAD que terminou antes dele. Na sessão 6 são 89 segmentos
       para 13 turnos da tutora: o Bruno fala em rajadas, e o "último segmento
       antes" pode ser uma rajada isolada em vez do fim da fala inteira.
    4. **n é o número de turnos da tutora**, ou seja, minúsculo.

    Serve para uma coisa só: dizer, antes de gastar sessão, se a maior parcela
    é a rede+modelo ou a saída. Para isso basta.
    """
    segs = [dict(r) for r in con.execute(
        "SELECT t_end_ms FROM vad_segments WHERE session_id=? ORDER BY t_end_ms",
        (session_id,))]
    bots = [dict(r) for r in con.execute(
        "SELECT started_ms FROM session_turns WHERE session_id=? AND "
        "speaker='tutor' AND started_ms IS NOT NULL ORDER BY started_ms",
        (session_id,))]
    fins = [s["t_end_ms"] for s in segs]
    saida = []
    for b in bots:
        antes = [f for f in fins if f <= b["started_ms"]]
        if not antes:
            # A abertura da sessão: a tutora fala sem ninguém ter falado. Sem
            # âncora não há delta, e inventar zero seria puxar a mediana.
            continue
        saida.append((antes[-1], b["started_ms"], b["started_ms"] - antes[-1]))
    return saida


def config_da_run(run: dict) -> dict:
    """Só os campos que o C-F3-12 diz que invalidam a comparação.

    Serve para que duas rodadas possam ser comparadas **por igualdade deste
    dicionário**, e não pelo olho de quem lê a tabela.
    """
    return {k: run.get(k) for k in (
        "git_commit", "backend", "model", "voice", "language",
        "in_device", "in_host_api", "in_sample_rate",
        "out_device", "out_host_api", "out_sample_rate", "out_channels",
        "pipeline_sample_rate", "vad_start_secs", "vad_stop_secs",
        "vad_confidence", "server_vad", "keepalive_mixer",
        # Bloco 12. Sessão lançada pela GUI roda com um servidor vivo, um
        # subprocesso a mais e uma thread de SSE relendo arquivo — configuração
        # diferente das runs 1–6, e ninguém mediu quanto ela custa. Medir
        # exigiria N rodadas na MESMA config com e sem GUI. Recusar é a saída
        # honesta, e o enunciado a declara aceitável.
        "lancado_por",
    )}


def comparaveis(a: dict, b: dict) -> tuple[bool, list[str]]:
    """Duas rodadas podem ser comparadas? C-F3-12, em código.

    Devolve `(pode, campos_que_diferem)`. O commit **não** entra: mudar de
    commit é o ponto de comparar. Mudar modelo, voz, taxa ou dispositivo é o
    que invalida.
    """
    ca, cb = config_da_run(a), config_da_run(b)
    difs = [k for k in ca if k != "git_commit" and ca[k] != cb[k]]
    return (not difs), difs


def dump(con: sqlite3.Connection, run_id: int) -> str:
    """A rodada inteira em JSON. É o que torna o número citável fora do CLI."""
    run = carregar_run(con, run_id)
    cic = ciclos(con, run_id)
    dists = distribuicoes(cic)
    return json.dumps(
        {
            "run_id": run_id,
            "session_id": run["session_id"],
            "config": config_da_run(run),
            "n_ciclos": len(cic),
            "etapas": [
                {"nome": d.nome, "n": d.n, "mediana_ms": d.mediana,
                 "p90_ms": d.p90, "min_ms": d.minimo, "max_ms": d.maximo}
                for d in dists
            ],
            "orcamento": orcamento(dists),
        },
        ensure_ascii=False, indent=2,
    )
