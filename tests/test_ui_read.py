"""Bloco 9 — C-F4-1 como varredura, e não como promessa.

O teste que importa é `test_a_camada_de_ui_nao_le_tabela_nenhuma`: ele lê o
CÓDIGO-FONTE de `tutor/ui/`, extrai todo `FROM x` e `JOIN x` de dentro de string
de SQL, e exige que cada `x` seja uma view que existe no banco migrado. Uma
lista de queries conferida à mão passaria a mentir no dia em que alguém
acrescentasse a décima query — que é o dia em que o contrato precisaria pegar.
"""

from __future__ import annotations

import ast
import pathlib
import re

import pytest

from tutor.session import latency as L
from tutor.session import quota as Q
from tutor.state import db
from tutor.ui import read

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGR = RAIZ / "migrations"
UI = RAIZ / "tutor" / "ui"
BANCO_REAL = RAIZ / "data" / "tutor.db"

#: `FROM x` / `JOIN x`, ignorando subquery (`FROM (`) e CTE aberto por `WITH`.
_FONTE = re.compile(r"\b(?:from|join)\s+([a-z_][a-z0-9_]*)", re.I)


def _docstrings(arvore: ast.Module) -> set[int]:
    """Os nós de docstring, por `id`. Prosa que fale de `FROM latency_marks`
    não é query, e um teste que confundisse os dois seria um teste que obriga a
    não escrever a documentação que este projeto inteiro depende de ter."""
    ids = set()
    for no in ast.walk(arvore):
        if isinstance(no, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef,
                           ast.ClassDef)) and no.body:
            p = no.body[0]
            if isinstance(p, ast.Expr) and isinstance(p.value, ast.Constant) \
                    and isinstance(p.value.value, str):
                ids.add(id(p.value))
    return ids


