"""Fase 6, bloco 14 — o sistema visual, e por que ele é um módulo e não um CSS.

### O dono único do desenho

Antes disto havia uma string `_CSS` dentro de `dashboard.py` e um `_JS_SESSAO`
dentro de `servidor.py`, e as duas telas coincidiam por hábito. Agora coincidem
por construção: **este módulo é o único lugar onde uma cor, um espaçamento ou um
raio é escolhido**, e tanto a GUI quanto o `reports/dashboard.html` estático
montam a folha daqui. `dashboard._CSS` continua existindo com o mesmo nome e o
mesmo uso — ele passou a ser `css()`.

### «Tipo Duolingo» lido corretamente

O pedido foi «tipo Duolingo». A leitura útil disso **não** é mascote e confete:
é **uma coisa por tela, o próximo passo sempre óbvio, e nenhum número sem
legenda ao lado**. Este projeto tem doze itens de falha silenciosa, e a tela
bonita que esconde o estado é o 9º deles outra vez — o `push --escrever` que
parecia travado e estava só fazendo backup. Por isso, aqui:

- **três estados desenhados por componente** (`ESTADOS`): vazio, carregando,
  erro. «Não apareceu nada na tela» não pode ser indistinguível de «não há
  nada», e um componente sem os três não entra na página;
- `NAO_CALIBRADO` tem **cor própria**, e ela não é a de um número medido;
- nenhum emoji como ícone semântico — `icone()` devolve SVG inline.

### As duas famílias de cor, e a colisão que quase aconteceu

O enunciado pede «uma cor para medido, uma para declarado e não calibrado, uma
para acima do corte». Mas o dashboard já usava `.acima` em **verde**, no sentido
de «acima do piso de 60 %», que é bom — e «acima do corte de 3,0 pal/s» é ruim.
A mesma palavra, dois significados opostos, e uma cor só entre as duas seria
legenda errada, que é pior que legenda ausente (achado 7 da Fase 4).

Então são **duas famílias**, e elas nunca se misturam:

- `PROCEDENCIA` — o que se sabe sobre a origem do número: `medido`,
  `nao_calibrado`, `acima_do_corte`, `desconhecida`;
- `VEREDITO` — o que o número diz contra uma fronteira: `aprovado`, `reprovado`.

`.acima`/`.abaixo` continuam existindo com o sentido de sempre (veredito), e a
ancoragem usa `.acima-do-corte`, que é outra cor e outra pergunta.

### Zero rede, e a fonte vendorizada

Nada de CDN, nada de npm, nada de `@import`, nada de fonte remota: há teste que
varre o HTML atrás de `http`, `<script` externo e `@import`. A fonte é a Inter
(OFL, `tutor/ui/estatico/OFL.txt`), variável, subset latino, **embutida em
`data:` URI** — o dashboard estático continua sendo um arquivo só que abre
offline. Sem o `.woff2`, a pilha cai para `system-ui` sem erro.

### Tema (redesign de 2026-10-25)

Segue o sistema (`prefers-color-scheme`), e o botão da barra lateral fixa
claro ou escuro em `<html data-tema>`. Os tokens de cada tema são UM dicionário
(`_ESCURO`, `_CLARO`), escrito duas vezes na folha só porque o CSS não tem
como dizer «sistema escuro OU botão escuro» num seletor só.
"""

from __future__ import annotations

# --------------------------------------------------------------------- cores
#: O que se sabe sobre a PROCEDÊNCIA de um número. Uma cor por estado
#: epistêmico, e a mesma cor nas quatro telas. `desconhecida` existe porque o
#: F6.1 provou que dois estados fazem «sem âncora» e «âncora limpa» sairem
#: iguais, e três nunca colapsam em dois.
PROCEDENCIA: dict[str, str] = {
    "medido": "--medido",
    "nao_calibrado": "--nao-calibrado",
    "acima_do_corte": "--acima-do-corte",
    "desconhecida": "--desconhecida",
}

#: O que o número diz contra uma fronteira. Família separada de PROCEDENCIA de
#: propósito: um número medido pode reprovar, e um não calibrado não pode nem
#: aprovar nem reprovar — é por isso que o drill sai sem veredito (F6.3).
VEREDITO: dict[str, str] = {
    "aprovado": "--aprovado",
    "reprovado": "--reprovado",
}

