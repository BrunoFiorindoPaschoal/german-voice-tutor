"""F3.6 — LanguageTool. Sem servidor, sem rede: payload gravado à mão.

O LanguageTool não roda nesta máquina (Java 1.8.0_212; o LT 6.x exige 17+), e
por isso **o mapeamento por regra não está verificado contra saída real** —
está declarado como vazio no YAML, de propósito. O que estes testes cobrem é
tudo o que não depende do servidor: o parsing da resposta, a validação do mapa,
a triagem, o casamento por trecho e o C-F3-9.
"""

from __future__ import annotations

import pathlib

import pytest

from tutor.evaluator import languagetool as lt


def _m(rule_id: str, categoria: str, trecho: str = "einer") -> lt.Match:
    return lt.Match(rule_id=rule_id, categoria_lt=categoria, mensagem="",
                    offset=0, comprimento=len(trecho), trecho=trecho)


# ------------------------------------------------------------- o mapa de verdade

def test_o_mapa_do_projeto_e_valido():
    """O YAML que vai para produção passa pelo validador. Sem exceções."""
    mapa = lt.carregar_mapa()
    assert mapa.por_categoria, "o palpite por categoria não pode estar vazio"
    assert mapa.excluidas, "as categorias de ruído são decisão, não omissão"


#: Os `rule_id` que o LanguageTool 6.6 de fato emitiu sobre as sessões 6, 7 e 8
#: (F4.2). É a lista fechada do que pode entrar em `por_regra` — C-F4-11.
#: Quem acrescentar uma sigla nova tem de acrescentá-la aqui primeiro, e só
#: consegue fazer isso honestamente depois de vê-la em saída real.
REGRAS_OBSERVADAS = {
    "GERMAN_SPELLER_RULE", "UPPERCASE_SENTENCE_START",
    "AUSLASSUNGSPUNKTE_LEERZEICHEN", "GERMAN_WORD_REPEAT_BEGINNING_RULE",
    "DE_AGREEMENT", "GERMAN_WORD_REPEAT_RULE", "ADJEKTIVE_ZU_ADVERBIEN",
    "DE_PHRASE_REPETITION", "ERSTE_PERSON_SIN_OHNE_E", "NACH_7_TAGE",
    "WHITESPACE_RULE",
}


def test_por_REGRA_so_tem_rule_id_OBSERVADO_em_saida_real():
    """C-F4-11. Era vazio porque não havia servidor; agora há, e o critério
    passou de "nada" para "só o que foi visto".

    Este teste é o que impede a regressão que o arquivo sempre temeu: uma
    sigla de memória pareceria mapeamento e não casaria com nada — pior que a
    lacuna, porque a lacuna aparece no relatório e o palpite não.
    """
    por_regra = lt.carregar_mapa().por_regra
    assert por_regra, "o servidor existe desde o F4.2; vazio agora é omissão"
    inventadas = set(por_regra) - REGRAS_OBSERVADAS
    assert not inventadas, (
        f"{sorted(inventadas)} não aparece em nenhuma saída real do LT. "
        "C-F4-11: o mapa por regra só recebe `rule_id` observado."
    )


def test_as_regras_de_REPETICAO_sao_ruido_e_nao_erro_de_lingua():
    """Gaguejo transcrito fielmente é hesitação, não erro de B2→C1.

    As três regras de repetição do LT disparam em fala espontânea porque o LT
    foi escrito para texto redigido. `GERMAN_WORD_REPEAT_RULE` chegou a estar
    mapeada em `nominalstil` pela rede de categoria, o que não tinha relação
    nenhuma com o que ela detecta.
    """
    mapa = lt.carregar_mapa()
    for regra, categoria in (
        ("GERMAN_WORD_REPEAT_BEGINNING_RULE", "REPETITIONS_STYLE"),
        ("GERMAN_WORD_REPEAT_RULE", "REDUNDANCY"),
    ):
        cat, motivo = mapa.mapear(_m(regra, categoria))
        assert cat is None, f"{regra} não é erro de língua"
        assert motivo, "exclusão sem motivo gravado é exclusão silenciosa"


def test_DE_AGREEMENT_e_a_regra_vencendo_o_palpite_de_categoria():
    """GRAMMAR aponta para `kasus_rektion`; a regra é mais específica.

    É o caso concreto que justifica `por_regra` existir.
    """
    mapa = lt.carregar_mapa()
    assert mapa.por_categoria["GRAMMAR"] == "kasus_rektion"
    cat, motivo = mapa.mapear(_m("DE_AGREEMENT", "GRAMMAR"))
    assert cat == "adjektivdeklination" and motivo is None


def test_TYPOS_e_ruido_e_o_motivo_fica_gravado():
    """O Bruno não digita. "Erro de digitação" numa transcrição é o ASR."""
    mapa = lt.carregar_mapa()
    cat, motivo = mapa.mapear(_m("GERMAN_SPELLER_RULE", "TYPOS"))
    assert cat is None
    assert motivo and "digita" in motivo


def test_PONTUACAO_e_ruido_porque_a_virgula_e_do_whisper():
    cat, motivo = lt.carregar_mapa().mapear(_m("COMMA_PARENTHESIS", "PUNCTUATION"))
    assert cat is None and motivo


