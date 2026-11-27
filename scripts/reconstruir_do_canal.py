"""Reconstrói no banco uma sessão que aconteceu e não chegou lá. Sessões 16 e 17.

As duas rodaram inteiras — 906,2 s e 850,6 s, com os dois WAV fechados e o
`live.jsonl` completo — e sumiram entre o fim do pipeline e a gravação, pelo
travamento do `asyncio.run` que o `tutor/session/parada.py` conserta. Este
script pega o que ficou no canal e monta as linhas que o `run_session` teria
montado.

### O que ele NÃO reconstrói, e por quê

- **`vad_segments` e a fluência.** Vêm do Silero rodando ao vivo (D-4) e não
  passam pelo canal. Sem eles não há `compute_fluency`, e inventar segmento a
  partir do instante do turno seria fabricar a medida que a fluência é.
- **Latência.** Os três taps carimbam instantes que o canal não carrega.
  `latency_runs` não ganha linha: uma mediana engordada por um caso que ninguém
  pode auditar é exatamente o número que a Fase 3 existe para impedir.
- **O texto anterior ao span da legenda.** O F6.18 fez o alemão só entrar no
  evento enquanto há span aberto — antes dele o canal sabe **quantas** palavras
  foram ditas e não sabe **quais**. Esses turnos entram como
  `canal_sem_texto`, com a contagem em `n_palavras_do_canal` e `text_live`
  vazio. Eles existem, e apagá-los mudaria a contagem de turnos da sessão.
- **A fronteira dos blocos.** Os blocos entram com `fronteira = 'alvo'`, que é o
  estado «não medida» que o F5.1 já definia — logo a quota destas sessões sai
  **NULL**, e não um número. Quem acha a fronteira de verdade é `pos.rodar()`,
  depois, sobre o texto.

### O guarda que importa mais

Sessão sem `session_blocks` cai no ramo `'livre'` de `v_quota_fala` — ou seja,
**seria contada como formato de controle**. As 16 e 17 são `dois_blocos/v4`.
Por isso os blocos entram junto com os turnos, sempre, e não como opção.

`--dry-run` é o default, como em toda escrita deste projeto.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tutor.config import caminho_para_banco, get_settings  # noqa: E402
from tutor.planner import gramatica                         # noqa: E402
from tutor.planner.orcamento import TAREFAS_ALVO            # noqa: E402
from tutor.session.runner import (                          # noqa: E402
    AQUECIMENTO_FALLBACK_MS,
    GRAMMATIK_MS,
)
from tutor.state import db                                  # noqa: E402


def ler_canal(caminho: pathlib.Path) -> list[dict]:
    eventos = []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha:
            continue
        try:
            eventos.append(json.loads(linha))
        except json.JSONDecodeError:
            # Linha truncada é o que se espera de um arquivo cujo processo
            # morreu. Contada, nunca silenciosa.
            eventos.append({"tipo": "_ilegivel"})
    return eventos


def montar(eventos: list[dict]) -> dict:
    """Do canal para as linhas. Não escreve nada e não toca no banco."""
    inicio = next((e for e in eventos if e.get("tipo") == "inicio"), None)
    if inicio is None:
        raise SystemExit("o canal não tem evento `inicio` — não dá para saber "
                         "de que sessão ele é.")

    turnos, spans, marcas, tarefas = [], [], [], []
    bargeins = 0
    ilegiveis = 0
    resumo = None
    ultimo_ms = 0
    for e in eventos:
        tipo = e.get("tipo")
        if tipo == "_ilegivel":
            ilegiveis += 1
            continue
        ultimo_ms = max(ultimo_ms, int(e.get("t_ms") or 0))
        if tipo == "turno":
            turnos.append(e)
        elif tipo == "span":
            spans.append(e)
        elif tipo == "marca":
            marcas.append(e)
        elif tipo == "tarefa":
            tarefas.append(e)
        elif tipo == "bargein":
            bargeins += 1
        elif tipo == "objetivos":
            resumo = e.get("summary_de") or resumo

    return {
        "session_id": inicio["session_id"],
        "formato": inicio.get("formato"),
        "formato_versao": inicio.get("formato_versao"),
        "topico": inicio.get("topico_gramatica"),
        "turnos": turnos,
        "spans": spans,
        "marcas": marcas,
        "tarefas": tarefas,
        "bargeins": bargeins,
        "ilegiveis": ilegiveis,
        "summary_de": resumo,
        "duracao_ms": ultimo_ms,
    }


def escrever(con, dados: dict, sdir: pathlib.Path) -> None:
    sid = dados["session_id"]
    agora = db.now()

    ja = con.execute("SELECT COUNT(*) FROM session_turns WHERE session_id=?",
                     (sid,)).fetchone()[0]
    if ja:
        raise SystemExit(
            f"a sessão {sid} já tem {ja} turno(s) no banco. Este script monta "
            f"do zero e não sabe mesclar — reconstruir por cima duplicaria a "
            f"conversa em vez de corrigi-la.")

    com_texto = 0
    for idx, t in enumerate(dados["turnos"]):
        texto = t.get("texto")
        tem = bool(texto)
        com_texto += tem
        con.execute(
            """INSERT INTO session_turns
                   (session_id, idx, speaker, text_live, started_ms, ended_ms,
                    raw, created_at, interrompida, procedencia,
                    n_palavras_do_canal)
               VALUES (?,?,?,?,?,NULL,NULL,?,?,?,?)""",
            (sid, idx, t["quem"], texto or "",
             # O único relógio de sessão que o canal tem. É o instante da
             # EMISSÃO — o fim do turno, não o começo — e está declarado assim
             # na migration 0050. Gravar NULL jogaria todos os turnos no
             # primeiro bloco de `v_quota_fala`, que é pior.
             int(t.get("t_ms") or 0),
             agora, 1 if t.get("interrompida") else 0,
             "canal" if tem else "canal_sem_texto",
             None if tem else t.get("n_palavras")))

    for s in dados["spans"]:
        if not s.get("ligada"):
            continue
        con.execute(
            """INSERT INTO session_legend_spans
                   (session_id, t_start_ms, t_end_ms, origem, fechado_por,
                    created_at)
               VALUES (?,?,?, 'gui', 'fim_da_sessao', ?)""",
            # Não houve segundo evento de span: a legenda ficou ligada até o
            # fim. O fim é o último evento do canal — não é chute, é a ausência
            # de um evento de desligar somada ao fim da sessão.
            (sid, int(s["t_span_ms"]), dados["duracao_ms"], agora))

    # Os blocos. Sem eles a sessão cai no ramo `livre` de `v_quota_fala` e vira
    # controle — que é o pior estrago possível para o experimento.
    fim_aq = AQUECIMENTO_FALLBACK_MS
    fim_gr = fim_aq + 1 + GRAMMATIK_MS
    con.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       created_at)
           VALUES (?, 'aquecimento', 0, ?, ?)""", (sid, fim_aq, agora))
    con.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       category, tarefas_alvo, created_at)
           VALUES (?, 'grammatik', ?, ?, ?, ?, ?)""",
        (sid, fim_aq + 1, fim_gr, dados["topico"], TAREFAS_ALVO, agora))
    con.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       category, created_at)
           VALUES (?, 'gespraech', ?, NULL, NULL, ?)""",
        (sid, fim_gr + 1, agora))
    if dados["topico"]:
        gramatica.registrar(con, sid, [(dados["topico"], "reativo")], agora)

    con.execute(
        """UPDATE sessions
              SET status='completed', duration_s=?, ended_by='interrupt',
                  summary_de=?, audio_path=?, transcript_path=?,
                  barge_in_vistos=?, barge_in_efetivos=0,
                  abort_reason = abort_reason || ?
            WHERE id=?""",
        (round(dados["duracao_ms"] / 1000), dados["summary_de"],
         caminho_para_banco(sdir / "user_raw.wav"),
         caminho_para_banco(sdir / "turns.json"),
         dados["bargeins"],
         (f"  == RECONSTRUIDA DO CANAL em {agora}: {len(dados['turnos'])} "
          f"turnos ({com_texto} com texto), blocos com fronteira alvo (quota "
          f"NULL), sem fluencia e sem latencia. status voltou para completed. "
          f"Ver scripts/reconstruir_do_canal.py e migration 0050."),
         sid))

    # `barge_in_efetivos = 0`: o canal emite o barge-in VISTO (chegada do
    # frame). O efetivo é o corte que de fato aconteceu, e quem sabe disso é o
    # `transcripts.barge_ins` do backend, que morreu com o processo. Zero aqui
    # é «não medido», e é indistinguível de «não houve» — está dito no
    # `abort_reason` porque a coluna não tem onde dizer.

    turns_json = [
        {"idx": i, "speaker": t["quem"], "text_live": t.get("texto") or "",
         "started_ms": t.get("t_ms"), "procedencia":
             "canal" if t.get("texto") else "canal_sem_texto"}
        for i, t in enumerate(dados["turnos"])]
    (sdir / "turns.json").write_text(
        json.dumps(turns_json, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sessao", type=int, action="append", required=True,
                   help="id da sessão (pode repetir)")
    p.add_argument("--escrever", action="store_true",
                   help="grava de verdade. Sem isto, só mostra.")
    args = p.parse_args()

    settings = get_settings()
    con = db.connect(settings.db_path)
    db.migrate(con, settings.migrations_dir)

    for sid in args.sessao:
        sdir = settings.sessions_dir / f"{sid:05d}"
        canal = sdir / "live.jsonl"
        if not canal.exists():
            print(f"sessão {sid}: sem live.jsonl em {sdir} — nada a fazer.")
            continue
        dados = montar(ler_canal(canal))
        # A duração vem do WAV, não do último evento do canal. Na sessão 16 o
        # canal para aos 844,7 s e o áudio tem 906,2 s — o canal é o que a tela
        # recebeu, e ele silencia antes do fim. O áudio é o que aconteceu.
        wav = sdir / "user_raw.wav"
        if wav.exists():
            import wave
            with wave.open(str(wav)) as w:
                dados["duracao_ms"] = round(
                    w.getnframes() / w.getframerate() * 1000)
                dados["duracao_fonte"] = "wav"
        else:
            dados["duracao_fonte"] = "canal (SEM wav)"
        if dados["session_id"] != sid:
            raise SystemExit(
                f"o canal de {sdir} diz ser da sessão {dados['session_id']}, "
                f"não da {sid}. Não reconstruo sessão trocada.")

        com = sum(1 for t in dados["turnos"] if t.get("texto"))
        sem = len(dados["turnos"]) - com
        print(f"\n=== sessão {sid} · {dados['formato']}/v"
              f"{dados['formato_versao']} · {dados['topico']}")
        print(f"  duração            : {dados['duracao_ms'] / 1000:.1f} s "
              f"(fonte: {dados['duracao_fonte']})")
        print(f"  turnos             : {len(dados['turnos'])} "
              f"({com} com texto, {sem} SEM texto — anteriores ao span)")
        print(f"  spans de legenda   : {len(dados['spans'])} "
              f"-> legenda_estado vira 'mista'")
        print(f"  marcas / tarefas   : {len(dados['marcas'])} / "
              f"{len(dados['tarefas'])}")
        print(f"  barge-in vistos    : {dados['bargeins']} "
              f"(efetivos: NÃO MEDIDO, gravado 0)")
        print(f"  linhas ilegíveis   : {dados['ilegiveis']}")
        print(f"  resumo da tutora   : "
              f"{'sim' if dados['summary_de'] else 'não'}")
        print("  NÃO reconstruído   : fluência (sem vad_segments), latência, "
              "quota (fronteira alvo = NULL)")

        if args.escrever:
            with con:
                escrever(con, dados, sdir)
            print(f"  [gravado] sessão {sid} agora é 'completed' com "
                  f"{len(dados['turnos'])} turnos.")
        else:
            print("  [dry-run] nada foi gravado. Use --escrever.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
