"""F3.5 — hesitação intra-turno. Confiança sintética; o modelo não roda aqui.

A segmentação é onde mora o erro possível, e ela é aritmética pura sobre um
array de confiança. Testá-la com áudio real testaria o Silero, que não é nosso
— e escondaria o único bug que este módulo pode ter: contar como hesitação um
vão que na verdade é troca de turno.
"""

from __future__ import annotations

import math

import pytest

from tutor.session import hesitation as hz

FRAME_MS = 32.0          # 512 quadros a 16 kHz
CONF = 0.6
START = 0.20             # ~6 quadros
STOP = 0.28              # ~9 quadros


def _conf(padrao: str) -> list[float]:
    """`#` = fala, `.` = silêncio. Um caractere por quadro de 32 ms."""
    return [0.9 if c == "#" else 0.0 for c in padrao]


def _seg(padrao: str, stop_secs: float = STOP) -> list[tuple[int, int]]:
    return hz.segmentar(_conf(padrao), FRAME_MS, confidence=CONF,
                        start_secs=START, stop_secs=stop_secs)


# ------------------------------------------------------------- a segmentação

def test_fala_continua_vira_UMA_fala():
    assert len(_seg("#" * 40 + "." * 20)) == 1


def test_silencio_puro_nao_vira_fala():
    assert _seg("." * 40) == []


def test_rajada_curta_demais_NAO_abre_fala():
    """Menos que `start_secs` de fala é ruído, e o VAD ao vivo pensa igual."""
    assert _seg("#" * 3 + "." * 40) == []


def test_o_stop_MENOR_parte_o_que_o_maior_nao_parte():
    """É o mecanismo inteiro da medida, num teste só.

    Um vão de 6 quadros (~192 ms) fica entre os dois limiares: a passada fina
    (stop 150 ms ≈ 5 quadros) o vê, a grossa (280 ms ≈ 9 quadros) não.
    """
    padrao = "#" * 20 + "." * 6 + "#" * 20 + "." * 20
    assert len(_seg(padrao, STOP)) == 1
    assert len(_seg(padrao, 0.150)) == 2


def test_o_desconto_de_start_e_stop_e_aplicado():
    """Sem descontar, todo limite sai deslocado por start+stop (~480 ms).

    A fala começa no quadro 10 e o VAD só confirma em 10+start. O limite
    reportado tem de ser 10, não 16.
    """
    (ini, _), = _seg("." * 10 + "#" * 30 + "." * 20)
    assert ini == pytest.approx(10 * FRAME_MS, abs=FRAME_MS)


def test_fala_aberta_no_fim_do_arquivo_NAO_some():
    """Ctrl+C no meio de uma frase. Sem isto, a última fala desaparecia."""
    assert len(_seg("." * 10 + "#" * 30)) == 1


# ---------------------------------------------------- o que é e o que não é

def test_pausa_ENTRE_falas_nao_conta_como_hesitacao():
    """O caso que faria a métrica dobrar a contagem de outra métrica.

    Um vão maior que `stop_secs` parte as DUAS passadas: ele é silêncio entre
    turnos e já está em `mean_inter_turn_silence_ms`. Contá-lo aqui somaria a
    mesma pausa em duas métricas de nomes diferentes.
    """
    grossas = [(0, 1000), (2000, 3000)]
    finas = [(0, 1000), (2000, 3000)]
    assert hz.pausas_internas(grossas, finas) == []


def test_pausa_DENTRO_da_fala_conta_e_sabe_de_qual_fala():
    grossas = [(0, 3000)]
    finas = [(0, 1000), (1200, 3000)]
    (p,) = hz.pausas_internas(grossas, finas)
    assert p.inicio_ms == 1000 and p.fim_ms == 1200
    assert p.duracao_ms == 200
    assert p.dentro_de == 0


def test_pausas_de_falas_diferentes_nao_se_misturam():
    grossas = [(0, 3000), (5000, 8000)]
    finas = [(0, 1000), (1200, 3000), (5000, 6000), (6300, 8000)]
    ps = hz.pausas_internas(grossas, finas)
    assert [p.dentro_de for p in ps] == [0, 1]
    assert [p.duracao_ms for p in ps] == [200, 300]


# ------------------------------------------------------------- o contrato

def test_min_ms_maior_que_stop_secs_LEVANTA():
    """A faixa ficaria vazia, e um zero silencioso pareceria "sem hesitação"."""
    with pytest.raises(ValueError) as e:
        hz.medir(None, None, session_id=1, confidence=CONF, start_secs=START,
                 stop_secs=0.28, min_ms=300)
    assert "intra-turno" in str(e.value)


