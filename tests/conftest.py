"""Infraestrutura da suíte: o migrate deixa de ser refeito 200 vezes.

### O problema, medido antes de mexer

`db.migrate()` sobre banco vazio custa **11,3 s** (mediana de 5, disco desta
máquina). Não há migration patológica: as 36 gastam entre 30 e 1 200 ms cada,
proporcionalmente ao número de statements. O custo é **um commit por
migration**, e commit é fsync. Trinta e seis fsyncs, uma vez por teste que
peça banco.

A suíte de 2026-08-08 levou **43 min 28 s** com 586 testes. A de 2026-08-09,
com 627, leva **4 min 57 s**, e restaura o molde **365 vezes** — o número é
impresso no fim de toda rodada, para não envelhecer separado deste texto.

Quanto do tempo velho era migrate: descontando as 365 restaurações (0,35 s
cada), o que a suíte nova gasta fora do migrate são ~169 s. Os mesmos 169 s
mais 365 migrates completos explicam os 2 608 s antigos com **6,7 s por
migrate** — abaixo dos 11,3 s medidos a frio, o que é esperado com o cache do
sistema de arquivos quente. De qualquer dos dois lados a conclusão é a mesma:
**~93 % do tempo da suíte era refazer as mesmas 36 migrations.**

### O conserto, e por que ele não é "banco compartilhado"

O caminho óbvio para acelerar é migrar uma vez e compartilhar a conexão entre
os testes. Esse caminho faz estado vazar de um teste para o outro, e este
projeto tem doze itens de placar dizendo que "tem teste" não é evidência de
nada. Não foi esse.

Aqui a migration roda **uma vez por sessão de pytest**, num banco `:memory:`
que serve de molde. Cada teste continua recebendo **o seu próprio arquivo**,
criado por `Connection.backup()` a partir do molde. O isolamento é idêntico ao
de antes — bancos separados, arquivos separados, um por teste. O que sumiu foi
o trabalho repetido, não a separação.

Custo por teste: **~350 ms** contra 11 300 ms. Trinta e duas vezes.

### Por que `backup()` e não copiar o arquivo

Copiar o arquivo do molde seria mais simples de ler, mas os testes chamam
`db.connect(p)` **antes** de `db.migrate(c, MIGR)` — quando o molde precisaria
ser copiado para o lugar, já há uma conexão aberta sobre o destino. Trocar o
arquivo debaixo de uma conexão aberta é corrupção. `backup()` é a API que o
sqlite oferece justamente para escrever num banco já aberto.

### O que foi verificado, e não suposto

Molde restaurado × migrate de verdade, no mesmo commit:

- dump de `sqlite_master` (tipo, nome, tabela, SQL) **byte a byte idêntico**,
  mesmo sha256 — 34 tabelas, 26 views, 10 gatilhos, 53 índices;
- dados semeados por migration preservados (`grammar_topics` = 17 nos dois);
- `PRAGMA integrity_check` = ok, `foreign_keys` = 1, `journal_mode` = wal,
  `page_size` = 4096 no destino;
- CHECK e NOT NULL continuam barrando escrita inválida.

`tests/test_suite_rapida.py` refaz essa comparação **em toda rodada**, para que
o molde não passe a divergir em silêncio quando alguém acrescentar uma
migration. Uma suíte rápida que testa outro schema seria a versão de
laboratório do 11º item do placar.

### A via lenta continua existindo

`@pytest.mark.migrate_real` faz o teste receber o migrate completo, uma
migration por vez, cada uma na transação dela. Hoje **nenhum teste usa** — as
36 migrations rodam de verdade uma vez por sessão para construir o molde, e é
disso que os testes de CHECK e gatilho dependem. A marca existe para quem
precisar observar o *processo* de migrar, não o resultado dele.

### Ordem aleatória

`--semente N` embaralha a coleta. Vazamento entre testes aparece aí e em
nenhum outro lugar, e é a única prova de que trocar o caminho do migrate não
passou a fazer ninguém passar pelo motivo errado. Sem plugin: são nove linhas
e o comportamento fica sob controle do projeto.
"""

from __future__ import annotations

import hashlib
import pathlib
import random
import sqlite3
import sys

import pytest

from tutor.state import db

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGRACOES = RAIZ / "migrations"

_migrate_real = db.migrate

# Um molde por diretório de migrations, keyed pela IDENTIDADE do conteúdo.
# Sem o hash, acrescentar uma migration no meio de uma sessão de pytest daria
# molde velho para o teste novo — falha silenciosa com cara de bug de schema.
_moldes: dict[tuple[str, str], sqlite3.Connection] = {}


def _identidade(migrations_dir: pathlib.Path) -> str:
    h = hashlib.sha256()
    for p in sorted(migrations_dir.glob("*.sql")):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def _molde(migrations_dir: pathlib.Path) -> sqlite3.Connection:
    chave = (str(migrations_dir.resolve()), _identidade(migrations_dir))
    if chave not in _moldes:
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        db._registrar_funcoes(con)
        con.execute("PRAGMA foreign_keys = ON")
        _migrate_real(con, migrations_dir)
        _moldes[chave] = con
    return _moldes[chave]


def _banco_virgem(con: sqlite3.Connection) -> bool:
    """Nada aplicado ainda? Só então o molde é resposta certa.

    Consultado por `sqlite_master` de propósito: `db.applied_versions()` CRIA a
    tabela para responder, e criar tabela no destino às vésperas de sobrescrevê-lo
    é ruído que confundiria quem depurasse isto depois.
    """
    n = con.execute(
        "SELECT count(*) FROM sqlite_master "
        "WHERE type='table' AND name='schema_migrations'").fetchone()[0]
    if not n:
        return True
    return not con.execute("SELECT count(*) FROM schema_migrations").fetchone()[0]


