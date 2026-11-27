# Proposta de missão (TBLT) — documento, nada implementado

**Escrito em 2026-08-16. REVISADO em 2026-08-16 (mesma data, timestamp
2026-08-16T12:00:00 — depois da leitura do Bruno, antes de qualquer sessão de
missão).** O documento original foi **aprovado, com quatro emendas ao
pré-registro** — a aprovação e as emendas estão nas seções marcadas
"revisão" abaixo. O que valia como STOP POINT A continua valendo para o
Bloco 4 em diante; o que mudou é que a implementação agora está liberada,
**depois** deste bloco de revisão (Bloco 3.1).

Os seis scripts que sustentam os números abaixo são zero-API e reproduzíveis
contra o banco real a qualquer momento:

- `scripts/composicao_do_drill.py` — quanto da fala da tutora no `grammatik`
  é emissão de tarefa, correção, ou resto;
- `scripts/quota_do_grammatik.py` — a quota de fala do bloco, sessão a
  sessão, pela mesma view que a UI usa;
- `scripts/mediana_palavras_por_turno.py` — mediana de palavras por turno do
  Bruno, por `kind` de bloco;
- `scripts/revisao_previsao_missao.py` (Bloco 3.1) — palavras/min do Bruno
  no bloco `grammatik` (métrica absoluta, imune a viés de razão), a
  declaração de procedência pós-conserto da quota, e a quota quebrada por
  `formato_completo`.

---

## §1 — De onde vêm os números

Rodado contra o banco real em 2026-08-16, sobre as **7 sessões** com bloco
`grammatik` medido (`fronteira='marca'`): 10, 11, 12, 13, 15, 16, 18.

### §1.1 — Composição da fala da tutora no drill

```
 sessão   tarefa  correção   resto   total  %tarefa  %correção  %resto
     10      205        86     143     434     47.2       19.8    32.9
     11       33        34     160     227     14.5       15.0    70.5
     12      101        76      99     276     36.6       27.5    35.9
     13       38        61      38     137     27.7       44.5    27.7
     15       68        21      59     148     45.9       14.2    39.9
     16      145        33     108     286     50.7       11.5    37.8
     18      104        28      54     186     55.9       15.1    29.0

agregado (7 sessões): 694 tarefa · 339 correção · 661 resto · 1694 total
  %tarefa=41.0  %correção=20.0  %resto=39.0
```

O agregado confirma, com sete sessões em vez de uma, o que
`PROPOSTAS-DE-RITMO-DO-BLOCO.md` §1 já tinha achado à mão na sessão 10:
**tarefa + correção somam 61 % da fala da tutora no drill**, contra 39 % de
resto (transições, a pergunta de autoavaliação, as duas marcas). É estrutural,
não um acidente da sessão 10 — está em todas as sete, com dispersão real
(14,5 % a 55,9 % de tarefa).

### §1.2 — Quota de fala do bloco `grammatik`

```
 sessão  palavras_bruno  palavras_tutora     pct
     10             105              394    21.0
     11              85              180    32.1
     12              60              207    22.5
     13              69               90    43.4
     15             102              132    43.6
     16              24              235     9.3
     18              43              135    24.2

n=7 · mín 9,3 % · mediana 24,2 % · máx 43,6 %
```

Piso 60 % **não calibrado** para este `kind` (Fase 6, decisão 2) — os números
não são reprovação, são o piso que a missão precisa bater para valer a pena
trocar o formato. A mediana de 24,2 % está longe do que qualquer combinação de
ritmo dentro do próprio drill já conseguiu prever (o teto aritmético de
`PROPOSTAS-DE-RITMO-DO-BLOCO.md` §3 era 51,1 %, e ele nunca foi implementado).

### §1.3 — Mediana de palavras por turno do Bruno, por bloco

```
kind          n_turnos   mín  mediana    p90   máx
aquecimento         97     1      8.0   16.0    38
gespraech           86     1      7.0   16.5    39
grammatik           96     1      5.0    9.5    13
livre               77     1      7.0   14.4    32
```

O `grammatik` tem a mediana **mais baixa** dos quatro (5,0 palavras) e o p90
mais baixo também (9,5) — é o único bloco cujo teto de fala por turno (13
palavras) é menor que a mediana de qualquer outro. É esperado por desenho: o
drill pede a forma de UM item por vez. É também o número que a missão
precisa mover se a promessa é "turnos mais longos".

### §1.4 — REVISÃO (Bloco 3.1): palavras do Bruno por minuto de bloco

