# Fase 5 — fechamento

**2026-08-09.** Fecha o que o `FASE-5-FECHAMENTO-PARCIAL.md` deixou em aberto:
a sessão 11 rodou, foi avaliada, e o braço de tratamento saiu de n=1.

Este documento **não substitui** o parcial. O parcial tem a história dos blocos
1–10 do §B, a auditoria à mão da sessão 10 (§11) e o pré-voo (§12), e continua
sendo a fonte para tudo isso. Aqui está o que a sessão 11 mudou.

> **Leia o §1 antes de citar qualquer eixo desta fase.** Ele não é um detalhe de
> procedência: ele é a razão pela qual três dos números abaixo não significam o
> que parecem significar.

---

## §1 — O achado que reordena o resto: 56 dos 77 erros não têm áudio que os sustente

O diário do projeto diz desde a Fase 2 que **«o verbatim da C4 declara mais fala do que
o áudio comporta»**, com dois exemplos da sessão 6 (17,8 e 26,1 palavras por
segundo, contra fala real do Bruno entre 0,2 e 2,5). O gate de 3,0 pal/s
(`anki/gate.py`) foi construído na Fase 3 para isso, com precisão medida de
100 % e zero falsos positivos na fixture do V-3.

**Esse gate existe só no caminho do card.** `error_events`, `production_events`,
`lexical_gaps` e o veredito de gramática nunca passaram por ele. Estava
declarado no diário do projeto como «é PISO, não garantia» — o que faltava era o
tamanho. Medido agora, com `scripts/ancoragem_pal_s.py`:

| sessão | segmentos | acima de 3,0 pal/s | máximo | erros | ancorados acima |
|---|---|---|---|---|---|
| 5 | 3 | 0 (0 %) | 1,9 | 1 | 0 de 1 |
| 6 | 37 | 16 (43 %) | 31,2 | 17 | 13 de 17 |
| 7 | 17 | 2 (12 %) | 6,2 | 3 | 1 de 3 |
| 8 | 24 | 3 (12 %) | 10,8 | 3 | **0 de 3** |
| 9 | 18 | 9 (50 %) | **67,0** | 9 | 7 de 9 |
| 10 | 35 | 24 (69 %) | 30,4 | 19 | 15 de 19 |
| 11 | 45 | 24 (53 %) | 42,6 | 25 | 20 de 25 |
| | | | | **77** | **56** |

O caso concreto, para não ficar abstrato. Segmento 31 da sessão 11, **1,64 s de
áudio**, e o «verbatim» que o Gemini emitiu:

> «Ich finde, dass man muss eine gute Heimatort finden, wenn man ein
> ausgeglichen Leben haben will.»

São 16 palavras em 1,64 s: **9,8 pal/s**. O Groq (C2), no mesmo áudio, devolveu
«Beteiligendungen und Worte.» — as duas engines não discordam de nuance, elas
ouviram coisas incompatíveis, e por isso `engines_agree = 0` em todos esses.
Esse único segmento gerou **quatro** `error_events`.

**O padrão importa mais que o caso.** As frases confabuladas são feitas com os
**alvos da agenda** — Heimatort, Zone, zusenden, missverstehen, ausgeglichen,
Aufschub, Erbse, finden. É a mesma família do 10º achado da Fase 4 («o extrator
de fatos transforma recitação da agenda em biografia»), agora no caminho do
avaliador: os alvos vão no prompt do juiz para a detecção de produção, e o
modelo escreve sentenças com eles e chama aquilo de transcrição.

### O que isso contamina, item por item

* **O primeiro veredito de gramática da história.** `adjektivdeklination` da
  sessão 10 saiu `reincidiu` contando 4 erros da sessão 11 — e os **4 estão
  acima do corte**, três deles no mesmo segmento de 1,64 s.
* **`vivos` = 31.** Dos 8 `production_events` com `mode='elicited'` da sessão
  11, vários se apoiam em trechos como «ich kann Zone nicht finden an diesem
  Heimatort» — segmento 15, **42,6 pal/s**.
* **A primeira `lexical_gap` da história.** Ver §4.

### O que NÃO é

**Não é o 13º item do placar de falha silenciosa.** O fenômeno estava declarado
e nomeado; o que não existia era o número. Chamá-lo de descoberta nova seria
inflar o placar com uma medição de coisa conhecida.

