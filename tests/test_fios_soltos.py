"""Fio solto novo quebra a suíte — o teste que a Fase 4 não tinha.

Três vezes o mesmo defeito, e nas três ele foi achado por acidente meses depois:

* `gramatica.autoavaliar()` — Fase 4, sem chamador. O eixo de calibração
  parecia «0/0 por falta de sessão» e era 0/0 para sempre.
* `facts.para_revisitar()` — o prompt nunca recebia `fatos`. A memória inteira
  fora do caminho (F5.3.4).
* `reafirmar()`, `registrar_pergunta()`, `desmentir()` — a camada do C-F4-6.
  Não era eixo vazio, era um LAÇO: nada saía de `provisorio`, e a tutora
  refaria a mesma pergunta em toda sessão para sempre (F5.17).

Os três tinham teste de unidade **verde**. Um teste de unidade não distingue
«funciona» de «é alcançável», e a segunda coisa é a que faltava.

Este arquivo transforma a próxima descoberta em aviso: acrescentar função
pública sem chamador e sem declará-la morta faz a suíte falhar na mesma hora.
"""

from __future__ import annotations

import importlib.util
import pathlib

import pytest

RAIZ = pathlib.Path(__file__).resolve().parent.parent


def _modulo():
    """Carrega `scripts/fios_soltos.py` por caminho.

    `scripts/` não é pacote e o `--import-mode=importlib` mantém a raiz fora do
    `sys.path` (é o nltk que exige, ver o `pyproject.toml`).
    """
    spec = importlib.util.spec_from_file_location(
        "fios_soltos", RAIZ / "scripts" / "fios_soltos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def fios():
    return _modulo()


def test_nenhuma_funcao_publica_sem_chamador_e_sem_declaracao(fios):
    """O teste inteiro, em uma linha de asserção.

    Falhar aqui tem duas saídas legítimas — ligar a função ou declará-la morta
    com o motivo. A que não é legítima é ela ficar no repositório sem ninguém
    ter olhado, que foi o que aconteceu três vezes.
    """
    soltas = [(m, n, l) for m, n, l in fios.varrer()
              if n not in fios.MORTAS_DE_PROPOSITO]
    assert not soltas, (
        "função pública sem chamador e não declarada:\n  "
        + "\n  ".join(f"{m}:{l}  {n}()" for m, n, l in soltas)
        + "\n\nOu ligue, ou acrescente a MORTAS_DE_PROPOSITO com o motivo.")


def test_a_varredura_PEGA_um_fio_solto_de_verdade(fios, tmp_path, monkeypatch):
    """Sem isto, o teste acima passaria por não achar nada — inclusive se a
    varredura estivesse quebrada. É a diferença entre «não há» e «não olhei»,
    que é o assunto do arquivo."""
    raiz = tmp_path
    (raiz / "tutor").mkdir()
    (raiz / "scripts").mkdir()
    (raiz / "tutor" / "m.py").write_text(
        "def usada():\n    return 1\n\n\n"
        "def ninguem_chama():\n    return 2\n\n\n"
        "def chama():\n    return usada()\n", encoding="utf-8")
    monkeypatch.setattr(fios, "RAIZ", raiz)

    achados = {n for _, n, _ in fios.varrer()}
    assert "ninguem_chama" in achados
    assert "usada" not in achados, "chamada dentro do próprio módulo conta"
    # `chama` também é fio solto, e é bom que apareça: quem chama alguém não
    # fica automaticamente alcançável. Foi exatamente o caso de `autoavaliar`,
    # que chamava três funções e não era chamada por ninguém.
    assert "chama" in achados


def test_a_referencia_sem_chamada_CONTA(fios, tmp_path, monkeypatch):
    """`n_palavras` é registrada no sqlite por `create_function(..., n_palavras)`
    e nunca chamada por nome. A primeira versão desta varredura só olhava
    `ast.Call` e a acusou. Acusar quem funciona é o erro que faz a lista deixar
    de ser lida."""
    raiz = tmp_path
    (raiz / "tutor").mkdir()
    (raiz / "scripts").mkdir()
    (raiz / "tutor" / "m.py").write_text(
        "def registrada(x):\n    return x\n\n\n"
        "def liga(con):\n    con.create_function('registrada', 1, registrada)\n",
        encoding="utf-8")
    monkeypatch.setattr(fios, "RAIZ", raiz)
    assert "registrada" not in {n for _, n, _ in fios.varrer()}


def test_comando_de_CLI_nao_conta_como_solto(fios, tmp_path, monkeypatch):
    """Quem chama um comando do typer é o typer. Acusá-los encheria a lista de
    dezenas de falsos positivos, e uma lista assim não é lida."""
    raiz = tmp_path
    (raiz / "tutor").mkdir()
    (raiz / "scripts").mkdir()
    (raiz / "tutor" / "cli.py").write_text(
        "import typer\napp = typer.Typer()\n\n\n"
        "@app.command('x')\ndef comando():\n    return 1\n", encoding="utf-8")
    monkeypatch.setattr(fios, "RAIZ", raiz)
    assert "comando" not in {n for _, n, _ in fios.varrer()}


def test_todo_motivo_declarado_aponta_para_funcao_que_EXISTE(fios):
    """Ponteiro morto é pior que lacuna declarada — é a lição da auditoria de
    legendas. Uma entrada em `MORTAS_DE_PROPOSITO` para função que já foi
    ligada, ou que já não existe, é declaração envelhecida se passando por
    decisão."""
    todas = set()
    for f in (RAIZ / "tutor").rglob("*.py"):
        for nome, _ in fios._publicas(f):
            todas.add(nome)
    fantasmas = set(fios.MORTAS_DE_PROPOSITO) - todas
    assert not fantasmas, f"declaradas mortas e inexistentes: {sorted(fantasmas)}"


def test_as_QUATRO_do_historico_estao_LIGADAS(fios):
    """Regressão nomeada. Se alguma delas voltar à lista, o defeito voltou —
    e desta vez com nome e data."""
    soltas = {n for _, n, _ in fios.varrer()}
    for nome in ("autoavaliar", "para_revisitar", "reafirmar", "julgar"):
        assert nome not in soltas, (
            f"`{nome}()` voltou a ficar sem chamador. Foi assim que o eixo de "
            f"calibração e a promoção de fato ficaram parados por uma fase "
            f"inteira.")


def test_a_homonimia_entre_MODULOS_nao_esconde_mais_um_fio(fios, tmp_path,
                                                           monkeypatch):
    """F5.29 — o defeito que deixou `gramatica.julgar()` invisível.

    `judge.julgar()` é chamada em `runner.py:361`; `gramatica.julgar()` nunca
    foi chamada por ninguém. Com casamento por nome puro, a primeira cobria a
    segunda, e o eixo de veredito de gramática ficou vazio uma fase inteira com
    a varredura dizendo «nenhum fio solto novo».
    """
    raiz = tmp_path
    (raiz / "tutor").mkdir()
    (raiz / "scripts").mkdir()
    (raiz / "tutor" / "a.py").write_text(
        "def julgar():\n    return 1\n", encoding="utf-8")
    (raiz / "tutor" / "b.py").write_text(
        "def julgar():\n    return 2\n", encoding="utf-8")
    (raiz / "tutor" / "usa.py").write_text(
        "from tutor import b\n\n\ndef roda():\n    return b.julgar()\n",
        encoding="utf-8")
    monkeypatch.setattr(fios, "RAIZ", raiz)

    soltas = {(m, n) for m, n, _ in fios.varrer()}
    assert ("tutor/a.py", "julgar") in soltas, "a homônima não chamada é solta"
    assert ("tutor/b.py", "julgar") not in soltas, "a chamada não é solta"


def test_o_ALIAS_de_import_nao_esconde_mais_um_fio(fios, tmp_path, monkeypatch):
    """F6.13 — o F5.29 um degrau acima, e achado por acidente.

    Eu escrevi uma `profile.ler()` sem chamador e esta varredura passou limpa.
    O motivo: noutro arquivo havia `from tutor.session import canal as C`, e
    `C.ler(...)` caía no ramo permissivo — `C` não é nome de arquivo conhecido
    —, então `ler` passava a contar como uso de QUALQUER `ler()` do projeto.
    Casava por nome; passou a casar por módulo; o alias desfazia a
    qualificação em silêncio.

    Resolver o alias não inventa nada: o `asname` está no próprio `import`, e
    o que ele aponta é o nome do módulo. Aplicada ao repositório real, a
    correção não acusou nenhuma função nova — cinco antes, as mesmas cinco
    depois, todas declaradas.
    """
    raiz = tmp_path
    (raiz / "tutor").mkdir()
    (raiz / "scripts").mkdir()
    (raiz / "tutor" / "a.py").write_text(
        "def ler():\n    return 1\n", encoding="utf-8")
    (raiz / "tutor" / "b.py").write_text(
        "def ler():\n    return 2\n", encoding="utf-8")
    (raiz / "tutor" / "usa.py").write_text(
        "from tutor import b as B\n\n\ndef roda():\n    return B.ler()\n",
        encoding="utf-8")
    monkeypatch.setattr(fios, "RAIZ", raiz)

    soltas = {(m, n) for m, n, _ in fios.varrer()}
    assert ("tutor/a.py", "ler") in soltas, (
        "o alias voltou a esconder a homônima não chamada")
    assert ("tutor/b.py", "ler") not in soltas


def test_a_base_DESCONHECIDA_continua_contando_para_todos(fios, tmp_path,
                                                          monkeypatch):
    """O outro lado do aperto do F5.29, e o que impede que ele acuse quem
    funciona: `obj.f()` em que `obj` não é módulo conhecido é irresolvível
    daqui, e o irresolvível cai do lado permissivo."""
    raiz = tmp_path
    (raiz / "tutor").mkdir()
    (raiz / "scripts").mkdir()
    (raiz / "tutor" / "m.py").write_text(
        "def metodo_homonimo():\n    return 1\n", encoding="utf-8")
    (raiz / "tutor" / "usa.py").write_text(
        "def roda(qualquer):\n    return qualquer.metodo_homonimo()\n",
        encoding="utf-8")
    monkeypatch.setattr(fios, "RAIZ", raiz)
    assert "metodo_homonimo" not in {n for _, n, _ in fios.varrer()}
