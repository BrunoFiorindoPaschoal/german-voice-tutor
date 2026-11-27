"""Redesign da GUI, Fase 3: a prática por texto (`tutor sandbox` pela GUI).

O subprocesso é trocado em todos os testes: um `say` de verdade gasta a cota
da Live. O que se prova é a ponte (rota → comando → texto da tutora) e as
recusas; que a tutora responde bem é assunto do swarm.
"""

from __future__ import annotations

import json
import subprocess
import threading
import urllib.request

import pytest

from tutor.cli import sandbox as sb
from tutor.ui import app, servidor

SAIDA_SAY = ("\r\n--- tutora (turno 3) ---\r\nSchön! Kleine Korrektur: „ich bin "
             "gegangen\" – Perfekt mit sein.\r\nWohin?\r\n---\r\n")


class _Run:
    """`subprocess.run` falso: grava os comandos e devolve uma saída fixa."""

    def __init__(self, saida: str = SAIDA_SAY, codigo: int = 0):
        self.saida, self.codigo, self.chamadas = saida, codigo, []

    def __call__(self, cmd, **kw):
        self.chamadas.append(cmd)
        return subprocess.CompletedProcess(cmd, self.codigo,
                                           self.saida.encode("utf-8"), b"")


@pytest.fixture(autouse=True)
def sem_aula():
    servidor._PROCESSO["popen"] = None
    yield
    servidor._PROCESSO["popen"] = None


@pytest.fixture()
def run(monkeypatch):
    r = _Run()
    monkeypatch.setattr(subprocess, "run", r)
    return r


def test_le_a_fala_da_tutora_da_saida_do_cli_com_crlf(run, monkeypatch):
    monkeypatch.setattr(sb, "pratica_ativa", lambda: True)
    r = servidor.pratica_falar("Ich bin nach Hause gegangen.")
    assert r["ok"] is True
    assert r["texto"].startswith("Schön! Kleine Korrektur:")
    assert r["texto"].endswith("Wohin?")
    assert run.chamadas[0][-2:] == ["say", "Ich bin nach Hause gegangen."]


def test_falar_NAO_reenvia_quando_a_tutora_nao_responde(monkeypatch):
    """Repetir gastaria a cota duas vezes: uma tentativa, e a tela diz."""
    r = _Run(saida="Traceback...\nTimeoutError", codigo=1)
    monkeypatch.setattr(subprocess, "run", r)
    monkeypatch.setattr(sb, "pratica_ativa", lambda: True)
    res = servidor.pratica_falar("Hallo")
    assert res["ok"] is False and "didn't answer" in res["erro"]
    assert len(r.chamadas) == 1


def test_iniciar_RECUSA_durante_uma_aula_de_voz(run):
    class _Vivo:
        pid = 1
        def poll(self):
            return None
    servidor._PROCESSO["popen"] = _Vivo()
    res = servidor.pratica_iniciar("livre")
    assert res["ok"] is False and "voice lesson" in res["erro"]
    assert not run.chamadas


def test_iniciar_semeia_uma_vez_e_passa_a_flag_do_modo(run, monkeypatch,
                                                       tmp_path):
    monkeypatch.setattr(sb, "pratica_ativa", lambda: False)
    monkeypatch.setattr(sb, "_db_path", lambda: tmp_path / "nao-existe.db")
    res = servidor.pratica_iniciar("missao")
    assert res["ok"] is True
    assert [c[4:] for c in run.chamadas] == [["seed"],
                                             ["start", "--sim", "--missao"]]


def test_iniciar_recusa_modo_desconhecido_e_conversa_ja_aberta(run,
                                                               monkeypatch):
    assert "Unknown" in servidor.pratica_iniciar("drill")["erro"]
    monkeypatch.setattr(sb, "pratica_ativa", lambda: True)
    assert "already open" in servidor.pratica_iniciar("livre")["erro"]
    assert not run.chamadas


def test_falar_e_encerrar_sem_conversa_aberta_sao_recusados(run, monkeypatch):
    monkeypatch.setattr(sb, "pratica_ativa", lambda: False)
    assert servidor.pratica_falar("Hallo")["ok"] is False
    assert servidor.pratica_encerrar()["ok"] is False
    assert servidor.pratica_falar("   ")["erro"] == "Type something first."
    assert not run.chamadas


def test_as_rotas_respondem_json(run, monkeypatch, tmp_path):
    monkeypatch.setattr(sb, "pratica_ativa", lambda: True)
    srv = servidor.montar_servidor(tmp_path / "t.db", porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://{servidor.HOST}:{srv.server_address[1]}"
    try:
        req = urllib.request.Request(
            base + "/pratica/falar", method="POST",
            data="texto=Guten%20Tag".encode())
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read())
        assert d["ok"] is True and "Wohin?" in d["texto"]
        with urllib.request.urlopen(base + "/api/pratica", timeout=20) as r:
            assert json.loads(r.read())["ativa"] is True
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_pagina_avisa_da_cota_e_bloqueia_com_aula_rodando():
    class _Vivo:
        pid = 1
        def poll(self):
            return None
    livre = app.pagina_pratica(None, True)
    assert "free quota" in livre and "data-formato=" in livre
    assert " disabled" not in livre.split('class="modos"')[1][:2000]
    servidor._PROCESSO["popen"] = _Vivo()
    ocupada = app.pagina_pratica(None, True)
    assert ocupada.split('class="modos"')[1].count(" disabled") == 3
