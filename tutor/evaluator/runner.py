"""Orquestra o F1.5: corta, transcreve com duas engines, julga, persiste.

Ordem, e cada passo tem razão:

1. **Corta** o áudio bruto nos limites do VAD (`segments.py`). Sem API.
2. **Groq C2** por segmento — engine 1. Cai para `faster-whisper` C3 só por
   indisponibilidade, e a linha sai marcada `is_fallback=1`.
3. **Gemini** por segmento — engine 2 **e** avaliador, na mesma chamada
   (`judge.py`). Isso é I-1: o §10 mediu 81,0% transcrevendo antes de julgar e
   14,3% julgando direto. Separar em duas chamadas produziria a C5 na segunda.
4. **Divergências** entre as duas transcrições → `asr_divergences` (I-3).
5. **`engines_agree`** por erro, comparando `evidence_de` contra os dois
   transcripts → decide `confidence_tier` e o direito de corrigir (I-2).
6. **Recasts**, uma passada de LLM sobre pares, com rótulo de aproximada.
7. **Live × Groq C2**, que mede o quanto o ASR do Google normaliza.

### O que este módulo NÃO faz

Não escreve no Anki. Nem nesta fase nem por acidente: não há import de
AnkiConnect neste pacote.

### Custo

`--dry-run` conta as chamadas **antes** de gastar. Aritmética: 2 chamadas por
segmento (Groq não conta contra o RPD do Gemini) mais 1 por lote de 12 pares de
recast. A Live API não expõe `countTokens`; o teto de RPD do Gemini é 500.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
from dataclasses import dataclass, field

from loguru import logger

from tutor.config import Settings, caminho_do_banco, caminho_para_banco
from tutor.evaluator import engines, judge, recasts, text_fluency
from tutor.evaluator.contract import MORFOLOGIA
from tutor.evaluator.divergence import ancorado, comparar, concordam
from tutor.evaluator.segments import Corte, cortar
from tutor.state.db import now


@dataclass
class Orcamento:
    """O que `--dry-run` devolve. Nenhuma chamada foi feita."""

    n_segmentos: int
    n_descartados: int
    audio_s: float
    fala_s: float
    chamadas_gemini: int
    chamadas_groq: int
    n_pares_recast: int

    @property
    def total(self) -> int:
        return self.chamadas_gemini + self.chamadas_groq


@dataclass
class Resultado:
    session_id: int
    n_segmentos: int
    n_transcripts: int
    n_divergencias: int
    n_erros: int
    n_erros_suprimidos: int
    #: Alegações cujo `evidence_de` não ocorre no verbatim que o próprio modelo
    #: emitiu. Não viram linha nenhuma — afirmação sem prova (I-1).
    n_sem_ancora: int
    n_invalidos: int
    chamadas_gemini: int
    chamadas_groq: int
    usou_fallback_c3: bool
    recast: recasts.ResultadoRecast | None = None
    live_vs_c2: dict[str, object] = field(default_factory=dict)
    fluencia_texto: object | None = None
    #: F5.3. O lote pós-sessão sem API: fronteira de bloco, autoavaliação,
    #: tarefas emitidas. Roda no fim porque lê o que já está gravado.
    pos: object | None = None
    #: F5.12. Fatos cuja âncora (`bruno_facts.evidence_segment_id`) foi refeita
    #: pela chave natural do transcript, e os que ficaram sem — a segmentação
    #: nova pode não ter o mesmo `segment_idx`. Órfão é resultado honesto;
    #: âncora chutada não seria.
    fatos_religados: int = 0
    fatos_sem_ancora: list[int] = field(default_factory=list)
    #: F5.29. Blocos de gramática de sessões ANTERIORES fechados por esta —
    #: `superado` ou `reincidiu`, contando `error_events` da categoria. Vazio é
    #: o normal quando não há bloco pendente; era o valor de sempre porque
    #: `gramatica.julgar()` não tinha chamador nenhum.
    vereditos: list[dict] = field(default_factory=list)
    #: F6.1. A ancoragem em pal/s, refeita. Derivada do transcript: reavaliar a
    #: invalida inteira, e por isso ela é recalculada aqui e não por lembrança.
    ancoragem: object | None = None
    #: Fase 7, bloco 2.1. Hesitação intra-turno (F3.5) — existia só como
    #: comando manual (`tutor session hesitation`), nunca chamada daqui, e
    #: por isso ficou em n=1 apesar de nove sessões avaliáveis terem áudio.
    #: Zero custo de API (Silero local), por isso NÃO entra em `Orcamento`.
    #: `com_hesitacao=False` com `hesitacao_erro` preenchido = ela falhou e a
    #: avaliação seguiu — `hesitation_metrics` fica sem linha nova para esta
    #: sessão até alguém rodar `tutor session hesitation` à mão.
    com_hesitacao: bool = False
    hesitacao_erro: str | None = None


# --------------------------------------------------------------------------- #
# Leitura do estado
# --------------------------------------------------------------------------- #

def _limites(con: sqlite3.Connection, session_id: int) -> list[tuple[int, int, int]]:
    return [
        (r["idx"], r["t_start_ms"], r["t_end_ms"])
        for r in con.execute(
            "SELECT idx, t_start_ms, t_end_ms FROM vad_segments "
            "WHERE session_id=? ORDER BY idx", (session_id,))
    ]


def _turnos(con: sqlite3.Connection, session_id: int) -> list[tuple[int, str, str]]:
    return [
        (r["idx"], r["speaker"], r["text_live"])
        for r in con.execute(
            "SELECT idx, speaker, text_live FROM session_turns "
            "WHERE session_id=? ORDER BY idx", (session_id,))
    ]


def _audio(con: sqlite3.Connection, session_id: int) -> pathlib.Path:
    r = con.execute(
        "SELECT audio_path, status FROM sessions WHERE id=?", (session_id,)).fetchone()
    if r is None:
        raise ValueError(f"sessão {session_id} não existe")
    if r["status"] == "aborted":
        # D-1: sessão abortada não é avaliada. O áudio pode até existir, mas a
        # gravação falhou em algum ponto e não se sabe o quê está faltando.
        raise ValueError(
            f"sessão {session_id} foi abortada e não pode ser avaliada "
            "(D-1: falha de gravação é falha da sessão)")
    if not r["audio_path"]:
        raise ValueError(f"sessão {session_id} não tem áudio bruto gravado")
    p = caminho_do_banco(r["audio_path"])
    if not p.exists():
        raise ValueError(f"áudio bruto não está mais em {p}")
    return p


class SessaoNaoAvaliavel(ValueError):
    """A sessão existe, tem áudio, tem turnos — e não há o que avaliar.

    Irmã do `status == 'aborted'` de `_audio` acima, e nasceu do mesmo tipo de
    estrago: uma sessão que passa por avaliar sem que nada seja medido sai do
    outro lado marcada `evaluated`, e daí em diante todo o resto do sistema a
    trata como uma sessão medida.
    """


def _exige_avaliavel(con: sqlite3.Connection, session_id: int) -> None:
    """Recusa a avaliação de uma sessão sem `vad_segments`. F6.28.

    Medido em 2026-08-13, e é o achado que a reconstrução do canal previu por
    escrito e não impediu. As sessões 16 e 17 voltaram do `live.jsonl` com 45 e
    36 turnos, **sem** `vad_segments` — eles vêm do Silero rodando ao vivo
    (D-4) e morreram com o processo. `segments.cortar()` recorta o áudio a
    partir deles, logo o corte sai vazio, logo o laço de `avaliar()` não roda
    uma vez sequer e a função chega ao fim **sem erro nenhum**:

    - `sessions` vira `evaluated`, com `evaluated_at` preenchido;
    - `gramatica.julgar()` roda logo depois, conta `error_events` desta sessão,
      acha **zero**, e fecha os blocos pendentes das anteriores como
      **`superado`**.

    Foi o que aconteceu: `konnektor` (sessão 15) e `lexikalische_luecke`
    (sessão 16) ficaram `superado` julgados pela 17, que não mediu nada. Dois
    vereditos fabricados no eixo de calibração de gramática, sem uma linha de
    log e com a suíte verde.

    É o 11º item do placar outra vez — «devolve zero linhas sem erro» —, agora
    do lado da escrita, que é o lado caro. `tests/test_parada_da_sessao.py` já
    afirmava que estas sessões não são avaliáveis; o que faltava era o programa
    **saber disso na hora**, e não só o teste.

    O caminho de volta existe e está declarado no diário do projeto: o Silero roda
    offline (`session/hesitation.py` já o faz), então regenerar os
    `vad_segments` a partir do WAV é possível e não custa cota. Não é feito
    aqui porque segmento offline não tem a procedência do que rodou ao vivo, e
    isso é decisão do Bruno.
    """
    n = con.execute("SELECT count(*) FROM vad_segments WHERE session_id=?",
                    (session_id,)).fetchone()[0]
    if n:
        return
    n_turnos = con.execute("SELECT count(*) FROM session_turns WHERE session_id=?",
                           (session_id,)).fetchone()[0]
    proc = con.execute(
        "SELECT procedencia FROM v_procedencia_dos_turnos WHERE session_id=?",
        (session_id,)).fetchone()
    de_onde = proc["procedencia"] if proc else "desconhecida"
    raise SessaoNaoAvaliavel(
        f"sessão {session_id} não tem `vad_segments`: não há o que cortar, e "
        f"avaliar assim marcaria `evaluated` uma sessão em que nada foi "
        f"medido. Ela tem {n_turnos} turno(s), de procedência {de_onde!r}.\n"
        f"Se ela foi reconstruída do canal, os segmentos morreram com o "
        f"processo (o Silero é D-4, roda AO VIVO). Regenerá-los offline a "
        f"partir do WAV é possível e não gasta cota — e muda a procedência do "
        f"que os eixos vão contar, então é decisão sua, não do programa.")


# --------------------------------------------------------------------------- #
# Idempotência por sessão
# --------------------------------------------------------------------------- #

#: Ordem de deleção respeitando as FK: quem aponta sai antes de quem é apontado.
#: `error_events` → `evaluations`; `asr_divergences` e `evaluations` →
#: `asr_transcripts`.
_DERIVADOS = ("error_events", "asr_divergences", "evaluations",
              "asr_transcripts")


def _limpar_derivados(con: sqlite3.Connection, session_id: int) -> dict[str, int]:
    """Apaga o veredito anterior da sessão. Reavaliar SUBSTITUI, nunca soma.

    Descoberto medindo, em 2026-08-05: `production.registrar` já era idempotente
    (`DELETE ... WHERE session_id`) e `asr_transcripts` também, por ter
    `ON CONFLICT(session_id, segment_idx, config_label)`. As outras quatro
    tabelas não eram, e ninguém percebia porque **nenhuma sessão tinha sido
    reavaliada ainda**. Ao reavaliar a 6, o banco passou a ter 74 `evaluations`
    para 37 segmentos, 89 divergências e 16 `error_events` — sem erro nenhum, e
    com os dois vereditos convivendo como se fossem um só.

    O efeito mais caro não era a contagem inflada, era a leitura: como
    `production._evidencias` para no primeiro trecho que encontra por lema, o
    veredito VELHO ganhava do novo. Uma correção no prompt do avaliador não
    apareceria em `production_events` nunca, e nada indicaria por quê.

    A limpeza é por `session_id`, jamais global — mesma disciplina do F1.6.
    """
    contagem: dict[str, int] = {}
    with con:
        # F5.12 — `bruno_facts.evidence_segment_id` aponta para
        # `asr_transcripts.id`, e essa FK chegou na Fase 4, três fases depois
        # desta função. Reavaliar a sessão 6 morria em `FOREIGN KEY constraint
        # failed`, alto e no meio da rodada.
        #
        # As duas saídas óbvias estão as duas erradas. Apagar `bruno_facts`
        # junto destruiria memória que o Bruno aprovou — o fato é dele, não
        # veredito do avaliador. Zerar a âncora e deixar assim tiraria do fato
        # exatamente o que a I-1 exige dele: o trecho literal de onde veio.
        #
        # A saída certa existe porque o transcript tem CHAVE NATURAL estável:
        # `UNIQUE (session_id, segment_idx, config_label)`. O id muda a cada
        # reavaliação; a chave não. Guardamos a chave, soltamos a âncora, e
        # `_religar_ancoras` a refaz depois que os transcripts novos entraram.
        con.execute(
            """UPDATE bruno_facts SET evidence_segment_id = NULL
               WHERE evidence_segment_id IN (
                   SELECT id FROM asr_transcripts WHERE session_id = ?)""",
            (session_id,))
        # F5.14 — `lt_matches` NÃO está em `_DERIVADOS`, e é decisão: ela
        # sobrevive à reavaliação porque apagá-la destruiria a única prova de
        # que a defasagem existiu (mesma decisão que a fixture do V-3 recebeu).
        # O que ela não pode é sobreviver em silêncio: `trecho` e
        # `offset_chars` foram congelados sobre um texto que esta função está
        # prestes a apagar. Medido em 2026-08-08, depois da reavaliação
        # retroativa: 39 de 82 trechos não ocorriam em transcript nenhum.
        con.execute("UPDATE lt_matches SET defasado_em=? WHERE session_id=?",
                    (now()[:10], session_id))
        for tabela in _DERIVADOS:
            cur = con.execute(f"DELETE FROM {tabela} WHERE session_id=?", (session_id,))
            contagem[tabela] = cur.rowcount
    return contagem


def _ancoras_de_fatos(
    con: sqlite3.Connection, session_id: int
) -> list[tuple[int, int, str]]:
    """`(fact_id, segment_idx, config_label)` de cada fato ancorado na sessão.

    Chamada ANTES de `_limpar_derivados`, porque depois dele o id já não
    resolve. A chave natural é o que sobrevive à troca de id.
    """
    return [(r["id"], r["segment_idx"], r["config_label"]) for r in con.execute(
        """SELECT f.id, t.segment_idx, t.config_label
             FROM bruno_facts f JOIN asr_transcripts t
               ON t.id = f.evidence_segment_id
            WHERE t.session_id = ?""", (session_id,))]


def _religar_ancoras(
    con: sqlite3.Connection, session_id: int, ancoras: list[tuple[int, int, str]]
) -> tuple[int, list[int]]:
    """Refaz a âncora pela chave natural. Devolve `(religados, orfaos)`.

    Um fato só volta a apontar para um segmento se a rodada nova produziu um
    segmento com o MESMO `segment_idx` e o MESMO `config_label`. Se a
    segmentação mudou — outro `stop_secs`, outro áudio — o segmento
    correspondente pode não existir, e aí o fato fica com âncora NULL e entra
    na lista de órfãos. **Ficar sem âncora é o resultado correto ali**: uma
    âncora chutada para o segmento mais próximo seria a I-1 dizendo que o
    trecho veio de um lugar de onde ele não veio.
    """
    religados, orfaos = 0, []
    with con:
        for fact_id, seg_idx, label in ancoras:
            novo = con.execute(
                """SELECT id FROM asr_transcripts
                    WHERE session_id = ? AND segment_idx = ? AND config_label = ?""",
                (session_id, seg_idx, label)).fetchone()
            if novo is None:
                orfaos.append(fact_id)
                continue
            con.execute("UPDATE bruno_facts SET evidence_segment_id = ? WHERE id = ?",
                        (novo["id"], fact_id))
            religados += 1
    return religados, orfaos


# --------------------------------------------------------------------------- #
# Dry-run
# --------------------------------------------------------------------------- #

def orcar(con: sqlite3.Connection, session_id: int, settings: Settings,
          *, tmp: pathlib.Path) -> Orcamento:
    """Conta chamadas **antes** de gastar. Corta o áudio; não chama API."""
    # A mesma recusa do `avaliar()`, e aqui é ainda mais importante: sem ela o
    # orçamento sai `0 chamadas` — um número que parece barato e é, na verdade,
    # a ausência de qualquer medição. É esse zero que a GUI punha dentro do
    # botão.
    _exige_avaliavel(con, session_id)
    corte = cortar(_audio(con, session_id), _limites(con, session_id), tmp)
    pares = recasts.montar_pares(_turnos(con, session_id))
    n_lotes = -(-len(pares) // 12) if pares else 0
    return Orcamento(
        n_segmentos=len(corte.segmentos),
        n_descartados=len(corte.descartados),
        audio_s=corte.audio_ms / 1000,
        fala_s=sum(s.duracao_ms for s in corte.segmentos) / 1000,
        # 1 por segmento (transcreve E julga no mesmo turno) + os lotes de recast.
        chamadas_gemini=len(corte.segmentos) + n_lotes,
        chamadas_groq=len(corte.segmentos),
        n_pares_recast=len(pares),
    )


# --------------------------------------------------------------------------- #
# Execução
# --------------------------------------------------------------------------- #

def avaliar(
    con: sqlite3.Connection,
    session_id: int,
    settings: Settings,
    *,
    tmp: pathlib.Path,
    com_recast: bool = True,
) -> Resultado:
    """Roda o F1.5 inteiro sobre uma sessão. Gasta cota.

    A memória NÃO roda aqui desde 2026-10-16: ela é resumida no fim da
    própria sessão (`memory/resumo.py`), sem depender desta avaliação.
    """
    # ANTES de tudo: antes das chaves, antes do corte e — o que importa —
    # antes de `_limpar_derivados`. Uma sessão que não pode ser medida não pode
    # nem perder o que já tem por tentar.
    _exige_avaliavel(con, session_id)

    gemini_key = _chave(settings.gemini_api_key, "GEMINI_API_KEY")
    groq_key = _chave(settings.groq_api_key, "GROQ_API_KEY")
    models = _modelos(settings)

    corte: Corte = cortar(_audio(con, session_id), _limites(con, session_id), tmp)

    # Reavaliar a MESMA sessão substitui o veredito anterior; não soma a ele.
    ancoras = _ancoras_de_fatos(con, session_id)     # F5.12: antes da limpeza
    _limpar_derivados(con, session_id)

    res = Resultado(
        session_id=session_id, n_segmentos=len(corte.segmentos),
        n_transcripts=0, n_divergencias=0, n_erros=0, n_erros_suprimidos=0,
        n_sem_ancora=0, n_invalidos=0, chamadas_gemini=0, chamadas_groq=0,
        usou_fallback_c3=False,
    )

    for seg in corte.segmentos:
        # --- engine 1: Groq C2, com fallback de DISPONIBILIDADE -------------
        try:
            t_groq = engines.groq_c2(seg.path, groq_key,
                                     model=settings.groq_stt_model)
            res.chamadas_groq += 1
        except engines.EngineIndisponivel:
            t_groq = engines.faster_whisper_c3(seg.path)
            res.usou_fallback_c3 = True

        # --- engine 2 + avaliador: uma chamada só (I-1) ---------------------
        j = judge.julgar(seg.path, gemini_key, models=models, alvos=[])
        res.chamadas_gemini += 1

        id_groq = _grava_transcript(
            con, session_id, seg, t_groq,
            limiar_logprob=settings.evaluator.asr_avg_logprob_min)
        # C-14: marcada, não apagada. A linha está no banco; o que ela perde é
        # o direito de servir de segunda escuta para `engines_agree`.
        c2_desqualificada = (
            t_groq.avg_logprob is not None
            and t_groq.avg_logprob < settings.evaluator.asr_avg_logprob_min)
        if id_groq:
            res.n_transcripts += 1

        if not j.valid or j.veredito is None:
            _grava_avaliacao(con, session_id, j, transcript_id=None)
            res.n_invalidos += 1
            continue

        t_gem = engines.Transcricao(
            engine="gemini", config_label="C4", model=j.model,
            text=j.veredito.transcript_verbatim, raw=None,
            is_fallback=j.model != models[0],
        )
        id_gem = _grava_transcript(con, session_id, seg, t_gem)
        if id_gem:
            res.n_transcripts += 1

        eval_id = _grava_avaliacao(con, session_id, j, transcript_id=id_gem)

        # --- I-3: divergência preservada -----------------------------------
        if id_groq and id_gem:
            for d in comparar(t_groq.text, t_gem.text):
                with con:
                    con.execute(
                        """INSERT INTO asr_divergences
                           (session_id, segment_idx, transcript_a_id,
                            transcript_b_id, span_a, span_b, token_index,
                            offset_s, kind, created_at)
                           VALUES (?,?,?,?,?,?,?,NULL,?,?)""",
                        (session_id, seg.idx, id_groq, id_gem, d.span_a,
                         d.span_b, d.token_index, d.kind, now()),
                    )
                res.n_divergencias += 1

        # --- I-2: morfologia só passa com concordância ----------------------
        for erro in j.veredito.errors:
            # A âncora vem ANTES da concordância: um trecho que não existe no
            # próprio verbatim que o modelo acabou de emitir não é evidência de
            # nada, e não há o que comparar entre engines.
            if not ancorado(t_gem.text, erro.evidence_de):
                res.n_sem_ancora += 1
                continue
            # A concordância é sobre o SEGMENTO, não sobre o trecho: I-2
            # pergunta se a segunda engine estava ouvindo, e quem diz o que foi
            # dito é o verbatim (I-1). Ver F2.11 e o comentário do limiar.
            if not id_groq:
                acordo, base = False, "sem_segunda_engine"
            elif c2_desqualificada:
                # Sem promoção: uma escuta desqualificada deixa UMA escuta, não
                # duas, e promover morfologia com uma escuta é o que I-2 proíbe.
                # O que muda é só o motivo ficar gravado (F2.7.c).
                acordo, base = False, "c2_desqualificada"
            else:
                acordo = concordam(
                    t_groq.text, t_gem.text,
                    limiar=settings.evaluator.agreement_min_ratio)
                base = "acordo" if acordo else "discordancia"
            e_morfologia = erro.category in MORFOLOGIA
            tier = "alta" if (acordo or not e_morfologia) else "baixa"
            # `corrected_to_user` é 0 sempre nesta fase: nada do batch é dito ao
            # Bruno ainda. Quando for, I-2 já está no CHECK do banco.
            if e_morfologia and not acordo:
                res.n_erros_suprimidos += 1
            with con:
                con.execute(
                    """INSERT INTO error_events
                       (session_id, evaluation_id, category, evidence_de,
                        correction_de, severity, confidence, confidence_tier,
                        engines_agree, corrected_to_user, created_at,
                        agreement_basis)
                       VALUES (?,?,?,?,?,?,?,?,?,0,?,?)""",
                    (session_id, eval_id, erro.category, erro.evidence_de,
                     erro.correction_de, erro.severity, erro.confidence,
                     tier, 1 if acordo else 0, now(), base),
                )
            res.n_erros += 1

    # --- métricas de recast, aproximadas e rotuladas ------------------------
    destino = settings.sessions_dir / f"{session_id:05d}"
    if com_recast:
        pares = recasts.montar_pares(_turnos(con, session_id))
        res.recast = recasts.detectar(pares, gemini_key, models=models)
        res.chamadas_gemini += res.recast.chamadas
        erros_do_batch = [
            (r["category"], r["evidence_de"])
            for r in con.execute(
                "SELECT category, evidence_de FROM error_events WHERE session_id=?",
                (session_id,))
        ]
        recasts.escrever_relatorio(
            destino / "recasts.md",
            recasts.precisao_recall(res.recast.detectados, erros_do_batch),
            res.recast,
        )
        # Fase 7, bloco 4. Até aqui o resultado só existia em memória e no
        # `.md` — `recasts.py` nunca escreveu tabela nenhuma desde a Fase 4.
        recasts.salvar(con, session_id, res.recast)

    res.live_vs_c2 = comparar_live_vs_c2(con, session_id)
    _escrever_live_vs_c2(destino / "live_vs_c2.md", res.live_vs_c2)

    # --- F2.0.c: as duas métricas de fluência que saem do TEXTO -------------
    # Depende do verbatim das avaliações desta sessão, então roda depois do
    # laço. Preenche `self_correction_count` e `filler_ratio`, que o F1.4 deixa
    # NULL de propósito por não serem deriváveis do VAD.
    res.fluencia_texto = text_fluency.atualizar(con, session_id)

    # --- F5.3: o lote pós-sessão que NÃO gasta API -------------------------
    # Fronteira de bloco, autoavaliação e tarefas emitidas. Roda aqui para que
    # o caminho normal continue sendo um comando só, e existe separado
    # (`tutor session pos`) para que as sessões antigas possam ser
    # reprocessadas sem gastar cota nenhuma.
    from tutor.session import pos as pos_sessao
    res.pos = pos_sessao.rodar(con, session_id)

    # F5.12 — os transcripts novos já existem; agora a âncora pode voltar.
    res.fatos_religados, res.fatos_sem_ancora = _religar_ancoras(
        con, session_id, ancoras)

    # F6.1 — a ancoragem em pal/s é DERIVADA do transcript, e por isso é refeita
    # aqui e não por lembrança de quem roda um script. Sobreviver defasada é o
    # modo de falha do `lt_matches` (F5.14), e este é o lugar em que ele não se
    # repete. Não filtra nada: só diz em que áudio cada linha se apoia.
    from tutor.evaluator import ancoragem
    res.ancoragem = ancoragem.recalcular(con, session_id)

    with con:
        con.execute(
            "UPDATE sessions SET evaluated_at=?, status='evaluated' WHERE id=?",
            (now(), session_id),
        )

    # --- F5.29: o veredito de gramática, e ele estava DESLIGADO -------------
    #
    # `gramatica.julgar()` fecha os blocos pendentes de sessões anteriores
    # contando `error_events` desta. Ela foi entregue na Fase 4 com teste verde
    # e **zero chamadores**, e a varredura de fios soltos não a via: `julgar` é
    # homônima de `judge.julgar()`, que é chamada aqui mesmo na linha 361, e o
    # casamento era por nome. Oitavo fio solto, e o mais caro até agora — o
    # veredito é a razão de a sessão 11 existir, e depois dela os três blocos
    # continuavam `pendente` com o eixo de calibração em 0/0.
    #
    # DEPOIS do UPDATE de propósito, e não é ordem estética: o gatilho
    # `trg_veredito_exige_sessao_avaliada` aborta se a sessão julgadora não
    # estiver `evaluated`. Chamar antes derrubaria a avaliação inteira no fim.
    from tutor.planner import gramatica
    res.vereditos = gramatica.julgar(con, session_id, now())

    # --- Fase 7, bloco 2.1: hesitação intra-turno, que só rodava por comando
    #
    # `hesitation.medir()` já existia (F3.5), com teste, e um chamador só:
    # `tutor session hesitation <id>`, um comando manual que ninguém digitava.
    # É o mesmo defeito do F5.29 (`gramatica.julgar`) e do bloco 25
    # (`extract.extrair_da_sessao`) — a varredura de fios soltos NÃO acusa,
    # porque a função TEM chamador, só que nenhum caminho automático passa
    # por ele. Zero custo (Silero local, já rodou ao vivo para os
    # `vad_segments`); por isso não há flag `--sem-hesitacao` nem entrada em
    # `Orcamento` — a diferença para a memória é exatamente essa.
    try:
        from pipecat.audio.vad.silero import SileroVADAnalyzer

        from tutor.session import hesitation as hesitacao_mod

        analyzer = SileroVADAnalyzer(sample_rate=settings.vad.sample_rate)
        analyzer.set_sample_rate(settings.vad.sample_rate)
        # `medir_por_blocos`: UMA passada do Silero, uma linha `kind='sessao'`
        # (compatibilidade com quem já lê `hesitation_metrics`) + uma linha
        # por `session_blocks` existente (bloco 2.3) — sessão de formato
        # `livre`, sem blocos, sai só com a linha `sessao`.
        hs = hesitacao_mod.medir_por_blocos(
            con, _audio(con, session_id), analyzer, session_id=session_id,
            confidence=settings.vad.confidence,
            start_secs=settings.vad.start_secs,
            stop_secs=settings.vad.stop_secs,
        )
        hesitacao_mod.salvar_todos(con, hs)
        res.com_hesitacao = True
    except BaseException as exc:                           # noqa: BLE001
        res.hesitacao_erro = f"{type(exc).__name__}: {exc}"
        logger.error(
            "A MEDIÇÃO DE HESITAÇÃO FALHOU e a avaliação seguiu: {}. Rode "
            "`tutor session hesitation {}` quando quiser.",
            res.hesitacao_erro, session_id)
    return res


# --------------------------------------------------------------------------- #
# Live × Groq C2
# --------------------------------------------------------------------------- #

def comparar_live_vs_c2(con: sqlite3.Connection, session_id: int) -> dict[str, object]:
    """Mede quanto o ASR do Google normaliza — NÃO mede o tutor.

    Precisa estar escrito em cima da tabela, sempre: o transcript da Live **não
    está no caminho de percepção do modelo**. `send_realtime_input(audio=...)`
    manda o áudio (`llm.py:1445-1472`) e `_handle_user_transcription` é `pass`
    (`llm.py:1886-1890`) — o transcript sai UPSTREAM e nunca volta ao contexto.
    O modelo ouve; o transcript é subproduto.

    O que esta comparação mede, então, é outra coisa e é útil: quanto o ASR do
    Google conserta o erro em silêncio. E mata sem gravar fixture nova o
    resíduo "fala espontânea nunca foi gravada" do §10 — agora foi.
    """
    live = " ".join(
        r["text_live"] for r in con.execute(
            "SELECT text_live FROM session_turns "
            "WHERE session_id=? AND speaker='user' ORDER BY idx", (session_id,))
    )
    c2 = " ".join(
        r["text"] for r in con.execute(
            "SELECT text FROM asr_transcripts "
            "WHERE session_id=? AND config_label='C2' ORDER BY segment_idx",
            (session_id,))
    )
    if not live.strip() or not c2.strip():
        return {"comparavel": False, "motivo": "falta um dos dois lados"}

    divs = comparar(live, c2)
    return {
        "comparavel": True,
        "palavras_live": len(live.split()),
        "palavras_c2": len(c2.split()),
        "n_divergencias": len(divs),
        "divergencias": [
            {"live": d.span_a, "c2": d.span_b, "kind": d.kind} for d in divs
        ],
    }


def _escrever_live_vs_c2(caminho: pathlib.Path, dados: dict[str, object]) -> None:
    """O que a tabela mede vai ESCRITO EM CIMA dela, não no rodapé.

    Ela é fácil de ler errado: parece medir o tutor e não mede. O que mede está
    no cabeçalho, antes de qualquer número.
    """
    linhas = [
        "# Transcript da Live × Groq C2",
        "",
        "> **O que esta tabela mede:** quanto o ASR do Google **normaliza** o erro",
        "> em silêncio — e, de quebra, mata o resíduo \"fala espontânea nunca foi",
        "> gravada\" do §10 sem precisar de fixture nova.",
        ">",
        "> **O que ela NÃO mede: o tutor.** O transcript da Live não está no",
        "> caminho de percepção do modelo. `send_realtime_input(audio=...)` manda o",
        "> áudio (`llm.py:1445-1472`) e `_handle_user_transcription` é `pass`",
        "> (`llm.py:1886-1890`): o transcript sai UPSTREAM e nunca volta ao",
        "> contexto. O modelo **ouve**; o transcript é subproduto.",
        "",
    ]
    if not dados.get("comparavel"):
        linhas.append(f"_Não comparável: {dados.get('motivo', 'sem dado')}._")
    else:
        linhas += [
            f"Palavras — Live: **{dados['palavras_live']}** · "
            f"Groq C2: **{dados['palavras_c2']}** · "
            f"divergências: **{dados['n_divergencias']}**",
            "",
            "| tipo | Live (Google) | Groq C2 |",
            "|---|---|---|",
        ]
        for d in dados.get("divergencias", []):  # type: ignore[union-attr]
            linhas.append(
                f"| {d['kind']} | {d['live'] or '_(nada)_'} | {d['c2'] or '_(nada)_'} |")

    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- #
# Persistência
# --------------------------------------------------------------------------- #

def _grava_transcript(con, session_id, seg, t: engines.Transcricao,
                      *, limiar_logprob: float | None = None) -> int | None:
    """Transcrição vazia não é gravada: a `CHECK` recusaria, e com razão.

    Segmento onde nenhuma engine ouviu nada é informação, mas não é transcript.

    **A linha é MARCADA, nunca apagada** (C-14, I-3): `excluded_reason` diz por
    que ela não conta como segunda escuta, e a linha continua inteira e legível.
    """
    if not t.text.strip():
        return None
    motivo = None
    if (limiar_logprob is not None and t.avg_logprob is not None
            and t.avg_logprob < limiar_logprob):
        motivo = "avg_logprob"
    with con:
        return con.execute(
            """INSERT INTO asr_transcripts
               (session_id, segment_idx, engine, config_label, model, text,
                audio_path, raw, is_fallback, created_at,
                avg_logprob, no_speech_prob, compression_ratio, excluded_reason)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(session_id, segment_idx, config_label) DO UPDATE SET
                 text=excluded.text, model=excluded.model,
                 raw=excluded.raw, is_fallback=excluded.is_fallback,
                 created_at=excluded.created_at,
                 avg_logprob=excluded.avg_logprob,
                 no_speech_prob=excluded.no_speech_prob,
                 compression_ratio=excluded.compression_ratio,
                 excluded_reason=excluded.excluded_reason
               RETURNING id""",
            (session_id, seg.idx, t.engine, t.config_label, t.model, t.text,
             caminho_para_banco(seg.path), t.raw, 1 if t.is_fallback else 0, now(),
             t.avg_logprob, t.no_speech_prob, t.compression_ratio, motivo),
        ).fetchone()[0]


def _grava_avaliacao(con, session_id, j: judge.Julgamento,
                     *, transcript_id: int | None) -> int:
    """Grava inclusive a tentativa inválida. Falha de contrato é dado."""
    with con:
        return con.execute(
            """INSERT INTO evaluations
               (session_id, model, raw_json, valid, retries, validation_error,
                transcript_id, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (session_id, j.model, j.raw_json, 1 if j.valid else 0, j.retries,
             j.validation_error, transcript_id, now()),
        ).lastrowid