# --------------------------------------------------------------- a validação

def _mapa(tmp_path: pathlib.Path, conteudo: str) -> pathlib.Path:
    p = tmp_path / "m.yaml"
    p.write_text(conteudo, encoding="utf-8")
    return p


def test_categoria_fora_do_paragrafo_7_LEVANTA(tmp_path):
    """Só falharia no INSERT, depois de a avaliação inteira ter rodado — e o
    §9 diz para nunca aplicar parcialmente ao estado."""
    p = _mapa(tmp_path, "por_categoria:\n  GRAMMAR: subjekt_verb_kongruenz\n")
    with pytest.raises(ValueError) as e:
        lt.carregar_mapa(p)
    assert "taxonomia do §7" in str(e.value)


def test_regra_apontando_para_categoria_inexistente_LEVANTA(tmp_path):
    p = _mapa(tmp_path, "por_regra:\n  DE_QUALQUER: nao_existe\n")
    with pytest.raises(ValueError):
        lt.carregar_mapa(p)


def test_categoria_que_e_ruido_E_sinal_ao_mesmo_tempo_LEVANTA(tmp_path):
    p = _mapa(tmp_path,
              "por_categoria:\n  STYLE: nominalstil\n"
              "excluidas:\n  STYLE: porque sim\n")
    with pytest.raises(ValueError) as e:
        lt.carregar_mapa(p)
    assert "ruído e sinal" in str(e.value)


def test_a_REGRA_vence_a_categoria(tmp_path):
    """O Bruno preenche `por_regra` com a saída real na mão. Ele tem de poder
    contradizer o palpite grosso sem editar código."""
    p = _mapa(tmp_path,
              "por_regra:\n  DE_X: modalpartikel\n"
              "por_categoria:\n  GRAMMAR: kasus_rektion\n")
    cat, motivo = lt.carregar_mapa(p).mapear(_m("DE_X", "GRAMMAR"))
    assert cat == "modalpartikel" and motivo is None


def test_regra_desconhecida_em_categoria_desconhecida_fica_SEM_mapa(tmp_path):
    p = _mapa(tmp_path, "por_categoria:\n  GRAMMAR: kasus_rektion\n")
    assert lt.carregar_mapa(p).mapear(_m("X", "MISC")) == (None, None)


# ------------------------------------------------------ parsing da resposta

def test_o_trecho_sai_do_OFFSET_e_nao_da_mensagem():
    """Apontar sem o trecho é apontar sem prova — mesma disciplina de I-1."""
    texto = "Ich habe in einer Suche gefunden."
    payload = {"matches": [{
        "offset": 12, "length": 5,
        "message": "Möglicher Fehler",
        "rule": {"id": "DE_CASE", "category": {"id": "GRAMMAR"}},
        "replacements": [{"value": "einem"}, {"value": "eine"}],
    }]}
    (m,) = [lt._match(x, texto) for x in payload["matches"]]
    assert m.trecho == "einer"
    assert m.rule_id == "DE_CASE" and m.categoria_lt == "GRAMMAR"
    assert m.correcao == "einem"


def test_match_sem_sugestao_tem_correcao_None():
    m = lt._match({"offset": 0, "length": 3, "rule": {"id": "R",
                   "category": {"id": "MISC"}}}, "abc")
    assert m.correcao is None


def test_texto_vazio_nao_chama_o_servidor():
    """Se chamasse, este teste falharia por conexão recusada."""
    assert lt.verificar("   ", url="http://127.0.0.1:9") == []


def test_servidor_fora_do_ar_LEVANTA_com_mensagem_util():
    """§3: degradar, não quebrar — mas nunca em silêncio.

    A porta 9 (discard) recusa. A sessão tem de ficar marcada como NÃO
    verificada pelo LT, e não como verificada e limpa.
    """
    with pytest.raises(lt.LanguageToolIndisponivel) as e:
        lt.verificar("Hallo", url="http://127.0.0.1:9")
    assert "etapa 2" in str(e.value)


# ------------------------------------------------------- `tutor lt check`

class _Resp:
    """Resposta falsa de `urlopen`, suficiente para o `checar()`."""

    def __init__(self, payload: str) -> None:
        self._p = payload.encode("utf-8")

    def read(self) -> bytes:
        return self._p

    def __enter__(self):
        return self

    def __exit__(self, *a) -> bool:
        return False


def _servidor(monkeypatch, *, versao="6.6", api=1, matches=("GERMAN_SPELLER_RULE",)):
    import json as _json
    corpo = _json.dumps({
        "software": {"version": versao, "apiVersion": api, "premium": False},
        "matches": [{"offset": 0, "length": 1, "rule": {"id": r,
                     "category": {"id": "TYPOS"}}} for r in matches],
    })
    monkeypatch.setattr(lt.urllib.request, "urlopen",
                        lambda *a, **k: _Resp(corpo))


def test_lt_check_aprova_a_versao_testada(monkeypatch):
    _servidor(monkeypatch)
    s = lt.checar("http://x")
    assert s.versao == "6.6" and s.major == 6 and s.api_version == 1
    assert s.n_matches_sonda == 1


