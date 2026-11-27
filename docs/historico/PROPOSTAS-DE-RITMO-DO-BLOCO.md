# Propostas de ritmo do bloco de gramática — documento, nada implementado

**Escrito em 2026-08-09. Nenhuma destas propostas foi implementada, e o formato
continua congelado em `dois_blocos/v3`** até a sessão 11 ser avaliada. Mexer
agora zeraria a comparação de versão pela terceira vez e o braço de tratamento
nunca sairia de n=1.

O que está aqui é o que o bloco 2.2 pediu: as propostas com **o número que cada
uma prevê**, e a leitura que o número obriga.

---

## §1 — De onde vêm os números

Bloco de gramática da sessão 10, turnos 17 a 50, contados com a mesma definição
de palavra que a view usa (`db.n_palavras`, registrada em runtime justamente
para não haver duas).

| | palavras |
|---|---|
| tutora | **437** |
| Bruno | **104** |
| **quota** | **19,2 %** — piso 60 % |

A quota do banco para este bloco é 19,5 %; a diferença de 0,3 pp é o recorte por
turno contra o recorte por `t_ms` da fronteira. Uso 19,2 % aqui porque é o
número que eu consigo decompor palavra a palavra.

**A decomposição é o que interessa:**

| o que a tutora falou | palavras | % da fala dela |
|---|---|---|
| emissão de tarefa (`Aufgabe N: … Bilde bitte …`) | 218 | 50 % |
| correção (`Richtig: …`) | 85 | 19 % |
| resto (transições, a pergunta de autoavaliação, as duas marcas) | 134 | 31 % |

Dentro das 218 de emissão, **112 são a mesma frase-moldura** — «Bilde bitte
einen vollständigen Satz damit.», 7 palavras, dita 16 vezes (10 tarefas + 6
reemissões).

---

## §2 — As propostas, com a previsão de cada uma

Tudo abaixo aplica a mudança aos números medidos da sessão 10. **É previsão
aritmética sobre uma sessão, n=1**, não estimativa de efeito: o que o Bruno faz
com mais espaço para falar é justamente o que ninguém mediu.

| | mudança | tutora | Bruno | quota prevista | Δ |
|---|---|---|---|---|---|
| **P1** | a moldura é dita **uma vez** no começo do bloco, e depois só o item | 325 | 104 | **24,2 %** | +5,0 pp |
| **P2** | reemissão verbatim sai do denominador (medição, não desenho) | 311 | 104 | **25,1 %** | +5,8 pp |
| **P3** | ele produz **duas** frases por item (afirmativa + uma variação) | 437 | 208 | **32,2 %** | +13,0 pp |
| **P4** | ela dá **pista** (`Kasus?`) em vez da forma pronta; ele reformula | 372 | 168 | **31,1 %** | +11,9 pp |
| **P1+P3+P4** | as três de desenho juntas | 260 | 272 | **51,1 %** | +31,9 pp |

Premissas explícitas das linhas P3 e P4, porque elas são as únicas que inventam
fala do Bruno: **P3** dobra o que ele disse (104 → 208), o que é o caso mais
favorável — duas frases de tamanho igual, sem ele encurtar a segunda; **P4**
troca as 85 palavras de correção por ~20 de pista e dá a ele uma segunda
tentativa nos 8 itens que errou, a 8 palavras cada (+64).

---

## §3 — A leitura que os números obrigam, e ela não é confortável

**Nenhuma combinação de ritmo chega aos 60 %.** Com as três mudanças de desenho
juntas — a mais otimista que eu consigo defender com aritmética — o bloco vai a
**51,1 %**, e continua reprovando.

O motivo é estrutural e dá para dizer em uma linha: **numa tarefa de drill, a
tutora enuncia o item e devolve a forma certa, e as duas coisas somam mais
palavras do que a frase que ele produz.** Para o Bruno chegar a 60 %:

| se a tutora ficar em… | ele precisaria dizer | contra as 104 que disse |
|---|---|---|
| 437 palavras (hoje) | 656 | **6,3×** |
| 325 palavras (P1) | 488 | 4,7× |
| 260 palavras (P1+P3+P4) | 390 | **3,8×** |