#: Todo componente desenha os três. A tupla é iterada pelo teste: componente
#: que não declare os três não passa.
ESTADOS: tuple[str, str, str] = ("vazio", "carregando", "erro")

#: O texto padrão de cada estado. Genérico é pior que nada aqui — «carregando»
#: sozinho não diz o que está carregando —, então quem chama passa o seu; estes
#: são o piso, para que nenhum estado saia mudo.
TEXTO_DO_ESTADO: dict[str, str] = {
    "vazio": "não há linha para mostrar — isto é o dado, não uma falha",
    "carregando": "buscando no banco — se isto ficar aqui, o problema é a "
                  "consulta, não a sua conexão",
    "erro": "não deu para ler. O que falhou está escrito abaixo.",
}


def _fonte_embutida() -> str:
    """`@font-face` com a Inter em `data:` URI, ou nada se o arquivo faltar."""
    import base64
    import pathlib

    arq = pathlib.Path(__file__).with_name("estatico") / "inter-latin-wght-normal.woff2"
    try:
        b64 = base64.b64encode(arq.read_bytes()).decode("ascii")
    except OSError:
        return ""
    return ('@font-face { font-family: "Inter"; font-style: normal; '
            'font-weight: 100 900; font-display: swap; '
            f'src: url(data:font/woff2;base64,{b64}) format("woff2") }}\n')


#: Os tokens que mudam com o tema. O resto (escala, raio) é um só.
_CLARO: dict[str, str] = {
    "--papel": "#f6f7f9", "--caixa": "#ffffff", "--caixa-2": "#f0f2f5",
    "--caixa-3": "#e7eaef",
    "--tinta": "#14161b", "--tinta-fraca": "#5d636f", "--linha": "#e3e6eb",
    "--linha-forte": "#cfd4dc",
    "--realce": "#4f5bd5", "--realce-tinta": "#ffffff",
    "--realce-suave": "rgba(79,91,213,.10)",
    "--aluno": "#4f5bd5", "--aluno-tinta": "#ffffff",
    "--sombra": "0 1px 2px rgba(16,24,40,.04), 0 1px 3px rgba(16,24,40,.06)",
    "--sombra-alta": "0 4px 12px rgba(16,24,40,.08), 0 16px 40px rgba(16,24,40,.10)",
    "--medido": "#1f8a5b", "--nao-calibrado": "#9a6a00",
    "--acima-do-corte": "#c2410c", "--desconhecida": "#6b7280",
    "--aprovado": "#1f8a5b", "--reprovado": "#c2410c",
    "--leg": "#fdf8ea", "--leg-borda": "#e0bf63",
    "--correcao": "#fff7e6", "--correcao-borda": "#f0b429",
    # o rótulo «Correction» em #f0b429 dava 1,8:1 sobre o creme; este dá 5,6:1
    "--correcao-tinta": "#8a5a00",
    "--foco": "#4f5bd5",
}

_ESCURO: dict[str, str] = {
    "--papel": "#0b0c10", "--caixa": "#13151b", "--caixa-2": "#1a1d24",
    "--caixa-3": "#232731",
    "--tinta": "#e8eaef", "--tinta-fraca": "#8d93a0", "--linha": "#242833",
    "--linha-forte": "#323744",
    "--realce": "#8b95ff", "--realce-tinta": "#0b0c10",
    "--realce-suave": "rgba(139,149,255,.12)",
    "--aluno": "#5865f2", "--aluno-tinta": "#ffffff",
    "--sombra": "0 1px 0 rgba(255,255,255,.03) inset, 0 1px 2px rgba(0,0,0,.4)",
    "--sombra-alta": "0 8px 24px rgba(0,0,0,.45), 0 24px 60px rgba(0,0,0,.35)",
    "--medido": "#4ade80", "--nao-calibrado": "#fbbf24",
    "--acima-do-corte": "#fb923c", "--desconhecida": "#9ca3af",
    "--aprovado": "#4ade80", "--reprovado": "#fb923c",
    "--leg": "rgba(251,191,36,.07)", "--leg-borda": "rgba(251,191,36,.45)",
    "--correcao": "rgba(251,191,36,.10)", "--correcao-borda": "#fbbf24",
    "--correcao-tinta": "#fbbf24",
    "--foco": "#8b95ff",
}


def _bloco(tokens: dict[str, str]) -> str:
    return "".join(f"  {k}: {v};\n" for k, v in tokens.items())