**Nada foi apagado, filtrado ou reavaliado.** C-9 (mostra, nunca filtra) e C-15
(`produced` é append-only) valem os dois. Reavaliar não conserta: o mesmo áudio
com o mesmo prompt produziria confabulação nova, e moveria os oito dependentes
de `congelados.py`. O instrumento está em `scripts/ancoragem_pal_s.py` e a
legenda entrou em `tutor grammar verdicts` e no pré-voo.

**Isto é decisão do Bruno**, e é a maior aberta desta fase: aplicar o gate de
3,0 pal/s a `error_events`/`production_events` mudaria a definição de três
eixos e derrubaria mais da metade do corpus de erros. Não foi feito.

---

## §2 — O braço de tratamento em n = 2

As sessões 10 e 11 são as duas em `dois_blocos/v3`. **Isto é n=2, e n=2 não é
tendência** — está aqui porque a versão de formato existe para permitir a
comparação, não porque duas sessões concluam algo.

| | sessão 10 | sessão 11 |
|---|---|---|
| duração | 17 min | **27 min 55 s** |
| tópico | adjektivdeklination | genus |
| escolha | rotativo | reativo |
| tarefas | 10 de 10 | 10 de 10 |
| custo por tarefa | 46,3 s | **46,7 s** |
| autoavaliação | unsicher | unsicher |
| aquecimento | 408,9 s | **526,1 s** |
| quota do aquecimento | 23,4 % | **36,2 %** |
| quota do drill | 19,5 % | 27,2 % |
| quota da conversa | 26,4 % | 22,7 % |
| erros | 19 | 25 |
| barge-in vistos / efetivos | 29 / 0 | 48 / 1 |
| `vivos` depois | 25 | **31** |

**O orçamento de 10 tarefas cumpriu duas vezes**, e o custo por tarefa é
praticamente o mesmo: 46,3 s e 46,7 s. Esse é o resultado mais sólido da fase —
duas sessões, tópicos diferentes, escolhas diferentes, e o número não se mexeu.
A faixa medida por tarefa (12,0 a 63,0 s) segue valendo.

**As seis quotas medidas contra fronteira real reprovam as seis.** Nenhuma
chega perto de 60 %. O `PROPOSTAS-DE-RITMO-DO-BLOCO.md` §3 já tinha mostrado que
nem a combinação mais otimista passa de 51,1 %; a sessão 11 acrescenta um dado
que aquele documento não previa — **o melhor bloco de todos é o aquecimento da
11, com 36,2 %, e ele é o único que ninguém desenhou.** O drill, feito para ele
falar, deu 27,2 %.

---

## §3 — Os defeitos que a sessão 11 achou, e os consertos

Cinco, e nenhum deles é sobre o Bruno.

### F5.25 — reemissão na mesma linha virava «colisão de número»

A tutora reemitiu dois itens acrescentando a instrução na mesma linha
(«Aufgabe 1: Erbse» → «Aufgabe 1: Erbse. Welchen Artikel hat das Wort…»). O
corte do prompt era por linha, os dois textos não batiam, e a reemissão caía no
ramo de colisão de `idx` — descartada, com um aviso dizendo que ela **«reusou um
número para um item DIFERENTE»**. Era o mesmo item. Legenda errada de novo, e
essa mandava reabrir a decisão de usar `Aufgabe N` como chave por causa de um
ponto final.

Corrigido: o corte é na frase. Consequência nas tarefas 1 e 4 da sessão 11 — a
resposta delas era «Was?» e «Kannst du das wiederholen, bitte?», que são de
antes da reemissão; agora são «Ich kenne nicht diese Wörter.» e «Die zu sind.»

### F5.26 — a tutora emitiu o item por cima da resposta anterior

Duas de dez. Turno 59 emite a tarefa 8 entre 864 116 e 867 271 ms; o transcript
do turno 60 («dem zusammenpassen», que é a resposta da tarefa **7**) chegou em
864 560 — **2 711 ms antes de a emissão acabar**. O guarda do F5.20 não acendia,
porque ele pergunta «ele falou desde a emissão?» e ali ele tinha falado.

O discriminador novo é mecânico e não lê alemão: a transcrição de um turno do
Bruno só chega depois de ele parar de falar, então transcript anterior ao fim da
emissão implica fala inteiramente anterior a ela. O VAD confirma por caminho
independente — segmentos 49–50 em 861 063→862 704, e ela só começou a falar
**1,4 s depois de ele calar**.

