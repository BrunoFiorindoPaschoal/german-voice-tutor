"""Bloco 10 — os testes do dashboard.

Todos verificam a mesma coisa por ângulos diferentes: **a página não pode
mentir por omissão.** Não pode renderizar um dos seis números sem a ressalva,
não pode mostrar alemão sem `--reveal`, não pode ligar os pontos de
`rede_e_modelo`, não pode pedir nada pela rede, e não pode esconder o `n`.
"""

from __future__ import annotations

import pathlib
import re

import pytest

from tutor.state import db
from tutor.ui import dashboard as D
from tutor.ui import read

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGR = RAIZ / "migrations"
BANCO_REAL = RAIZ / "data" / "tutor.db"


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    _povoar(c)
    return c


def _povoar(con):
    con.execute("INSERT INTO sessions (id, started_at, agenda, status, topic, "
                "duration_s) VALUES (1, '2026-08-07T10:00:00', '{}', "
                "'evaluated', 'Künstliche Intelligenz', 600)")
    con.execute("INSERT INTO session_targets (session_id, note_id, position, "
                "source_list, lemma_at_plan, created_at) "
                "VALUES (1, 9, 0, 'cohort', 'Zuversicht', '2026-08-07')")
    con.execute("INSERT INTO session_turns (session_id, idx, speaker, "
                "text_live, started_ms, created_at) "
                "VALUES (1, 0, 'tutor', 'a b c d e f g h i j', 0, 't')")
    con.execute("INSERT INTO session_turns (session_id, idx, speaker, "
                "text_live, started_ms, created_at) "
                "VALUES (1, 1, 'user', 'x y', 10, 't')")
    con.execute("""INSERT INTO dossie (session_id, texto_de, created_at)
                   VALUES (1, 'Er spielt gern Brettspiele.', '2026-08-07')""")
    con.commit()


# ------------------------------------------------------------------ C-F4-3
def test_um_dos_seis_sem_legenda_NAO_renderiza(con):
    """A legenda não é lembrança de quem desenha a tela: é exceção."""
    with pytest.raises(D.LegendaAusente):
        D._cartao("vivos", "<p>13</p>", legenda=None, obrigatoria=True)
    with pytest.raises(D.LegendaAusente):
        D._cartao("vivos", "<p>13</p>", legenda="", obrigatoria=True)


def test_a_pagina_carrega_a_ressalva_especifica_de_cada_um_dos_seis(con):
    """Não basta ter legenda: tem de ser A legenda daquele número.

    Roda com latência gravada porque a parcela NÃO MEDIDA é uma linha da
    tabela de latência — sem rodada não há tabela. As outras cinco ressalvas
    saem mesmo com o banco vazio, e isso é de propósito: a legenda é da
    métrica, não da linha.
    """
    _latencia(con)
    html = D.montar(con)
    for pedaco in ("NAO e hesitacao", "teto", "NAO MEDIDA", "3,7x"):
        assert pedaco in html, pedaco


# ------------------------------------------------------------------ C-F4-4
def test_a_pagina_nasce_cega(con):
    html = D.montar(con)
    assert "Zuversicht" not in html
    assert "Brettspiele" not in html
    assert "Künstliche Intelligenz" not in html
    assert read.OCULTO in html
    assert "CEGO" in html


def test_com_reveal_o_alemao_aparece(con):
    html = D.montar(con, reveal=True)
    assert "Brettspiele" in html
    assert "Künstliche Intelligenz" in html


def test_so_as_secoes_declaradas_recebem_reveal(con):
    """Se uma seção nova precisar revelar alemão, tem de entrar em
    `COM_REVEAL` — o default é a seção não receber a flag e portanto não poder
    revelar nada, nem por engano."""
    for fn in D.COM_REVEAL:
        assert fn in {f for _, f in D.SECOES}


# ------------------------------------------------- o que não pode virar linha
def test_rede_e_modelo_sai_como_faixa_de_pontos_e_nao_como_curva(con):
    _latencia(con)
    html = D.montar(con)
    assert "faixa" in html
    # A curva usa `<path d="M...L...">`; a faixa, só `<circle>`. Se aparecer um
    # path dentro da seção de rede e modelo, alguém ligou os pontos.
    trecho = html.split("rede e modelo", 1)[1].split("</div>", 1)[0]
    assert "<path" not in trecho


