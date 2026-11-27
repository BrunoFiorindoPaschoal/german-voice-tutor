"""O runner do F1.5, sem gastar cota.

As chamadas de API são substituídas; tudo o mais é o código de produção, contra
um banco de verdade com as migrations de verdade — é lá que moram as `CHECK` do
I-2, e testá-las contra um schema de mentira não provaria nada.
"""

from __future__ import annotations

import inspect
import json
import pathlib
import sqlite3
import tempfile
import wave

import pytest

from tutor.evaluator import engines, judge, recasts, runner
from tutor.evaluator.contract import parse
from tutor.state.db import connect, migrate, now

MIGRATIONS = pathlib.Path(__file__).resolve().parent.parent / "migrations"


# --------------------------------------------------------------------------- #
# Cenário
# --------------------------------------------------------------------------- #

def _settings(destino: pathlib.Path):
    """`Settings` com `sessions_dir` no tmp DO TESTE, nunca o real.

    F6.24, e a segunda vez que o projeto paga por isto. `runner.avaliar` deriva
    `destino = settings.sessions_dir / f"{session_id:05d}"` (runner.py:598) e
    escreve `recasts.md` e `live_vs_c2.md` la dentro. Passar `get_settings()`
    aqui faz a suite escrever dentro de `data/sessions/00001` — a sessao 1 do
    Bruno, de verdade — porque o `session_id` destes testes e 1.

    A primeira vez foram tres testes da Fase 1 e o estrago foram 72 linhas de
    `live.jsonl` de um acidente que nunca aconteceu. Desta vez foram os dois
    `.md` da sessao 1, com numeros de recast que ninguem mediu.
    """
    from tutor.config import get_settings
    destino.mkdir(parents=True, exist_ok=True)
    return get_settings().model_copy(update={"sessions_dir": destino})