_TOKENS = (
    _fonte_embutida() + """
:root {
  color-scheme: light dark;

  /* Inter embutida (ver o topo do módulo); sem ela, a pilha do sistema. */
  --fonte: "Inter", system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  --fonte-num: ui-monospace, "Cascadia Mono", "Segoe UI Mono", Menlo, monospace;

  /* escala tipográfica */
  --t-xs: .75rem;  --t-sm: .84rem; --t-md: .94rem; --t-lg: 1.08rem;
  --t-xl: 1.45rem; --t-2xl: 1.9rem; --t-3xl: 2.6rem;

  /* escala de espaçamento */
  --e-1: .25rem; --e-2: .5rem;  --e-3: .75rem; --e-4: 1rem;
  --e-5: 1.5rem; --e-6: 2rem;   --e-7: 3rem;   --e-8: 4rem;

  /* raio */
  --r-sm: 8px; --r-md: 14px; --r-lg: 20px; --r-full: 999px;

  /* largura da barra lateral */
  --lateral: 15rem;
""" + _bloco(_CLARO) + """
  /* a barra da quota usava estes dois nomes sem que existissem */
  --alvo: var(--aprovado); --alerta: var(--reprovado);
}

@media (prefers-color-scheme: dark) {
  :root:not([data-tema=claro]) {
""" + _bloco(_ESCURO) + """  }
}
:root[data-tema=escuro] {
""" + _bloco(_ESCURO) + """  color-scheme: dark;
}
:root[data-tema=claro] { color-scheme: light }
""")


_BASE = """
* { box-sizing: border-box }

html { background: var(--papel) }
body {
  margin: 0; padding: var(--e-6) clamp(1rem, 4vw, 3rem) var(--e-8);
  background: var(--papel); color: var(--tinta);
  font: var(--t-md)/1.6 var(--fonte);
  font-feature-settings: "cv11", "ss01";
  -webkit-font-smoothing: antialiased;
}
/* Sem barra (o dashboard estático): coluna centrada. Com barra: a coluna
   fica à direita dela. */
body:not(:has(> nav.barra)) { max-width: 72rem; margin-inline: auto }
body > :not(nav):not(script) { max-width: 72rem }

h1 { font-size: var(--t-xl); font-weight: 700; margin: 0 0 var(--e-1);
     letter-spacing: -.02em }
h2 { font-size: var(--t-lg); font-weight: 650; margin: var(--e-7) 0 var(--e-3);
     letter-spacing: -.01em }
/* `.rotulo`: um h2 com cara de h3, para a hierarquia não pular h1 → h3. */
h3, .rotulo { font-size: var(--t-xs); margin: var(--e-5) 0 var(--e-2);
     color: var(--tinta-fraca); font-weight: 600; letter-spacing: .06em;
     text-transform: uppercase }
p { margin: var(--e-2) 0; text-wrap: pretty }
a { color: var(--realce); text-underline-offset: 2px }
code { font-family: var(--fonte-num); font-size: .88em; background: var(--caixa-2);
       border: 1px solid var(--linha); border-radius: 6px; padding: .05em .35em }
pre { white-space: pre-wrap; overflow-x: auto }
::selection { background: var(--realce-suave) }

.sub { color: var(--tinta-fraca); font-size: var(--t-sm); margin: 0 0 var(--e-5) }

/* Foco visível SEMPRE. Um foco invisível é uma tela que só funciona com
   mouse, e o interruptor de legenda tem de funcionar com o teclado enquanto
   ele fala alemão. */
:focus-visible { outline: 3px solid var(--foco); outline-offset: 2px;
                 border-radius: var(--r-sm) }

/* Alvo de toque >= 44 px em tudo que se clica. */
button, .botao, input[type=submit], select, summary {
  min-height: 44px; font-family: inherit; font-size: var(--t-sm);
}
input, select, textarea { font: inherit; color: var(--tinta);
  background: var(--caixa); border: 1px solid var(--linha-forte);
  border-radius: var(--r-sm); padding: var(--e-2) var(--e-3); max-width: 100% }
input:focus, select:focus, textarea:focus { border-color: var(--realce) }

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: .001ms !important; animation-iteration-count: 1 !important;
    transition-duration: .001ms !important; scroll-behavior: auto !important;
  }
}
"""


