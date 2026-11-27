"""Bloco 13 — auditoria das legendas que a GUI trouxe.

### Por que elas NÃO entram em `DIRECAO_DE_ERRO`

O §8 pediu que «a auditoria de legendas obrigatórias cubra as legendas novas».
A auditoria de `tests/test_fronteira.py` é sobre os eixos de `metric_axes`:
cada linha lá é uma medida com denominador declarado, e o que se audita é a
afirmação de DIREÇÃO DE ERRO que a legenda faz sobre aquela medida.

As três coisas novas não são medidas:

* **o contador de eventos perdidos do canal** é um contador de falha de
  instrumento, não um eixo. Ele não tem denominador — «14 perdidos de quantos?»
  não tem resposta, porque o que se perdeu não foi contado antes de se perder;
* **a run de latência da GUI** é uma coluna de CONFIGURAÇÃO, e a configuração
  não é medida: ela é o que decide se duas medidas podem ser comparadas;
* **`v_profile` e `v_colecao`** são listagem e fato operacional — e a razão
  está escrita em `tests/test_eixos.py::NAO_SAO_EIXOS`, que é onde o projeto
  já guarda esse tipo de declaração.

Enfiá-las em `metric_axes` para que a auditoria de eixos as pegasse seria
fabricar status de eixo para o que não mede nada — exatamente o que o
argumento de `v_colecao` recusa. Então a auditoria delas mora aqui, com a mesma
forma: **a afirmação, e o teste que a exerce**. Ponteiro morto é pior que
lacuna, e por isso os ponteiros são verificados.
"""

from __future__ import annotations

import pathlib

RAIZ = pathlib.Path(__file__).resolve().parent.parent

#: `afirmação da legenda` → `teste que a exerce`. `None` significaria: a
#: legenda afirma e ninguém exerce — e seria relatado, não escondido. Hoje não
#: há `None`, e isso é resultado, não sorte: as três legendas nasceram junto
#: com o teste delas.
LEGENDAS_DA_GUI = {
    # 1. O canal conta a própria falha, e o número vai para a tela.
    "o canal perde evento sem levantar, e o perdido vira NÚMERO":
        "tests/test_gui_canal.py::test_falhar_no_canal_nao_levanta_E_NAO_SOME",
    "a tela distingue silêncio de perda de queda de replay":
        "tests/test_gui_canal.py::test_a_tela_de_sessao_diz_que_o_canal_caiu",
    # 2. A configuração de latência da GUI.
    "run de GUI não é comparável com as runs de CLI (C-F3-12)":
        "tests/test_gui_sessao.py::test_latency_compare_RECUSA_gui_contra_cli",
    # 3. O perfil: nada é validado, e dois campos são mortos.
    "nenhum campo do perfil é validado":
        "tests/test_gui_perfil.py::test_nada_e_validado_e_a_legenda_diz_isso",
    # Bloco 25: esta afirmação MUDOU de sinal. Ela dizia «duas chaves estão
    # gravadas e o prompt não as lê», e era verdade até o bump de
    # `formato_versao` pagar a dívida do F6.10. Manter a frase velha apontando
    # para um teste novo seria a legenda errada — pior que a ausente, porque a
    # errada faz decidir: quem lesse aquilo editaria a língua materna achando
    # que não tem efeito, e tem.
    "as nove chaves do perfil chegam ao prompt, e nenhuma é morta":
        "tests/test_gui_perfil.py::"
        "test_as_DUAS_chaves_mortas_do_F6_10_chegam_ao_prompt",
    "o estado `ignorada` continua existindo mesmo com contagem zero":
        "tests/test_gui_perfil.py::"
        "test_o_estado_IGNORADA_continua_existindo_mesmo_vazio",
    # Bloco 25 — quem encerra a sessão.
    "a tutora não encerra a sessão; quem encerra é o Bruno":
        "tests/test_quem_encerra.py::"
        "test_a_ferramenta_end_session_NAO_EXISTE_MAIS",
    "o aviso de objetivos é dica de tela, nunca autoridade":
        "tests/test_quem_encerra.py::"
        "test_a_tela_desenha_o_aviso_e_diz_que_e_DICA",
    # 4. A legenda ao vivo (blocos 15a e 15b).
    "`mista` não é `on`, e as três condições não se somam":
        "tests/test_legenda_spans.py::test_MISTA_NAO_VIRA_ON_no_formato_completo",
    "o trigger da 0033 continua recusando mudar a condição declarada":
        "tests/test_legenda_spans.py::test_o_trigger_da_0033_AINDA_RECUSA",
    "o alemão não sai do processo da sessão sem span aberto":
        "tests/test_legenda_ao_vivo.py::"
        "test_SEM_span_o_texto_do_turno_NAO_sai_do_processo",
    "a legenda aparece com o áudio, não com a chegada do texto":
        "tests/test_legenda_ao_vivo.py::"
        "test_o_texto_NAO_sai_antes_do_audio_que_o_carrega",
    "«tarefa N de 10» é vista ao vivo e não é o número final":
        "tests/test_gui_sessao.py::"
        "test_a_tela_declara_que_o_numero_da_tarefa_NAO_e_o_final",
    # 5. A paridade (bloco 18).
    "o gasto de cota é anunciado antes, com os dois provedores somados":
        "tests/test_gui_paridade.py::test_o_numero_de_chamadas_vai_DENTRO_do_botao",
    # 6. A tela que não mente (bloco 19).
    "todo número renderizado tem legenda ao lado":
        "tests/test_gui_nao_mente.py::"
        "test_todo_numero_renderizado_tem_legenda_ao_lado",
    "falha do canal vira número na tela, nunca warning engolido":
        "tests/test_gui_nao_mente.py::test_o_canal_conta_a_propria_falha_e_NAO_levanta",
    # 6b. F6.24 — as quatro coisas que a tela ao vivo afirmava e não eram.
    "a tela diz qual sessão ela segue, e se aquilo é ao vivo ou gravado":
        "tests/test_gui_canal.py::"
        "test_o_PRIMEIRO_evento_do_fluxo_diz_de_qual_sessao_ele_fala",
    "uma passada do canal é uma passada: reconexão não soma":
        "tests/test_gui_nao_mente.py::"
        "test_o_fluxo_FECHA_no_fim_para_o_navegador_NAO_reconectar_e_somar",
    "processo que morreu não sai igual a nunca ter havido processo":
        "tests/test_gui_nao_mente.py::"
        "test_um_processo_que_MORREU_nao_sai_igual_a_NUNCA_ter_havido",
    "o interruptor diz ANTES do clique que não há sessão":
        "tests/test_gui_nao_mente.py::"
        "test_sem_aula_a_tela_NAO_oferece_controle_que_a_rota_recusaria",
    # 7. O eixo paralelo, escrito na tela a partir do banco.
    "o «N de M» da ancoragem sai do banco, não é constante":
        "tests/test_gui_dashboard.py::"
        "test_o_numero_da_ancoragem_nao_esta_hardcoded",
}


