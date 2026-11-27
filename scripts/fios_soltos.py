"""Funções públicas sem chamador — a varredura que o §1 do handoff pedia.

### Por que ela existe

Três vezes a mesma família de defeito:

* **Fase 4** — `gramatica.autoavaliar()` entregue com teste de unidade verde e
  **zero chamadores**. `grammar_blocks.self_assessment` era NULL, e o eixo de
  calibração parecia "0/0 por falta de sessão".
* **Fase 5, F5.3.4** — `facts.para_revisitar()` existia, e o prompt nunca
  recebia `fatos`. A memória inteira estava fora do caminho.
* **Fase 5, F5.17** — `reafirmar()`, `registrar_pergunta()` e `desmentir()`,
  a camada inteira do C-F4-6, sem chamador. Não era eixo vazio: era um LAÇO,
  porque nada saía de `provisorio` e a tutora refaria a mesma pergunta em toda
  sessão para sempre.

Um teste de unidade não distingue **«funciona»** de **«é alcançável»**, e é a
segunda coisa que faltava nas três vezes.

### O método, e o que ele não vê

AST, não `grep`. Coleta as funções públicas de nível de módulo em `tutor/` e
procura, em `tutor/` e `scripts/`, qualquer **referência** ao nome — chamada
(`nome(...)`, `modulo.nome(...)`), passagem como valor, decorador, entrada de
dicionário.

Referência e não só chamada, e a escolha custa alguma sensibilidade: a primeira
versão desta varredura só olhava `ast.Call` e acusou `n_palavras`, que é
registrada no sqlite por `con.create_function("n_palavras", 1, n_palavras)` — ou
seja, é usadíssima e nunca chamada por nome no Python. Acusar quem funciona é o
erro que faz a lista deixar de ser lida.

### F5.29 — a homonímia deixou passar um, e era o veredito

A primeira versão casava só por **nome**, e o topo deste arquivo declarava a
consequência: «dois módulos com uma função homônima se cobrem». A declaração
estava certa e o preço apareceu na sessão 11 — **`gramatica.julgar()` nunca teve
chamador**, e a varredura não a via porque `judge.julgar()` existe e é chamada
em `runner.py:361`. Duas funções, nomes iguais, módulos diferentes, e a que
importava era invisível. O eixo de veredito de gramática ficou `pendente` em
três blocos com a sessão 11 já avaliada.

Agora a referência é qualificada quando dá:

* `modulo.f(...)`, com `modulo` sendo o nome curto de um arquivo de `tutor/`,
  conta **só** para as funções daquele arquivo;
* `f(...)` solto, ou `qualquer_coisa.f` cuja base não seja um módulo conhecido,
  continua contando para todo mundo — não há como resolver, e chutar aqui
  acusaria quem funciona.

Ou seja, ela ficou mais sensível sem ficar mais acusatória: o caso ambíguo
continua caindo do lado permissivo. Dois módulos com o mesmo nome curto
(`voice/latency.py` e `session/latency.py`) continuam se cobrindo entre si, e
isso é o comportamento antigo restrito a eles.

As duas decisões erram para o mesmo lado: esta varredura pode **deixar passar**
um fio solto e não acusa um que não existe. Para o uso — achar o que ninguém
alcança — é o lado certo. E os três casos históricos (`autoavaliar`,
`para_revisitar`, `reafirmar`) não eram referenciados em lugar nenhum, então
continuariam pegos.

Não conta: teste, docstring, string, e o próprio `def`.
Conta: qualquer arquivo de `tutor/` (inclusive o mesmo módulo) e de `scripts/`.

Sai com código 1 se houver função pública sem chamador que não esteja declarada
morta em `MORTAS_DE_PROPOSITO`.
"""

from __future__ import annotations

import ast
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent

#: Morta de propósito, com o motivo. Uma entrada aqui é uma declaração de que
#: alguém olhou e decidiu — que é exatamente o que faltava nas três vezes.
MORTAS_DE_PROPOSITO: dict[str, str] = {
    # `gemini_c4` SAIU DAQUI porque saiu do código (Fase 6, decisão 5). A
    # declaração era «candidata a remoção — decisão do Bruno, porque é código
    # entregue», e a decisão veio. Deixar a linha aqui depois da remoção seria
    # um ponteiro morto, que é o que a auditoria do F5.24 já cobrou uma vez:
    # a lacuna se lê, o ponteiro morto se acredita. Ver o comentário no lugar
    # onde a função estava, em `tutor/evaluator/engines.py`.
    "dump_json":
        "Serializa o `Resultado` do avaliador. Nasceu para um `--json` do "
        "`eval run` que nunca foi ligado. Inofensiva: não toca banco nem API. "
        "Candidata a virar a saída citável do `eval run`, como o "
        "`latency report --json` já é.",
    "zerar_pedidos":
        "Costura de teste, e só. O contador de pedidos de fim é POR PROCESSO "
        "de propósito — é ele que faz o segundo clique ser ignorado depois de "
        "o pipeline já ter acabado —, e a suíte roda muitos casos no mesmo "
        "processo. Zerá-lo em produção rearmaria o botão no meio do "
        "encerramento, que é exatamente o dano que o contador existe para "
        "impedir. Ver `tutor/session/parada.py`, sessões 16 e 17.",
    "duracao_acima_do_limiar":
        "Medida do loopback (quanto da fala chegou ao endpoint). Tem teste e "
        "nenhum chamador de produção: o `harness audio` hoje só mede THD+N e "
        "inteligibilidade. É instrumento pronto para uma pergunta que ainda "
        "não foi feita — e por §D não se constrói tela para eixo sem uso.",
    "canais_suportados":
        "Diria quantos canais o dispositivo declara, para a mensagem de erro "
        "de `devices.checar_saida()`. Ligá-la melhoraria o texto quando o fone "
        "não aceitar estéreo. NÃO ligada agora de propósito: mexe no caminho "
        "de áudio na véspera da sessão 11, e o ganho é uma frase melhor num "
        "erro que hoje já diz o que fazer.",
}