Quinto motivo em `session_tasks` (migration 0040):
`resposta_anterior_a_emissao`. **A sessão 10 não mudou uma linha** — os dez
deltas dela são positivos, o menor é +12 955 ms. O guarda pega, sozinho, a mesma
tarefa 5 que o F5.20 já tinha pegado por outro caminho.

### F5.27 — a autoavaliação existia e o campo ficava NULL

Turno 71 pergunta, turno 72 é a resposta atrasada da tarefa 10, turno 73 é a
marca de fim de bloco, **turno 74 é «unsicher»**. A janela era de um turno.

Alargada para três turnos, ainda dentro do bloco, com dois guardas: negação
adjacente («nicht sicher») é **recusada** em vez de gravada invertida, e a
partir do segundo turno o turno precisa ter no máximo 2 palavras. O limiar tem
número: nos 18 turnos que seguem a pergunta nas três sessões com bloco de
gramática, as **três autoavaliações reais são turnos de uma palavra** e nenhum
outro turno casa.

**E ele recuperou a sessão 9.** Ela responde «sicher» no segundo turno depois da
pergunta — o `self_assessment` dela estava NULL desde 2026-08-07, e a docstring
da função citava esse caso exato como o que ela resolvia. A função não
alcançava o próprio exemplo.

### F5.28 — a regra 0a promete itens que a agenda não tem

Seis dos dez itens do drill de `genus` eram verbos e um adjetivo. Não é o modelo
desobedecendo: a regra 0a diz «Die Liste oben gibt dir fünf davon» e a agenda
tinha quatro substantivos. Medido contra as 11 agendas reais, `genus` é
cumprível em 3 de 11 e `genitiv` em **0 de 11**.

Números completos e as quatro saídas em `PROPOSTAS-DE-RITMO-DO-BLOCO.md` §6.
**Nada implementado** — mexer no prompt é mudança de formato, e o formato acabou
de chegar a n=2.

### F5.29 — o oitavo fio solto, e o mais caro

**`gramatica.julgar()` nunca teve chamador.** Ela fecha o veredito dos blocos
anteriores, é a razão de o veredito vir da sessão seguinte, e é o eixo que a
sessão 11 existia para alimentar. Depois da 11 avaliada, os três blocos
continuavam `pendente` e a calibração seguia em 0/0.

**A varredura de fios soltos não a via**, e o motivo estava declarado no topo do
próprio script desde ontem: ela casava por nome, e «dois módulos com uma função
homônima se cobrem». `judge.julgar()` existe e é chamada em `runner.py:361`. A
declaração estava certa e virou preço.

Consertado nos dois lugares: `avaliar()` chama `julgar()` depois de marcar
`evaluated` (a ordem importa — há gatilho que aborta se a sessão julgadora não
estiver avaliada), e a varredura passou a qualificar a referência pelo módulo,
mantendo o caso irresolvível do lado permissivo. **Um achado novo, nenhuma
acusação falsa.**

Os vereditos atrasados foram fechados por `scripts/backfill_vereditos.py`, na
ordem histórica e sem gastar API:

| bloco | julgado por | veredito | erros da categoria depois |
|---|---|---|---|
| s9 / kollokation | sessão 10 | reincidiu | 1 |
| s10 / adjektivdeklination | sessão 11 | reincidiu | 4 |

Calibração: **superconfiança 1 · subestima 0 · calibrado 1 — denominador 2.** O
eixo saiu de 0/0. Leia o §1 antes de usá-lo.

---

## §4 — `lexical_gaps` deixou de ser zero, e a primeira linha é suspeita

O diário do projeto dizia: «`lexical_gaps` continua em ZERO, e agora isso está MEDIDO,
não suposto» — 203 chamadas sobre 99 segmentos de 5 sessões, com a instrução já
pedindo o array, e zero de volta. **A afirmação venceu em 2026-08-09.**

Há uma linha: sessão 11, `attempted_utterance_de = 'Aufschub'`,
`target_word_de = 'Formular'`. Ninguém pediu nada de novo ao modelo — a
instrução é a mesma.

E ela está ancorada no **segmento 23, a 18,2 pal/s**. O denominador que faltava
chegou por confabulação.

`tests/test_gate.py` guardava o zero e previu a própria queda na docstring («se
um dia gravar, este teste cai e o número do fechamento passa a estar errado, que
é exatamente o momento em que alguém tem de reescrevê-lo»). Foi reescrito para
travar as duas metades juntas: a tabela não está mais vazia **e** a procedência
da única linha.