Isso é uma conclusão sobre o **piso**, não só sobre o bloco. O piso de 60 % foi
posto para a sessão inteira, onde a conversa livre pode carregá-lo; aplicado a
um drill, ele mede a definição de drill. As saídas são duas, e as duas são
decisão do Bruno:

1. **O bloco deixa de ser drill** — ele produz vários enunciados por item e a
   tutora só aponta. É a direção P3+P4, e ainda assim para em ~51 %.
2. **O drill tem piso próprio, declarado e justificado** — e aí o número não é
   «falha do bloco», é «este bloco mede outra coisa». Isso exige escrever o
   piso novo com a razão dele, e é o tipo de decisão que o §D proíbe eu tomar
   sozinho.

O que **não** é saída: mudar o recorte para o número subir. Foi o que o F5.1 já
impediu uma vez, quando a quota de 23,8 % da sessão 9 virou 13,1 % ao ser medida
contra a fronteira certa.

---

## §4 — Repetição: custo ou exercício?

O bloco 2.2 pergunta, e a resposta muda o número em 5,8 pp, então ela precisa
ser explícita.

**Nas propostas acima, repetição é CUSTO** (é por isso que a P2 aparece separada
e não entra na combinação). Três razões:

1. O F5.16 declarou que repetir verbatim é **um evento** para a contagem de
   tarefas — o orçamento não infla. Isso é sobre *quantas tarefas houve*, e não
   sobre *quanta fala houve*. As palavras foram ditas: o Bruno as ouviu, e o
   tempo passou.
2. Das 6 reemissões, **4 vieram de ele pedir** («Kannst du das wiederholen,
   bitte?»). Chamar isso de exercício seria transformar dificuldade de escuta
   em prática deliberada.
3. A P2 é a única proposta que **melhora o número sem melhorar o bloco**. É
   exatamente a direção que absolve o desenho, e este projeto tem uma regra
   sobre isso.

**Se o Bruno decidir o contrário** — que ouvir o item duas vezes é parte do
exercício —, a P2 passa a ser legítima, mas então ela tem de entrar na
**legenda**, não só na conta. Um 25,1 % sem a legenda dizendo «reemissão fora do
denominador» é a legenda errada de novo.

---

## §5 — O aquecimento, e por que a proposta do enunciado já estava feita

O bloco 3.2 propõe que «o fim do aquecimento vire marca anunciada, como as
outras duas». **Ele já é**: `fronteira.MARCA_AQUECIMENTO_DE` («So, jetzt zum
Grammatikblock.») existe desde o bloco 6 do §B, e a sessão 10 é a primeira em
que ela foi dita — turno 17, e é por isso que a fronteira do aquecimento está
`marca` e não `alvo`. As «duas marcas ditas» da sessão 10 são essa e a de
fechamento.

O que **não** é ceiling nenhum é `AQUECIMENTO_MS = 240 000` (`runner.py:42`).
Ele não é dito à tutora, não entra no prompt e não interrompe nada: é só o valor
gravado em `session_blocks` **antes** de a marca ser procurada, e a marca o
sobrescreve. Na sessão 10 o aquecimento real foi **408 904 ms**, 70 % acima.

Proposta, para depois da sessão 11:

* renomear o valor para deixar claro que é **fallback**, não alvo — ele só
  sobrevive quando a marca não é dita;
* se o Bruno quiser um teto de verdade, ele precisa **entrar no prompt**, e isso
  é mudança de formato.

**O número continua `NAO_CALIBRADO`.** Uma medição não calibra nada: 408,9 s é
n=1. A série já é obtível sem instrumento novo — é `t_end_ms` do bloco
`aquecimento` quando `fronteira = 'marca'` —, e o segundo ponto dela é a
sessão 11.

### §5.1 — o segundo ponto chegou, e ele subiu

Sessão 11: **526 124 ms**, contra 408 904 da 10 e os 240 000 declarados. A série
é 408,9 s · 526,1 s, e o valor declarado está agora **119 % abaixo** do último.
Duas medições ainda não calibram — mas as duas apontam para o mesmo lado, e
nenhuma delas chegou perto do número escrito no código. O aquecimento da 11
levou **8 min 46 s** de uma sessão de 27 min 55 s: 31 % dela.