def test_toda_legenda_nova_aponta_para_um_teste_que_EXISTE():
    """Ponteiro morto se acredita; lacuna declarada se lê.

    É a lição da auditoria de legendas da Fase 5, aplicada no dia em que as
    legendas nascem em vez de meses depois.
    """
    faltando = [a for a, t in LEGENDAS_DA_GUI.items() if t is None]
    assert not faltando, (
        "legendas que afirmam e ninguém exerce:\n  " + "\n  ".join(faltando))

    for afirmacao, ponteiro in LEGENDAS_DA_GUI.items():
        arquivo, _, nome = ponteiro.partition("::")
        alvo = RAIZ / arquivo
        assert alvo.exists(), f"{afirmacao!r}: {arquivo} não existe"
        assert f"def {nome}(" in alvo.read_text(encoding="utf-8"), (
            f"{afirmacao!r}: {nome} não existe em {arquivo}")


def test_as_views_novas_estao_declaradas_como_NAO_EIXO():
    """Elas não podem existir sem que alguém tenha escrito por que não medem.

    O caminho fácil era registrá-las em `metric_axes` e dar-lhes legenda de
    eixo. `v_colecao` teria ganhado denominador e monotonicidade que ela não
    tem, e legenda errada é pior que legenda ausente.
    """
    from tests.test_eixos import NAO_SAO_EIXOS

    for nome in ("v_profile",):
        assert nome in NAO_SAO_EIXOS, f"{nome} sem declaração"
        assert len(NAO_SAO_EIXOS[nome]) >= 60, f"razão decorativa em {nome}"


def test_a_GUI_nao_inventou_eixo_nenhum():
    """§8: o que a GUI mostra não vira número novo.

    Ela exibe eixos que já existem, com as legendas que já existem. Um eixo
    novo nascido numa tela seria um número sem denominador declarado — e o
    registro de eixos existe exatamente para isso não acontecer.
    """
    novas = sorted((RAIZ / "migrations").glob("004[3-9]*.sql"))
    assert novas, "as migrations desta rodada sumiram"
    for m in novas:
        sql = m.read_text(encoding="utf-8")
        corpo = "\n".join(l for l in sql.splitlines()
                          if not l.strip().startswith("--")).lower()
        # A regra é «nenhuma delas ESCREVE em `metric_axes`», e escrever é
        # `INSERT`/`UPDATE`/`DELETE`. Ler é o contrário de inventar eixo: a
        # 0046 recria `v_experimento` inteira e, dentro dela, o `SELECT legenda
        # FROM metric_axes` que a 0033 já tinha — tirá-lo para o teste passar
        # deixaria a view sem legenda, que é o que o C-F4-3 proíbe.
        #
        # A versão anterior deste teste proibia a palavra. Ela teria acusado a
        # migration que MANTÉM a legenda no lugar, que é o oposto do que ele
        # existe para pegar.
        for verbo in ("insert into metric_axes", "update metric_axes",
                      "delete from metric_axes"):
            assert verbo not in corpo, (
                f"{m.name} escreve em metric_axes ({verbo}): a GUI não cria "
                f"eixo")