def test_nao_existe_funcao_que_desenhe_tendencia(con):
    fonte = (RAIZ / "tutor" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    for proibido in ("tendencia", "tendência", "trend"):
        # A palavra só pode aparecer em prosa que a PROÍBE, nunca como nome.
        for m in re.finditer(proibido, fonte, re.I):
            linha = fonte[:m.start()].count("\n") + 1
            texto = fonte.splitlines()[linha - 1]
            assert not texto.strip().startswith("def "), texto


# --------------------------------------------------------------- custo zero
def test_a_pagina_nao_pede_nada_pela_rede(con):
    html = D.montar(con)
    for proibido in ("<script", "http://", "https://", "@import", "src="):
        assert proibido not in html, proibido


# ------------------------------------------------------------------- o n
def test_n_pequeno_aparece_ao_lado_do_numero(con):
    assert 'class="n1">n=3<' in D._n_badge(3)
    assert "n=90" in D._n_badge(90)


def test_o_bloco_sem_denominador_nao_vira_zero_por_cento(con):
    """A asserção é sobre a SEÇÃO DE QUOTA, e passou a ser desde a Fase 5.

    Antes ela varria a página inteira, o que funcionava enquanto a quota era a
    única coisa em porcentagem. O bloco 4 acrescentou a violação de A, onde
    `0 de 8` **é** uma medida legítima de 0,0 % — nenhuma violação numa agenda
    de oito alvos. Manter a varredura global faria o teste proibir um número
    verdadeiro em outra seção, que é uma maneira ruim de proteger esta.

    O que ele continua travando é o que ele sempre quis travar: um bloco sem
    fala não vira `0,0 %` na quota.
    """
    con.execute("UPDATE session_turns SET text_live = '' WHERE session_id = 1")
    con.commit()
    quota = D._sec_quota(con)
    assert "sem denominador" in quota
    assert "0,0 %" not in quota


def test_a_parcela_nao_medida_aparece_nomeada_na_tela(con):
    _latencia(con)
    html = D.montar(con)
    assert "NÃO MEDIDA" in html
    assert "buffer_do_dispositivo" in html


def test_sessao_nao_avaliada_nao_conta_como_zero_erros(con):
    con.execute("INSERT INTO sessions (id, started_at, agenda, status) "
                "VALUES (2, '2026-08-07T11:00:00', '{}', 'completed')")
    con.commit()
    html = D.montar(con)
    assert "ninguém julgou" in html or "ninguém ter julgado" in html


# ------------------------------------------------------------ o banco real
@pytest.mark.skipif(not BANCO_REAL.exists(), reason="banco real ausente")
def test_a_pagina_do_banco_real_monta_e_continua_cega(tmp_path):
    import shutil
    copia = tmp_path / "c.db"
    shutil.copy(BANCO_REAL, copia)
    c = db.connect(copia)
    try:
        db.migrate(c, MIGR)
        html = D.montar(c)
        assert "CEGO" in html
    finally:
        c.close()


# --------------------------------------------- Fase 7, bloco 2.4: por bloco
def test_hesitacao_por_bloco_sai_marcada_NAO_CALIBRADO_ao_lado_da_sessao(con):
    """A linha `kind='sessao'` continua na tabela de sempre; as de bloco
    ganham tabela PRÓPRIA, com a ressalva explícita — sem piso, sem
    veredito."""
    for kind, n in (("sessao", 10), ("grammatik", 4), ("gespraech", 6)):
        con.execute(
            """INSERT INTO hesitation_metrics
                   (session_id, kind, n_pausas, mediana_ms, p90_ms,
                    fala_total_ms, n_falas, por_minuto_de_fala, config,
                    computed_at)
               VALUES (1, ?, ?, 200, 300, 60000, 5, 3.0, '{}', '2026-08-16')""",
            (kind, n))
    con.commit()
    html = D.montar(con)
    assert "POR BLOCO" in html and "NÃO CALIBRADO" in html
    assert "grammatik" in html and "gespraech" in html


def test_hesitacao_sem_bloco_nao_mostra_a_tabela_de_bloco(con):
    """Sessão de formato `livre` só tem a linha `sessao` — nada a mais."""
    con.execute(
        """INSERT INTO hesitation_metrics
               (session_id, kind, n_pausas, mediana_ms, p90_ms,
                fala_total_ms, n_falas, por_minuto_de_fala, config,
                computed_at)
           VALUES (1, 'sessao', 10, 200, 300, 60000, 5, 3.0, '{}',
                   '2026-08-16')""")
    con.commit()
    html = D.montar(con)
    assert "POR BLOCO" not in html


# -------------------------------------------------------------- ajudantes
def _latencia(con):
    con.execute("INSERT INTO latency_runs (id, session_id, backend, server_vad,"
                " keepalive_mixer, created_at) "
                "VALUES (1, 1, 'live', 1, 0, '2026-08-07')")
    for idx, (stop, srv, dev) in enumerate(
            [(1000, 2300, 2370), (20000, 24500, 24610)]):
        for stage, t in (("vad_user_stopped", stop),
                         ("vad_user_stopped_decided", stop + 280),
                         ("server_first_audio", srv),
                         ("server_first_text", srv),
                         ("device_first_audio", dev),
                         ("bot_stopped", dev + 5000)):
            con.execute("INSERT INTO latency_marks (run_id, cycle_idx, stage, "
                        "t_ms) VALUES (1, ?, ?, ?)", (idx, stage, t))
    con.commit()