A quota (%) é uma razão — ela sobe se a tutora falar menos, **mesmo que o
Bruno fale menos também**. Entra uma métrica absoluta, imune a esse viés,
medida por `scripts/revisao_previsao_missao.py` nas mesmas 7 sessões:

```
 sessão  palavras  ms_bloco   min  pal/min  formato
     10       105    462563   7.7     13.6  dois_blocos/v3
     11        85    467098   7.8     10.9  dois_blocos/v3
     12        60    290664   4.8     12.4  dois_blocos/v3
     13        69    350886   5.8     11.8  dois_blocos/v3
     15       102    317288   5.3     19.3  dois_blocos/v3+legenda_mista
     16        24    315583   5.3      4.6  dois_blocos/v4+legenda_mista
     18        43    295700   4.9      8.7  dois_blocos/v4+legenda_mista

n=7 · mín 4,6 · mediana 11,8 · máx 19,3 palavras/min
```

**Se a quota subir e palavras/min cair, a leitura é "piorou", não
"melhorou"** — a tutora falando menos não é o mesmo que o Bruno falando mais,
e só a segunda coisa é a promessa da missão.

### §1.5 — REVISÃO (Bloco 3.1): a quota é PÓS-conserto, e quebrada por formato

**Procedência**: `Q.por_bloco()` (usado por `quota_do_grammatik.py` e por
este documento) lê `v_quota_fala`, que a migration `0052` (Bloco 1.1 desta
mesma fase, commit `343ccad`) corrigiu — o turno-marca deixou de contar para
o bloco que fecha. O banco real só tem um schema (o corrigido); os 24,2 % do
§1.2 **já são pós-conserto**. Não há um número "antes" a reconciliar.

**Quebra por formato completo** (`v_experimento.formato_completo`):

```
dois_blocos/v3                n=4 · [21.0, 22.5, 32.1, 43.4] · mediana 27,3 %
dois_blocos/v3+legenda_mista   n=1 · [43.6]                   · mediana 43,6 %
dois_blocos/v4+legenda_mista   n=2 · [9.3, 24.2]               · mediana 16,7 %
```

`v4` (sessões 16, 18) é o formato geneticamente mais próximo da missão — é
quem já tirou o teto de 25 min e mudou quem encerra a sessão (Bloco 25,
`dois_blocos/v4` no diário do projeto). Mas **n=2 não é tendência**, o mesmo
precedente que o próprio projeto já aplicou ao aquecimento da sessão 11.
Comparar a missão só contra o v4 seria decidir com dois pontos; comparar só
contra a mistura das 7 ignoraria que v4 mede algo diferente de v3.

**Decisão**: o §4 revisado usa a mediana das 7 sessões (24,2 %) como
referência primária — é a amostra maior e mais estável — e declara,
lado a lado, que o v4 sozinho está **abaixo** dela (16,7 %). Isso torna o
piso de 24,2 % **conservador em relação ao formato mais próximo**, não
inflado: se a missão bater 24,2 %, ela já superou o v4 puro; a faixa "confirma"
em 35 % continua sendo o alvo real.

---

## §2 — O que a missão desliga, e o que substitui

Nada disto é implementação. É a lista do que muda de FORMATO (mudança que só
acontece com aprovação e novo bump de `formato_versao`, Bloco 9):

| desliga | substitui por |
|---|---|
| `_grammatik_de(topico)` — tarefa isolada, tutora enuncia e corrige | `_mission_de(cenario)` — um cenário com papel, problema e alvo gramatical, negociado em turnos |
| `Aufgabe N: … Bilde bitte einen Satz` (item isolado) | um objetivo comunicativo com 3–4 marcos (milestones), sem a moldura repetida |
| correção imediata (`Richtig: …`) fechando cada item | o alvo gramatical continua sendo exigido pela tarefa, mas o fechamento é o marco atingido, não a forma corrigida item a item |
| `_TAREFA`/`_CERTA`/`_KORREKT` como únicas marcas do bloco | novas marcas de milestone (Bloco 6.2), com teste na mesma migration/commit — nenhuma marca nova sem teste, constraint dura do plano |
| tópico escolhido só por `gramatica.escolher()` (S1) | cenário escolhido pela MESMA máquina (`cumprivel()`/`EXIGENCIA`), com a recusa gravada em `topic_recusals` (Bloco 1.3), reaproveitada sem migration nova |

O que **NÃO** desliga, porque `_grammatik_de` continua intocada e chamável
(constraint dura do plano): o braço `dois_blocos/v4` (16, 17, 18, 19) continua
comparável a si mesmo depois da missão nascer, e `build_system_prompt()`
ganha um branch por `formato_versao` — v4 continua indo para `_grammatik_de`,
só uma versão nova vai para `_mission_de`.

