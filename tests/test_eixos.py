"""Bloco 8 — C-F4-2 e C-F4-3 como teste, não como convenção.

O teste que importa é o primeiro: ele **varre o banco** em vez de conferir uma
lista escrita à mão. Uma lista à mão passa a mentir no dia em que alguém cria
uma view e esquece de atualizá-la — que é exatamente o dia em que o contrato
precisaria pegar o erro.
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.state import db

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"

#: Views que existem e NÃO são eixos plotáveis. Cada exceção precisa de razão
#: ESCRITA, e a razão fica aqui do lado, não num comentário perdido na
#: migration. O dicionário substituiu o conjunto no bloco 9 por um motivo
#: concreto: a lista de exceções é o buraco por onde o C-F4-2 vazaria, e uma
#: exceção que exige escrever a razão é uma exceção que alguém pensa antes de
#: acrescentar. Há teste que exige que a razão exista e não seja decorativa.
NAO_SAO_EIXOS = {
    "v_erros_da_sessao":
        "listagem: cada linha é um error_event, mostrado ao lado da "
        "transcrição no histórico da GUI (0071). A contagem por categoria "
        "tem eixo próprio, `erros_por_categoria`, e é lá que está a legenda",
    "v_resumo_da_sessao":
        "listagem: a linha curta do resumo de UMA sessão, que a tela ao vivo "
        "mostra depois do fim para dizer que a memória foi gravada (0072). "
        "Texto, sem denominador",
    "v_dossie_versoes":
        "listagem: cada linha é a versão do dossiê gravada no fim de uma "
        "sessão (0069/0071). É texto de memória para o prompt, não medida — "
        "não tem denominador nem monotonicidade",
    "production_state":
        "estado derivado por note, consumido pelo planner: cada linha é um "
        "item, não uma medida, e não há denominador único",
    "v_eixos":
        "é o próprio registro — declarar-se a si mesmo seria circular",
    "v_procedencia_dos_turnos":
        "procedência, não medida: diz DE ONDE o turno veio (backend ou canal "
        "reconstruído), que é a pergunta que se faz ANTES de somar qualquer "
        "eixo. Não tem denominador congelado nem monotonicidade — cresce e "
        "encolhe com o que for reconstruído. Migration 0050, sessões 16 e 17",
    "v_sessoes":
        "listagem: cada linha é uma sessão. Os números dentro dela (turnos, "
        "erros) têm eixo próprio e é lá que o denominador está declarado",
    "v_gramatica_topicos":
        "listagem: cada linha é um dos 17 tópicos. A medida é "
        "`gramatica_cobertura`, com denominador 17 congelado",
    "v_tarefas":
        "listagem: cada linha é uma tarefa emitida no bloco. A medida com "
        "denominador é `tarefas_do_bloco`, e é ela que o registro declara; "
        "aqui cada linha é um item, com o prompt e a resposta em alemão",
    "v_transcript":
        "listagem: cada linha é um turno da sessão. Não há denominador — o "
        "número de turnos não mede nada sozinho, e o que se mede sobre turnos "
        "(quota, hesitação, fluência) tem eixo próprio e denominador "
        "declarado lá",
    "v_ancoragem_segmentos":
        "listagem: cada linha é um segmento de áudio com o pal/s do verbatim "
        "da C4. Não é medida — a medida com denominador é `erros_ancorados` e "
        "`vivos_ancorados`, e é lá que o corte de 3,0 e o recall de 44 % estão "
        "declarados",
    "v_ancoragem_eventos":
        "listagem: cada linha é um evento (erro, produção ou lacuna) com o "
        "segmento em que ele se apoia e o método pelo qual a âncora foi "
        "reconstruída. É a junção que os dois eixos ancorados usam; o "
        "denominador está declarado neles",
    "v_profile":
        "listagem: cada linha é um par chave/valor do perfil, com "
        "`uso_no_prompt`. Não há denominador — «9 campos» não mede nada, e o "
        "que ela carrega de informativo (dois campos gravados que o prompt "
        "nunca lê) é classificação por linha, não fração de um total",
    "v_legenda_estado":
        "CONFIGURAÇÃO, não medida — e a distinção é a mesma que `lancado_por` "
        "já fez para a latência: o que ela carrega é a condição sob a qual a "
        "sessão foi medida, ou seja, o que decide se duas medidas podem ser "
        "comparadas. Não há denominador: «off/on/mista de quantos» não é "
        "pergunta, porque cada sessão tem um estado e não uma fração. E não é "
        "monotônica nem poderia ser — a próxima sessão pode ser `off` depois "
        "de uma `on`. Registrá-la como eixo lhe daria legenda de eixo para "
        "algo que não mede aprendizado nenhum",
    "v_legenda_incoerente":
        "AUDITORIA: cada linha é uma sessão em que a condição declarada e o "
        "que aconteceu não batem (declarada com legenda e sem span nenhum, ou "
        "o contrário). O número de linhas é zero quando está tudo certo, e um "
        "eixo cujo valor bom é zero e cujo denominador não existe é um alarme, "
        "não uma medida — é a mesma forma de `queue.orfaos_de_origem`",
}


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


def _views(c) -> set[str]:
    return {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='view'")} - set(NAO_SAO_EIXOS)


# ------------------------------------------------------------- C-F4-2
def test_toda_view_de_eixo_esta_no_registro(con):
    """Eixo sem declaração não entra em view. Varredura, não lista."""
    registradas = {r[0] for r in con.execute("SELECT view_name FROM v_eixos")}
    orfas = _views(con) - registradas
    assert not orfas, (
        f"views sem declaração de denominador/monotonicidade: {sorted(orfas)}. "
        f"Registre em `metric_axes` ou acrescente a `NAO_SAO_EIXOS` com a razão.")


def test_toda_excecao_tem_razao_escrita_e_a_view_existe(con):
    """A lista de exceções é o único caminho para furar o C-F4-2. Ela custa
    escrever uma razão, e a razão tem de ser mais que o nome da view."""
    reais = {r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='view'")}
    for nome, razao in NAO_SAO_EIXOS.items():
        assert nome in reais, f"exceção para view inexistente: {nome}"
        assert len(razao) >= 60, f"razão decorativa em {nome}: {razao!r}"


def test_nenhuma_view_chamada_v_eixo_escapa_pela_excecao(con):
    """O prefixo `v_eixo_` não pode virar rótulo sem declaração: se alguém
    nomear assim, tem de registrar. Fechar isto impede a saída mais fácil —
    criar a view, chamá-la de eixo e pô-la na lista de não-eixos."""
    for nome in NAO_SAO_EIXOS:
        assert not nome.startswith("v_eixo_"), nome


def test_todo_eixo_registrado_aponta_para_uma_view_que_existe(con):
    declaradas = {r[0] for r in con.execute("SELECT view_name FROM v_eixos")}
    reais = {r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='view'")}
    assert declaradas <= reais, sorted(declaradas - reais)


def test_todo_eixo_declara_denominador_e_monotonicidade(con):
    for r in con.execute("SELECT * FROM v_eixos"):
        assert len(r["denominador"]) >= 10, r["axis"]
        assert r["monotonico"] in (0, 1), r["axis"]
        assert r["denominador_congelado"] in (0, 1), r["axis"]


def test_monotonico_exige_denominador_congelado(con):
    """A combinação que engana mais: numerador que só sobe sobre um
    denominador que se move debaixo dele."""
    with pytest.raises(Exception):
        con.execute(
            """INSERT INTO metric_axes (axis, view_name, denominador,
                   denominador_congelado, monotonico, fonte)
               VALUES ('x', 'v_eixos', 'um denominador qualquer', 0, 1, 't')""")


# ------------------------------------------------------------- C-F4-3
#: Os seis da §2 do handoff da Fase 4, mais o que a Fase 5 acrescentou. O
#: conjunto CRESCE, e nunca encolhe: tirar um daqui é tirar a exigência de
#: legenda, e é a operação que este teste existe para tornar visível.
#:
#: `experimento_dois_blocos` entrou no bloco 2 da Fase 5 porque o número dele
#: tem n=1 **e** estava errado até o bloco 1 desta fase — a quota reportada era
#: 23,8 % sobre uma janela declarada que continha 534 s de conversa livre.
COM_LEGENDA_OBRIGATORIA = {
    # os seis da §2 do handoff da Fase 4
    "mean_inter_turn_silence_ms", "hesitation_por_minuto",
    "latencia_por_etapa", "rede_e_modelo",
    # bloco 2: n=1, e o número estava errado até o bloco 1
    "experimento_dois_blocos",
    # bloco 3: NULL aqui é "não gravado", nunca "terminou normalmente"
    "fim_de_sessao",
    # bloco 3: zero linhas de propósito até a sessão 10, e `acertou` é NULL
    # por desenho — julgar alemão custa API e é do avaliador
    "tarefas_do_bloco",
    # bloco 4: o número depende de qual detector de eco mediu
    # bloco 4: "dito" não é "coberto", e a terceira pergunta não é automatizável
    # bloco 5: o bloco da sessão 9 não virou aula, ACABOU — e o 0 de 5 é
    # resultado sobre a tarefa, com n = 1 bloco e 1 categoria de 17
    "orcamento_de_tarefas",
    # F5.22: o número conta CANDIDATOS a reencontro por paráfrase, e chamá-los
    # de reencontro seria afirmar o que ninguém verificou. Sem a legenda, dois
    # fatos novos num domínio que já tinha fatos parecem duas confirmações.
    # F6.1: os dois lados da decisão 1. O cheio já tinha legenda; estes são os
    # paralelos, e sem legenda o `n_ancorado` seria lido como "os erros
    # verdadeiros" — que é o erro simétrico de ler o cheio como limpo.
    "erros_ancorados", # Fase 7, bloco 8: `severity` vem de UMA chamada de modelo, sem o gate de
    # duas engines que `category` tem (I-2). Sem a legenda, este número seria
    # lido com a mesma força do eixo de categoria, e ele é mais fraco.
    "forma_funcao",
    # Saída 2 do vazamento (2026-09-08): o detector de eco é frouxo de
    # propósito (prefixo de lema, acusa de sobra). Sem a legenda, `vivos_sem_eco`
    # seria lido como "os vivos verdadeiros" — e ele é piso, não taxa; a
    # auditoria à mão é quem refina.
    }


def test_os_seis_numeros_estao_todos_marcados(con):
    marcados = {r[0] for r in con.execute(
        "SELECT axis FROM v_eixos WHERE legenda_obrigatoria = 1")}
    assert marcados == COM_LEGENDA_OBRIGATORIA


def test_numero_com_legenda_obrigatoria_nao_entra_sem_legenda(con):
    for legenda in (None, "curta demais"):
        with pytest.raises(Exception):
            con.execute(
                """INSERT INTO metric_axes (axis, view_name, denominador,
                       denominador_congelado, monotonico, legenda_obrigatoria,
                       legenda, fonte)
                   VALUES ('y', 'v_eixos', 'denominador qualquer', 0, 0, 1, ?, 't')""",
                (legenda,))


def test_a_legenda_dos_seis_carrega_a_ressalva_e_nao_so_o_nome(con):
    """Cada uma tem de dizer a coisa específica que faz o número mentir."""
    leg = {r[0]: r[1] for r in con.execute(
        "SELECT axis, legenda FROM v_eixos WHERE legenda_obrigatoria = 1")}
    assert "NAO e hesitacao" in leg["mean_inter_turn_silence_ms"]
    assert "teto" in leg["hesitation_por_minuto"]
    assert "NAO MEDIDA" in leg["latencia_por_etapa"]
    assert "3,7x" in leg["rede_e_modelo"]
    assert "tendencia" in leg["rede_e_modelo"]


def test_a_view_de_cada_um_dos_seis_carrega_a_legenda_junto_do_dado(con):
    """A legenda mora AO LADO do dado, não na cabeça de quem plota.

    Sem isto, a UI teria de fazer um segundo SELECT para achar a ressalva — e
    o segundo SELECT é o que ninguém escreve com pressa.
    """
    for axis, view in con.execute(
        "SELECT axis, view_name FROM v_eixos WHERE legenda_obrigatoria = 1"
    ):
        cols = {d[1] for d in con.execute(f"PRAGMA table_info({view})")}
        assert "legenda" in cols, f"{view} ({axis}) não expõe a legenda"
        assert "monotonico" in cols, f"{view} ({axis}) não expõe monotonicidade"


# ------------------------------------------------------- os números reais
def test_o_eixo_de_rede_e_modelo_nao_agrega(con):
    """`v_eixo_rede_modelo` devolve ciclo a ciclo, de propósito: uma view que
    já entregasse mediana convidaria a ligar os pontos, e ligar os pontos é
    exatamente o que a §2 proibiu."""
    cols = {d[1] for d in con.execute("PRAGMA table_info(v_eixo_rede_modelo)")}
    assert {"run_id", "cycle_idx", "t_ms"} <= cols
    for proibido in ("mediana", "media", "p50", "p90"):
        assert proibido not in cols