def test_lt_check_ABORTA_se_a_major_mudou(monkeypatch):
    """Não degrada: o `rule_id` é a chave do mapa do §9.

    Um major novo pode renomear regras, e o mapa deixaria de casar em
    silêncio — o resultado seria "nenhum apontamento", indistinguível de
    "texto correto". Mesma disciplina do `VERSAO_TESTADA` do AnkiConnect.
    """
    _servidor(monkeypatch, versao="7.0")
    with pytest.raises(lt.LanguageToolProtocoloMudou) as e:
        lt.checar("http://x")
    assert "rule_id" in str(e.value)


def test_lt_check_ABORTA_se_a_apiVersion_mudou(monkeypatch):
    _servidor(monkeypatch, api=2)
    with pytest.raises(lt.LanguageToolProtocoloMudou):
        lt.checar("http://x")


def test_lt_check_ABORTA_se_o_servidor_esta_MUDO(monkeypatch):
    """A checagem que impede a falha silenciosa deste comando.

    Um LT sem o pacote de alemão responde 200 com `matches: []` para tudo.
    Sem esta terceira condição, servidor mudo passaria por texto limpo e toda
    sessão sairia marcada como verificada pelo LT tendo passado por nada.
    """
    _servidor(monkeypatch, matches=())
    with pytest.raises(lt.LanguageToolProtocoloMudou) as e:
        lt.checar("http://x")
    assert "NENHUM erro" in str(e.value)


def test_lt_check_fora_do_ar_e_INDISPONIVEL_e_nao_protocolo(monkeypatch):
    """As duas exceções são distintas porque as consequências são distintas:
    uma degrada (§3), a outra aborta."""
    with pytest.raises(lt.LanguageToolIndisponivel):
        lt.checar("http://127.0.0.1:9")


# ------------------------------------------------- a pergunta da variância

def test_trecho_CONTIDO_conta_como_o_mesmo_erro():
    """O LT marca a palavra, o LLM marca a frase em volta.

    Exigir igualdade daria interseção zero e a conclusão errada de que as duas
    fontes nunca concordam — o erro que o F2.11 já cometeu com `evidence_de`.
    """
    assert lt.sobrepoe("einer", "in einer Suche")
    assert lt.sobrepoe("in einer Suche", "einer")


def test_trechos_diferentes_nao_sobrepoem():
    assert not lt.sobrepoe("einer", "gefunden")


def test_trecho_vazio_nunca_sobrepoe():
    """String vazia está contida em tudo — sem esta guarda, tudo casaria."""
    assert not lt.sobrepoe("", "qualquer coisa")


def test_a_comparacao_ignora_o_que_nao_foi_MAPEADO():
    """Comparar o LLM contra ruído de pontuação inflaria `so_lt` e faria o LT
    parecer estar vendo coisas que o avaliador perde."""
    matches = [
        (_m("A", "GRAMMAR", "einer"), "kasus_rektion", None),
        (_m("B", "TYPOS", "Suche"), None, "ruído"),
        (_m("C", "MISC", "gefunden"), None, None),
    ]
    s = lt.comparar(matches, ["in einer Suche"])
    assert s.n_lt == 1 and s.n_ambos == 1
    assert s.excluidos == 1 and s.nao_mapeados == 1
    assert s.so_lt == 0


def test_jaccard_e_None_quando_nao_ha_nada_dos_dois_lados():
    """Zero diria "discordam totalmente", que é afirmação diferente."""
    assert lt.comparar([], []).jaccard is None


def test_jaccard_com_sobreposicao_parcial():
    matches = [(_m("A", "GRAMMAR", "einer"), "kasus_rektion", None),
               (_m("B", "GRAMMAR", "Tisch"), "genus", None)]
    s = lt.comparar(matches, ["in einer Suche", "am Bahnhof", "sehr gut"])
    # 2 do LT, 3 do LLM, 1 em comum -> 1 / (2 + 3 - 1)
    assert s.jaccard == pytest.approx(0.25)


def test_as_regras_nao_mapeadas_saem_por_FREQUENCIA():
    """É o que torna preencher o YAML mecânico em vez de adivinhação."""
    matches = (
        [(_m("RARA", "MISC"), None, None)]
        + [(_m("COMUM", "MISC"), None, None)] * 3
        + [(_m("RUIDO", "TYPOS"), None, "é ruído")]
    )
    assert lt.regras_nao_mapeadas(matches) == [("COMUM", "MISC", 3),
                                               ("RARA", "MISC", 1)]


# ------------------------------------------------------------------- C-F3-9

def test_NENHUM_modulo_de_voz_importa_o_languagetool():
    """C-F3-9: LanguageTool roda fora do caminho quente. Batch, no avaliador.

    Um import é o primeiro passo para uma chamada, e uma chamada de rede
    dentro do loop entraria direto no orçamento de latência que a fase inteira
    existe para proteger.
    """
    for py in pathlib.Path("tutor/voice").glob("*.py"):
        assert "languagetool" not in py.read_text(encoding="utf-8"), py.name