O que **NÃO** desliga, porque é constraint do §D do enunciado original: o
critério de saída continua sendo `ExitCriterion`/`objectives_met`
**relatando**, nunca encerrando a sessão sozinha; nenhum cenário é gerado por
LLM em runtime — são dado versionado, inserido por migration/seed
(`mission_scenarios`); nenhum loop de ajuste automático de dificuldade.

### §2.1 — REVISÃO: onde a missão fica

**Decisão do Bruno (resposta ao STOP POINT A, §4 da carta): a estrutura de
três blocos fica, e a missão ocupa a posição do `grammatik`** — entre as duas
marcas de fronteira que já existem (`MARCA_AQUECIMENTO_DE` e `MARCA_DE`). Ela
**não** absorve o `gespraech`. Se ela absorvesse a conversa livre, a
comparação deixaria de ser drill × missão e passaria a ser
drill+conversa × missão, e as faixas do §4 não significariam nada. As duas
marcas de fronteira permanecem intocadas — são o denominador — e é contra
elas que `_mission_de` também vai ser recortada em `session_blocks`.

---

## §3 — Candidatos, contra as 17 agendas reais

`scripts/itens_por_categoria.py` já mede, para os 17 tópicos de gramática de
hoje, quantas das 17 agendas reais têm substantivos/verbos suficientes para
cumprir a tarefa declarada (F5.28/S1). A missão herda a MESMA restrição: um
cenário que exige, por exemplo, "negocie o aluguel de um apartamento usando
`Genitiv` duas vezes" só é cumprível se a agenda do dia tiver os alvos certos
— e `genitiv` está em **0 de 17** agendas hoje.

**Limitação declarada, não escondida**: como nenhum `mission_scenarios` existe
ainda (Bloco 6, além do STOP POINT A), não há cenário concreto para rodar
contra as 17 agendas. O que dá para afirmar hoje, sem inventar cenário:

- a distribuição de classe de palavra por agenda (§ acima, `nomen` mín 2 /
  mediana 4 / máx 6; `verb` mín 2 / mediana 4 / máx 6) é o teto que qualquer
  cenário de missão vai bater contra — um cenário desenhado para exigir mais
  de 4–5 palavras de uma classe só vai recusar tão frequentemente quanto
  `genus`/`kollokation`/`praepositionalverb` recusam hoje (3 de 17 = 17,6 %
  de cobertura);
- a máquina de recusa (`cumprivel()`/`EXIGENCIA`, Bloco 1.3 estendida) é
  reaproveitável sem mudança de contrato — o Bloco 6 só precisa alimentá-la
  com a exigência de cada cenário, e a tabela `topic_recusals` já aceita a
  recusa de cenário sem migration nova.

### §3.1 — REVISÃO: quantos cenários, e a regra que os torna cumpríveis

**Decisão do Bruno: 4 a 6 cenários no seed inicial.** Não mais — repetir o
mesmo cenário com conteúdo diferente é repetição procedimental (a condição
com melhor evidência para desenvolvimento linguístico), então um catálogo
maior dilui o desenho sem ganho, e ainda multiplica o trabalho de
verificação de cada cenário contra as agendas.

**A regra dura de admissão (aplicada no Bloco 6, quando os cenários
concretos forem escritos)**: nenhum cenário pode exigir mais de **3 palavras
de uma mesma classe**. Justificativa medida, não estética —
`scripts/itens_por_categoria.py` já mostra que `nomen` tem mín 2 / mediana 4
por agenda e `verb` mín 2 / mediana 4, e que exigências de 3 substantivos
(`adjektivdeklination`) são cumpríveis em 17 de 18 agendas enquanto
exigências de 5 (`genitiv`) caem para 0 de 18. **O corte de admissão é
~15 de 18 agendas cumpríveis** (≈83 %): cenário abaixo disso não entra no
seed — ele seria o `genitiv` da missão, desenhado e nunca escolhido.

A tabela concreta (cenário × quantas das 18 agendas o cumprem) só existe
quando os cenários tiverem texto — ela é entregável do **Bloco 6**, não
deste documento, porque fabricar a tabela sobre cenários hipotéticos seria
o mesmo erro que o §3 acima já recusa fazer com `mission_scenarios` vazio.
O que este documento fixa é a régua (`≤3 palavras/classe`, `≥15/18`), para
que o Bloco 6 tenha um teste, não um julgamento improvisado na hora.

---

## §4 — A previsão pré-registrada (REVISADA — três faixas contíguas, sem zona morta)