def _wav(path: pathlib.Path, ms: int, rate: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(b"\x01\x00" * int(rate * ms / 1000))


@pytest.fixture
def cenario():
    d = pathlib.Path(tempfile.mkdtemp())
    audio = d / "user_raw.wav"
    _wav(audio, 20000)

    con = connect(d / "t.db")
    migrate(con, MIGRATIONS)

    sid = con.execute(
        "INSERT INTO sessions (started_at, agenda, status, audio_path, duration_s)"
        " VALUES (?,'{}','completed',?,20)", (now(), str(audio))).lastrowid
    con.executemany(
        "INSERT INTO vad_segments (session_id, idx, t_start_ms, t_end_ms)"
        " VALUES (?,?,?,?)",
        [(sid, 0, 2000, 6000), (sid, 1, 12000, 16000)])
    con.executemany(
        "INSERT INTO session_targets (session_id, note_id, position, source_list,"
        " lemma_at_plan, elicitable, created_at) VALUES (?,?,?,'cohort',?,?,?)",
        [(sid, 1, 0, "bohren", 1, now()),
         (sid, 2, 1, "Geschirr", 1, now()),
         (sid, 3, 2, "beirren", 0, now())])   # quarentena de lema
    con.executemany(
        "INSERT INTO session_turns (session_id, idx, speaker, text_live, created_at)"
        " VALUES (?,?,?,?,?)",
        [(sid, 0, "tutor", "Hast du gebohrt?", now()),
         (sid, 1, "user", "Ich habe die Geschirr gespült", now()),
         (sid, 2, "tutor", "Ach, DAS Geschirr hast du gespült!", now())])
    con.commit()
    return con, sid, d


# --------------------------------------------------------------------------- #
# Orçamento
# --------------------------------------------------------------------------- #

def test_dry_run_conta_antes_de_gastar(cenario):
    con, sid, d = cenario
    from tutor.config import get_settings

    o = runner.orcar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")

    assert o.n_segmentos == 2
    # 1 chamada por segmento (transcreve E julga no mesmo turno) + 1 lote de
    # recast + a memória, que numa sessão nunca avaliada conta pelo TETO: o
    # gate só tem o que ler depois da avaliação (a sessão 24 anunciou 0).
    # Desde 2026-10-16 a memória é resumida no fim da sessão, não aqui.
    assert o.chamadas_gemini == 3
    assert o.chamadas_groq == 2
    assert o.n_pares_recast == 1


def test_sessao_abortada_nao_e_avaliada(cenario):
    """D-1: falha de gravação é falha da sessão."""
    con, sid, d = cenario
    con.execute("UPDATE sessions SET status='aborted' WHERE id=?", (sid,))
    con.commit()
    from tutor.config import get_settings

    with pytest.raises(ValueError, match="abortada"):
        runner.orcar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")


def test_alias_latest_e_recusado():
    """O 75% em morfologia do C4 antigo veio de um alias e é irreprodutível."""
    from tutor.config import Settings

    s = Settings(gemini_model_primary="gemini-flash-latest")
    with pytest.raises(ValueError, match="alias"):
        runner._modelos(s)


# --------------------------------------------------------------------------- #
# I-2 e I-3 de ponta a ponta, com as engines trocadas
# --------------------------------------------------------------------------- #

def _falsas_engines(monkeypatch, *, groq_text, gemini_veredito,
                    groq_logprob=-0.3):
    """`runner.engines is engines`, então um patch por função basta.

    `groq_logprob` default acima do limiar: quem não fala de confiança está
    testando outra coisa e não deve tropeçar no filtro do F2.7.
    """
    monkeypatch.setattr(engines, "groq_c2", lambda *a, **k: engines.Transcricao(
        engine="groq", config_label="C2", model="whisper-large-v3-turbo",
        text=groq_text, raw=None, is_fallback=False,
        avg_logprob=groq_logprob, no_speech_prob=0.0, compression_ratio=0.8))
    # `raw_json` é o JSON do veredito, como o `judge` real o grava: é de lá que
    # o F1.6 relê as evidências. Um mock com "{}" esconderia essa dependência.
    monkeypatch.setattr(judge, "julgar", lambda *a, **k: judge.Julgamento(
        veredito=parse(gemini_veredito), model="gemini-3.5-flash-lite",
        raw_json=json.dumps(gemini_veredito, ensure_ascii=False),
        valid=True, retries=0, validation_error=None))
    monkeypatch.setattr(recasts, "detectar", lambda *a, **k: recasts.ResultadoRecast(
        n_pares=1, n_ambiguos=0, chamadas=1))


def test_morfologia_sem_concordancia_nao_vira_correcao(cenario, monkeypatch):
    """I-2. A segunda engine NÃO ESTAVA OUVINDO — não há com o que confirmar.

    A pergunta mudou no F2.11 (2026-08-05): antes era "as duas escreveram este
    trecho igual?", agora é "a segunda engine ouviu o mesmo áudio?". Por isso o
    cenário aqui é alucinação de silêncio da C2, literal da sessão 6 (seg12), e
    não mais uma diferença de uma palavra.

    O que a troca custa está no teste seguinte, e é deliberado.
    """
    con, sid, d = cenario
    from tutor.config import get_settings

    _falsas_engines(
        monkeypatch,
        groq_text="Vielen Dank.",                            # não estava ouvindo
        gemini_veredito={
            "transcript_verbatim": "Ich habe die Geschirr gespült",
            "errors": [{"category": "genus", "evidence_de": "die Geschirr",
                        "correction_de": "das Geschirr"}],
        },
    )
    runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")

    linhas = list(con.execute(
        "SELECT category, engines_agree, confidence_tier, corrected_to_user "
        "FROM error_events WHERE session_id=?", (sid,)))
    assert linhas, "o erro deve ser GRAVADO como sinal, não descartado"
    for r in linhas:
        assert r["engines_agree"] == 0
        assert r["confidence_tier"] == "baixa"
        assert r["corrected_to_user"] == 0


def test_o_que_a_definicao_nova_de_acordo_CUSTA(cenario, monkeypatch):
    """Registro explícito do trade-off do F2.11, para não virar surpresa.

    Sob a definição antiga, uma engine ouvindo `das Geschirr` e a outra `die
    Geschirr` era DISCORDÂNCIA, e o genus caía para `baixa`. Sob a nova, as
    duas frases têm similaridade 0,8 — ouviram o mesmo áudio — e o erro sobe a
    `alta` com uma única engine tendo grafado `die`.

    Trocamos proteção contra confusão morfológica por proteção contra artefato
    do critério (6 dos 13 erros da sessão 6 eram artefato). Foi escolha do
    Bruno em 2026-08-05, com os 13 na mesa. Este teste existe para que a perda
    esteja escrita, não para defendê-la: se ele começar a incomodar, é sinal de
    que o terceiro `tier` da Fase 3 virou necessário.
    """
    con, sid, d = cenario
    from tutor.config import get_settings

    _falsas_engines(
        monkeypatch,
        groq_text="Ich habe das Geschirr gespült",           # ouviu certo
        gemini_veredito={
            "transcript_verbatim": "Ich habe die Geschirr gespült",
            "errors": [{"category": "genus", "evidence_de": "die Geschirr",
                        "correction_de": "das Geschirr"}],
        },
    )
    runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")

    r = con.execute(
        "SELECT engines_agree, confidence_tier FROM error_events "
        "WHERE session_id=? LIMIT 1", (sid,)).fetchone()
    assert (r["engines_agree"], r["confidence_tier"]) == (1, "alta")


def test_morfologia_com_concordancia_pode_ter_confianca_alta(cenario, monkeypatch):
    con, sid, d = cenario
    from tutor.config import get_settings

    _falsas_engines(
        monkeypatch,
        groq_text="Ich habe die Geschirr gespült",           # as duas ouviram igual
        gemini_veredito={
            "transcript_verbatim": "Ich habe die Geschirr gespült",
            "errors": [{"category": "genus", "evidence_de": "die Geschirr"}],
        },
    )
    runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")

    r = con.execute(
        "SELECT engines_agree, confidence_tier FROM error_events "
        "WHERE session_id=? LIMIT 1", (sid,)).fetchone()
    assert (r["engines_agree"], r["confidence_tier"]) == (1, "alta")


# --------------------------------------------------------------------------- #
# F2.7 — confiança do ASR: MARCA, não apaga (C-14, I-3)
# --------------------------------------------------------------------------- #

def _com_c2_desqualificada(monkeypatch):
    _falsas_engines(
        monkeypatch,
        groq_text="Körgiere Häsitationen.",     # eco do `initial_prompt`
        groq_logprob=-1.31,                     # abaixo de -1,21 (seg5, sessão 6)
        gemini_veredito={
            "transcript_verbatim": "Ich habe die Geschirr gespült",
            "errors": [{"category": "genus", "evidence_de": "die Geschirr",
                        "correction_de": "das Geschirr"}],
        },
    )


def test_filtro_de_confianca_MARCA_e_NAO_apaga(cenario, monkeypatch):
    """C-14 e I-3. A linha fica no banco, inteira e legível.

    Suprimir a linha seria apagar o único sinal gratuito de pronúncia que
    existe. O que ela perde é o direito de servir de segunda escuta.
    """
    con, sid, d = cenario
    from tutor.config import get_settings
    _com_c2_desqualificada(monkeypatch)

    runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")

    r = con.execute(
        "SELECT text, avg_logprob, no_speech_prob, compression_ratio,"
        " excluded_reason FROM asr_transcripts"
        " WHERE session_id=? AND engine='groq' LIMIT 1", (sid,)).fetchone()
    assert r is not None, "a linha NÃO pode sumir"
    assert r["text"] == "Körgiere Häsitationen."
    assert r["excluded_reason"] == "avg_logprob"
    # Os TRÊS campos gravados, inclusive o inútil de hoje (F2.7.b).
    assert (r["avg_logprob"], r["no_speech_prob"], r["compression_ratio"]) == (
        -1.31, 0.0, 0.8)
    assert con.execute(
        "SELECT count(*) FROM asr_divergences WHERE session_id=?",
        (sid,)).fetchone()[0] > 0, "divergência preservada mesmo desqualificada"


def test_c2_desqualificada_grava_o_motivo_sem_mexer_no_tier(cenario, monkeypatch):
    """Decisão do Bruno em 2026-08-05: motivo na linha, sem terceiro `tier`.

    Desqualificar uma engine deixa UMA escuta, não duas. Promover morfologia
    com uma escuta só é o que I-2 proíbe — daí `tier` seguir `baixa`.
    """
    con, sid, d = cenario
    from tutor.config import get_settings
    _com_c2_desqualificada(monkeypatch)

    runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")

    r = con.execute(
        "SELECT engines_agree, confidence_tier, agreement_basis, corrected_to_user"
        " FROM error_events WHERE session_id=? LIMIT 1", (sid,)).fetchone()
    assert r["agreement_basis"] == "c2_desqualificada"
    assert (r["engines_agree"], r["confidence_tier"]) == (0, "baixa")
    assert r["corrected_to_user"] == 0


def test_motivo_distingue_desqualificada_de_discordancia(cenario, monkeypatch):
    """O ponto do bloco: "não estava ouvindo" ≠ "ouviu e discordou"."""
    con, sid, d = cenario
    from tutor.config import get_settings

    _falsas_engines(
        monkeypatch,
        groq_text="völlig etwas anderes wurde hier gesagt ja",
        groq_logprob=-0.30,                     # ACIMA do limiar: estava ouvindo
        gemini_veredito={
            "transcript_verbatim": "Ich habe die Geschirr gespült",
            "errors": [{"category": "genus", "evidence_de": "die Geschirr"}],
        },
    )
    runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")

    r = con.execute(
        "SELECT agreement_basis, confidence_tier FROM error_events"
        " WHERE session_id=? LIMIT 1", (sid,)).fetchone()
    assert r["agreement_basis"] == "discordancia"
    assert r["confidence_tier"] == "baixa"


def test_idempotencia_reavaliar_nao_acumula_nas_seis_tabelas(cenario, monkeypatch):
    """F2.12.a — o critério de saída, provado sem gastar cota.

    Com engines FALSAS a saída é determinística, então "as contagens não se
    movem" é uma afirmação testável. Com as engines reais não seria: quatro das
    seis tabelas derivam de texto livre do modelo, e `temperature=0` não é
    garantia de determinismo numa API hospedada.

    O que o `_limpar_derivados` de fato garante é NÃO-ACUMULAÇÃO, e é isso que
    este teste prova. A variância do modelo é outra medição (F2.12.b).
    """
    con, sid, d = cenario
    from tutor.config import get_settings
    _com_c2_desqualificada(monkeypatch)

    TABELAS = ("asr_transcripts", "asr_divergences", "evaluations",
               "error_events", "lexical_gaps", "production_events")

    def contar():
        return {t: con.execute(
            f"SELECT count(*) FROM {t} WHERE session_id=?", (sid,)).fetchone()[0]
            for t in TABELAS}

    runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")
    antes = contar()
    linhas_antes = list(con.execute(
        "SELECT excluded_reason, avg_logprob FROM asr_transcripts"
        " WHERE session_id=? ORDER BY id", (sid,)))

    runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")

    assert contar() == antes, "reavaliar acumulou — foi o bug mais caro da rodada 1"
    depois = list(con.execute(
        "SELECT excluded_reason, avg_logprob FROM asr_transcripts"
        " WHERE session_id=? ORDER BY id", (sid,)))
    assert [tuple(r) for r in depois] == [tuple(r) for r in linhas_antes]


def test_divergencia_entre_engines_vira_linha(cenario, monkeypatch):
    """I-3: o único sinal gratuito de pronúncia que existe."""
    con, sid, d = cenario
    from tutor.config import get_settings

    _falsas_engines(
        monkeypatch,
        groq_text="wir haben den Regelkreis entworfen",
        gemini_veredito={
            "transcript_verbatim": "wir haben den Hägelkreis entworfen"},
    )
    runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")

    r = con.execute(
        "SELECT span_a, span_b, kind, segment_idx FROM asr_divergences "
        "WHERE session_id=? LIMIT 1", (sid,)).fetchone()
    assert (r["span_a"], r["span_b"]) == ("Regelkreis", "Hägelkreis")
    assert r["kind"] == "substitution"


def test_avaliacao_invalida_e_gravada_e_nao_gera_erro(cenario, monkeypatch):
    """Falha de contrato é dado. E um JSON sem transcrição não vira veredito."""
    con, sid, d = cenario
    from tutor.config import get_settings

    monkeypatch.setattr(runner.engines, "groq_c2", lambda *a, **k: engines.Transcricao(
        engine="groq", config_label="C2", model="m", text="qualquer coisa",
        raw=None, is_fallback=False))
    monkeypatch.setattr(runner.judge, "julgar", lambda *a, **k: judge.Julgamento(
        veredito=None, model="gemini-3.5-flash-lite", raw_json="{}",
        valid=False, retries=1, validation_error="transcript_verbatim vazio"))
    monkeypatch.setattr(runner.recasts, "detectar",
                        lambda *a, **k: recasts.ResultadoRecast())

    res = runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")

    assert res.n_invalidos == 2
    assert con.execute("SELECT count(*) FROM error_events").fetchone()[0] == 0
    r = con.execute("SELECT valid, transcript_id, validation_error "
                    "FROM evaluations LIMIT 1").fetchone()
    assert r["valid"] == 0 and r["transcript_id"] is None
    assert "transcript_verbatim" in r["validation_error"]


def test_alegacao_sem_ancora_no_verbatim_nao_vira_linha(cenario, monkeypatch):
    """Um trecho que não existe no verbatim que o modelo acabou de emitir.

    Passa pela `CHECK` (que só exige não-vazio) e ainda assim é afirmação sem
    prova — I-1. Não vira `error_events` nem `production_events`.
    """
    con, sid, d = cenario
    from tutor.config import get_settings

    _falsas_engines(
        monkeypatch, groq_text="ich habe nichts gemacht",
        gemini_veredito={
            "transcript_verbatim": "ich habe nichts gemacht",
            "errors": [{"category": "genus", "evidence_de": "die Geschirr"}],
            "produced_targets": [{"lemma": "bohren", "evidence_de": "gebohrt"}],
        },
    )
    res = runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")

    assert res.n_sem_ancora == 2        # 1 erro sem âncora × 2 segmentos (alvo saiu)
    assert res.n_erros == 0
    assert con.execute(
        "SELECT count(*) FROM production_events WHERE event_type='produced'"
    ).fetchone()[0] == 0


# --------------------------------------------------------------------------- #
# Reavaliar substitui o veredito anterior — não soma a ele
# --------------------------------------------------------------------------- #

def test_reavaliar_a_sessao_nao_duplica_o_veredito(cenario, monkeypatch):
    """Medido na sessão 6: a 2ª rodada deixou 74 `evaluations` para 37 segmentos.

    Nenhum erro foi emitido. Os dois vereditos passaram a conviver como se
    fossem um só, e o VELHO ganhava na leitura, porque `_evidencias` para no
    primeiro trecho por lema. Uma correção no prompt do avaliador não chegaria
    a `production_events` nunca.
    """
    con, sid, d = cenario
    from tutor.config import get_settings

    _falsas_engines(
        monkeypatch,
        groq_text="Ich habe die Geschirr gespült",
        gemini_veredito={
            "transcript_verbatim": "Ich habe die Geschirr gespült",
            "errors": [{"category": "genus", "evidence_de": "die Geschirr"}],
            "produced_targets": [{"lemma": "Geschirr",
                                  "evidence_de": "Ich habe die Geschirr gespült"}],
        },
    )

    def _conta() -> dict[str, int]:
        return {t: con.execute(f"SELECT COUNT(*) FROM {t} WHERE session_id=?",
                               (sid,)).fetchone()[0]
                for t in runner._DERIVADOS}

    runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs", com_recast=False)
    primeira = _conta()
    runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs", com_recast=False)

    assert _conta() == primeira
    assert primeira["evaluations"] > 0       # senão o teste passaria vazio


# --------------------------------------------------------------------------- #
# F2.0.a — a evidência de produção é a frase, não o lema pelado
# --------------------------------------------------------------------------- #

def test_instrucao_de_alvos_pede_a_frase_e_nao_a_palavra():
    """Sem isto, os 10 alvos voltam a sair como `fortschreiten <- 'fortschreiten'`.

    Medido na sessão 6: os 10 vieram com o lema como evidência. A âncora do I-1
    segurava — os 10 estavam mesmo no verbatim — mas um trecho que é só o lema
    não distingue "ele usou a palavra" de "o modelo repetiu a palavra que eu
    acabei de dar na lista de alvos". A instrução é o único lugar onde essa
    distinção pode ser exigida: o `ancorado()` não tem como vê-la.
    """
    texto = judge.montar_instrucao(["Krankenkasse"])
    assert "GANZE SATZ" in texto
    assert "nicht nur\ndas Zielwort allein" in texto
    # E o motivo tem de viajar junto com a ordem: um pedido sem o porquê é o
    # primeiro a ser encurtado numa edição futura.
    assert "beweist nichts" in texto


def test_instrucao_de_alvos_some_quando_nao_ha_alvo():
    """Sessão sem pauta elicitável não recebe seção de alvos vazia."""
    assert "GANZE SATZ" not in judge.montar_instrucao([])


# --------------------------------------------------------------------------- #
# Recast: pares e rótulo
# --------------------------------------------------------------------------- #

def test_par_exige_o_tutor_como_proximo_a_falar():
    """Se outro turno meu vier antes, o tutor não estava respondendo àquilo."""
    turnos = [(0, "user", "a"), (1, "user", "b"), (2, "tutor", "c")]
    pares = recasts.montar_pares(turnos)
    assert [p.idx for p in pares] == [1]


def test_ultima_fala_sem_resposta_nao_vira_par():
    """Inventar um par vazio inflaria o denominador do recall."""
    assert recasts.montar_pares([(0, "tutor", "x"), (1, "user", "y")]) == []


def test_resultado_de_recast_nasce_rotulado_como_aproximado():
    """Não existe versão sem rótulo. Ver o cabeçalho de `recasts.py`."""
    assert recasts.ResultadoRecast().aproximada is True


def test_relatorio_de_recast_traz_o_rotulo_antes_da_tabela():
    d = pathlib.Path(tempfile.mkdtemp())
    alvo = d / "recasts.md"
    r = recasts.ResultadoRecast(n_pares=8, n_ambiguos=3, chamadas=1)
    recasts.escrever_relatorio(alvo, {"genus": {
        "erros_no_audio": 2, "recasts_ao_vivo": 1,
        "precisao": 1.0, "recall": 0.5}}, r)

    texto = alvo.read_text(encoding="utf-8")
    assert texto.index("MÉTRICA APROXIMADA") < texto.index("| grupo de erro")
    assert "ambíguos: 3" in texto
    assert "não foi medido" in texto


# ------------------------------ Fase 7, bloco 4: kind e feedback_movements

def test_kind_default_e_recast_para_compatibilidade():
    """Todo `RecastDetectado` de antes do bloco 4 era, por definição, recast."""
    d = recasts.RecastDetectado(idx=1, category="genus", original_de="x",
                                 corrected_de="y", ambiguous=False)
    assert d.kind == "recast"


def test_n_recasts_e_n_esclarecimentos_sao_contados_separado():
    r = recasts.ResultadoRecast(detectados=[
        recasts.RecastDetectado(idx=1, category="genus", original_de="a",
                                 corrected_de="b", ambiguous=False,
                                 kind="recast"),
        recasts.RecastDetectado(idx=2, category=None, original_de="c",
                                 corrected_de="d", ambiguous=False,
                                 kind="esclarecimento"),
    ])
    assert r.n_recasts == 1
    assert r.n_esclarecimentos == 1


def test_precisao_recall_ignora_esclarecimento():
    """Esclarecimento nunca tem categoria — comparar contra error_events não
    faz sentido para ele (ele não corrige nada)."""
    recastados = [
        recasts.RecastDetectado(idx=1, category="genus", original_de="a",
                                 corrected_de="b", ambiguous=False,
                                 kind="recast"),
        recasts.RecastDetectado(idx=2, category=None, original_de="c",
                                 corrected_de="d", ambiguous=False,
                                 kind="esclarecimento"),
    ]
    grupos = recasts.precisao_recall(recastados, [("genus", "x")])
    assert set(grupos) == {"genus"}


def test_salvar_grava_um_movimento_por_linha(cenario):
    con, sid, _ = cenario
    r = recasts.ResultadoRecast(detectados=[
        recasts.RecastDetectado(idx=1, category="genus", original_de="a",
                                 corrected_de="b", ambiguous=False,
                                 kind="recast"),
        recasts.RecastDetectado(idx=3, category=None, original_de="c",
                                 corrected_de=None, ambiguous=True,
                                 kind="esclarecimento"),
    ])
    n = recasts.salvar(con, sid, r)
    assert n == 2
    linhas = con.execute(
        "SELECT kind, category, corrected_de, ambiguous FROM feedback_movements "
        "WHERE session_id=? ORDER BY pair_idx", (sid,)).fetchall()
    assert [dict(l) for l in linhas] == [
        {"kind": "recast", "category": "genus", "corrected_de": "b", "ambiguous": 0},
        {"kind": "esclarecimento", "category": None, "corrected_de": None, "ambiguous": 1},
    ]


def test_salvar_recusa_esclarecimento_com_corrected_de_nao_nulo(cenario):
    """A sessão 21 quebrou porque o schema exigia `corrected_de NOT NULL`
    para TODO movimento — inclusive `esclarecimento`, que por desenho nunca
    corrige nada (`INSTRUCAO`: "sie korrigiert nichts"). O CHECK novo
    (migration 0059) inverte a direção do erro: agora é `esclarecimento` COM
    `corrected_de` que é recusado, não `esclarecimento` sem ele."""
    con, sid, _ = cenario
    r = recasts.ResultadoRecast(detectados=[
        recasts.RecastDetectado(idx=1, category=None, original_de="a",
                                 corrected_de="isto não devia existir",
                                 ambiguous=False, kind="esclarecimento"),
    ])
    with pytest.raises(sqlite3.IntegrityError):
        recasts.salvar(con, sid, r)


def test_detectar_aceita_corrected_de_null_do_json_para_esclarecimento(monkeypatch):
    """Regressão da sessão 21: o Gemini manda `"corrected_de": null`
    (chave PRESENTE, valor `None`) para `esclarecimento` — não a chave
    ausente. `.get("corrected_de", "")` só cobre o segundo caso; o primeiro
    chegava como `None` em `RecastDetectado.corrected_de` e o schema antigo
    (`NOT NULL`) rejeitava o INSERT. Isto testa só o parsing do JSON, sem
    tocar no banco."""
    class _RespostaFalsa:
        text = json.dumps({"pairs": [
            {"idx": 1, "kind": "esclarecimento", "category": None,
             "original_de": "a", "corrected_de": None, "ambiguous": False},
        ]})

    class _ClienteFalso:
        class models:
            @staticmethod
            def generate_content(**_kwargs):
                return _RespostaFalsa()

    monkeypatch.setattr(
        "google.genai.Client", lambda api_key: _ClienteFalso())
    pares = [recasts.Par(idx=1, aluno="a", tutor="b")]
    res = recasts.detectar(pares, "fake-key", models=["m"])
    assert len(res.detectados) == 1
    assert res.detectados[0].corrected_de is None
    assert res.detectados[0].kind == "esclarecimento"


def test_avaliar_grava_feedback_movements_de_ponta_a_ponta(cenario, monkeypatch):
    """A ligação real: `avaliar()` chama `recasts.salvar()`, não só
    `escrever_relatorio()`. Antes do bloco 4 isto não existia em lugar
    nenhum além do `.md`."""
    con, sid, d = cenario
    from tutor.config import get_settings

    _falsas_engines(
        monkeypatch,
        groq_text="Ich habe das Geschirr gespült",
        gemini_veredito={
            "transcript_verbatim": "Ich habe die Geschirr gespült",
            "errors": [{"category": "genus", "evidence_de": "die Geschirr",
                        "correction_de": "das Geschirr"}],
        },
    )
    monkeypatch.setattr(recasts, "detectar", lambda *a, **k: recasts.ResultadoRecast(
        n_pares=1, n_ambiguos=0, chamadas=1, detectados=[
            recasts.RecastDetectado(idx=1, category="genus",
                                     original_de="die Geschirr",
                                     corrected_de="das Geschirr",
                                     ambiguous=False, kind="recast"),
        ]))
    runner.avaliar(con, sid, _settings(d / "sessoes"), tmp=d / "segs")

    linha = con.execute(
        "SELECT kind, category FROM feedback_movements WHERE session_id=?",
        (sid,)).fetchone()
    assert dict(linha) == {"kind": "recast", "category": "genus"}


def test_salvar_de_novo_nao_duplica_reavaliar(cenario):
    con, sid, _ = cenario
    r = recasts.ResultadoRecast(detectados=[
        recasts.RecastDetectado(idx=1, category="genus", original_de="a",
                                 corrected_de="b", ambiguous=False,
                                 kind="recast"),
    ])
    recasts.salvar(con, sid, r)
    recasts.salvar(con, sid, r)
    n = con.execute(
        "SELECT count(*) c FROM feedback_movements WHERE session_id=?",
        (sid,)).fetchone()["c"]
    assert n == 1


# --------------------------------- Fase 7, bloco 2.1: hesitação fora de n=1
def test_a_hesitacao_e_medida_dentro_de_avaliar_DEPOIS_do_evaluated():
    """`hesitation.medir()` só tinha chamador manual (`tutor session
    hesitation`) — mesmo defeito do F5.29 (`gramatica.julgar`) e do bloco 25
    (`extrair_da_sessao`): a varredura de fios soltos não acusa porque a
    função TEM chamador, só que nenhum caminho automático passa por ele."""
    fonte = inspect.getsource(runner.avaliar)
    assert "hesitation" in fonte and "medir(" in fonte
    assert fonte.index("status='evaluated'") < fonte.index("hesitacao_mod.medir")
    # E ela NÃO derruba a avaliação, pelo mesmo motivo da memória.
    assert "hesitacao_erro" in fonte
    assert "com_hesitacao" in fonte


def test_a_hesitacao_nao_entra_no_orcamento_por_ser_zero_api():
    """Diferente da memória (1 chamada Gemini, anunciada no `--dry-run`), a
    hesitação é Silero local — zero custo, então não há campo em `Orcamento`
    nem número novo dentro do botão da GUI."""
    campos = {f for f in runner.Orcamento.__dataclass_fields__}
    assert not any("hesita" in f for f in campos)