_COMPONENTES = """
/* ------------------------------------------------------------------ cartão */
.cartao { background: var(--caixa); border: 1px solid var(--linha);
  border-radius: var(--r-md); padding: var(--e-4) var(--e-5);
  margin: var(--e-3) 0; box-shadow: var(--sombra) }
.cartao > h2:first-child, .cartao > h3:first-child { margin-top: 0 }

.grade { display: grid; gap: var(--e-3);
  grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr)) }
.grade > .cartao { margin: 0 }

/* ------------------------------------------------------------- os números */
.num { font-size: var(--t-2xl); font-weight: 650; line-height: 1.1;
       font-variant-numeric: tabular-nums; letter-spacing: -.03em }
.num-mestre { font-size: var(--t-3xl) }
.den { color: var(--tinta-fraca); font-size: var(--t-sm) }
.mono { font-family: var(--fonte-num); font-variant-numeric: tabular-nums }

/* KPI: o rótulo em cima, o número, a linha que o explica. */
.kpi h3, .kpi .rotulo { margin: 0 0 var(--e-2) }
.kpi .num { margin-bottom: var(--e-1) }

/* PROCEDÊNCIA: a mesma cor quer dizer a mesma coisa nas quatro telas. */
.medido { color: var(--medido) }
.nao-calibrado { color: var(--nao-calibrado) }
.acima-do-corte { color: var(--acima-do-corte) }
.desconhecida { color: var(--desconhecida) }

/* VEREDITO: outra família, outra pergunta. `.acima`/`.abaixo` são o piso da
   quota e existem desde a Fase 4 com este sentido — não os reaproveite para
   «acima do corte de pal/s», que é a colisão descrita no topo do módulo. */
.acima { color: var(--aprovado); font-weight: 650 }
.abaixo { color: var(--reprovado); font-weight: 650 }

.selo { display: inline-flex; align-items: center; gap: var(--e-1);
  border-radius: var(--r-full); padding: .1rem .55rem; font-size: var(--t-xs);
  font-weight: 600; border: 1px solid currentColor; white-space: nowrap }
.chip { display: inline-flex; align-items: center; gap: var(--e-1);
  border-radius: var(--r-full); padding: .15rem .6rem; font-size: var(--t-xs);
  font-weight: 600; background: var(--caixa-2); color: var(--tinta-fraca);
  border: 1px solid var(--linha); white-space: nowrap }
.chip-realce { background: var(--realce-suave); color: var(--realce);
  border-color: transparent }
.n1 { display: inline-block; background: var(--caixa-3); color: var(--tinta-fraca);
  border-radius: var(--r-sm); padding: .05rem .4rem; font-size: var(--t-xs);
  vertical-align: middle; margin-left: var(--e-1); font-weight: 600 }
.cego { display: inline-block; border: 1px dashed var(--linha-forte);
  border-radius: var(--r-sm); padding: .05rem .45rem; font-size: var(--t-xs);
  color: var(--tinta-fraca) }

/* ------------------------------------------------------------- a legenda */
.legenda { background: var(--leg); border: 1px solid var(--leg-borda);
  border-radius: var(--r-sm);
  padding: var(--e-2) var(--e-3); margin: var(--e-3) 0 0;
  font-size: var(--t-sm); line-height: 1.55; color: var(--tinta) }
.legenda b { letter-spacing: .01em }

/* --------------------------------------------------------------- tabelas */
table { border-collapse: collapse; width: 100%; font-size: var(--t-sm);
        margin: var(--e-2) 0 }
th, td { text-align: right; padding: var(--e-2) var(--e-3);
         border-bottom: 1px solid var(--linha) }
th:first-child, td:first-child { text-align: left }
th { font-weight: 600; color: var(--tinta-fraca); font-size: var(--t-xs);
     text-transform: uppercase; letter-spacing: .05em }
tbody tr:hover td, tr:hover > td { background: var(--caixa-2) }
td.na { color: var(--tinta-fraca) }
.rolagem { overflow-x: auto }
/* No celular a tabela larga rola dentro dela mesma, sem empurrar a página. */
@media (max-width: 700px) { table { display: block; overflow-x: auto } }

/* ----------------------------------------------------- detalhe atrás de um clique */
details { border-radius: var(--r-sm) }
details > summary { cursor: pointer; list-style: none; display: flex;
  align-items: center; gap: var(--e-2); padding: 0 var(--e-2);
  border-radius: var(--r-sm) }
details > summary::-webkit-details-marker { display: none }
details > summary::before { content: ""; width: .45rem; height: .45rem;
  border-right: 2px solid currentColor; border-bottom: 2px solid currentColor;
  transform: rotate(-45deg); transition: transform .15s ease; flex: 0 0 auto }
details[open] > summary::before { transform: rotate(45deg) }
details > summary:hover { background: var(--caixa-2) }

/* --------------------------------------------------------------- botões */
.botao { display: inline-flex; align-items: center; justify-content: center;
  gap: var(--e-2); padding: var(--e-2) var(--e-4); border-radius: var(--r-sm);
  border: 1px solid var(--linha-forte); background: var(--caixa); color: var(--tinta);
  font-weight: 600; cursor: pointer; text-decoration: none;
  transition: background .15s ease, border-color .15s ease, transform .05s ease }
.botao:hover:not([disabled]) { background: var(--caixa-2) }
.botao:active:not([disabled]) { transform: translateY(1px) }
.botao-principal { background: var(--realce); color: var(--realce-tinta);
  border-color: transparent }
.botao-principal:hover:not([disabled]) { background: var(--realce);
  filter: brightness(1.08) }
.botao-perigo { border-color: var(--reprovado); color: var(--reprovado) }
.botao[disabled], .botao[aria-disabled=true] { opacity: .5; cursor: not-allowed }
.botoes { display: flex; flex-wrap: wrap; gap: var(--e-2); margin: var(--e-3) 0 }
button:not(.botao):not(.modo) { border-radius: var(--r-sm); cursor: pointer;
  border: 1px solid var(--linha-forte); background: var(--caixa);
  color: var(--tinta); padding: 0 var(--e-4); font-weight: 600 }

/* ------------------------------------------------- OS TRÊS ESTADOS (bloco 14)
   Componente sem os três não entra na página. O vazio diz que está vazio, o
   carregando diz que está buscando, o erro diz o que falhou — e nenhum dos
   três é «a tela em branco», que é o 9º item do placar. */
.estado { display: flex; align-items: flex-start; gap: var(--e-2);
  border-radius: var(--r-sm); padding: var(--e-3);
  font-size: var(--t-sm); line-height: 1.5 }
.estado svg { flex: 0 0 auto; margin-top: .15rem }
.estado-vazio { background: var(--caixa-2); color: var(--tinta-fraca);
  border: 1px dashed var(--linha-forte) }
.estado-carregando { background: var(--caixa-2); color: var(--tinta-fraca);
  border: 1px solid var(--linha) }
.estado-carregando svg { animation: girar 1s linear infinite }
.estado-erro { background: var(--leg); color: var(--acima-do-corte);
  border: 1px solid var(--acima-do-corte) }
@keyframes girar { to { transform: rotate(360deg) } }

/* ------------------------------------------------- navegação: barra lateral */
nav.barra { display: flex; flex-direction: column; gap: 2px;
  position: fixed; inset: 0 auto 0 0; width: var(--lateral);
  padding: var(--e-5) var(--e-3); background: var(--caixa);
  border-right: 1px solid var(--linha); overflow-y: auto; z-index: 10 }
body:has(> nav.barra) { padding-left: calc(var(--lateral) + clamp(1rem, 4vw, 3rem)) }
nav.barra .marca { display: flex; align-items: center; gap: var(--e-2);
  font-weight: 700; letter-spacing: -.01em; padding: 0 var(--e-3) var(--e-5);
  font-size: var(--t-md); color: var(--tinta); text-decoration: none }
nav.barra .marca-logo { display: grid; place-items: center; width: 28px;
  height: 28px; border-radius: 8px; background: var(--realce);
  color: var(--realce-tinta) }
nav.barra a, nav.barra button { display: flex; align-items: center;
  gap: var(--e-3); min-height: 40px; padding: 0 var(--e-3);
  border-radius: var(--r-sm); text-decoration: none; color: var(--tinta-fraca);
  border: 1px solid transparent; font-weight: 550; font-size: var(--t-sm);
  background: none; width: 100%; text-align: left; cursor: pointer }
nav.barra a:hover, nav.barra button:hover { background: var(--caixa-2);
  color: var(--tinta) }
nav.barra a[aria-current=page] { background: var(--realce-suave);
  color: var(--realce) }
nav.barra .espaco { flex: 1; min-height: var(--e-5) }
nav.barra .rodape { border-top: 1px solid var(--linha); padding-top: var(--e-3);
  display: flex; flex-direction: column; gap: 2px }

@media (max-width: 900px) {
  /* Quebra em linhas em vez de rolar de lado: rolando, Profile e Theme
     ficavam fora da tela sem pista nenhuma. */
  nav.barra { position: static; width: auto; flex-direction: row;
    flex-wrap: wrap; padding: var(--e-2);
    margin: 0 0 var(--e-5); border: 1px solid var(--linha);
    border-radius: var(--r-md) }
  body:has(> nav.barra) { padding-left: clamp(1rem, 4vw, 3rem) }
  nav.barra .marca, nav.barra .espaco { display: none }
  nav.barra a, nav.barra button { width: auto; white-space: nowrap }
  nav.barra .rodape { border: 0; padding: 0; flex-direction: row;
    flex-wrap: wrap }
}

/* ----------------------------------------------------------- abas (CSS puro) */
.abas { display: flex; flex-wrap: wrap; gap: var(--e-1);
  border-bottom: 1px solid var(--linha); margin: var(--e-4) 0 var(--e-3) }
.abas > input { position: absolute; opacity: 0; pointer-events: none }
.abas > label { display: inline-flex; align-items: center; gap: var(--e-2);
  min-height: 44px; padding: 0 var(--e-4); cursor: pointer;
  color: var(--tinta-fraca); font-weight: 600; font-size: var(--t-sm);
  border-bottom: 2px solid transparent; margin-bottom: -1px }
.abas > label:hover { color: var(--tinta) }
.abas > input:checked + label { color: var(--realce);
  border-bottom-color: var(--realce) }
.abas > input:focus-visible + label { outline: 3px solid var(--foco);
  outline-offset: -3px; border-radius: var(--r-sm) }
.abas > .painel-aba { display: none; order: 99; width: 100%;
  padding-top: var(--e-3) }
.abas > input:nth-of-type(1):checked ~ .painel-aba:nth-of-type(1),
.abas > input:nth-of-type(2):checked ~ .painel-aba:nth-of-type(2),
.abas > input:nth-of-type(3):checked ~ .painel-aba:nth-of-type(3),
.abas > input:nth-of-type(4):checked ~ .painel-aba:nth-of-type(4),
.abas > input:nth-of-type(5):checked ~ .painel-aba:nth-of-type(5) { display: block }
.texto-longo { white-space: pre-wrap; line-height: 1.7; max-width: 46rem }

/* ------------------------------------------------- lançador de aulas */
.modos { display: grid; gap: var(--e-3);
  grid-template-columns: repeat(auto-fit, minmax(13rem, 1fr)) }
.modo { display: flex; flex-direction: column; align-items: flex-start;
  gap: var(--e-2); text-align: left; padding: var(--e-4) var(--e-5);
  background: var(--caixa); color: var(--tinta);
  border: 1px solid var(--linha); border-radius: var(--r-md);
  box-shadow: var(--sombra); cursor: pointer; font: inherit; width: 100%;
  transition: border-color .15s ease, transform .15s ease, box-shadow .15s ease }
.modo:hover:not([disabled]) { border-color: var(--realce);
  transform: translateY(-2px); box-shadow: var(--sombra-alta) }
.modo[disabled] { opacity: .55; cursor: not-allowed }
.modo .modo-icone { display: grid; place-items: center; width: 40px;
  height: 40px; border-radius: 10px; background: var(--realce-suave);
  color: var(--realce) }
.modo b { font-size: var(--t-md) }
.modo span { color: var(--tinta-fraca); font-size: var(--t-sm); line-height: 1.45 }

/* ----------------------------------------------------- balões de conversa */
.conversa { display: flex; flex-direction: column; gap: var(--e-3);
  padding: var(--e-2) 0 }
.balao { max-width: min(42rem, 85%); padding: var(--e-3) var(--e-4);
  border-radius: var(--r-lg); line-height: 1.55; position: relative;
  animation: entrar .28s ease-out both }
.balao-tutora { align-self: flex-start; background: var(--caixa);
  border: 1px solid var(--linha); border-bottom-left-radius: 6px }
.balao-aluno { align-self: flex-end; background: var(--aluno);
  color: var(--aluno-tinta); border-bottom-right-radius: 6px }
.balao .quem { display: block; font-size: var(--t-xs); font-weight: 600;
  letter-spacing: .04em; text-transform: uppercase; opacity: .7;
  margin-bottom: var(--e-1) }
.balao .cortada { opacity: .7; font-style: italic }
.balao-marca { align-self: center; font-size: var(--t-xs);
  color: var(--tinta-fraca); background: var(--caixa-2);
  border: 1px solid var(--linha); border-radius: var(--r-full);
  padding: .2rem .8rem; animation: entrar .28s ease-out both }
.korrektur { display: block; margin: var(--e-2) 0; padding: var(--e-2) var(--e-3);
  background: var(--correcao); border: 1px solid var(--correcao-borda);
  border-radius: var(--r-sm) }
.korrektur::before { content: "Correction"; display: block;
  font-size: var(--t-xs); font-weight: 700; letter-spacing: .05em;
  text-transform: uppercase; color: var(--correcao-tinta);
  margin-bottom: .15rem }
@keyframes entrar { from { opacity: 0; transform: translateY(8px) }
                    to { opacity: 1; transform: none } }

/* ---------------------------------------------- histórico: lista + detalhe */
.dividido { display: grid; gap: var(--e-5);
  grid-template-columns: minmax(14rem, 18rem) minmax(0, 1fr) }
/* Coluna estreita à DIREITA (Home, detalhe da aula). Classe, não `style`:
   o inline anulava o media query e empilhava nada no celular. */
.dividido.lado { grid-template-columns: minmax(0, 1fr) minmax(16rem, 22rem) }
@media (max-width: 1100px) {
  .dividido, .dividido.lado { grid-template-columns: 1fr } }
.lista-sessoes { display: flex; flex-direction: column; gap: var(--e-1) }
.lista-sessoes a { display: flex; justify-content: space-between; gap: var(--e-2);
  align-items: center; padding: var(--e-2) var(--e-3); min-height: 44px;
  border-radius: var(--r-sm); text-decoration: none; color: var(--tinta);
  border: 1px solid transparent }
.lista-sessoes a:hover { background: var(--caixa-2) }
.lista-sessoes a[aria-current=page] { background: var(--realce-suave);
  border-color: transparent; color: var(--realce) }

/* -------------------------------------------- gráfico de barras por sessão */
.barras { display: grid; gap: var(--e-2) var(--e-4); align-items: center;
  grid-template-columns: minmax(9rem, max-content) minmax(0, 1fr) }
.barras .rot { font-size: var(--t-sm) }
.barras .rot small { display: block; color: var(--tinta-fraca);
  font-size: var(--t-xs) }
.barras svg { max-width: 100%; color: var(--realce) }
.barras svg text { fill: var(--tinta-fraca) }

/* -------------------------------------------------- herdados do dashboard */
.faixa { margin: var(--e-2) 0 var(--e-3) }
.faixa .rot { font-size: var(--t-xs); color: var(--tinta-fraca);
              margin-bottom: .15rem }
.hm { display: grid; gap: 2px; font-size: var(--t-xs); overflow-x: auto }
.hm div { padding: .2rem .3rem; text-align: center; border-radius: 2px }
.hm .rot { text-align: left; color: var(--tinta-fraca); white-space: nowrap }
svg { max-width: 100%; height: auto }
footer { margin-top: var(--e-7); padding-top: var(--e-4);
  border-top: 1px solid var(--linha); color: var(--tinta-fraca);
  font-size: var(--t-xs) }
"""


