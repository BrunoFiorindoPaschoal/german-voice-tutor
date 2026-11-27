"""F3.7 — o que os comandos de sessão mostram sem `--reveal`.

O risco que estes testes guardam não é de código: é a métrica-mestre. A agenda
é um par pergunta/resposta pronto (`die Tätigkeit` / `atividade`), e os alvos
não produzidos voltam à pauta em 7 dias. Lê-los antes de conversar faz a
coorte de 1 678 medir memória de curto prazo em vez de vocabulário ativo — foi
isso que produziu o segmento de recitação do F2.0.a.
"""

from __future__ import annotations

import pathlib
import re

import pytest
from typer.testing import CliRunner

from tutor.cli.session import app as session_app
from tutor.config import get_settings
from tutor.state.db import connect, migrate, now

LEMA = "Tätigkeit"
FALA_DA_TUTORA = "Und was machst du beruflich?"
NAO_FALADO = "Erzähl mir mehr davon."


@pytest.fixture()
def banco(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    get_settings.cache_clear()
    con = connect(tmp_path / "t.db")
    migrate(con, pathlib.Path("migrations"))
    sid = con.execute(
        "INSERT INTO sessions (started_at, agenda, status, duration_s) "
        "VALUES (?, '{}', 'completed', 900)", (now(),)).lastrowid
    con.execute(
        "INSERT INTO session_targets (session_id, note_id, position, "
        "source_list, lemma_at_plan, artikel_at_plan, elicited, produced, "
        "created_at) VALUES (?, 42, 1, 'cohort', ?, 'die', 1, 0, ?)",
        (sid, LEMA, now()))
    con.execute(
        "INSERT INTO session_turns (session_id, idx, speaker, text_live, "
        "interrompida, audio_reproduzido_ms, audio_recebido_ms, "
        "texto_nao_falado, created_at) VALUES (?,0,'tutor',?,1,1200,3000,?,?)",
        (sid, FALA_DA_TUTORA, NAO_FALADO, now()))
    con.commit()
    yield sid
    get_settings.cache_clear()


#: Sequências de escape ANSI. O `rich` decide colorir no `Console()` de módulo,
#: lendo `FORCE_COLOR` no import — mudar o ambiente na hora do `invoke` já é
#: tarde. E colorido ele parte a frase no meio: `\x1b[1m` entre «1» e «turnos».
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _show(sid: int, *args) -> str:
    """A saída do comando SEM cor e sem quebra de linha por largura.

    Um teste que só passa quando o terminal não colore é um teste que mede o
    terminal. O harness de automação exporta `FORCE_COLOR=3` e o do Bruno
    não, e por seis dias o mesmo commit foi verde num e vermelho no outro —
    que é a versão de suíte de «não deu erro não é evidência de nada».

    `COLUMNS` entra pelo mesmo motivo: a 80 colunas o `rich` quebra a linha no
    meio da frase procurada, e a falha teria a mesma cara.
    """
    r = CliRunner(env={"COLUMNS": "200"}).invoke(
        session_app, ["show", str(sid), *args])
    assert r.exit_code == 0, r.output
    return _ANSI.sub("", r.output)


# --------------------------------------------------------------- o que ESCONDE

def test_sem_reveal_o_LEMA_nao_aparece(banco):
    """O alvo não produzido volta em 7 dias. Lê-lo aqui é ver a prova antes."""
    assert LEMA not in _show(banco)


def test_sem_reveal_o_TEXTO_DO_TURNO_nao_aparece(banco):
    """A fala da tutora carrega os alvos em contexto — vazamento igual."""
    saida = _show(banco)
    assert "beruflich" not in saida
    assert "palavras" in saida


def test_sem_reveal_o_texto_NAO_FALADO_tambem_nao_aparece(banco):
    """Ele é mais texto em alemão. Ser não falado não o torna inofensivo."""
    assert "Erzähl" not in _show(banco)


# --------------------------------------------------------------- o que MOSTRA

def test_com_reveal_tudo_aparece(banco):
    saida = _show(banco, "--reveal")
    assert "beruflich" in saida
    assert "Erzähl" in saida


def test_o_CORTE_do_C_F3_7_aparece_sem_reveal(banco):
    """Que houve corte e em que ponto é forma. Só o texto cortado é conteúdo."""
    saida = _show(banco)
    assert "barge-in" in saida
    assert "1200" in saida
    assert "3000" in saida


def test_o_total_de_cortes_sai_na_sessao(banco):
    assert "1 turnos cortados por barge-in" in _show(banco)


# ------------------------------------------------------------- os outros dois

def test_o_list_NAO_imprime_alemao(banco):
    """Por isso ele não tem `--reveal`: uma flag que não esconde nada tornaria
    as outras duas decorativas."""
    r = CliRunner().invoke(session_app, ["list"])
    assert r.exit_code == 0, r.output
    assert LEMA not in r.output
    assert "beruflich" not in r.output


def test_o_list_conta_os_cortes(banco):
    r = CliRunner().invoke(session_app, ["list"])
    assert r.exit_code == 0, r.output
    assert "cortes" in r.output