def _publicas(caminho: pathlib.Path) -> list[tuple[str, int]]:
    arvore = ast.parse(caminho.read_text(encoding="utf-8"), str(caminho))
    fora = []
    for no in arvore.body:            # só nível de módulo: método não conta
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and not no.name.startswith("_"):
            # Comando de CLI é chamado pelo typer, não por código nosso.
            decorado = any(
                isinstance(d, ast.Call) and getattr(d.func, "attr", "") in
                ("command", "callback", "fixture")
                for d in no.decorator_list)
            if not decorado:
                fora.append((no.name, no.lineno))
    return fora


def _referenciados(
    arquivos: list[pathlib.Path], modulos: set[str],
) -> tuple[set[str], dict[str, set[str]]]:
    """`(globais, por_modulo)`.

    `globais` são as referências que não dá para atribuir a um módulo — nome
    solto, ou atributo de uma base que não é módulo conhecido. Elas contam para
    todo mundo, de propósito: resolver a origem exigiria seguir imports e
    reatribuições, e errar aí acusaria função que funciona.
    """
    globais: set[str] = set()
    por_modulo: dict[str, set[str]] = {}
    for f in arquivos:
        try:
            arvore = ast.parse(f.read_text(encoding="utf-8"), str(f))
        except SyntaxError:
            continue
        # F6.13. O ALIAS derrotava a qualificação por módulo, e o buraco foi
        # achado por acidente: escrevi uma `profile.ler()` sem chamador, esta
        # varredura passou limpa, e o motivo era `from tutor.session import
        # canal as C` noutro arquivo. `C.ler(...)` caía no ramo permissivo —
        # `C` não é nome de arquivo conhecido —, e `ler` passava a contar como
        # uso de QUALQUER `ler()` do projeto.
        #
        # É o F5.29 um degrau acima: casava por nome, passou a casar por
        # módulo, e o alias desfazia a qualificação em silêncio. Resolver o
        # alias é barato e não inventa nada — o `asname` está no próprio
        # `import`, e o que ele aponta é o nome do módulo, não um palpite.
        apelidos: dict[str, str] = {}
        for no in ast.walk(arvore):
            if isinstance(no, ast.ImportFrom):
                for a in no.names:
                    if a.asname and a.name in modulos:
                        apelidos[a.asname] = a.name
            elif isinstance(no, ast.Import):
                for a in no.names:
                    curto = a.name.rsplit(".", 1)[-1]
                    if a.asname and curto in modulos:
                        apelidos[a.asname] = curto

        for no in ast.walk(arvore):
            if isinstance(no, ast.Name) and isinstance(no.ctx, ast.Load):
                globais.add(no.id)
            elif isinstance(no, ast.Attribute) and isinstance(no.ctx, ast.Load):
                base = no.value.id if isinstance(no.value, ast.Name) else None
                base = apelidos.get(base, base)
                if base in modulos:
                    por_modulo.setdefault(base, set()).add(no.attr)
                else:
                    globais.add(no.attr)
        # `from x import y` NÃO entra: o alias de um import não é `ast.Name`,
        # e um módulo de fachada que só reexporta não deve contar como uso. Era
        # assim que `autoavaliar` aparecia "usado" em `grep`.
    return globais, por_modulo


def varrer() -> list[tuple[str, str, int]]:
    """`[(modulo, funcao, linha)]` das públicas que ninguém chama."""
    fontes = sorted(RAIZ.joinpath("tutor").rglob("*.py"))
    chamadores = fontes + sorted(RAIZ.joinpath("scripts").glob("*.py"))
    modulos = {f.stem for f in fontes}
    globais, por_modulo = _referenciados(chamadores, modulos)

    soltas = []
    for f in fontes:
        rel = f.relative_to(RAIZ).as_posix()
        # A referência qualificada só vale para o módulo em que a função mora.
        # `judge.julgar` não alcança `gramatica.julgar`, e era isso que escondia
        # o oitavo fio solto.
        deste = por_modulo.get(f.stem, set())
        for nome, linha in _publicas(f):
            if nome not in globais and nome not in deste:
                soltas.append((rel, nome, linha))
    return soltas


def main() -> int:
    soltas = varrer()
    naodeclaradas = [s for s in soltas if s[1] not in MORTAS_DE_PROPOSITO]
    declaradas = [s for s in soltas if s[1] in MORTAS_DE_PROPOSITO]

    print(f"funções públicas sem chamador: {len(soltas)}")
    if declaradas:
        print("\n  declaradas mortas de propósito:")
        for mod, nome, linha in declaradas:
            print(f"    {mod}:{linha}  {nome}()")
            print(f"        {MORTAS_DE_PROPOSITO[nome]}")
    if naodeclaradas:
        print("\n  NÃO DECLARADAS — fio solto ou declaração faltando:")
        for mod, nome, linha in naodeclaradas:
            print(f"    {mod}:{linha}  {nome}()")
        print("\nOu ligue a função, ou acrescente-a a MORTAS_DE_PROPOSITO com "
              "o motivo. As duas saídas são legítimas; o que não é legítimo é "
              "ela ficar aí sem ninguém ter decidido.")
        return 1
    print("\nnenhum fio solto novo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