#: Ícones em SVG inline. Emoji como ícone semântico está proibido no enunciado
#: e a razão é boa: `⚠` é uma fonte diferente em cada máquina, muda de cor com
#: o tema do sistema e não tem `aria-label`. Todos herdam `currentColor`, então
#: a cor vem da classe de PROCEDENCIA/VEREDITO e não de dentro do ícone.
_ICONES: dict[str, str] = {
    "aviso": '<path d="M12 3 1.5 21h21L12 3Z"/><path d="M12 10v4"/>'
             '<path d="M12 17.5v.01"/>',
    "vazio": '<path d="M4 7h16"/><path d="M4 12h10"/><path d="M4 17h7"/>',
    "carregando": '<path d="M12 3a9 9 0 1 0 9 9"/>',
    "erro": '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5"/>'
            '<path d="M12 16.5v.01"/>',
    "legenda": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/>'
               '<path d="M12 7.5v.01"/>',
    "ok": '<path d="m4.5 12.5 5 5 10-11"/>',
    "olho": '<path d="M1.8 12S6 5.5 12 5.5 22.2 12 22.2 12 18 18.5 12 18.5'
            ' 1.8 12 1.8 12Z"/><circle cx="12" cy="12" r="3"/>',
    "olho-cortado": '<path d="M3 3l18 18"/><path d="M10.6 6.1A9.9 9.9 0 0 1 12'
                    ' 5.5c6 0 10.2 6.5 10.2 6.5a18 18 0 0 1-3.3 3.9"/>'
                    '<path d="M6.5 8.2A18 18 0 0 0 1.8 12S6 18.5 12 18.5a9.8'
                    ' 9.8 0 0 0 3.6-.7"/>',
    "parar": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "tocar": '<path d="M7 5.5 18.5 12 7 18.5V5.5Z"/>',
    # redesign 2026-10-25: barra lateral e lançador
    "casa": '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/>'
            '<path d="M10 21v-6h4v6"/>',
    "microfone": '<rect x="9" y="3" width="6" height="11" rx="3"/>'
                 '<path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3"/>',
    "livro": '<path d="M4 4.5A1.5 1.5 0 0 1 5.5 3H20v15H5.5A1.5 1.5 0 0 0 4 '
             '19.5v-15Z"/><path d="M4 19.5A1.5 1.5 0 0 0 5.5 21H20v-3"/>',
    "relogio": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "chat": '<path d="M4 5h16v11H9l-5 4V5Z"/>',
    "pessoa": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "lista": '<path d="m4 6 1.5 1.5L8 5"/><path d="M11 6h9"/>'
             '<path d="m4 12 1.5 1.5L8 11"/><path d="M11 12h9"/>'
             '<path d="m4 18 1.5 1.5L8 17"/><path d="M11 18h9"/>',
    "paleta": '<circle cx="12" cy="12" r="9"/><circle cx="8" cy="10" r="1"/>'
              '<circle cx="12" cy="7.5" r="1"/><circle cx="16" cy="10" r="1"/>'
              '<path d="M12 21a2.5 2.5 0 0 1 0-5h2a3 3 0 0 0 3-3"/>',
    "lua": '<path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5Z"/>',
    "gramatica": '<path d="M4 19 9 5l5 14"/><path d="M6 14h6"/>'
                 '<path d="M16 9h4"/><path d="M18 7v4"/>',
    "alvo": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/>'
            '<circle cx="12" cy="12" r="1"/>',
}