Isso interage com o §3 deste documento de um jeito que não estava previsto. A
quota do aquecimento da 11 é **36,2 %**, a melhor de qualquer bloco de qualquer
sessão já medida — e é o bloco em que ninguém desenhou nada. O drill, desenhado
para ele falar, deu 27,2 %.

---

## §6 — A regra 0a promete itens que a agenda não tem (F5.28)

Achado da sessão 11, e é do PLANNER, não do modelo.

O tópico foi `genus`, cuja tarefa é «Nenne fünf Substantive ohne Artikel». A
agenda do dia trouxe **quatro** substantivos em dez alvos. A tutora usou os
alvos que havia, e **seis dos dez itens do drill eram verbos e um adjetivo**:
ela pediu o artigo de `zusenden`, `finden`, `ragen`, `zusammenpassen`,
`ausgeglichen` e `missverstehen`, nominalizando-os. O Bruno protestou duas
vezes — «zusammenpassen ist ein Verb», «Hagen ist eine Verb» — e nos dois casos
ela respondeu «Richtig: das Zusammenpassen» e seguiu.

Ela não desobedeceu. A regra 0a do prompt afirma, literalmente, «Die Liste oben
gibt dir fünf davon», e ninguém tinha conferido essa afirmação contra a lista.

Medido em `scripts/itens_por_categoria.py`, contra as **11 agendas reais**:

| categoria | pede | agendas que cumprem |
|---|---|---|
| adjektivdeklination | 3 substantivos | 11 de 11 |
| kasus_rektion | 4 verbos | 7 de 11 |
| genus | 5 substantivos | **3 de 11** |
| praepositionalverb | 5 verbos | **3 de 11** |
| kollokation | 5 substantivos | **3 de 11** |
| genitiv | 8 substantivos (4 pares) | **0 de 11** |

Substantivos por agenda: mín 3 · mediana 4 · máx 6. Verbos: mín 2 · mediana 4 ·
máx 6. E o orçamento não é a primeira rodada: são **10 tarefas**, logo 10 itens
da classe certa, e **nenhuma agenda da história passou de 6**.

Duas consequências que valem separado:

1. **`kollokation` foi o tópico da sessão 9** e pede 5 substantivos; aquela
   agenda tinha 4. O bloco que «acabou em 66,2 s» tinha esse problema também, e
   ele nunca apareceu porque o bloco morreu antes.
2. **O tópico da sessão 12, pela escolha de hoje, é `genitiv`** — o único que
   **nenhuma** agenda já foi capaz de alimentar. Rodar a 12 sem decidir nada
   aqui é rodar o pior caso da tabela.

### As saídas, e nenhuma foi implementada

Mexer no prompt é mudança de FORMATO (C-F5-1), e o formato está congelado em
`dois_blocos/v3` com **n=2** desde hoje. Trocar agora zera a comparação pela
terceira vez.

* **S1 — o planner filtra por classe.** `gramatica.escolher()` passaria a
  recusar tópico cuja exigência a agenda do dia não cobre, e cairia para o
  seguinte da lista. Custo: os tópicos caros (`genitiv`, `genus`) quase nunca
  seriam escolhidos, e é uma decisão pedagógica disfarçada de filtro técnico.
* **S2 — a regra 0a para de prometer.** Trocar «Die Liste oben gibt dir N
  davon» por «pega da lista o que servir; o resto você inventa». Honesto, e não
  resolve nada: ela já inventa, o que muda é a legenda.
* **S3 — o prompt recebe a classe de cada alvo.** A agenda já sabe (`wortart`
  está no JSON e não vai ao prompt). Mais promissora e a mais invasiva.
* **S4 — não fazer nada, e declarar.** `genus` sobre verbo nominalizado é
  alemão real; o custo é o Bruno gastar turno protestando, o que ele fez duas
  vezes em dez tarefas.

**Decisão do Bruno.** O que este documento não faz é escolher.
