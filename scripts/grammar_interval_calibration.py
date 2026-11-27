"""F4.5 — quantos tópicos cada configuração de intervalo deixa elegíveis.

Mesmo contrato do `cooldown_calibration.py` e do C-12: limiar não entra sem a
contagem que ele produz. Não escreve nada, não chama API:

    .venv\\Scripts\\python scripts\\grammar_interval_calibration.py

### Por que projetar, e não medir hoje

Hoje **zero blocos de gramática foram dados**, então todas as configurações
dão a mesma resposta: 17 elegíveis, sempre. Exatamente o que aconteceu com o
cooldown no F2.17. A diferença entre as configurações só é legível para a
frente, e a pergunta que ela responde não é pedagógica — é mecânica e tem
resposta hoje: **com 17 tópicos e K por sessão, em que dia o poço seca?**

### O que ele NÃO responde

Se 30/7 ensina melhor que 21/7. Não há um único veredito no banco. Quando
houver, a `v_gramatica_calibracao` é o lugar de olhar, e não este script.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import pathlib
import sys

for _fh in (sys.stdout, sys.stderr):
    with contextlib.suppress(AttributeError, ValueError):
        _fh.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tutor.planner.gramatica import CATEGORIAS  # noqa: E402

#: `(superado, reincidiu)` em dias. O 1º par é o 30/7 do F2.17, transposto.
CONFIGS = [(30, 7), (30, 14), (21, 7), (14, 7), (14, 3)]

#: Tamanhos de bloco a testar. 2 é o 1 reativo + 1 rotativo do módulo.
BLOCOS = (1, 2, 3)

#: Cadência de sessões, em dias. O Bruno fez 8 sessões em 3 dias, mas a
#: cadência de projeto é diária — usar a real (2,7/dia) projetaria um regime
#: de teste como se fosse rotina.
CADENCIA = 1

#: Quantas das que forem ensinadas reincidem. Não é medido — é PARÂMETRO, e
#: por isso a tabela roda os dois extremos e o meio, em vez de fingir um valor.
TAXAS_REINCIDENCIA = (0.0, 0.5, 1.0)

HORIZONTE_D = 120


def simular(superado: int, reincidiu: int, k: int, p_rein: float) -> dict:
    """Roda `HORIZONTE_D` dias e conta. Determinístico: reincidência por índice."""
    proximo: dict[str, float] = {c: 0.0 for c in CATEGORIAS}  # dia de elegibilidade
    n_dado = 0
    dias_secos = 0
    dias_com_bloco = 0
    primeiro_seco: int | None = None
    ordem = 0

    for dia in range(0, HORIZONTE_D, CADENCIA):
        livres = [c for c in CATEGORIAS if proximo[c] <= dia]
        if len(livres) < k:
            dias_secos += 1
            if primeiro_seco is None:
                primeiro_seco = dia
        dias_com_bloco += 1
        # Mais frio primeiro; empate pela ordem da taxonomia (determinístico).
        livres.sort(key=lambda c: (proximo[c], CATEGORIAS.index(c)))
        for c in (livres or list(CATEGORIAS))[:k]:
            rein = (ordem % max(1, round(1 / p_rein))) == 0 if p_rein else False
            ordem += 1
            proximo[c] = dia + (reincidiu if rein else superado)
            n_dado += 1

    nunca = sum(1 for c in CATEGORIAS if proximo[c] == 0.0)
    return {"dias_secos": dias_secos, "sessoes": dias_com_bloco,
            "blocos": n_dado, "primeiro_seco": primeiro_seco, "nunca": nunca}


def main() -> int:
    print()
    print(f"Elegibilidade de tópicos de gramática — {len(CATEGORIAS)} tópicos, "
          f"horizonte de {HORIZONTE_D} dias, 1 sessão/dia")
    print()
    cab = (f"{'config':>9} | {'K':>2} | {'reincid.':>8} | {'blocos':>6} | "
           f"{'sessões secas':>13} | 1ª seca")
    print(cab)
    print("-" * len(cab))
    for sup, rei in CONFIGS:
        for k in BLOCOS:
            for p in TAXAS_REINCIDENCIA:
                r = simular(sup, rei, k, p)
                seco = f"{r['dias_secos']:>3}/{r['sessoes']:<3}"
                print(f"{f'{sup}/{rei}':>9} | {k:>2} | {p:>7.0%} | "
                      f"{r['blocos']:>6} | {seco:>13} | "
                      f"{('dia ' + str(r['primeiro_seco'])) if r['primeiro_seco'] is not None else '—'}")
            print()

    print("Como ler 'sessão seca': a sessão em que NÃO havia K tópicos dentro do")
    print("intervalo. O `gramatica.escolher()` não deixa o bloco vazio — ele cai")
    print("para o mais frio e DEVOLVE UM AVISO. Sessão seca não é falha; é a")
    print("frequência com que o intervalo passa a ser decorativo.")
    print()
    print("Nenhum número acima é afirmação pedagógica. A taxa de reincidência é")
    print("parâmetro varrido, não medida: existem 0 vereditos no banco.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