def icone(nome: str, tamanho: int = 16) -> str:
    """SVG inline, nunca emoji. Levanta se o nome não existir.

    Levantar é de propósito: um ícone que falha em silêncio vira um buraco na
    tela, e um buraco na tela é indistinguível de «não há nada» — que é o
    estado que este módulo inteiro existe para tornar visível.
    """
    if nome not in _ICONES:
        raise KeyError(f"ícone inexistente: {nome!r}. Os que existem: "
                       f"{sorted(_ICONES)}")
    return (f'<svg width="{tamanho}" height="{tamanho}" viewBox="0 0 24 24" '
            f'fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"'
            f' focusable="false">{_ICONES[nome]}</svg>')


def estado(tipo: str, texto: str | None = None, detalhe: str = "") -> str:
    """Um dos três estados, desenhado. `tipo` fora de `ESTADOS` levanta.

    A assinatura obriga o chamador a escolher um dos três — não há quarto
    caminho, e «devolver string vazia» deixou de ser opção. É o que faz o teste
    dos três estados poder iterar `ESTADOS` em vez de confiar numa lista escrita
    à mão que envelhece.
    """
    if tipo not in ESTADOS:
        raise ValueError(f"estado desconhecido: {tipo!r}. São {ESTADOS}.")
    import html as _html

    corpo = _html.escape(texto if texto is not None else TEXTO_DO_ESTADO[tipo])
    extra = (f'<br><span class="den mono">{_html.escape(detalhe)}</span>'
             if detalhe else "")
    return (f'<div class="estado estado-{tipo}" role="status">'
            f'{icone(tipo)}<span>{corpo}{extra}</span></div>')


def css() -> str:
    """A folha inteira. É daqui que a GUI e o dashboard estático saem iguais."""
    return _TOKENS + _BASE + _COMPONENTES
