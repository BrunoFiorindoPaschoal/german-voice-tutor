"""Caminho no banco é relativo a ROOT — o banco roda em duas máquinas.

Ver `migrations/0067_caminhos_relativos.sql`.
"""

from __future__ import annotations

import pathlib
import sqlite3

from tutor.config import ROOT, caminho_do_banco, caminho_para_banco


def test_dentro_de_ROOT_grava_relativo_com_barra():
    p = ROOT / "data" / "sessions" / "00001" / "user_raw.wav"
    assert caminho_para_banco(p) == "data/sessions/00001/user_raw.wav"


def test_fora_de_ROOT_continua_absoluto(tmp_path):
    p = tmp_path / "u.wav"
    assert caminho_para_banco(p) == str(p)


def test_nulo_e_vazio_viram_None():
    assert caminho_para_banco(None) is None
    assert caminho_do_banco(None) is None
    assert caminho_do_banco("") is None


def test_ida_e_volta():
    p = ROOT / "data" / "sessions" / "00001" / "user_raw.wav"
    assert caminho_do_banco(caminho_para_banco(p)) == p


def test_linha_antiga_absoluta_continua_legivel(tmp_path):
    p = tmp_path / "x.wav"
    assert caminho_do_banco(str(p)) == p


def test_migration_0067_converte_qualquer_maquina():
    """Não conhece prefixo: casa pelo `\\Tutor\\data\\` das duas máquinas."""
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE sessions (id INTEGER, audio_path TEXT, transcript_path TEXT)")
    con.execute("CREATE TABLE asr_transcripts (id INTEGER, audio_path TEXT)")
    con.executemany("INSERT INTO sessions VALUES (?,?,?)", [
        (1, r"C:\Users\bhfpa\Desktop\Bruno\Tutor\data\sessions\00001\user_raw.wav",
            r"C:\Users\bhfpa\Desktop\Bruno\Tutor\data\sessions\00001\turns.json"),
        (2, r"C:\Users\Bruno\Desktop\Bruno\Tutor\data\sessions\00002\user_raw.wav", None),
        (3, r"C:\tmp\pytest\u.wav", None),
        (4, None, None),
    ])
    con.execute("INSERT INTO asr_transcripts VALUES (1, ?)",
                (r"C:\Users\Bruno\Desktop\Bruno\Tutor\data\sessions\00005\segments\seg000.wav",))
    sql = (ROOT / "migrations" / "0067_caminhos_relativos.sql").read_text(encoding="utf-8")
    con.executescript(sql)
    assert con.execute("SELECT audio_path, transcript_path FROM sessions ORDER BY id").fetchall() == [
        ("data/sessions/00001/user_raw.wav", "data/sessions/00001/turns.json"),
        ("data/sessions/00002/user_raw.wav", None),
        (r"C:\tmp\pytest\u.wav", None),
        (None, None),
    ]
    assert con.execute("SELECT audio_path FROM asr_transcripts").fetchone()[0] == \
        "data/sessions/00005/segments/seg000.wav"


def test_banco_real_nao_tem_caminho_absoluto_dentro_do_repo():
    """Depois da 0067, nenhuma linha do banco real aponta para uma máquina."""
    db = ROOT / "data" / "tutor.db"
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    for tabela, col in [("sessions", "audio_path"), ("sessions", "transcript_path"),
                        ("asr_transcripts", "audio_path")]:
        n = con.execute(
            f"SELECT count(*) FROM {tabela} WHERE {col} LIKE '_:\\%' "
            f"AND instr({col}, '\\Tutor\\data\\') > 0").fetchone()[0]
        assert n == 0, (tabela, col, n)
        faltando = [r for (r,) in con.execute(
            f"SELECT DISTINCT {col} FROM {tabela} WHERE {col} IS NOT NULL")
            if not pathlib.Path(caminho_do_banco(r)).exists()]
        assert faltando == [], (tabela, col, faltando[:3])