# Quantas vezes o molde respondeu, e quantas a via lenta rodou. Impresso no fim
# da rodada: o ganho declarado no docstring envelheceria separado do que
# descreve, e é o número medido que diz se ele ainda vale.
_placar = {"molde": 0, "real": 0}


def _migrate_por_molde(con, migrations_dir) -> list[int]:
    migrations_dir = pathlib.Path(migrations_dir)
    if not _banco_virgem(con):
        _placar["real"] += 1
        # Migrate parcial ou repetido: o molde não sabe responder, e fingir que
        # sabe daria "0 aplicadas" onde o certo é aplicar as que faltam.
        return _migrate_real(con, migrations_dir)
    _placar["molde"] += 1
    con.commit()
    _molde(migrations_dir).backup(con)
    return [r[0] for r in con.execute(
        "SELECT version FROM schema_migrations ORDER BY version")]


def _quem_importou_migrate():
    """Todo módulo já carregado que aponte para o migrate real.

    Não basta trocar `tutor.state.db.migrate`: metade dos arquivos de teste faz
    `from tutor.state.db import migrate`, e esse nome foi resolvido no import,
    antes de qualquer fixture existir. Trocar só um dos dois deixaria metade da
    suíte na via lenta — e o sintoma seria "melhorou pela metade", que é o tipo
    de resultado que se aceita sem investigar.

    Comparar por identidade (`is`) em vez de por nome é o que impede reaplicar
    o patch sobre um patch, ou pegar um `migrate` homônimo de outra biblioteca.
    """
    for mod in list(sys.modules.values()):
        if getattr(mod, "migrate", None) is _migrate_real:
            yield mod


@pytest.fixture(autouse=True)
def _migrate_rapido(request, monkeypatch):
    if request.node.get_closest_marker("migrate_real"):
        return
    for mod in _quem_importou_migrate():
        monkeypatch.setattr(mod, "migrate", _migrate_por_molde)


@pytest.fixture()
def suite_rapida():
    """O próprio conftest, para quem precisa testá-lo.

    `import conftest` não funciona: `--import-mode=importlib` mantém o projeto
    fora do `sys.path` (ver o comentário no `pyproject.toml`, é o nltk que
    exige). Uma fixture é o caminho que o pytest oferece.
    """
    return sys.modules[__name__]


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "migrate_real: roda as 36 migrations uma a uma, na transação de cada. "
        "Só para quem observa o PROCESSO de migrar; o resultado é idêntico.")


def pytest_terminal_summary(terminalreporter):
    n = _placar["molde"]
    if not n:
        return
    terminalreporter.write_line(
        f"molde restaurado {n}x · via lenta {_placar['real']}x. "
        "Cada restauração substitui um migrate de 36 migrations.")


def pytest_addoption(parser):
    parser.addoption(
        "--semente", action="store", default=None, type=int,
        help="embaralha a ordem dos testes. Vazamento de estado entre testes "
             "aparece aqui e em nenhum outro lugar.")


#: Testes que leem o HISTÓRICO do banco real (`data/tutor.db`). O fresh start
#: de 2026-10-16 zerou as sessões; eles voltam a rodar sozinhos quando o banco
#: real tiver sessões de novo. Pular aqui é declarar, não esconder.
PRECISAM_DE_HISTORICO = {
    "test_o_instrumento_RODA_contra_o_banco_real_e_devolve_dado",
    "test_as_views_novas_devolvem_LINHA_contra_o_banco_real",
    "test_o_canal_chega_na_tela_por_SSE",
    "test_o_PRIMEIRO_evento_do_fluxo_diz_de_qual_sessao_ele_fala",
    "test_a_ancoragem_traz_as_TRES_procedencias_e_os_numeros_escritos",
    "test_o_drill_sem_piso_sai_SEM_veredito_na_dobra",
    "test_toda_rota_de_dados_devolve_conteudo",
    "test_o_transcript_nasce_CEGO_e_declara_que_e_INDICE",
    "test_o_orcamento_NAO_chama_API_e_traz_os_dois_provedores",
    "test_o_botao_de_avaliar_e_RECUSADO_se_a_tela_envelheceu",
    "test_toda_rota_de_dados_devolve_conteudo_contra_o_banco_real",
    "test_a_ancoragem_nunca_sai_sem_as_tres_procedencias",
    "test_o_preflight_da_GUI_e_o_preflight_DE_VERDADE",
    "test_pedir_legenda_escreve_o_ARQUIVO_e_nao_o_banco",
    "test_o_canal_ESPERA_a_sessao_do_processo_e_nao_manda_a_anterior",
    "test_ao_vivo_so_quando_a_sessao_seguida_e_a_do_processo",
    "test_no_banco_real_a_view_de_rede_e_modelo_devolve_linha",
}


def _banco_real_tem_historico() -> bool:
    banco = pathlib.Path(__file__).resolve().parent.parent / "data" / "tutor.db"
    if not banco.exists():
        return False
    c = sqlite3.connect(f"file:{banco}?mode=ro", uri=True)
    try:
        return bool(c.execute("SELECT 1 FROM sessions WHERE status='evaluated' "
                              "LIMIT 1").fetchone())
    except sqlite3.Error:
        return False
    finally:
        c.close()


def pytest_collection_modifyitems(config, items):
    if not _banco_real_tem_historico():
        pula = pytest.mark.skip(reason="banco real sem sessões avaliadas "
                                       "(fresh start 2026-10-16)")
        for it in items:
            if it.originalname in PRECISAM_DE_HISTORICO:
                it.add_marker(pula)
    semente = config.getoption("--semente")
    if semente is None:
        return
    random.Random(semente).shuffle(items)
    print(f"\nordem embaralhada com --semente {semente}")