def test_a_taxa_usa_tempo_de_FALA_e_nao_de_parede():
    h = hz.Hesitacao(
        session_id=1, n_falas=2, fala_total_ms=60000,
        pausas=[hz.Pausa(0, 200, 0), hz.Pausa(500, 700, 0)],
        frame_ms=FRAME_MS, confidence=CONF, start_secs=START, stop_secs=STOP,
        min_ms=150)
    assert h.por_minuto_de_fala == pytest.approx(2.0)


def test_sem_fala_a_taxa_e_None_e_nao_zero():
    """Zero diria "não hesitou". `None` diz "não dá para saber"."""
    h = hz.Hesitacao(session_id=1, n_falas=0, fala_total_ms=0, pausas=[],
                     frame_ms=FRAME_MS, confidence=CONF, start_secs=START,
                     stop_secs=STOP, min_ms=150)
    assert h.por_minuto_de_fala is None


def test_a_config_declara_o_piso_e_o_que_NAO_e_calibrado():
    """C-9: um limiar não medido não pode sair da tabela parecendo medido."""
    h = hz.Hesitacao(session_id=1, n_falas=1, fala_total_ms=1000, pausas=[],
                     frame_ms=FRAME_MS, confidence=CONF, start_secs=START,
                     stop_secs=STOP, min_ms=150)
    cfg = h.config()
    assert cfg["piso_ms"] == 150
    assert "min_ms_fino" in cfg["NAO_CALIBRADO"]
    assert "filler_ratio" in cfg["mede"]
    assert cfg["teto"].startswith("NÃO HÁ")


# ------------------------- o teto que eu declarei e a sessão 7 refutou

def test_um_BLIP_de_voz_produz_pausa_MAIOR_que_stop_secs():
    """O caso que derrubou a minha declaração de teto, em forma de teste.

    A passada grossa só fecha depois de 9 quadros CONSECUTIVOS abaixo do
    limiar. Um blip de 3 quadros de voz no meio de um vão longo zera esse
    contador — a fala grossa continua aberta — e é curto demais para reabrir a
    passada fina, que exige 6 quadros acima. Resultado: um vão de 15 quadros
    (480 ms) DENTRO de uma fala, muito acima dos 280 ms de `stop_secs`.

    Medido de verdade na sessão 7: 4 das 28 pausas passam de `stop_secs`, com
    máximas de 480 e 544 ms. O teto que a primeira versão deste módulo
    declarava não existe.
    """
    padrao = "#" * 20 + "." * 6 + "###" + "." * 6 + "#" * 20 + "." * 20
    grossas = _seg(padrao, STOP)
    finas = _seg(padrao, 0.150)

    assert len(grossas) == 1, "o blip mantém a fala grossa aberta"
    ps = hz.pausas_internas(grossas, finas)
    assert len(ps) == 1
    assert ps[0].duracao_ms > STOP * 1000


def test_a_maxima_e_a_contagem_acima_do_teto_saem_no_resultado():
    """Sem teto teórico, o máximo observado é o que diz até onde a métrica foi."""
    h = hz.Hesitacao(
        session_id=1, n_falas=1, fala_total_ms=60000,
        pausas=[hz.Pausa(0, 160, 0), hz.Pausa(1000, 1544, 0)],
        frame_ms=FRAME_MS, confidence=CONF, start_secs=START, stop_secs=STOP,
        min_ms=150)
    assert h.maxima_ms == 544
    assert h.acima_do_stop_secs == 1


# ------------------------------------------------------------ ida e volta

def test_recalcular_SUBSTITUI_em_vez_de_empilhar(tmp_path):
    """O oposto do `produced` (C-15), e de propósito.

    `produced` é veredito sobre o aluno e não pode encolher. Isto é medida
    sobre um arquivo que não muda; duas linhas com limiares diferentes só
    serviriam para alguém citar a mais favorável.
    """
    import pathlib

    from tutor.state.db import connect, migrate, now

    con = connect(tmp_path / "t.db")
    migrate(con, pathlib.Path("migrations"))
    sid = con.execute("INSERT INTO sessions (started_at, agenda, status) "
                      "VALUES (?,'{}','completed')", (now(),)).lastrowid

    for min_ms, n in ((150, 3), (200, 1)):
        hz.salvar(con, hz.Hesitacao(
            session_id=sid, n_falas=2, fala_total_ms=60000,
            pausas=[hz.Pausa(i * 1000, i * 1000 + 200, 0) for i in range(n)],
            frame_ms=FRAME_MS, confidence=CONF, start_secs=START,
            stop_secs=STOP, min_ms=min_ms))

    linhas = con.execute(
        "SELECT n_pausas, config FROM hesitation_metrics WHERE session_id=?",
        (sid,)).fetchall()
    assert len(linhas) == 1
    assert linhas[0]["n_pausas"] == 1
    assert '"min_ms_fino": 200' in linhas[0]["config"]


