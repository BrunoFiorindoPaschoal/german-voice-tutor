"""F5.25/F5.26/F5.27 — os três defeitos que só a sessão 11 mostrou.

O F5.20 consertou o pareamento para o modo de falha da sessão 10: a tutora
**fecha às cegas** e o turno seguinte fica ambíguo. A sessão 11 falhou de três
maneiras que aquele guarda não cobre, e as três têm em comum não serem sobre o
Bruno:

1. **F5.25** — ela reemitiu o item acrescentando a instrução na MESMA linha, e
   o corte do prompt era por linha. Os dois textos não batiam, então a
   reemissão caía no ramo de colisão de `idx` e era descartada com um aviso
   dizendo que ela «reusou o número para um item diferente». Era o mesmo item.
2. **F5.26** — ela emitiu a tarefa 8 enquanto a resposta da 7 estava no ar. O
   número do turno dizia «depois»; o relógio dizia que a fala dele tinha
   acabado 2,7 s antes de a emissão terminar.
3. **F5.27** — ele respondeu `unsicher` dois turnos depois da pergunta, porque
   ela perguntou por cima da resposta anterior. A janela era de um turno, e o
   campo ficou NULL com o dado gravado logo abaixo.

Os turnos aqui são os literais da sessão 11, com os carimbos reais em ms — sem
eles o item 2 não é testável, porque ele é exatamente sobre os carimbos.
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.session import pos
from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


class _T(dict):
    def __getitem__(self, k):
        return dict.__getitem__(self, k)


def _t(idx, speaker, texto, inicio, fim=None):
    return _T(idx=idx, speaker=speaker, text_live=texto,
              started_ms=inicio, ended_ms=fim if fim is not None else inicio)


#: Turnos 59–66 da sessão 11, com os ms reais. A tutora abre a tarefa 8 em
#: 864 116 e a fecha de emitir em 867 271; o transcript do Bruno chega em
#: 864 560, ANTES disso.
SOBREPOSICAO = [
    _t(54, "tutor", "Korrekt. Aufgabe 7: zusammenpassen.", 802279, 805376),
    _t(58, "user", "zusammenpassen", 856500),
    _t(59, "tutor", "Korrekt. Aufgabe 8: ausgeglichen.", 864116, 867271),
    _t(60, "user", "dem zusammenpassen", 864560),
    _t(61, "tutor", "Korrekt. Und wie lautet dein Satz im Dativ?", 874240, 877094),
    _t(62, "user", "das ausgeglichen", 874720),
]

#: Turnos 27–32: a reemissão com a instrução na mesma linha.
REEMISSAO = [
    _t(27, "tutor", "So, jetzt zum Grammatikblock.\n\nAufgabe 1: Erbse", 515858,
       526124),
    _t(28, "user", "Was?", 532018),
    _t(29, "tutor", "Aufgabe 1: Erbse. Welchen Artikel hat das Wort und wie "
                    "lautet dein Satz im Dativ?", 532622, 537694),
    _t(30, "user", "Ich kenne nicht diese Wörter.", 551861),
    _t(31, "tutor", "Richtig: die Erbse. Und wie wäre es mit einem Satz im "
                    "Dativ?", 551864, 557081),
]

#: Turnos 71–74: a pergunta de autoavaliação, a resposta atrasada da tarefa 10
#: no meio, e o `unsicher` depois da marca de fim de bloco.
AUTOAVALIACAO = [
    _t(70, "tutor", "Korrekt. Und wie lautet dein Satz im Dativ?", 941201, 944159),
    _t(71, "tutor", "Korrekt. Wie sicher fühlst du dich jetzt bei diesem Thema? "
                    "Sicher oder unsicher?", 966984, 971872),
    _t(72, "user", "den Missverstehen", 967220),
    _t(73, "tutor", "Soweit der Grammatikblock.", 978656, 993223),
    _t(74, "user", "unsicher", 978702),
]


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


# ------------------------------------------------------------------- F5.25
def test_a_reemissao_com_a_instrucao_na_MESMA_linha_e_reemissao():
    """O defeito: prompt cortado por linha não casava com o da primeira vez."""
    t1, = pos.extrair_tarefas(REEMISSAO)
    assert t1["prompt_de"] == "Erbse"
    assert t1["reemissoes"] == 1
    assert t1["turn_ultima_emissao"] == 29


def test_a_reemissao_NAO_e_contada_como_colisao_de_idx():
    """A legenda errada que ela produzia era pior que o número: mandava reabrir
    a decisão de usar o `Aufgabe N` como chave, por causa de um ponto final."""
    colisoes: list[tuple[int, str]] = []
    pos.extrair_tarefas(REEMISSAO, colisoes)
    assert colisoes == []


def test_a_janela_da_resposta_recomeca_na_REEMISSAO():
    """«Was?» veio antes de a tutora repetir o item: não é resposta ao item."""
    t1, = pos.extrair_tarefas(REEMISSAO)
    assert t1["turn_resposta"] == 30
    assert t1["resposta_de"] == "Ich kenne nicht diese Wörter."


def test_a_colisao_de_verdade_CONTINUA_sendo_colisao():
    """A fronteira do F5.25: mesmo número, item de fato diferente, ainda conta.

    Sem isto o conserto teria trocado um falso positivo por um falso negativo,
    que é o lado ruim de errar.
    """
    linhas = [
        _t(1, "tutor", "Aufgabe 1: Erbse", 0, 1000),
        _t(2, "user", "die Erbse", 2000),
        _t(3, "tutor", "Aufgabe 1: Zone. Welchen Artikel hat das Wort?", 3000, 4000),
    ]
    colisoes: list[tuple[int, str]] = []
    tarefas = pos.extrair_tarefas(linhas, colisoes)
    assert len(tarefas) == 1
    assert colisoes == [(1, "Zone")]


# ------------------------------------------------------------------- F5.26
def test_a_fala_que_terminou_antes_da_emissao_nao_e_resposta_dela():
    """O turno 60 chegou 2 711 ms antes de a emissão da tarefa 8 acabar."""
    _, t8 = pos.extrair_tarefas(SOBREPOSICAO)
    assert t8["resposta_anterior_a_emissao"] is True
    assert t8["turn_resposta"] == 62, "a resposta é a seguinte, não a atrasada"
    assert t8["resposta_de"] == "das ausgeglichen"


def test_o_turno_sobreposto_NAO_e_reatribuido_a_ninguem():
    """Dizer que «dem zusammenpassen» responde à 7 é ler alemão. O guarda tira
    o turno da tarefa 8 e para aí — a 7 não o herda."""
    t7, _ = pos.extrair_tarefas(SOBREPOSICAO)
    assert t7["turn_resposta"] == 58
    assert t7["resposta_de"] == "zusammenpassen"


def test_sem_outro_turno_na_janela_a_tarefa_fica_com_o_motivo_novo():
    """A fronteira: quando o sobreposto é o único candidato, sobra motivo, não
    um `sem_resposta` que acusaria o Bruno de ter ficado calado."""
    linhas = [l for l in SOBREPOSICAO if l["idx"] != 62]
    _, t8 = pos.extrair_tarefas(linhas)
    assert t8["turn_resposta"] is None
    assert pos._acerto(t8) == (None, "resposta_anterior_a_emissao")


def test_a_resposta_que_veio_DEPOIS_da_emissao_nao_e_tocada():
    """O caso normal — 8 das 10 tarefas da sessão 11 e 10 das 10 da sessão 10.

    Se o guarda marcasse estas, ele não distinguiria nada.
    """
    linhas = [
        _t(1, "tutor", "Aufgabe 1: Erbse", 0, 1000),
        _t(2, "user", "die Erbse", 5000),
    ]
    t1, = pos.extrair_tarefas(linhas)
    assert t1["resposta_anterior_a_emissao"] is False
    assert t1["turn_resposta"] == 2


def test_sem_carimbo_o_guarda_NAO_chuta():
    """Turno sem `started_ms` não vira suspeita: o guarda é sobre carimbos, e
    sem carimbo ele não tem o que comparar. Falhar em medir, nunca medir
    errado."""
    linhas = [
        _T(idx=1, speaker="tutor", text_live="Aufgabe 1: Erbse",
           started_ms=None, ended_ms=None),
        _T(idx=2, speaker="user", text_live="die Erbse",
           started_ms=None, ended_ms=None),
    ]
    t1, = pos.extrair_tarefas(linhas)
    assert t1["resposta_anterior_a_emissao"] is False
    assert t1["turn_resposta"] == 2


# ------------------------------------------------------------------- F5.27
def test_a_autoavaliacao_sobrevive_a_um_turno_atrasado_no_meio():
    achado = pos.extrair_autoavaliacao(AUTOAVALIACAO)
    assert achado == ("unsicher", 74, 1)


def test_a_janela_da_autoavaliacao_tem_FIM():
    """Três turnos dele, e depois acabou. Um `sicher` de vinte minutos adiante
    continua fora do alcance — o que mudou foi o tamanho da janela, não a
    existência dela."""
    linhas = list(AUTOAVALIACAO[:3]) + [
        _t(80, "user", "eins", 990000), _t(82, "user", "zwei", 992000),
        _t(84, "user", "drei", 994000), _t(86, "user", "sicher", 996000),
    ]
    assert pos.extrair_autoavaliacao(linhas) is None


def test_a_fronteira_do_BLOCO_tambem_fecha_a_janela():
    """Dois limites, não um: mesmo dentro dos três turnos, fora do bloco não
    conta."""
    assert pos.extrair_autoavaliacao(AUTOAVALIACAO, fim_do_bloco=73) is None


def test_nicht_sicher_e_RECUSADO_em_vez_de_gravado_invertido():
    """A negação é o pior erro possível neste campo: ele alimenta o delta
    contra o veredito, e `sicher` gravado no lugar de `unsicher` inverte o
    sinal. Traduzir a negação seria julgar alemão; então recusa-se."""
    linhas = [
        _t(1, "tutor", "Wie sicher fühlst du dich? Sicher oder unsicher?", 0, 1000),
        _t(2, "user", "Ich bin nicht sicher.", 2000),
    ]
    assert pos.extrair_autoavaliacao(linhas) is None


def test_o_sicher_DENTRO_de_uma_frase_nao_conta_longe_da_pergunta():
    """O preço da janela larga, e o limiar que o paga.

    «Ja, sicher, das Wetter war schön» é a partícula, não a resposta. Perto da
    pergunta ela ainda passa (é o que sempre valeu); a partir do segundo turno
    exige-se que o turno seja essencialmente só a palavra.
    """
    linhas = [
        _t(1, "tutor", "Wie sicher fühlst du dich? Sicher oder unsicher?", 0, 1000),
        _t(2, "user", "Ähm, das weiß ich nicht.", 2000),
        _t(3, "user", "Ja, sicher, das Wetter war schön.", 3000),
    ]
    assert pos.extrair_autoavaliacao(linhas) is None


def test_mas_a_palavra_SOZINHA_conta_longe_da_pergunta():
    """A outra metade do limiar. Sem ela o conserto não conserta nada: as três
    autoavaliações reais da história são turnos de uma palavra."""
    linhas = [
        _t(1, "tutor", "Wie sicher fühlst du dich? Sicher oder unsicher?", 0, 1000),
        _t(2, "user", "Ähm, das weiß ich nicht.", 2000),
        _t(3, "user", "unsicher", 3000),
    ]
    assert pos.extrair_autoavaliacao(linhas) == ("unsicher", 3, 1)


def test_a_sessao_9_continua_achando_de_primeira():
    """O caso que já funcionava: pergunta, e a resposta no turno seguinte.
    `pulados` é 0, e é assim que se distingue dele o caso da 11."""
    linhas = [
        _t(9, "tutor", "Wie sicher fühlst du dich? Sicher oder unsicher?", 0, 1000),
        _t(12, "user", "sicher", 2000),
    ]
    assert pos.extrair_autoavaliacao(linhas) == ("sicher", 12, 0)


# ---------------------------------------------------------------- o banco
def test_o_motivo_novo_e_aceito_pelo_CHECK(con):
    con.execute("INSERT INTO sessions (id, started_at, agenda, status) "
                "VALUES (11, '2026-08-09T19:28:30', '{}', 'completed')")
    con.execute(
        """INSERT INTO session_tasks (session_id, idx, turn_emitida,
             turn_ultima_emissao, prompt_de, acertou, motivo_sem_acerto,
             created_at)
           VALUES (11, 8, 59, 59, 'ausgeglichen', NULL,
                   'resposta_anterior_a_emissao', ?)""", (db.now(),))
    con.commit()
    assert con.execute("SELECT motivo_sem_acerto FROM session_tasks").fetchone()[0] \
        == "resposta_anterior_a_emissao"


def test_a_view_conta_o_motivo_novo_e_devolve_LINHA(con):
    """O 11º item do placar: view que devolve zero linhas sem erro. A coluna
    existir não é evidência de que ela conta alguma coisa."""
    con.execute("INSERT INTO sessions (id, started_at, agenda, status, formato,"
                " formato_versao) VALUES (11, '2026-08-09T19:28:30', '{}',"
                " 'completed', 'dois_blocos', 3)")
    con.execute("INSERT INTO session_blocks (session_id, kind, t_start_ms,"
                " t_end_ms, category, tarefas_alvo, created_at)"
                " VALUES (11, 'grammatik', 0, 600000, 'genus', 10, ?)",
                (db.now(),))
    bid = con.execute("SELECT id FROM session_blocks").fetchone()[0]
    con.execute(
        """INSERT INTO session_tasks (session_id, block_id, idx, turn_emitida,
             turn_ultima_emissao, prompt_de, acertou, motivo_sem_acerto,
             created_at)
           VALUES (11, ?, 8, 59, 59, 'ausgeglichen', NULL,
                   'resposta_anterior_a_emissao', ?)""", (bid, db.now()))
    con.commit()
    linhas = list(con.execute("SELECT * FROM v_orcamento_de_tarefas"))
    assert len(linhas) == 1, "view que alimenta tela precisa devolver linha"
    assert linhas[0]["n_resposta_anterior"] == 1
