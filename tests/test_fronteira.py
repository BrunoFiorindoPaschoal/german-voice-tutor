"""Fase 5, bloco 1 — a legenda invertida e a quota de bloco não medida.

Os dois defeitos que este arquivo trava são da mesma família e nenhum dos dois
dispara mecanismo nenhum:

- uma legenda pode apontar para o **lado errado**. `LegendaAusente` quebra a
  página; legenda invertida renderiza bonito e mente;
- uma quota de bloco pode ser calculada sobre uma janela que não é o bloco.

E há um teste de **auditoria** no fim: ele varre as 6 legendas obrigatórias
atrás de afirmações sobre direção de erro e exige que cada uma tenha um teste
nomeado que a exercite. Ele não inventa o teste que falta — ele diz qual falta.
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.session import fronteira as F
from tutor.session import quota as Q
from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def _sessao(c, sid, formato="livre"):
    c.execute(
        """INSERT INTO sessions (id, started_at, duration_s, agenda, status, formato)
           VALUES (?, '2026-08-07T10:00:00', 686, '{}', 'completed', ?)""",
        (sid, formato))
    c.commit()


def _turno(c, sid, idx, speaker, texto, ms=None, fim=None):
    c.execute(
        """INSERT INTO session_turns (session_id, idx, speaker, text_live,
                                      started_ms, ended_ms, created_at)
           VALUES (?, ?, ?, ?, ?, ?, '2026-08-07T10:00:00')""",
        (sid, idx, speaker, texto, ms, fim))
    c.commit()


def _dois_blocos(c, sid):
    c.execute(
        """INSERT INTO session_blocks (session_id, kind, t_start_ms, t_end_ms,
                                       category, created_at)
           VALUES (?, 'grammatik', 0, 600000, 'kollokation', '2026-08-07T10:00:00'),
                  (?, 'gespraech', 600001, NULL, NULL, '2026-08-07T10:00:00')""",
        (sid, sid))
    c.commit()


# ===================================================== §1.1 legenda invertida
def test_a_legenda_NAO_diz_mais_que_bargein_subconta_o_bruno(con):
    """A afirmação velha era falsa na direção. Ela não pode voltar por descuido."""
    leg = con.execute(
        "SELECT legenda FROM v_eixos WHERE axis = 'quota_de_fala'").fetchone()[0]
    assert "piso do piso" not in leg
    assert "NÃO subconta o Bruno" in leg


def test_a_legenda_declara_a_direcao_do_erro_com_o_numero(con):
    leg = con.execute(
        "SELECT legenda FROM v_eixos WHERE axis = 'quota_de_fala'").fetchone()[0]
    # o mecanismo: assimetria do corte, e a tutora é o denominador
    assert "assimétrico" in leg and "denominador" in leg
    # o número que fecha: nunca disparou
    assert "0 dos 310 turnos" in leg
    # a causa real, com a razão medida e o sinal que VARIA
    assert "1,48" in leg and "0,94" in leg
    # e a conclusão honesta: não é piso
    assert "direcao incerta" in leg


def test_o_corte_de_bargein_so_existe_do_lado_da_tutora():
    """A afirmação de direção da legenda tem de ser exercitada, não só escrita.

    `TranscriptCollector.add_user` cria a fala do usuário inteira, sem lista de
    fragmentos: não há o que truncar. `interromper()` age sobre `_bot_aberto`.
    """
    from tutor.voice.processors import TranscriptCollector

    tc = TranscriptCollector()
    tc.add_user("ich habe das gesagt", None)
    # Um InterruptionFrame com a tutora calada não corta coisa alguma: não há
    # fala dela aberta, e o lado do usuário não é truncável — `add_user` cria o
    # `_Utterance` inteiro, sem fragmentos.
    assert tc.interromper(audio_reproduzido_ms=100,
                          audio_recebido_ms=900) is None

    # E com a tutora falando, quem perde texto é ELA — o denominador.
    tc.add_bot_fragment("Und was hast du", audio_recebido_ms=0)
    tc.add_bot_fragment(" danach gemacht, erzähl mal", audio_recebido_ms=800)
    ev = tc.interromper(audio_reproduzido_ms=100, audio_recebido_ms=900)
    assert ev is not None and ev.palavras_nao_faladas > 0

    turnos = tc.turns()
    do_bruno = [t for t in turnos if t.speaker == "user"]
    da_tutora = [t for t in turnos if t.speaker == "tutor"]
    assert do_bruno[0].text_live == "ich habe das gesagt"
    assert not do_bruno[0].interrompida        # o Bruno NUNCA é truncado
    assert da_tutora[0].interrompida           # a tutora, sim
    assert da_tutora[0].texto_nao_falado


def test_a_legenda_continua_carregando_o_veredito_literal(con):
    leg = con.execute(
        "SELECT legenda FROM v_eixos WHERE axis = 'quota_de_fala'").fetchone()[0]
    assert "FALHA DO BLOCO, NÃO DO ALUNO" in leg.upper()


# ============================================ §1.2 quota do bloco não medida
def test_bloco_com_fronteira_alvo_nao_reporta_quota(con):
    """O caso da sessão 9, reproduzido: o número da janela declarada existe, e
    NÃO é apresentado como quota do bloco."""
    _sessao(con, 1, formato="dois_blocos")
    _dois_blocos(con, 1)
    _turno(con, 1, 0, "tutor", " ".join(["w"] * 53), ms=1300)
    _turno(con, 1, 1, "user", " ".join(["w"] * 8), ms=5000)
    _turno(con, 1, 2, "tutor", " ".join(["w"] * 427), ms=79000)
    _turno(con, 1, 3, "user", " ".join(["w"] * 142), ms=100000)

    g = Q.por_bloco(con, 1)[0]
    assert g.kind == "grammatik"
    assert g.fronteira == "alvo" and g.fronteira_medida is False
    assert g.pct is None
    assert g.motivo_sem_pct == "fronteira_nao_medida"
    assert g.aprovado is None
    # O número cru não some — só deixa de se chamar quota do bloco.
    assert g.pct_janela_declarada == pytest.approx(23.8, abs=0.15)
    assert "NÃO MEDIDA" in g.veredito and "conversa livre" in g.veredito


def test_a_view_separa_pct_de_pct_da_janela(con):
    _sessao(con, 1, formato="dois_blocos")
    _dois_blocos(con, 1)
    _turno(con, 1, 0, "tutor", "a b c", ms=100)
    _turno(con, 1, 1, "user", "d", ms=200)
    r = con.execute(
        "SELECT * FROM v_quota_fala WHERE session_id=1 AND kind='grammatik'"
    ).fetchone()
    assert r["pct"] is None
    assert r["pct_janela_declarada"] == pytest.approx(25.0)
    assert r["motivo_sem_pct"] == "fronteira_nao_medida"


def test_sessao_livre_continua_com_quota_porque_a_fronteira_e_a_sessao(con):
    """O controle não vira NULL: a fronteira dele é `sessions.duration_s`, que é
    medida. Marcar o controle como não medido esconderia o problema do
    tratamento numa nuvem de NULLs e mataria os dois lados do experimento."""
    _sessao(con, 1)
    _turno(con, 1, 0, "tutor", " ".join(["w"] * 90))
    _turno(con, 1, 1, "user", " ".join(["w"] * 10))
    q = Q.por_bloco(con, 1)[0]
    assert q.fronteira == "sessao" and q.fronteira_medida is True
    assert q.pct == pytest.approx(10.0)
    assert "falha do bloco, não do aluno" in q.veredito


def test_a_view_devolve_linha_para_o_banco_real_com_n_maior_que_zero(con):
    """A regra que saiu do 11º item do placar: view que alimenta tela precisa de
    teste que a rode e exija `n > 0`. `v_quota_fala` alimenta o dashboard."""
    _sessao(con, 1, formato="dois_blocos")
    _dois_blocos(con, 1)
    _turno(con, 1, 0, "tutor", "eins zwei", ms=10)
    n = con.execute("SELECT count(*) FROM v_quota_fala").fetchone()[0]
    assert n == 2, "a view devolveu zero linhas — é o defeito nº 11 de novo"


# ============================================== a fronteira que vira marca
def test_a_marca_move_a_fronteira_dos_dois_blocos(con):
    _sessao(con, 1, formato="dois_blocos")
    _dois_blocos(con, 1)
    _turno(con, 1, 0, "tutor", "Nenne fünf Substantive.", ms=1300, fim=5000)
    _turno(con, 1, 1, "tutor", f"Gut. {F.MARCA_DE} Und jetzt erzähl mal.",
           ms=60000, fim=66200)
    m = F.aplicar(con, 1)
    assert m is not None and m.turn_idx == 1 and m.t_ms == 66200

    g, c = Q.por_bloco(con, 1)
    assert g.t_end_ms == 66200 and g.fronteira == "marca"
    assert c.t_start_ms == 66201 and c.fronteira == "marca"
    assert g.fronteira_medida is True


def test_sem_a_frase_a_fronteira_continua_alvo(con):
    """A direção do erro: parafrasear faz FALHAR EM MEDIR, nunca medir errado."""
    _sessao(con, 1, formato="dois_blocos")
    _dois_blocos(con, 1)
    _turno(con, 1, 0, "tutor", "So viel zum Grammatikteil, würde ich sagen.",
           ms=1000, fim=5000)
    assert F.aplicar(con, 1) is None
    assert Q.por_bloco(con, 1)[0].fronteira == "alvo"


def test_a_marca_ignora_pontuacao_e_caixa(con):
    _sessao(con, 1, formato="dois_blocos")
    _dois_blocos(con, 1)
    _turno(con, 1, 0, "tutor", "soweit  der GRAMMATIKBLOCK!!", ms=1000, fim=2000)
    assert F.detectar(con, 1).turn_idx == 0


def test_a_marca_ignora_turno_do_bruno(con):
    """Se o Bruno repetir a frase, ela não é fronteira: quem fecha o bloco é
    quem o conduz."""
    _sessao(con, 1, formato="dois_blocos")
    _dois_blocos(con, 1)
    _turno(con, 1, 0, "user", F.MARCA_DE, ms=1000, fim=2000)
    assert F.detectar(con, 1) is None


def test_aplicar_e_idempotente(con):
    _sessao(con, 1, formato="dois_blocos")
    _dois_blocos(con, 1)
    _turno(con, 1, 0, "tutor", F.MARCA_DE, ms=1000, fim=66200)
    F.aplicar(con, 1)
    F.aplicar(con, 1)
    g = Q.por_bloco(con, 1)[0]
    assert g.t_end_ms == 66200


def test_o_prompt_manda_dizer_EXATAMENTE_a_frase_que_o_detector_procura():
    """Duas grafias da mesma frase em dois arquivos é como o detector passa a
    procurar o que ninguém mandou dizer — e a falha seria muda."""
    from tutor.planner.prompt import _grammatik_de

    texto = _grammatik_de("kollokation")
    assert F.MARCA_DE in texto
    assert F.detectar.__module__ == "tutor.session.fronteira"


# ================================================================ auditoria
#: Cada afirmação sobre DIREÇÃO DE ERRO nas 6 legendas obrigatórias, e o teste
#: que a exercita. `None` significa: a legenda afirma uma direção e **não há
#: teste que a exerça**. O teste abaixo relata os `None` em vez de os esconder,
#: e não inventa o teste que falta.
DIRECAO_DE_ERRO = {
    "mean_inter_turn_silence_ms": None,
    "hesitation_por_minuto": None,
    "latencia_por_etapa": None,
    "rede_e_modelo": None,
    "quota_de_fala":
        "tests/test_fronteira.py::test_o_corte_de_bargein_so_existe_do_lado_da_tutora",
    # Os eixos nascidos nos blocos 2 a 6 desta fase. Entram aqui no mesmo dia em
    # que nascem — é o que impede a auditoria de virar retrato de um dia só.
    "experimento_dois_blocos":
        "tests/test_experimento.py::test_agregar_versoes_diferentes_e_RECUSADO",
    "fim_de_sessao":
        "tests/test_pos_sessao.py::test_o_backfill_de_ended_by_e_NULL_e_isso_significa_nao_gravado",
    "tarefas_do_bloco":
        "tests/test_pos_sessao.py::test_tarefa_sem_resposta_e_o_defeito_de_ritmo_da_sessao_9",
    "orcamento_de_tarefas":
        "tests/test_orcamento.py::test_korrekt_como_adjetivo_no_meio_da_frase_NAO_fecha_nada",
    # F6.1. A direção do erro do eixo ancorado é conhecida:
    # o gate tem recall 44 %, então `n_ancorado` é PISO — sobra contaminação
    # dentro dele. O teste apontado é o que impede o eixo limpo de crescer por
    # ausência de dado, que é a única maneira de a direção se inverter.
    "erros_ancorados":
        "tests/test_eixo_ancorado.py::"
        "test_evento_sem_ancora_sai_como_desconhecida_e_nao_como_ancorado",
    # Fase 7, bloco 8. A direção do erro aqui é o terceiro estado: `severity`
    # NULL vira `desconhecida` e **não** se dilui em forma nem em função.
    # Dois estados fariam «o modelo não classificou» somar com uma
    # classificação de verdade, e a fatia de forma (86,1 %) subiria por
    # ausência de dado — que é a inversão da direção que a legenda afirma.
    "forma_funcao":
        "tests/test_forma_funcao.py::test_severity_nulo_vira_desconhecida",
}


def test_auditoria_das_afirmacoes_de_direcao_de_erro(con):
    """Varre as legendas obrigatórias e diz quais afirmam direção sem teste.

    Ele **não falha** por haver lacuna: falhar aqui empurraria quem passa para
    escrever um teste-fachada só para calar a suíte. Ele falha se a tabela
    acima ficar desatualizada em relação ao banco — que é o único jeito de a
    auditoria mentir. As lacunas são impressas, e estão no fechamento.
    """
    obrigatorias = {r[0] for r in con.execute(
        "SELECT axis FROM v_eixos WHERE legenda_obrigatoria = 1")}
    # `quota_de_fala` não é um dos seis, mas é a legenda que esta fase
    # consertou, então entra na auditoria de propósito.
    auditadas = set(DIRECAO_DE_ERRO)
    assert obrigatorias <= auditadas, (
        f"legenda obrigatória fora da auditoria de direção de erro: "
        f"{sorted(obrigatorias - auditadas)}")

    sem_teste = sorted(a for a, t in DIRECAO_DE_ERRO.items() if t is None)
    assert sem_teste == ["hesitation_por_minuto", "latencia_por_etapa",
                         "mean_inter_turn_silence_ms", "rede_e_modelo"], (
        f"a lista de lacunas mudou: {sem_teste}. Atualize-a e diga ao Bruno "
        f"quais afirmações de direção passaram a ter (ou a não ter) teste.")

    # Um ponteiro para teste que não existe é PIOR que a lacuna declarada: a
    # lacuna se lê, o ponteiro morto se acredita. Por isso ele é verificado.
    raiz = pathlib.Path(__file__).resolve().parent.parent
    for axis, ponteiro in DIRECAO_DE_ERRO.items():
        if ponteiro is None:
            continue
        arquivo, _, nome = ponteiro.partition("::")
        alvo = raiz / arquivo
        assert alvo.exists(), f"{axis}: {arquivo} não existe"
        if nome:
            assert f"def {nome}(" in alvo.read_text(encoding="utf-8"), \
                f"{axis}: {nome} não existe em {arquivo}"
