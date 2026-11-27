"""I-3 e o insumo do I-2. Determinístico, sem API.

Os casos não são inventados: vêm do §10 e do que o próprio deck do Bruno já
mostrou (R inicial virando H).
"""

from __future__ import annotations

from tutor.evaluator.divergence import (
    comparar, concordam, similaridade, tokenizar,
)


def test_engines_iguais_nao_produzem_divergencia():
    t = "ich habe nach Hause gegangen"
    assert comparar(t, t) == []


def test_r_inicial_virando_h_aparece_como_substituicao():
    """O sinal de pronúncia que só existe porque duas engines discordam."""
    d = comparar("wir haben den Regelkreis entworfen",
                 "wir haben den Hägelkreis entworfen")
    assert len(d) == 1
    assert (d[0].span_a, d[0].span_b) == ("Regelkreis", "Hägelkreis")
    assert d[0].kind == "substitution"
    assert d[0].token_index == 3


def test_omissao_de_um_lado_e_divergencia_legitima():
    """Uma engine ouviu a hesitação, a outra não. Span vazio é dado, não bug."""
    d = comparar("ich habe ähm das gemacht", "ich habe das gemacht")
    assert len(d) == 1
    assert d[0].span_a == "ähm"
    assert d[0].span_b == ""
    assert d[0].kind == "deletion"


def test_pontuacao_e_caixa_nao_viram_divergencia():
    """Senão toda frase divergiria e o sinal real se perderia no ruído."""
    assert comparar("Ich habe das gemacht.", "ich habe das gemacht") == []


def test_systeme_e_systemen_sao_tokens_diferentes():
    """A frase 06 do §10. Substring diria que um contém o outro."""
    d = comparar("mit die Systeme", "mit den Systemen")
    assert d and any(x.span_a == "die Systeme" or "Systeme" in x.span_a for x in d)


L = 0.50  # `EvaluatorSettings.agreement_min_ratio`; explícito nos testes


def test_concordancia_e_sobre_o_segmento_nao_sobre_o_trecho():
    """F2.11. I-2 pergunta se a segunda engine estava ouvindo.

    O err 32 da sessão 6, reduzido: as duas engines transcreveram `in der
    Suche` — o erro de regência está confirmado pelas duas — e a definição
    antiga negava acordo por causa de `eine`/`einer`, que não é o erro.
    """
    a = "deshalb bin ich nicht eigentlich in der Suche eine Werkstudentstelle"
    b = "Deshalb bin ich nicht eigentlich in der Suche einer Werkstudensstelle."
    assert concordam(a, b, limiar=L)


def test_engine_que_nao_estava_ouvindo_nao_concorda():
    """O caso que I-2 tem de pegar: a C2 devolveu alucinação de silêncio.

    Literal da sessão 6, seg12.
    """
    gem = "Ähm, ich habe gestern eine Uhr gekauft und das war ziemlich kaputt."
    groq = "Vielen Dank."
    assert not concordam(gem, groq, limiar=L)


def test_exigir_acordo_sobre_o_proprio_erro_seria_exigir_erro_igual():
    """seg9 da sessão 6: `feschtenden` × `festverstanden`.

    O mesmo áudio, duas grafias do mesmo tropeço. A definição antiga chamava
    isso de discordância — o que é pedir que as duas engines errem igual.
    """
    gem = "nicht eigentlich feschtenden hast. Ich, ich habe gesagt, dass"
    groq = ("Nichts eigentlich, äh, festverstanden, äh, hast. "
            "Ich, ich habe gesagt, dass, ja,")
    assert concordam(gem, groq, limiar=L)


def test_caixa_e_pontuacao_nao_derrubam_a_concordancia():
    assert concordam("Ich habe das gemacht.", "ich habe das gemacht", limiar=L)


def test_transcript_vazio_de_um_lado_nunca_concorda():
    """Divergência por omissão é legítima e não é acordo."""
    assert not concordam("ich habe das gemacht", "", limiar=L)
    assert similaridade("ich habe das gemacht", "") == 0.0


def test_limiar_e_parametro_nomeado_nao_literal():
    """0,50 não é calibrado; o código não pode fingir que é."""
    a, b = "ich habe mit die Systeme gearbeitet", "ich habe mit den Systemen gearbeitet"
    assert concordam(a, b, limiar=0.50)
    assert not concordam(a, b, limiar=0.90)


def test_tokenizar_pega_letras_alemas():
    assert tokenizar("Häsitationen, ähm — Überstunde!") == [
        "Häsitationen", "ähm", "Überstunde"
    ]


def test_ancorado_recusa_trecho_ausente():
    """O modelo devolvendo a correção no lugar do trecho falado."""
    from tutor.evaluator.divergence import ancorado
    assert not ancorado("ich habe die Geschirr gespült", "das Geschirr")
    assert ancorado("ich habe die Geschirr gespült", "die Geschirr")


def test_ancorado_recusa_trecho_vazio():
    from tutor.evaluator.divergence import ancorado
    assert not ancorado("qualquer coisa", "")