**Versão original escrita em 2026-08-16T00:00:00. REVISADA em
2026-08-16T12:00:00**, em resposta à emenda do Bruno: a versão original tinha
uma zona morta entre "24,2 % (refuta)" e "35 % (confirma)" — um resultado
entre os dois não confirmava nem refutava nada, e pré-registro com buraco é
pré-registro que sempre sobrevive. Reescrito com três faixas **contíguas**
por métrica, e uma quarta métrica absoluta contra o viés de razão do §1.4.

| métrica | REFUTA | NÃO CONFIRMA | CONFIRMA |
|---|---|---|---|
| quota de fala do bloco | < 24,2 % | 24,2 % ≤ x < 35 % | ≥ 35 % |
| mediana de palavras/turno do Bruno | < 5,0 | 5,0 ≤ x < 8,0 | ≥ 8,0 |
| %tarefa+correção da fala da tutora | ≥ 61 % | 45 % ≤ x < 61 % | < 45 % |
| palavras do Bruno por minuto de bloco (nova, §1.4) | < 11,8 | 11,8 ≤ x < 15,0 | ≥ 15,0 |

Os limites de REFUTA são os números medidos hoje no drill (§1.2–§1.4: mediana
24,2 %, mediana 5,0 palavras/turno, 61 % de tarefa+correção agregado, mediana
11,8 palavras/min) — a missão não pode ficar **pior** que o formato que ela
promete substituir. Os limites de CONFIRMA são os da versão original do
documento, inalterados.

**NÃO CONFIRMA não é "quase passou"**: é um resultado que **não** autoriza o
formato a substituir o drill sozinho — exige uma segunda sessão de missão
antes de qualquer decisão, exatamente como uma medição de n=1 fora da faixa
CONFIRMA não vira tendência em nenhum outro eixo deste projeto.

**A regra de leitura conjunta (emenda 3.1.b, contra o viés de razão)**: **se
a quota subir e as palavras/min do Bruno caírem no mesmo bloco, a leitura é
"piorou", não "melhorou"** — mesmo que a tabela acima, lida métrica a
métrica, sugira o contrário. A quota é uma razão; ela sobe quando a tutora
fala menos, independente do que o Bruno faz. Só a quarta métrica (absoluta)
decide se ele produziu mais.

**A referência de comparação é a mediana das 7 sessões (mista v3+v4), não o
v4 isolado** (§1.5) — n=2 do v4 sozinho não é tendência. Isso torna a faixa
REFUTA **conservadora**: o v4 puro já mede abaixo dela (mediana 16,7 % de
quota), então bater 24,2 % não é uma vitória sobre o formato mais parecido —
é apenas não regredir em relação à mistura inteira.

**n=1 não confirma tendência.** A primeira sessão de missão é evidência, não
prova — exatamente como a sessão 11 foi para o aquecimento (36,2 %, único
ponto, "não está explicado e n=2 não é tendência" já é o precedente do
próprio projeto para não superinterpretar um ponto).

---

## §5 — Decisão do Bruno (fechada em 2026-08-16)

As três perguntas da versão original foram respondidas pelo Bruno, por
escrito, em resposta ao STOP POINT A:

1. **Aprovado.** Bloco 4 (instrumento de feedback) → 5 (`_METODE`) → 6
   (missão) → 7 (`_verstehen_de`) → 8 (forma/função) → 9 (bump), na ordem
   desenhada no plano.
2. **As faixas mudaram** — ver §4 revisado acima: três faixas contíguas por
   métrica (REFUTA/NÃO CONFIRMA/CONFIRMA), mais a quarta métrica absoluta.
3. **4 a 6 cenários**, com a regra de admissão do §3.1 (≤3 palavras de uma
   classe, ≥15 de 18 agendas cumpríveis).

**Duas pendências do Bloco 2 fecham antes da primeira sessão de missão**
(§5 da carta do Bruno):

- o backfill de hesitação roda **de verdade** (`--escrever`), não só em
  dry-run — sem isso a série de hesitação continua em n=1 e não há linha de
  base para ler a carga cognitiva da missão contra nada;
- a série resultante entra no dashboard como está desde o Bloco 2.4:
  `NAO_CALIBRADO`, sem efeito sobre a agenda, sem loop de ajuste automático.

**O que a missão não conserta** (§7 da carta): 73 dos 98 `error_events`
continuam acima de 3,0 pal/s (ancoragem, F5.30/F6.1). A missão muda ritmo e
produção; ela não muda de onde o verbatim vem, e o relatório final do
Bloco 9 não pode sugerir o contrário.

Nenhuma sessão de voz e nenhum `tutor eval run` rodam até o fim do Bloco 9
(STOP POINT B, mais amplo que este documento).