def test_quadros_por_ms_batem_com_a_grade_do_silero():
    """512 quadros a 16 kHz são 32 ms. Se isso mudar, a faixa medida muda."""
    assert math.isclose(512 / 16000 * 1000, FRAME_MS)


# --------------------------- Fase 7, bloco 2.2: `scripts/backfill_hesitation`
def test_pendentes_pega_sessao_reconstruida_do_canal_por_ter_audio(tmp_path):
    """A 16 e a 17 são `completed`, sem `vad_segments` — mas TÊM áudio, e
    hesitação mede do WAV direto, não de `vad_segments`. O filtro certo é
    `audio_path IS NOT NULL`, não `status='evaluated'`."""
    import pathlib
    import sys

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent
                           / "scripts"))
    import backfill_hesitation as BH

    from tutor.state.db import connect, migrate, now

    con = connect(tmp_path / "t.db")
    migrate(con, pathlib.Path("migrations"))

    con.execute(
        "INSERT INTO sessions (id, started_at, agenda, status, audio_path) "
        "VALUES (1, ?, '{}', 'evaluated', 'a.wav')", (now(),))
    con.execute(
        "INSERT INTO sessions (id, started_at, agenda, status, audio_path) "
        "VALUES (2, ?, '{}', 'completed', 'b.wav')", (now(),))
    con.execute(
        "INSERT INTO sessions (id, started_at, agenda, status, audio_path) "
        "VALUES (3, ?, '{}', 'aborted', NULL)", (now(),))
    con.execute(
        """INSERT INTO hesitation_metrics
               (session_id, n_pausas, mediana_ms, p90_ms, fala_total_ms,
                n_falas, por_minuto_de_fala, config, computed_at)
           VALUES (1, 0, NULL, NULL, 0, 0, NULL, '{}', ?)""", (now(),))
    con.commit()

    assert BH._pendentes(con) == [2]


# ------------------------------------------- Fase 7, bloco 2.3: por bloco
def test_medir_de_confiancas_recorta_pela_janela_sem_rodar_o_modelo_de_novo():
    """A MESMA passada (o array `conf`) fatiada em duas janelas tem de achar
    só a pausa que cai dentro de cada uma — é a garantia de que fatiar não
    embaralha os quadros."""
    # O padrão de `test_o_stop_MENOR_parte_o_que_o_maior_nao_parte`, repetido
    # duas vezes: uma pausa de 6 quadros (a fina vê, a grossa não) por bloco,
    # separadas por 20 quadros de silêncio real (fecha as duas passadas).
    repeticao = "#" * 20 + "." * 6 + "#" * 20 + "." * 20
    padrao = repeticao * 2
    conf = _conf(padrao)
    meio = len(repeticao)

    a = hz.medir_de_confiancas(
        conf, FRAME_MS, session_id=1, kind="bloco_a",
        janela_ms=(0, meio * FRAME_MS),
        confidence=CONF, start_secs=START, stop_secs=STOP, min_ms=150)
    b = hz.medir_de_confiancas(
        conf, FRAME_MS, session_id=1, kind="bloco_b",
        janela_ms=(meio * FRAME_MS, None),
        confidence=CONF, start_secs=START, stop_secs=STOP, min_ms=150)

    assert a.kind == "bloco_a" and b.kind == "bloco_b"
    assert a.n == 1 and b.n == 1


def test_kind_default_e_sessao_quando_ninguem_passa():
    h = hz.Hesitacao(session_id=1, n_falas=0, fala_total_ms=0, pausas=[],
                     frame_ms=FRAME_MS, confidence=CONF, start_secs=START,
                     stop_secs=STOP, min_ms=150)
    assert h.kind == "sessao"


def test_salvar_por_kind_nao_apaga_os_outros_kinds_da_mesma_sessao(tmp_path):
    """A PK virou `(session_id, kind)` — gravar `grammatik` não pode fazer
    `REPLACE` sobre a linha `sessao`, nem vice-versa."""
    import pathlib

    from tutor.state.db import connect, migrate, now

    con = connect(tmp_path / "t.db")
    migrate(con, pathlib.Path("migrations"))
    sid = con.execute("INSERT INTO sessions (started_at, agenda, status) "
                      "VALUES (?,'{}','completed')", (now(),)).lastrowid

    for kind in ("sessao", "grammatik", "gespraech"):
        hz.salvar(con, hz.Hesitacao(
            session_id=sid, kind=kind, n_falas=1, fala_total_ms=1000,
            pausas=[], frame_ms=FRAME_MS, confidence=CONF, start_secs=START,
            stop_secs=STOP, min_ms=150))

    linhas = con.execute(
        "SELECT kind FROM hesitation_metrics WHERE session_id=? ORDER BY kind",
        (sid,)).fetchall()
    assert [r["kind"] for r in linhas] == ["gespraech", "grammatik", "sessao"]