**A instrução do diário do projeto continua valendo por um motivo a mais:** não gaste
outra rodada de cota nisso.

---

## §5 — O que a fase entrega, e o que ela não entrega

### Entrega

* **Orçamento de tarefas, cumprido duas vezes** a 46,3 e 46,7 s por tarefa.
* **Fronteira de bloco como marca**, dita nas duas sessões: seis quotas medidas
  contra fronteira real, não contra janela declarada.
* **Pareamento de resposta com cinco motivos distintos**, e três mecanismos de
  contaminação achados e travados (F5.20, F5.25, F5.26).
* **Autoavaliação gravando**, em três sessões, uma delas retroativa.
* **Veredito de gramática ligado**, com dois blocos fechados e o eixo de
  calibração com denominador pela primeira vez.
* **Suíte de 43m28s para ~3m20s**, sem remover teste e sem trocar isolamento por
  velocidade.
* **Três varreduras que transformam o próximo defeito em falha de suíte**:
  fios soltos, legendas obrigatórias e o pré-voo executável.

### Não entrega

* **Nenhuma quota chega ao piso de 60 %**, e está demonstrado que num drill ela
  não chega. Decisão pendente: o bloco deixa de ser drill, ou o drill ganha piso
  próprio declarado.
* **A procedência do §1.** Mais da metade do corpus de erros se apoia em
  verbatim que o áudio não comporta, e nada foi filtrado.
* **`AQUECIMENTO_MS` segue `NAO_CALIBRADO`**, agora com dois pontos (408,9 s e
  526,1 s) e os dois muito acima dos 240 s declarados.
* **`memoria_promocao` sai em contagem, nunca em porcentagem** — o denominador
  conta eventos `asked`, e `registrar_pergunta()` segue sem chamador de
  propósito. Zero promoções na sessão 11: os 4 fatos provisórios continuam
  provisórios, e o gatilho estreito (mesma `fact_key`) não disparou nenhuma vez.
* **Categoria de erro trocada continua não sendo contável.** Declaração, não
  pendência.

---

## §6 — O placar de falha silenciosa continua em DOZE

Nenhum item novo. As cinco coisas achadas nesta rodada são:

* **F5.25, F5.26** — instâncias novas do mesmo mecanismo do F5.20 (pareamento
  posicional atribuindo resposta a quem não a recebeu), a segunda por uma porta
  que o guarda não cobria.
* **F5.27** — janela curta demais; perda de medição, não medição errada.
* **F5.28** — o prompt afirma um fato sobre a agenda que ninguém conferiu. É a
  família da legenda errada.
* **F5.29** — fio solto, que já é a família nomeada em `fios_soltos.py`. **É o
  quarto**, e o primeiro que a varredura tinha na frente e não viu.
* **§1** — medição de um fenômeno já declarado.

O que subiu de fato: **`fios_soltos.py` achou o quarto**, e a lição é sobre a
própria varredura. A limitação estava escrita no topo do arquivo, em português
claro, e nem por isso deixou de custar um eixo inteiro. **Limitação declarada
não é limitação mitigada.**

---

## §7 — O que está esperando o Bruno

Cinco decisões, nenhuma tomada aqui.

1. **O gate de 3,0 pal/s vale para `error_events` e `production_events`?** (§1)
   Aplicá-lo derruba 56 dos 77 erros e mexe em `vivos`. Não aplicá-lo mantém
   três eixos apoiados em texto que o áudio não comporta. Os dois caminhos
   precisam de legenda; hoje existe a do segundo.
2. **O drill deixa de ser drill, ou ganha piso próprio?**
   (`PROPOSTAS-DE-RITMO-DO-BLOCO.md` §3.)
3. **O que fazer com a regra 0a**, sabendo que o tópico da sessão 12 seria
   `genitiv` — o único que 0 de 11 agendas conseguem alimentar. (§6 do mesmo
   documento, quatro saídas.)
4. **`gemini_c4` é removida?** Morta e perigosa de ressuscitar; é código
   entregue, então a remoção é sua.
5. **`AQUECIMENTO_MS` vira teto de verdade?** Isso exige entrar no prompt, e é
   mudança de formato.

O handoff da Fase 6 está em `HANDOFF-tutor-alemao-fase6.md`.