def _fontes_lidas(caminho: pathlib.Path) -> set[str]:
    arvore = ast.parse(caminho.read_text(encoding="utf-8"))
    docs = _docstrings(arvore)
    nomes: set[str] = set()
    for no in ast.walk(arvore):
        if not (isinstance(no, ast.Constant) and isinstance(no.value, str)):
            continue
        if id(no) in docs or "select" not in no.value.lower():
            continue
        nomes |= {m.lower() for m in _FONTE.findall(no.value)}
    return nomes


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def _views(c) -> set[str]:
    return {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='view'")}


# ------------------------------------------------------------------- C-F4-1
def test_a_camada_de_ui_nao_le_tabela_nenhuma(con):
    views = _views(con)
    for arquivo in sorted(UI.glob("*.py")):
        for nome in _fontes_lidas(arquivo):
            assert nome in views, (
                f"{arquivo.name} lê `{nome}`, que não é view. C-F4-1: a UI lê "
                f"view. Se o dado não existe em view, a view é que falta — e é "
                f"nela que moram denominador, monotonicidade e legenda.")


def test_a_varredura_pegaria_uma_tabela_se_alguem_escrevesse(con, tmp_path):
    """O teste acima só vale se souber falhar. Este é o controle dele."""
    isca = tmp_path / "tela_ruim.py"
    isca.write_text(
        'def f(con):\n'
        '    return con.execute("SELECT * FROM latency_marks")\n',
        encoding="utf-8")
    assert _fontes_lidas(isca) == {"latency_marks"}
    assert "latency_marks" not in _views(con)


def test_prosa_que_cita_tabela_nao_e_confundida_com_query(tmp_path):
    isca = tmp_path / "com_prosa.py"
    isca.write_text(
        '"""Esta tela NÃO pode fazer SELECT ... FROM latency_marks."""\n'
        'def f(con):\n'
        '    """Nem daqui: SELECT x FROM error_events."""\n'
        '    return con.execute("SELECT * FROM v_eixos")\n',
        encoding="utf-8")
    assert _fontes_lidas(isca) == {"v_eixos"}


# ------------------------------------------------------------------- C-F4-4
def test_a_memoria_nasce_cega(con):
    from tutor.memory import resumo
    _sessao_com_alvo(con)
    resumo.gravar(con, 1, resumo.Resumo(detalhado="Er arbeitet an einem Tutor.",
                                        kurz="k", linha="l", dossie="Tutor-Dossier"), "m")
    cego = read.memoria(con)
    assert cego["dossie"] == read.OCULTO and cego["sessoes"][0]["texto"] == read.OCULTO
    aberto = read.memoria(con, reveal=True)
    assert "Tutor" in aberto["sessoes"][0]["texto"] and aberto["dossie"] == "Tutor-Dossier"


def test_nenhuma_funcao_de_leitura_revela_alemao_por_default(con):
    """Varredura da assinatura: toda função que aceita `reveal` tem de tê-lo
    como `False`. Um default `True` seria invisível na revisão."""
    import inspect
    for nome, fn in vars(read).items():
        if not callable(fn) or not hasattr(fn, "__code__"):
            continue
        p = inspect.signature(fn).parameters.get("reveal")
        if p is not None:
            assert p.default is False, nome


# --------------------------------------------------- as duas contas em duplicata
def test_a_view_de_latencia_concorda_com_o_derivador_em_python(con):
    """`latency.py` deriva os deltas em Python; a view os deriva em SQL. As
    duas existem, então há uma maneira de divergirem — e é esta que impede."""
    _run_de_latencia(con)
    cic = L.ciclos(con, 1)
    py = {d.nome: sorted(d.valores) for d in L.distribuicoes(cic)}
    sql = {d.nome: sorted(d.valores) for d in read.latencia(con, 1) if d.medido}
    for nome, vals in py.items():
        assert sql[nome] == vals, nome


def test_a_mediana_da_ui_e_a_mesma_do_latency(con):
    _run_de_latencia(con)
    cic = L.ciclos(con, 1)
    py = {d.nome: (d.mediana, d.p90) for d in L.distribuicoes(cic)}
    for d in read.latencia(con, 1):
        if d.medido:
            assert (d.mediana, d.p90) == py[d.nome], d.nome


def test_a_quota_em_python_e_a_quota_da_view_sao_a_mesma_conta(con):
    """Desde o bloco 9 `quota.por_bloco` LÊ a view, então este teste verifica
    que a leitura não perdeu nada pelo caminho — e continua valendo se alguém
    reintroduzir a conta em Python."""
    _sessao_com_alvo(con)
    con.execute("INSERT INTO session_turns (session_id, idx, speaker, text_live,"
                " started_ms, created_at) VALUES (1,0,'tutor','a b c',0,'t')")
    con.execute("INSERT INTO session_turns (session_id, idx, speaker, text_live,"
                " started_ms, created_at) VALUES (1,1,'user','d e',10,'t')")
    py = Q.por_bloco(con, 1)
    ui = read.quota(con, 1)
    assert len(py) == len(ui) == 1
    assert (py[0].palavras_bruno, py[0].palavras_tutora) == (2, 3)
    assert ui[0]["palavras_bruno"] == 2 and ui[0]["pct"] == pytest.approx(40.0)


# --------------------------------------------- o que a §2 proibiu agregar
def test_nao_existe_funcao_que_agregue_rede_e_modelo_entre_rodadas(con):
    """A ausência é o ponto: nenhuma assinatura aqui aceita uma lista de runs
    de `rede_e_modelo`, porque juntar rodadas é o passo anterior a plotar
    tendência, e a variância não está caracterizada."""
    import inspect
    fn = read.rede_e_modelo
    assert list(inspect.signature(fn).parameters) == ["con", "run_id"]


def test_a_parcela_nao_medida_sai_como_etapa_e_nao_como_ausencia(con):
    _run_de_latencia(con)
    etapas = {d.nome: d for d in read.latencia(con, 1)}
    nm = [d for d in etapas.values() if not d.medido]
    assert len(nm) == 1
    assert "NAO_MEDIDO" in nm[0].nome
    assert nm[0].n == 0 and nm[0].mediana is None


def test_toda_medida_carrega_o_seu_n(con):
    """Não há caminho que devolva o número sem o n. `n=1 na tela` (bloco 10)
    depende disto ser estrutural e não lembrança de quem desenha a tela."""
    m = read.Medida(nome="x", valor=1.0, n=1)
    assert m.n_pequeno is True
    assert read.Medida(nome="x", valor=1.0, n=9).n_pequeno is False


# ------------------------------------------------------------- o banco real
@pytest.mark.skipif(not BANCO_REAL.exists(), reason="banco real ausente")
def test_no_banco_real_a_view_de_rede_e_modelo_devolve_linha():
    """A falha silenciosa nº 11 foi exatamente esta view devolvendo zero linhas
    sem erro, com os testes do bloco 8 verdes porque só olhavam nomes de
    coluna. Este teste olha o dado."""
    import shutil
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        copia = pathlib.Path(d) / "c.db"
        shutil.copy(BANCO_REAL, copia)
        c = db.connect(copia)
        try:
            db.migrate(c, MIGR)
            runs = read.runs_de_latencia(c)
            assert runs, "não há rodada de latência no banco real"
            for r in runs:
                assert read.rede_e_modelo(c, r).n > 0, f"run {r} sem rede_e_modelo"
        finally:
            # Windows não apaga arquivo aberto, e o WAL mantém `-wal`/`-shm`
            # abertos junto. Sem isto o teste passa e a limpeza estoura depois.
            c.close()


# ------------------------------------------------------------------ ajudantes
def _sessao_com_alvo(con):
    con.execute(
        "INSERT INTO sessions (id, started_at, agenda, status) "
        "VALUES (1, '2026-08-07T00:00:00', '{}', 'completed')")
    con.execute(
        """INSERT INTO session_targets (session_id, note_id, position,
               source_list, lemma_at_plan, created_at)
           VALUES (1, 111, 0, 'cohort', 'Zuversicht', '2026-08-07')""")


def _run_de_latencia(con):
    _sessao_com_alvo(con)
    con.execute(
        "INSERT INTO latency_runs (id, session_id, backend, server_vad, "
        "keepalive_mixer, created_at) VALUES (1, 1, 'live', 1, 0, '2026-08-07')")
    marcas = [
        (0, "vad_user_stopped", 1000), (0, "vad_user_stopped_decided", 1280),
        (0, "server_first_audio", 2300), (0, "server_first_text", 2300),
        (0, "device_first_audio", 2370), (0, "bot_stopped", 9000),
        (1, "vad_user_stopped", 20000), (1, "vad_user_stopped_decided", 20280),
        (1, "server_first_audio", 24500), (1, "server_first_text", 24502),
        (1, "device_first_audio", 24610), (1, "bot_stopped", 31000),
        # Um ciclo sem `vad_user_stopped`: a tutora falando sozinha na abertura.
        # Ele some das etapas ancoradas nele e continua nas outras.
        (2, "server_first_audio", 40000), (2, "device_first_audio", 40080),
        (2, "server_first_text", 40000), (2, "bot_stopped", 46000),
    ]
    for idx, stage, t in marcas:
        con.execute(
            "INSERT INTO latency_marks (run_id, cycle_idx, stage, t_ms) "
            "VALUES (1, ?, ?, ?)", (idx, stage, t))