def _chave(secret, nome: str) -> str:
    """Devolve a chave como `str`. Nunca a imprime, loga ou põe em erro."""
    if secret is None:
        raise ValueError(f"{nome} ausente no .env")
    return secret.get_secret_value()


def _modelos(settings: Settings) -> list[str]:
    """[primário, fallback], sem alias. Ver diário do projeto e o §10."""
    ms = [settings.gemini_model_primary]
    if settings.gemini_model_fallback:
        ms.append(settings.gemini_model_fallback)
    for m in ms:
        if m.endswith("-latest"):
            raise ValueError(
                f"modelo {m!r} é alias móvel. O 75% em morfologia do C4 antigo "
                "veio de um alias e é irreprodutível: use o id exato no .env."
            )
    return ms


def dump_json(res: Resultado) -> str:
    return json.dumps({
        "session_id": res.session_id,
        "segmentos": res.n_segmentos,
        "transcripts": res.n_transcripts,
        "divergencias": res.n_divergencias,
        "erros": res.n_erros,
        "erros_morfologia_suprimidos": res.n_erros_suprimidos,
        "alegacoes_sem_ancora": res.n_sem_ancora,
        "avaliacoes_invalidas": res.n_invalidos,
        "chamadas": {"gemini": res.chamadas_gemini, "groq": res.chamadas_groq},
        "usou_fallback_c3": res.usou_fallback_c3,
        "recast_aproximada": bool(res.recast and res.recast.aproximada),
    }, ensure_ascii=False, indent=2)
