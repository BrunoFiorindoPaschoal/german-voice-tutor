"""`python -m tutor.cli.main` é como a GUI e o sandbox lançam a sessão.

Sem o `if __name__ == "__main__"` no fim de `cli/main.py` o subprocesso sai
com código 0 sem fazer nada — aconteceu no refactor de 2026-10-16.
"""

import subprocess
import sys


def test_python_m_tutor_cli_main_responde():
    r = subprocess.run([sys.executable, "-m", "tutor.cli.main", "--help"],
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0
    assert "session" in r.stdout and "sandbox" in r.stdout
