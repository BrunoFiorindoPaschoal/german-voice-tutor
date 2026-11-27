# Fase 4 — fechamento

Branch `fase-4-pedagogia-e-ui`, a partir de `b936faa` (Fase 3 completa, 327
testes). Este documento cresce por bloco; o fechamento formal é o bloco 11.

O relatório detalhado de cada medição vive em `reports/`, que é **gitignored de
propósito** (`.gitignore:10`) — carrega verbatim da fala do Bruno, que é dado
pessoal. O que entra aqui é o número e o que ele decide.

---

## §0 — As quatro verificações antes de escrever qualquer linha

Pedidas no item 0.2 do prompt da fase. Todas conferidas **no código instalado**,
não de memória.

### 0.2.1 — As 17 categorias da `CHECK` de `error_events`

Copiadas de `migrations/0004_sessions_and_evaluation.sql:167-176`. São 17,
conferidas uma a uma, e **o bloco 5 usa estas e nenhuma outra**:

- *precisão residual* (8): `adjektivdeklination`, `genus`, `kasus_rektion`,
  `wechselpraeposition`, `praepositionalverb`, `verbstellung`, `konjunktiv`,
  `genitiv`
- *naturalidade* (6): `kollokation`, `modalpartikel`, `konnektor`, `register`,
  `nominalstil`, `wortstellung_information`
- *fluência* (3): `lexikalische_luecke`, `umschreibung`, `lusismus`

Nota: `error_log` (migration 0001) tem uma coluna `category` **sem CHECK** e foi
dropada na 0005. Quem procurar a taxonomia por `grep category` acha as duas.
A que vale é a de `error_events`.

### 0.2.2 — Sessões 7 e 8 têm agenda e áudio segmentado? **Agenda sim; segmentos não existiam, e isso era esperado.**

Agenda: as duas têm **10 `targeted` cada** em `production_events` e 10 linhas em
`session_targets`, todas `elicitable=1`. Áudio: as duas têm `user_raw.wav`
gravado e `status='completed'`.

`data/sessions/0000{7,8}/segments/` **não existia** antes desta fase — mas isso
não é falta de dado. Os segmentos não são gravados pela sessão: são cortados na
avaliação, por `evaluator/segments.cortar()`, a partir de `vad_segments` (34 na
sessão 7, 62 na 8) sobre o WAV bruto. Rodar `eval run` criou os dois diretórios.

**O bloco 1 não mudou de forma.**

Verificação extra, porque a Fase 3 mexeu na saída: `bot_raw.wav` da sessão 8 —
a primeira sessão pós-PP-2 — é **mono a 16 kHz**, igual às sessões 6 e 7, e tem
hash diferente do `user_raw.wav` de mesma duração. Ou seja, a duplicação de
canal do `stereo.py` de fato acontece só no `write_audio_frame` e **não
contaminou o buffer de gravação**, que era o risco que o módulo declara. Medido,
não suposto.

### 0.2.3 — O gate de `pal/s` é chamável fora do caminho da fila? **Sim, já é. Zero recorte necessário.**

`tutor/anki/gate.py` não importa `queue`. As quatro funções são independentes:
`taxa_do_segmento(texto, audio_path)` e `reprova(taxa, corte)` são puras;
`taxas_por_error_event(con, session_id)` só precisa de conexão. Quem depende de
quem é `queue` → `gate`, e não o contrário.

### 0.2.4 — `lexical_gap` guarda vínculo com transcript? **Não guarda — e a tabela está VAZIA, que é o achado maior.**

A premissa do prompt está certa quanto ao vínculo: `lexical_gaps`
(`0001_init.sql:112-122`) tem `session_id`, `attempted_utterance_de`,
`target_word_de`, `context`, `status`, `anki_note_id`, `created_at` — e nenhuma
coluna que chegue a um segmento. O campo que faltaria é `evaluation_id`, do
mesmo jeito que `error_events` tem: é ele que leva a
`evaluations.transcript_id` → `asr_transcripts.audio_path`, que é o caminho que
`gate.taxas_por_error_event()` já percorre.

**Mas a tabela nunca recebeu uma linha.** Medido nas sessões 6, 7 e 8: **78
avaliações válidas, 0 com `lexical_gaps` não-vazio.** O contrato tem o campo
(`contract.py:111`) e o runner tem o INSERT (`runner.py:367-375`); o avaliador
simplesmente nunca emite o array. O sinal de lacuna lexical está saindo pela
categoria **`lexikalische_luecke` de `error_events`** — 2 linhas na sessão 6,
2 na sessão 8 — que o gate **já cobre**.

Consequência para o bloco 7, e é preciso decisão do Bruno: acrescentar
`evaluation_id` a `lexical_gaps` colocaria no gate uma tabela que nunca é
escrita, e o entregável ("quantos `lexical_gap` das sessões 6–8 o gate reprova
retroativamente") tem como resposta **0 de 0** — verdadeiro e vazio. Ver §Bloco 7.

---

## Bloco 1 — sessões 7 e 8 avaliadas

Detalhe completo em `reports/bloco1_sessoes_7_8.md`.

**84 chamadas de API** (43 Gemini, 41 Groq), contra ~150 autorizadas. O
`--dry-run` acertou exato: 35 e 49.

| o que | 6 | 7 | 8 |
|---|---|---|---|
| `error_events` | 14 | 5 | 4 |
| `engines_agree` = 1 / 0 | 6 / 8 | 2 / 3 | 2 / 2 |
| `produced` | 7 | 5 | 5 |
| **produzidos com eco da tutora** | **2 de 7** | **0 de 5** | **0 de 5** |
| alvos mencionados pela tutora | 4 de 10 | 2 de 10 | 1 de 10 |
| reprovados pelo gate `pal/s ≥ 3,0` | 3 de 9 | 0 de 3 | 0 de 4 |
| segmentos de fala | 37 | 17 | 24 |
| fala / parede | 161 s / 729 s (22 %) | 100 s / 453 s (22 %) | 168 s / 544 s (31 %) |

`vivos` **5 → 13**, denominador **1 678 intacto**.

### A dívida 7 da Fase 2 (eco) está fechada, e fechou do lado bom

**2 de 7 → 0 de 5 → 0 de 5.** A menção de alvo pela tutora, que é a condição
necessária do eco, caiu **4 → 2 → 1 de 10**. A limpeza do `_einstieg_de()`
funcionou.

Com a ressalva que o `echo.py` já carrega e que continua valendo: **o número é
PISO**, casamento por token exato mais prefixo de 5, e o alemão flexiona. "0 de
5" é "nenhum eco que este detector veja".

### A variância entre sessões não é comparável com a intra-sessão

Intra-sessão (sessão 6, duas rodadas): 13 → 14 e 52 → 49, ~6–7 %. Entre
sessões: 14 → 5 → 4. Normalizado por segmento de fala: 0,38 · 0,29 · 0,17
erros/segmento — a queda persiste, mas está confundida com o tamanho da sessão e
com o próprio Bruno ter mudado entre elas. **Com n=3, indício e não medição.**

### Achado: "0 reprovados pelo gate" não é "0 contaminados"

Dois dos cinco `error_events` da sessão 7 vieram de um segmento a **9,99
pal/s** — o triplo do corte e o quádruplo do teto de 2,5 da fala real do Bruno.
O gate reprovou **zero**, e está correto: os dois saíram **antes** dele.

| id | categoria | pal/s | filtro que o removeu antes do gate |
|---|---|---:|---|
| 50 | `kasus_rektion` | 9,99 | `confidence_tier='baixa'` (I-2) |
| 51 | `modalpartikel` | 9,99 | `correction_de` vazio (`queue.candidatos()`) |

`queue.candidatos()` filtra por tier mínimo e por correção não-vazia; só o
resíduo encontra `gate.reprova()`. Então o contador do gate tem **denominador
implícito** — os candidatos que sobreviveram aos filtros anteriores, não o total
de `error_events`.

**Isto é um sétimo número que precisa de legenda no bloco 10**, e por um motivo
diferente do recall de 44 % já conhecido. Plotado cru, uma sessão inteiramente
alucinada pode exibir zero rejeições.

Registro adicional, que é o alvo do aviso da §2 do prompt sobre memória: o id 51
é tier **alta**, sem correção, ancorado num segmento de 9,99 pal/s. Passou o
`ancorado()` porque o trecho de fato ocorre no verbatim — mas o verbatim é do
segmento implausível. **A âncora do I-1 prova que o modelo não inventou o
trecho; não prova que o Bruno o disse.** Um extrator de fatos que confiasse em
`ancorado()` como prova de que algo foi dito herdaria exatamente esse erro, e é
por isso que o C-F4-7 existe.

Nada foi escrito no Anki. Coleção em **6 904 notes**. Fila: 3 pendentes da
sessão 7, 4 da 8, nenhuma aprovada.

---

## Bloco 2 — Java 17 + LanguageTool 6.6

### Como o Java foi instalado, sem trocar o default da máquina

```
winget install --id EclipseAdoptium.Temurin.17.JDK -e
```

Instalou em `C:\Program Files\Eclipse Adoptium\jdk-17.0.20.8-hotspot`
(Temurin 17.0.20+8). **O Java 8 continua intacto e continua sendo o default**:
`java -version` ainda responde `1.8.0_212` e `JAVA_HOME` continua vazio, como
antes. Nada global foi tocado.

O LT é apontado para o 17 pelo **caminho absoluto do binário**, que é o que o
prompt da fase pedia como preferência:

```
cd data/languagetool/LanguageTool-6.6
"C:\Program Files\Eclipse Adoptium\jdk-17.0.20.8-hotspot\bin\java.exe" \
    -cp languagetool-server.jar org.languagetool.server.HTTPServer --port 8081
```

O LT vive em `data/languagetool/`, que é gitignored — 252 MB de JAR não entram
no repo. SHA-256 do zip:
`53600506b399bb5ffe1e4c8dec794fd378212f14aaf38ccef9b6f89314d11631`.

Nota para quem for baixar de novo: `languagetool.org/download` devolve **403 sem
`User-Agent`**. Não é link quebrado.

### `tutor lt check`

Verde:

```
LanguageTool no ar em http://localhost:8081
  versão .......... 6.6 (major 6, testada 6)
  apiVersion ...... 1
  premium ......... não (esperado)
  sonda ........... 1 match(es) em 'Ich habe ein Buch gelest.'
                    regras: GERMAN_SPELLER_RULE
```

Ele **falha alto** em três condições, e a terceira é a que interessa:

1. servidor não responde → `LanguageToolIndisponivel`, que **degrada** (§3);
2. major ou `apiVersion` diferente do testado → `LanguageToolProtocoloMudou`,
   que **aborta** — o `rule_id` é a chave do mapa do §9, e renomeação de regra
   entre majors faria o mapa parar de casar em silêncio;
3. **servidor no ar que não acha nada na frase-sonda** → aborta. Um LT que sobe
   sem o pacote de alemão responde `200` com `matches: []` para tudo, e isso
   passaria por "texto limpo" em toda sessão. É a décima falha silenciosa
   possível deste projeto, fechada antes de acontecer.

### O número que não existia: sobreposição LT × avaliador

**82 achados do LT nas três sessões. A interseção com o avaliador é ZERO.**

| sessão | achados LT | mapeados §7 | ruído | **só LT** | **ambos** | **só LLM** | Jaccard |
|---|---:|---:|---:|---:|---:|---:|---:|
| 6 | 23 | 2 | 21 | 3 | **0** | 14 | 0,00 |
| 7 | 9 | 2 | 7 | 2 | **0** | 5 | 0,00 |
| 8 | 50 | 2 | 48 | 3 | **0** | 4 | 0,00 |
| **total** | **82** | **6** | **76** | **8** | **0** | **23** | **0,00** |

O casamento é por **trecho** (contido conta), não por categoria — é a leitura
generosa, escolhida no F3.6 justamente para não repetir o erro do F2.11. Mesmo
assim: **nunca, nas três sessões, o LT e o avaliador apontaram para o mesmo
lugar.**

A pergunta que o F3.6 deixou registrada era: «se os dois acharem sempre o
mesmo, o LT é redundante; se nunca, um dos dois está olhando para outro lugar.»
A resposta medida é **nunca**, e o "outro lugar" é identificável: **76 dos 82
achados do LT (93 %) são ruído de transcrição** — ortografia, maiúscula,
pontuação, espaçamento. Coisas que não existem em áudio. O LT foi escrito para
texto redigido e está lendo a saída de um ASR.

**Isto não recomenda remover o LT**, e a razão é o C-F4-10: ele preenche
`source`, não `confidence_tier`. Seis achados mapeados no §7 em três sessões é
pouco, mas é sinal independente do LLM, e independência é o que I-2 usa. O que
o número recomenda é **não esperar corroboração dele** — nenhum `error_event`
vai ganhar `source='both'` com esta taxa.

### Achados do LT em segmento reprovado pelo gate de `pal/s`

Pedido explicitamente, e é interessante por si só:

| sessão | achados LT | em segmento com `pal/s ≥ 3,0` | % |
|---|---:|---:|---:|
| 6 | 23 | 6 | 26 % |
| 7 | 9 | 2 | 22 % |
| 8 | 50 | 1 | 2 % |
| **total** | **82** | **9** | **11 %** |

**11 % dos apontamentos do LT são erro fantasma** no sentido do F3.6: o LT é
determinístico sobre o texto, o texto é transcrição a 81,0 % de preservação, e
esses 9 apontam para palavra vinda de segmento que o gate considera implausível.
E como o gate tem recall de 44 %, **11 % é piso**.

### O mapa de regra (C-F4-11)

**Onze `rule_id` distintos** apareceram em saída real. `por_regra` deixou de ser
`{}` e recebeu **um**, porque só um justificou entrada própria:

| `rule_id` | categoria LT | n | destino |
|---|---|---:|---|
| `GERMAN_SPELLER_RULE` | TYPOS | 54 | ruído (já) |
| `UPPERCASE_SENTENCE_START` | CASING | 13 | ruído (já) |
| `AUSLASSUNGSPUNKTE_LEERZEICHEN` | TYPOGRAPHY | 3 | ruído (já) |
| `GERMAN_WORD_REPEAT_BEGINNING_RULE` | REPETITIONS_STYLE | 3 | **ruído (novo)** |
| `DE_AGREEMENT` | GRAMMAR | 2 | **`adjektivdeklination` (novo, por regra)** |
| `GERMAN_WORD_REPEAT_RULE` | REDUNDANCY | 2 | **ruído (movido)** |
| `ADJEKTIVE_ZU_ADVERBIEN` | STYLE | 1 | `nominalstil` (rede) |
| `DE_PHRASE_REPETITION` | GRAMMAR | 1 | `kasus_rektion` (rede) — **errado, ver abaixo** |
| `ERSTE_PERSON_SIN_OHNE_E` | COLLOQUIALISMS | 1 | `register` (rede) |
| `NACH_7_TAGE` | GRAMMAR | 1 | `kasus_rektion` (rede) |
| `WHITESPACE_RULE` | TYPOGRAPHY | 1 | ruído (já) |

Duas correções que a saída real forçou:

- **As regras de repetição não são erro de língua.** `GERMAN_WORD_REPEAT_RULE`
  dispara em *"ist meine meine Semesterarbeitslehrer"* — gaguejo transcrito
  fielmente pelo verbatim do I-1. O transcript está **certo**; a repetição é
  real; e ela é hesitação, que `hesitation_metrics` já mede do lado correto.
  `REDUNDANCY` estava em `por_categoria` apontando para `nominalstil`, o que
  não tinha relação nenhuma com o que a regra detecta. Foi para `excluidas`,
  junto com `REPETITIONS_STYLE`.
- **`DE_AGREEMENT` é o caso que justifica `por_regra` existir**: a rede de
  categoria o mandaria para `kasus_rektion` (GRAMMAR é a categoria mais
  populosa), e a regra é concordância dentro do sintagma nominal —
  `adjektivdeklination`. Mapear não promove: é morfologia, então sem
  `engines_agree=1` o I-2 a mantém em `baixa`.

Depois disso, **zero regras sem entrada** nas três sessões.

### Limitação encontrada, deixada em aberto de propósito

**Não existe como excluir uma REGRA — só uma categoria do LT.** `mapear()`
resolve `por_regra` → `excluidas` → `por_categoria`, e `por_regra` só sabe
apontar para uma categoria do §7.

Isso deixa `DE_PHRASE_REPETITION` sem saída honesta: ela é repetição de
sintagma (gaguejo, igual às outras duas), mas mora em GRAMMAR, e GRAMMAR
precisa continuar mapeada. Ela cai em `kasus_rektion` pela rede, **e isso está
errado**.

Está anotado no YAML em vez de "resolvido" com um sentinela inventado. Resolver
exige acrescentar ao `Mapa` a noção de exclusão por regra — mudança pequena em
código entregue na Fase 3, e por isso **pergunta antes**, não patch.

### Bug corrigido de passagem

`tutor eval languagetool --regras` morria com `UnicodeEncodeError: 'charmap'`
ao imprimir `→`: o console do Windows abre em cp1252 quando a saída é
redirecionada. O usuário via **traceback de 40 linhas no lugar do relatório**,
com o dado já pronto no banco. `sys.stdout/stderr` passam a ser reconfigurados
para UTF-8 no ponto de entrada da CLI. Este projeto escreve alemão e português
em toda saída — a codificação não é detalhe de apresentação.

### Decisão do Bruno sobre as duas perguntas em aberto (2026-08-06)

Ele respondeu as duas de uma vez: **`DE_PHRASE_REPETITION` fica anotado no
YAML**, e o **bloco 7 segue com a tabela vazia** — dívida declarada, sem
`evaluation_id`. Premissa menor violada fica ao meu critério, com o que decidi
registrado aqui.

---

## Bloco 3 — partição dura A (produção) × B (compreensão)

O que muda não é *incluir* leech, que já estava lá com cota desde a Fase 1. É a
**mecânica**: até aqui a agenda era UMA lista, fechada por *"Nenne sie nicht
zuerst"*, e isso valia também para os leeches — a fonte inteira virava espera
silenciosa por uma palavra em que o Bruno falha há meses.

| conjunto | fontes | a tutora | gera `produced`? | vai ao avaliador? |
|---|---|---|---|---|
| **A** produktion | `cohort`, `due`, `dead_vocab` | **nunca** diz o lema | sim | sim |
| **B** verstehen | `leech` | **deve** usar o lema | **não** | **não** |

Nenhuma fonte foi inventada: são as quatro da `CHECK` de `source_list`,
repartidas em `tutor/planner/particao.py`.

### A ∩ B tinha de ser por LEMA, e isso não era hipótese

O `build_agenda` deduplicava por `note_id`. Medido no espelho:

| pool | linhas | lemas distintos | repetidos |
|---|---:|---:|---:|
| coorte elegível | 1 678 | 1 640 | **38 dentro dela mesma** |
| leech vivo | 1 499 | 1 490 | 9 |
| **A ∩ B por lema** | | | **3** |

Os três são `aufhören`, `gerade` e `Nachmittag` — duas notes cada, uma em cada
conjunto. Com dedup só por `note_id`, os dois entram: a tutora fica **proibida
de dizer a palavra pelo conjunto A e obrigada a dizê-la pelo B**, e o que o
Bruno disser depois é eco contado como produção. É a mesma mecânica que pôs
`Tätigkeit` na boca da tutora no turno 0 da sessão 6, aos 12,6 s.

Três em ~1 500 é raro, e é exatamente por isso que precisa de teste: uma
colisão a cada muitas sessões é uma colisão que ninguém reconhece quando
acontece. O desempate vai para o lado seguro — `SOURCE_ORDER` põe A antes de B,
então na colisão o lema fica em A e a tutora continua calada.

### Quatro barreiras, e a que importa é a quarta

1. **planner** — dedup por `particao.chave()` (`casefold` + NFC), com a colisão
   registrada em `agenda.notes` em vez de descartada em silêncio;
2. **avaliador** — `_alvos()` filtra `modo='produktion'`: o lema de B nem chega
   a ser procurado, e a chamada não é gasta;
3. **`production.registrar`** — ignora alvo de B;
4. **banco** — `trg_verstehen_nunca_produz` (migration 0019) **ABORTA** o
   `INSERT` de `produced` para alvo de compreensão, com `C-F4-5` na mensagem.

As três primeiras são código, e código muda. A quarta é a que sobrevive a uma
refatoração — mesmo argumento com que a 0004 pôs I-1/I-2/I-3 como `CHECK`.

Mais uma rede: índice único parcial em `(session_id, lemma_key)`. Ele **nunca
deve disparar**, porque o planner já deduplica — e por isso é testado.

### `casefold()`, não `lower()` — e a `lemma_key` histórica fica NULL

`lower()` do SQLite é ASCII-only: `Ä` não vira `ä`. Preencher `lemma_key` na
migration produziria chaves que **não casam** com as que o Python gera — um
índice que parece proteger e deixa passar exatamente o caso alemão. As oito
sessões antigas ficam com `lemma_key IS NULL`, o índice é parcial, e a partição
começa a valer nas sessões novas.

(`casefold` também faz `ß` → `ss`, então `Straße` e `Strasse` são a mesma chave.
Aqui isso é o que se quer, e está testado para não virar surpresa.)

### O backfill teve UMA exceção, e ela é real

Rotular `leech` → `verstehen` retroativamente é o certo: era o que aquelas
pautas queriam dizer. Mas a **sessão 7 tem um leech com `produced` já
registrado** — `aufregen`, note `1720913036755`. C-15 é append-only: aquele
fato não é revisável por uma decisão de design tomada depois. Se a linha
virasse `verstehen`, o gatilho passaria a **abortar qualquer reavaliação da
sessão 7** — o dado histórico derrubaria o código.

A exceção é condicional e auditável por consulta:

```sql
SELECT * FROM session_targets WHERE source_list='leech' AND modo='produktion';
```

Hoje devolve **exatamente uma linha**. Duas seria um bug. Resultado do backfill
no banco do Bruno: 48 `cohort` + 16 `due` + **1 `leech`** em `produktion`, **15
`leech`** em `verstehen`.

`aufregen` nunca moveu a métrica-mestre de qualquer forma — leech e coorte são
disjuntos por construção (a definição de "consolidado" exige `is_leech = 0`).

### O critério de saída estava prestes a exigir o impossível

`min_targets_produced` era `round(len(targets) * ratio)` sobre a pauta
**inteira**. Com B incapaz de produzir por construção, isso passaria a exigir
produção de itens que o banco proíbe produzir — e a sessão sairia marcada como
falhada por um alvo que nunca teve como contar. Passou a contar só o conjunto A.
Na agenda de hoje: **6 → 5**.

### Quantos itens cada cota de B produz no deck real

Agenda de 10 alvos, cota de `cohort` 0,6 e de `due` 0,2, variando só a de leech:

| cota B | alvos em A | alvos em B | `min_targets_produced` | o pool de 1 499 dura |
|---:|---:|---:|---:|---|
| 0,0 | 10 | 0 | 6 | — |
| **0,2** (atual) | **8** | **2** | **5** | 2,1 anos |
| 0,1 | 9 | 1 | 5 | 4,1 anos |
| 0,3 | 7 | 3 | 4 | 1,4 anos |

**Cada vaga de B custa uma vaga de A**, porque a agenda é de tamanho fixo. B
não move a métrica-mestre — é a tese (d), não é bug —, então subir a cota de B
é literalmente trocar métrica por pedagogia. **Não mexi na cota**: 0,2 é o que
as Fases 1–3 rodaram, e mudá-la junto com a mecânica tornaria as sessões novas
incomparáveis com as oito antigas. Fica como número na mesa, para o Bruno.

### O teste do `_einstieg_de()` não foi contornado

`test_einstieg_nao_contem_lema_algum` (F2.13.a) continua passando sem uma linha
alterada, e o `test_particao.py` acrescenta a versão dura: a abertura não
contém lema **nem de A nem de B**. A seção B autoriza a tutora a dizer o lema
**dentro** da conversa; não autoriza nada na abertura, que é a seção mais
próxima do turno gerado e a que produziu `Tätigkeit` aos 12,6 s.

A proibição do `_METODE` foi **escopada, não removida** — "nenne ein Zielwort
**aus der Agenda** nie zuerst selbst", com a exceção nomeada logo em seguida.
Deixá-la global seria entregar ao modelo duas instruções que se contradizem, e
a sessão 6 já mostrou o que ele faz com ambiguidade quando há uma lista
concreta ao lado.

### O rastro `tutor::falado` NÃO foi implementado

O prompt autoriza condicionalmente ("só se couber inteiro dentro das cinco
condições do C-3, e mesmo assim não escreva nada nesta fase sem autorização
explícita por batch"). Não implementei: seria código de escrita no Anki que
nesta fase não pode rodar, e escrever caminho de escrita que ninguém exerce é
como o `lexical_gaps` ficou vazio por três fases sem ninguém notar. Fica como
dívida declarada, com o desenho já decidido.

### O que a partição NÃO conserta

O `echo.registrar` continua marcando `tutor_said_lemma=1` nos alvos de B — e
está certo. A tutora dizer o lema de B é o desenho **dentro daquela sessão**,
mas o F2.13.d vale igual: se aquele lema virar alvo de A numa sessão futura,
ele chega contaminado. O sinal fica gravado; quem tem de olhá-lo é o dashboard
(bloco 10), e ele entra na conta de números que precisam de legenda — o oitavo.

---

## Bloco 4 — memória sobre o Bruno (§7.2)

**Não é RAG.** SQLite relacional: `bruno_facts` + `bruno_fact_events`, migration
0020. Nenhum embedding, nenhuma busca vetorial, e a seleção do que entra no
prompt é um `ORDER BY` auditável linha a linha.

### O erro que o §2 mandou procurar EXISTE, e não é o que eu esperava

> "Fato extraído de transcrição contaminada vira crença permanente. Cheque isso
> de propósito no bloco 4, e me diga o que achou mesmo que seja 'nada'."

Não é "nada". Mas o caminho pelo qual ele entra **não** é o que a frase sugere,
e é por isso que valeu rodar de verdade em vez de raciocinar.

Rodei a extração nas sessões 6–8 com o gate de `pal/s` já aplicado antes da
chamada (C-F4-7). Cinco fatos vieram. Dois deles:

> «Er arbeitet gerade an einer Tätigkeit in Ägypten.» — 0,9 pal/s
> «Er war heute in Ägypten für eine Tätigkeit.» — 2,9 pal/s

`Tätigkeit` e `Ägypten` são **alvos da pauta da sessão 6**. São dois dos três
lemas que estavam no `_einstieg_de()` e que a tutora recitou no turno 0, aos
12,6 s. A evidência do segundo é literal:

> "ich war heute sehr skeptisch ähm bezüglich dieser Tätigkeit in Ägypten"

`skeptisch`, `Tätigkeit` e `Ägypten` — os três são alvos. Isso é o Bruno
**construindo frase com as palavras que lhe deram**, que é o exercício
funcionando. O extrator leu como biografia e escreveu no banco que ele trabalha
no Egito.

**E o gate aprovou os dois, a 0,9 e 2,9 pal/s.** A contaminação aqui é
**semântica, não acústica**: é fala real do Bruno, devagar, transcrita
corretamente. `pal/s` mede velocidade e não tem como ver isto. Está provado nos
dois sentidos por teste — o mesmo segmento sem lema da pauta entra normalmente.

**C-F4-7 é necessária e esta é a prova concreta de que não é suficiente.**

### Décimo item do placar de falha silenciosa

> **10. O extrator de fatos transforma recitação da agenda em biografia.**
> *Sintoma:* fatos plausíveis, em alemão correto, com trecho literal e âncora
> válida, sobre coisas que o Bruno nunca disse de si. Nada dá erro. O gate de
> `pal/s` aprova, porque a fala é real e lenta. O único sinal é que as palavras
> do fato são as palavras da pauta.

### As duas guardas, e nenhuma das duas sozinha basta

1. **Regra da agenda** — fato cujo texto ou evidência contém um lema da pauta
   daquela sessão é recusado. Casamento por prefixo de 5, igual ao
   `echo.ocorre`. Não é heurística de língua e C-9 continua valendo: é regra de
   **proveniência**, do mesmo tipo do C-F4-5. A palavra veio da pauta, logo pode
   ter vindo da boca da tutora, logo um fato construído sobre ela não se
   distingue de eco.
2. **Âncora do I-1** — `evidence_de` tem de estar no transcript do segmento
   apontado. Também foi violada na rodada real: «Er arbeitet an der Verbesserung
   der Umbox.» citou um trecho que não estava no segmento.

Custo declarado: a regra da agenda perde recall. Um fato genuíno sobre o Egito
se perderia. A assimetria já está decidida em todo este projeto — um card errado
o Bruno recusa na revisão, um fato errado a tutora diz de volta a ele.

### O resultado com as guardas

| sessão | segmentos aprovados | reprovados pelo gate | fatos propostos | **gravados** |
|---|---:|---:|---:|---:|
| 6 | 26 | 11 | 3 | **1** |
| 7 | 14 | 3 | 1 | **0** |
| 8 | 20 | 4 | 1 | **1** |
| **total** | **60** | **18 (23 %)** | **5** | **2** |

Os dois sobreviventes são «Er arbeitet gerade.» e «Er ist nicht auf der Suche
nach einer Werkstudentenstelle.» — os dois verdadeiros e sustentados pelo
trecho. **Três de cinco propostos foram recusados, e os três eram os
fabricados.**

O seg 14 da sessão 7, reprovado pelo gate a **10,0 pal/s**, é o mesmo do
`error_event` 51 que o bloco 1 tinha marcado como suspeito. Fecha.

### Custo: 3 chamadas, não 120 — e por quê

O primeiro desenho era pedir os fatos ao juiz, dentro da chamada por segmento.
Custaria zero chamadas e caro em outra moeda: **mudaria a tarefa do avaliador**,
e o §10 mediu que o que se pede ao modelo antes de julgar muda o resultado em
ordem de grandeza (81,0 % contra 14,3 %). Invalidaria o baseline sem ninguém
medir nada.

O segundo era uma passada própria por segmento: ~120 chamadas. Fora do
orçamento.

O que se faz: **os `transcript_verbatim` já estão no banco, em texto.** Extrair
fato é tarefa de texto. Uma chamada por sessão, com os segmentos aprovados
concatenados e numerados, e o modelo devolve qual segmento sustenta cada fato —
que é o vínculo que C-F4-7 exige. I-1 não é contornado: o verbatim que entra
aqui já foi emitido no mesmo turno do juízo que o produziu.

### O prompt: provisório se PERGUNTA, confirmado se AFIRMA

É C-F4-6 virado em duas subseções com verbos opostos, e não é delicadeza
conversacional. Perguntado, um fato errado é um soluço e vira `contradicted`,
que é dado. Afirmado, ele vira a crença permanente.

### Tamanho do prompt de abertura, por N — medido, não estimado

`count_tokens` do modelo configurado, agenda de 10 alvos (8 em A, 2 em B):

| N fatos | chars | Δ chars | tokens | Δ tok | Δ % | por fato |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 5 264 | — | **1 408** | — | — | — |
| 3 | 6 102 | +838 | 1 598 | +190 | +13 % | 63 tok |
| **5** | 6 358 | +1 094 | **1 652** | **+244** | **+17 %** | 49 tok |
| 8 | 6 742 | +1 478 | 1 733 | +325 | +23 % | 41 tok |
| 12 | 7 254 | +1 990 | 1 841 | +433 | +31 % | 36 tok |
| 20 | 8 278 | +3 014 | 2 057 | +649 | +46 % | 32 tok |

O custo marginal por fato **cai** (63 → 32 tok) porque o cabeçalho da seção é
fixo. **Teto proposto: N = 5**, +17 % de prompt de abertura — é o default do
`memory revisit --n`.

**O que NÃO afirmo:** que isso custa X ms de TTFT. `rede_e_modelo` foi de
**1 441 a 5 402 ms dentro da sessão 8** e a variância não está caracterizada
(§2 negou as N rodadas). Medir o efeito de +244 tokens contra um ruído de 3,7×
não daria número nenhum. O script diz isso na saída, para ninguém citar a tabela
como se fosse latência.

### As duas métricas para o dashboard

`v_memoria_precisao` e `v_memoria_promocao` (views, C-F4-1 já valendo), as duas
com `denominador`, `monotonico=0` e `legenda` como colunas literais — a legenda
viaja junto com o número (C-F4-2/C-F4-3).

### O que ficou de fora, dito

**Nenhum fato foi promovido a `confirmado`, e nenhum podia ser.** A promoção
exige o Bruno reafirmar numa sessão POSTERIOR, e as sessões 6–8 já aconteceram
antes de a memória existir. A taxa de promoção é **0/0** — não é zero de
fracasso, é ausência de denominador, e a view diz isso.

A injeção da memória no `session run` **não foi ligada**. `build_system_prompt`
aceita `fatos` e a seção existe e está testada, mas ligá-la muda o prompt de uma
sessão real — e a próxima sessão é o controle do bloco 6. Fica como a linha que
o bloco 6 vai ligar de olhos abertos.

### Bug corrigido, de novo

O cp1252 voltou: a correção do F4.2 ficou no ponto de entrada da CLI, e um
**script solto** abre o console em cp1252 do mesmo jeito. Custou uma rodada de
`count_tokens` inteira, porque o traceback aparece **depois** das chamadas, na
hora de imprimir. Corrigido no script.

E um meu, mais caro: `tutor/cli/memoria.py` conectava sem rodar `migrate`. A
tabela nova não existia no banco do Bruno e o comando **gastou duas chamadas de
API e morreu ao gravar** — o sintoma aparece depois do custo. Duas chamadas
perdidas, contadas no total.

---

## F4.5 — o eixo de gramática (bloco 5)

`migrations/0021_gramatica.sql` · `tutor/planner/gramatica.py` ·
`tutor/cli/gramatica.py` · `scripts/grammar_interval_calibration.py` ·
`tests/test_gramatica.py` (20 testes)

### Duas premissas do enunciado, conferidas antes de construir

**1. "Tópicos = as 17 categorias da CHECK de `error_events`." Confere.** São 17
exatamente. `test_as_17_categorias_do_modulo_sao_as_da_CHECK_do_0004` extrai a
lista do texto da migration 0004 e compara com a do módulo — se alguém
acrescentar uma categoria em um lugar só, o teste cai.

**2. "Prioridade para a categoria que apareceu em `error_events` recentes."
Confere como intenção, NÃO como consulta.** `error_events.created_at` é o
instante em que **o avaliador rodou**, não o instante em que o Bruno falou.
Medido: sessões 7 e 8 aconteceram com 5 h de diferença na fala e foram
avaliadas com **2 minutos** de diferença (20:14:33 e 20:16:25). Ordenar por
`created_at` ordenaria pela ordem em que eu disparei o avaliador — um fato
sobre mim, não sobre o aluno. `recencia()` usa `sessions.started_at` via
`session_id`, e há teste que reproduz exatamente esse par e falha se alguém
trocar de volta.

### O número que decidiu o desenho: 8 de 17

26 `error_events` nas 4 sessões avaliadas, em **8 categorias**. As outras
**9 nunca apareceram**: `konjunktiv`, `genitiv`, `wechselpraeposition`,
`konnektor`, `register`, `nominalstil`, `wortstellung_information`,
`umschreibung`, `lusismus`.

Se a prioridade por recência fosse a única fonte, **9 dos 17 tópicos nunca
seriam escolhidos, para sempre, e o eixo pareceria saudável** cobrindo metade
da taxonomia. E "sem erro observado" não é "dominado" — pode ser que o Bruno
evite a estrutura, que é precisamente o que `umschreibung` mede.

Por isso a híbrida **alterna** bloco a bloco em vez de "reativo se houver erro
recente, rotativo caso contrário": as 8 categorias com erro reincidem, então a
segunda regra quase nunca dispararia. As 17 linhas nascem na migration com tudo
NULL — tópico nunca ensinado é uma **linha que ordena primeiro**, não uma
ausência.

### O intervalo: NÃO é 30/7, e o 30 do F2.17 não transpõe

`scripts/grammar_interval_calibration.py`, 17 tópicos, 1 sessão/dia, 120 dias.
"Sessão seca" = sessão em que não havia K tópicos dentro do intervalo:

| K | `superado` | sessões secas | 1ª seca |
|---|---|---|---|
| 1 | 30 d | **55/120** (46 %) | dia 17 |
| 1 | 21 d | 25/120 | dia 17 |
| 1 | **14 d** | **0/120** | — |
| 2 | 30 d | **91/120** (76 %) | dia 8 |
| 2 | 14 d | 56/120 | dia 8 |
| 3 | 30 d | 103/120 (86 %) | dia 5 |

A regra por trás é aritmética, não pedagógica: a K tópicos por sessão o ciclo
completo dos 17 leva **17/K dias**, e qualquer intervalo acima disso é
decorativo por construção. O 30 funciona na coorte porque lá o poço tem **1 678
itens**; aqui tem 17.

**Escolhido: `superado` = 14 d, `reincidiu` = 7 d, `pendente` = 7 d, K = 1.**
Há teste que falha se alguém puser `superado` acima de `len(CATEGORIAS) // K`.
Reverter é uma linha em `INTERVALO` — e a tabela acima é o que se paga.

A taxa de reincidência é **parâmetro varrido** (0 %, 50 %, 100 %) e não medida:
existem **zero vereditos** no banco. O script diz isso na saída.

### O veredito vem da sessão SEGUINTE

Julgar na mesma sessão mediria **eco**: o Bruno acabou de ouvir a forma, repete
nos dois minutos seguintes, e o eixo registra vitória. É o mesmo erro que a
partição A × B custou uma migration para não cometer no conjunto B.

O preço está declarado: existe uma janela `pendente`, sem veredito, e nela o
tópico usa o intervalo **curto**. Conservador de propósito.

E o gatilho que fecha a falha silenciosa óbvia:
`trg_veredito_exige_sessao_avaliada` **aborta** se a sessão julgadora não estiver
`evaluated`. Sem ele, `julgar()` chamado cedo demais leria zero `error_events`
— porque o avaliador não rodou — e gravaria **'superado' para todos**. Número
bom, causa nenhuma. Tem teste.

### A autoavaliação não alimenta o intervalo

O Bruno diz `sicher` / `unsicher` em alemão no fim do bloco. Isso **não** entra
no agendamento — se entrasse, o eixo mediria a confiança dele em vez da língua.
O intervalo vem de `verdict`, e só dele; há teste. O delta é uma métrica
separada, `v_gramatica_calibracao`, com quatro células: superconfiança
(`sicher` + reincidiu), subestima, calibrado ×2. Denominador = blocos com
**ambos** preenchidos, sempre menor que o total, porque o veredito atrasa uma
sessão. Hoje: **0/0** — ausência de denominador, não resultado.

A pergunta é feita **depois** da produção, nunca antes: perguntada antes, ela
vira a resposta em vez de medi-la.

### C-F4-12 escrito onde ele age

`_TAREFAS_DE` no `prompt.py`: uma tarefa por categoria, **toda entrada um
imperativo com saída contável** (`bilde`, `formuliere`, `sag`), nenhuma
`erkläre`. A seção do prompt diz com todas as letras `Du ERKLÄRST nichts. Keine
Regel, keine Tabelle, keine Metasprache.` e `In diesem Block redet er mehr als
du.` Se a tarefa fosse "explique o caso", o modelo daria aula, o Bruno ouviria,
e a sessão gastaria 10 min sem uma sílaba dele — a métrica de palavras por
bloco (bloco 6) pegaria isso, mas tarde.

### C-F4-2 e C-F4-4

`v_gramatica_cobertura` (numerador, **denominador 17**, monotônico **1**,
legenda) e `v_gramatica_calibracao` (denominador variável, monotônico **0**,
legenda) carregam as três colunas literalmente, para que a UI do bloco 9 não
consiga renderizar o número sem elas. `tutor grammar status` e `next` começam
cegos; `--reveal` mostra a tarefa em alemão.

### Não implementado, e por quê

O bloco de gramática **não foi ligado ao `session run`**. O formato de duas
partes é o experimento do bloco 6, e ligá-lo agora contaminaria o próprio
controle que aquele bloco precisa. `grammar_blocks` está vazia, e a CLI diz
isso com essas palavras em vez de mostrar tabela vazia.

Zero chamadas de API neste bloco.

---

## F4.6 — a sessão de duas partes, como experimento com controle (bloco 6)

`migrations/0022_blocos_e_quota.sql` · `tutor/session/quota.py` ·
`tutor session quota` · `tutor session run --dois-blocos` ·
`tests/test_quota.py` (12 testes)

### O controle não precisava ser esperado: ele já estava no banco

O enunciado pede que a instrumentação de palavras por bloco rode **também no
formato atual**. Ela roda retroativamente, sem gravar uma sessão nova. Medido em
2026-08-07 sobre `session_turns.text_live`, os dois falantes na mesma fonte:

| sessão | Bruno | tutora | quota do Bruno |
|---|---|---|---|
| 6 | 264 | 523 | **33,5 %** |
| 7 | 111 | 376 | **22,8 %** |
| 8 | 189 | 467 | **28,8 %** |

**As três reprovam o piso de 60 %**, a pior por quase 3×. E isso é o que torna
o experimento honesto: o piso não foi calibrado para o formato novo passar — ele
reprova o formato que está no ar hoje. No formato livre a tutora gasta ~70 % das
palavras da aula fazendo pergunta longa e comentando a resposta.

Sessões 1–4 **não são computáveis**: zero turnos de usuário gravados. A sessão 5
tem 3 turnos para 92 linhas da tutora, e por isso os 22,7 % dela são frágeis. O
controle honesto é **n = 3**, e `quota.controle()` exige ≥ 5 turnos de usuário
para não medir a instrumentação incompleta daquele dia em vez do formato.

### A escolha de fonte muda o número em até 48 %, e foi decidida com o dado

Há duas contagens possíveis das palavras do Bruno:

| sessão | `text_live` | verbatim do avaliador | razão |
|---|---|---|---|
| 6 | 264 | 391 | **1,48** |
| 7 | 111 | 113 | 1,02 |
| 8 | 189 | 178 | 0,94 |

A divergência grande está na sessão 6 — **a mesma cujo verbatim declara
segmentos a 17,8 e 26,1 pal/s**, ou seja, a que tem alucinação medida. O
verbatim ali **superconta**, e usá-lo infla a cota do Bruno com palavras que ele
não disse. A quota usa `text_live` para os dois falantes: fonte única,
comparação simétrica.

E o resultado é robusto à escolha: mesmo tomando o verbatim para a sessão 6, a
quota vai a **42,8 %** — ainda longe de 60. Nenhuma sessão passa por nenhuma
das duas contagens.

Como o `text_live` do usuário pode **subcontar** (barge-in trunca), a quota
medida é **piso do piso**. Está escrito na legenda da view, que é onde a UI lê.

### As palavras exatas, onde a UI as encontra

O enunciado exigiu que abaixo do piso a leitura seja "é falha do bloco, não do
aluno, e a UI tem de dizer isso com essas palavras". A frase está em três
lugares e há teste em dois deles: `quota.VEREDITO_ABAIXO`, a propriedade
`veredito` de cada bloco, e a coluna `legenda` de `v_quota_fala` — em maiúsculas
lá, porque é a versão que a UI do bloco 9 vai renderizar.

Não é retórica: ela muda o que se faz com o número. Lida como falha do aluno,
25 % vira "ele estava cansado". Lida como falha do bloco, vira "a tarefa era
responder pergunta aberta e a resposta cabia em cinco palavras". A segunda é
acionável.

### Denominador é palavra, não tempo

Tempo mediria silêncio, hesitação e latência do modelo juntos — e a latência já
tem eixo próprio, com variância **não caracterizada** (§2). Palavra mede
produção. Pausa continua sendo assunto do `hesitation.py`.

E zero palavras **não é 0 %**: é ausência de denominador, `pct is None`. A mesma
distinção que separa a taxa de promoção de fato (0/0) de um fracasso medido.

### O controle não pode virar tratamento por descuido

`sessions.formato` nasce `'livre'` para as oito sessões existentes — backfill
que é a verdade, não suposição. `trg_bloco_exige_formato` **aborta** qualquer
`session_blocks` numa sessão marcada `livre`. Sem esse gatilho, um bloco
inserido por engano numa sessão de controle faria o número do controle virar o
número do tratamento sem ninguém ver.

E `session_blocks` com `kind='grammatik'` **exige** `category`: sem isso, "o
bloco de gramática falhou" não diria qual tópico falhou, e o eixo do bloco 5
ficaria desconectado da medida do bloco 6.

### O experimento é rodável, e o default continua sendo o controle

`tutor session run --dois-blocos` escolhe o tópico pelo eixo do bloco 5, injeta
a seção `_grammatik_de` no prompt, marca `formato='dois_blocos'`, grava os dois
blocos e registra o tópico como ensinado. **Sem a flag, nada muda** — o caminho
das Fases 1 a 3 é byte a byte o mesmo, e a sessão entra no controle.

A fronteira de 10 min gravada em `session_blocks` é **alvo, não medida**: a Live
API não emite marca de fim de bloco. Um corte declarado e auditável é melhor que
nenhum, e corrigi-lo depois é um `UPDATE`, nunca uma reavaliação.

**Nenhuma sessão no formato novo foi rodada.** Isso é decisão do Bruno: rodar
gasta cota da Live API e é ele quem fala.

Zero chamadas de API neste bloco.

---

## F4.7 — `lexical_gap` no gate (bloco 7)

`migrations/0023_lexical_gap_no_gate.sql` · `tutor/anki/gate.py` ·
`tutor/anki/queue.py` · 3 testes em `tests/test_gate.py`

### O deliverable pedido, e ele é zero

**"Quantos `lexical_gap` das sessões 6–8 o gate reprova retroativamente?"**
→ **0 de 0.** A tabela `lexical_gaps` tem **zero linhas**. As três sessões
avaliadas produziram 26 `error_events` e nenhum `lexical_gap`.

Não é 0 % de reprovação: é **ausência de denominador**. O caminho existe em
`queue.candidatos()` desde a Fase 2, tem teste, e nunca recebeu uma linha — o
avaliador não preenche a tabela. Dívida declarada, não achado desta fase, e o
Bruno decidiu em 2026-08-06 seguir com a tabela vazia em vez de fabricar dado
para exercitá-la.

Há um número vizinho que **não** é este, e confundi-los daria um denominador
falso de 4: `error_events` tem a categoria `lexikalische_luecke`, com 4 eventos
(2 na sessão 6, 2 na 8), todos tier `alta`. A categoria descreve um erro no que
ele **disse**; a tabela descreve uma palavra que ele **não tinha**.

### A implementação exigia uma coluna, e sem ela a frase seria falsa

`gate.taxas_por_error_event` chega ao áudio por
`error_events.evaluation_id → evaluations.transcript_id → asr_transcripts`.
**`lexical_gaps` não tinha `evaluation_id`.** Sem ele não existe caminho até o
segmento, e "o gate agora cobre `lexical_gap`" seria uma linha de código
verdadeira e uma afirmação falsa. A 0023 acrescenta a coluna (NULL-ável — não
há backfill possível numa tabela vazia) e a `taxas_por_lexical_gap` a percorre.

`aplicar_gate` filtrava `origin_kind='error_event'` no `WHERE`; agora varre a
fila inteira.

### Uma assimetria deliberada: no caminho novo, não-medível REPROVA

No caminho de `error_event`, `pal/s` desconhecido **não** reprova — é a
convenção herdada, e mudá-la reclassificaria em massa as 16 linhas já
enfileiradas sem dado novo nenhum.

No caminho de `lexical_gap`, `pal/s` desconhecido **reprova**, com a nota
`NOTA_SEM_MEDIDA`. Custa zero hoje (tabela vazia, nenhuma linha existente muda
de status) e compra que o caminho nasça estrito: C-F4-7 exige segmento que
**passou** no gate, e "não medido" não é "passou". Afrouxar depois é decisão com
dado; apertar depois seria reabrir rejeição, que `aplicar_gate` não faz por
desenho.

`pals_corte=None` continua desligando o gate **inteiro**, nos dois caminhos —
com teste, senão "desligar o gate" passaria a significar "desligar metade dele"
e a reprodução da fila pré-gate deixaria de reproduzir.

### Uma frase do repositório deixou de ser verdadeira

A docstring de `queue.montar` dizia que `lexical_gap` estava «fora do alcance
do gate». Estava certa até a 0023. Foi reescrita no lugar, não apagada — a
frase antiga e a razão dela ficam registradas.

Zero chamadas de API neste bloco.

---

## F4.8 — registro de eixos e a camada de views (bloco 8)

`migrations/0024_registro_de_eixos.sql` · `tutor axes` ·
`tests/test_eixos.py` (10 testes)

### O problema, com o número que já existe

Hoje há **um** eixo com denominador congelado e série monotônica: a coorte,
**1 678**, `vivos` = **13**. Se gramática, quota de fala e memória entrassem sem
declaração, o dashboard plotaria curvas incomparáveis lado a lado e ninguém
saberia qual delas mente. Pior: `vivos` sobe **por construção** (C-15,
append-only), e um gráfico ascendente parece aprendizado.

`metric_axes` faz a pergunta "qual é o denominador disto?" ter resposta em SQL.
São **11 eixos** registrados — os 6 números da §2 do handoff mais os 5 desta
fase. O denominador é guardado **em palavras**, não em número: `1 678 lemas da
coorte congelada 2026-08-04` diz o que `1678` não diz, e é o que impede somar
eixos de denominadores diferentes.

### C-F4-2 e C-F4-3 como CHECK, e como varredura

Duas constraints no banco:

- `legenda_obrigatoria = 1` exige `length(legenda) >= 40`. Os 40 caracteres não
  são estética: abaixo disso a legenda repete o nome do eixo e não diz nada.
- **`monotonico = 1` exige `denominador_congelado = 1`.** É a combinação que
  engana mais — numerador que só sobe sobre um denominador que se move debaixo
  dele.

E o teste que importa **varre o `sqlite_master`** em vez de conferir uma lista
escrita à mão: toda view que não esteja em `metric_axes` nem na exceção
`NAO_SAO_EIXOS` (com razão escrita ao lado) derruba a suíte. Uma lista à mão
passaria a mentir exatamente no dia em que alguém criasse uma view e esquecesse
de registrá-la — o dia em que o contrato precisaria pegar o erro.

### Os seis, e a ressalva específica de cada um

| eixo | o que a legenda tem de dizer |
|---|---|
| `vivos` | append-only: sobe por construção, ascensão não é evidência |
| `mean_inter_turn_silence_ms` | **não é hesitação**; carrega a latência dentro; não soma com `filler_ratio` |
| `hesitation_por_minuto` | sem teto e sem piso calibrado — o teto que declarei não existe |
| `latencia_por_etapa` | soma das medianas ≠ mediana do total; há uma parcela **NÃO MEDIDA** |
| `rejeitados_pelo_gate` | recall 44 % — não é "alucinações eliminadas" |
| `rede_e_modelo` | varia **3,7×** dentro da sessão 8; **proibido virar linha de tendência** |

Há teste que exige cada uma dessas palavras dentro da legenda respectiva, e
outro que exige que **a view do eixo exponha a coluna `legenda` junto do dado**.
Sem isso a UI precisaria de um segundo `SELECT` para achar a ressalva — e o
segundo `SELECT` é o que ninguém escreve com pressa.

### `v_eixo_rede_modelo` não agrega, de propósito

Devolve `run_id, cycle_idx, t_ms` — ciclo a ciclo. Uma view que já entregasse
mediana convidaria a ligar os pontos, e ligar os pontos é o que a §2 proibiu.
Há teste que falha se aparecer coluna `mediana`, `media`, `p50` ou `p90`.

### As views da metade 2 nascem aqui, com C-F4-1 já valendo

`v_eixo_vivos`, `v_eixo_fluencia`, `v_eixo_hesitacao`, `v_eixo_latencia`,
`v_eixo_rede_modelo`, `v_eixo_gate` e `v_eixos`. Se a metade 2 tivesse de ler
`latency_marks` ou `cohort_members` direto, o contrato estaria quebrado no dia
em que a primeira tela fosse escrita.

Conferido contra o banco real: `v_eixo_vivos` devolve denominador **1 678** e
`vivos` **13**, batendo com `tutor cohort status`.

Zero chamadas de API neste bloco.

---

## F4.9 — a camada de leitura (bloco 9)

`migrations/0025_camada_de_leitura.sql` · `tutor/ui/read.py` ·
`tutor/state/db.py` · `tests/test_ui_read.py` (13 testes)

### O primeiro achado do bloco não foi da UI: duas views do bloco 8 estavam erradas

**`v_eixo_rede_modelo` devolvia zero linhas contra o banco real.** Ela filtrava
`WHERE stage = 'rede_e_modelo'`, e **não existe marca com esse nome**.
`latency_marks.stage` guarda os taps crus — `vad_user_stopped`,
`server_first_audio`, `device_first_audio` — e `rede_e_modelo` é um **delta**
entre dois deles, derivado em `tutor/session/latency.py` e nunca gravado. A
migration 0014 diz isso com todas as letras: *"deltas nunca são gravados"*. Eu
escrevi a view contra a minha lembrança do nome, não contra o schema.

Os dez testes do bloco 8 passaram porque verificavam **nomes de coluna**. Nenhum
verificava que saía uma linha.

**É o item nº 11 do placar de falha silenciosa, e é meu:** *"a view existe e tem
teste" não é evidência de que ela devolve dado.* O sintoma seria um gráfico
vazio no dashboard — indistinguível de "ainda não medimos".

`v_eixo_latencia` errava de um jeito menos visível e mais duradouro: agrupava
por `stage` cru e devolvia `n_ciclos` por tap. Quem plotasse aquilo veria
quantas vezes cada carimbo foi feito, com os nomes das etapas do orçamento
(`rede_e_modelo`, `fila_de_saida`) **ausentes da saída** — e não teria como
saber que estava olhando outra coisa.

As duas foram refeitas com os deltas calculados em SQL. Como agora existem
**duas** implementações da mesma conta, há teste que compara as duas ciclo a
ciclo, etapa por etapa, mediana e p90 inclusive. Divergir derruba a suíte.

### A parcela NÃO MEDIDA virou linha da tabela, não nota de rodapé

O buffer do dispositivo até o endpoint (~22 ms em MME, ~6 ms em WASAPI estéreo)
não está instrumentado. Ele sai de `v_eixo_latencia` como uma **etapa de
verdade**, com `t_ms` nulo e `medido = 0`. Qualquer renderizador que percorra a
view em laço a mostra sem precisar lembrar dela.

Deixá-la fora e confiar que a tela escreva a ressalva é o desenho que este
projeto já mediu falhar. Há teste que exige a linha na tela, com essas palavras.

### `v_eixo_vivos` virou série, e continua sendo **um** eixo

A §11 do spec pede a curva ao longo do tempo. A curva e o valor de hoje são o
**mesmo número**: registrá-los como dois eixos daria dois denominadores para uma
coisa só e furaria o `test_os_seis_numeros`. A view devolve uma linha por dia,
acumulada, com uma linha de dia zero (`frozen_at`) para a curva ter origem.

Contra o banco real: `2026-08-04 → 0`, `2026-08-05 → 5`, `2026-08-06 → 13`, de
**1 678**. A primeira produção de cada lema é o que conta (`min(occurred_at)`),
e não a última — é isso que impede uma reavaliação de mover um ponto que já está
na curva, com `produced` sendo append-only.

### `n_palavras` como função do SQLite, e o custo disso

A quota de fala precisava sair em SQL para a UI poder lê-la (C-F4-1). Contar
palavras com `length(x) - length(replace(x, ' ', '')) + 1` teria criado uma
**segunda definição de "palavra"**, divergente da primeira em espaço duplo,
quebra de linha e tabulação — e divergente em silêncio.

`db.connect()` registra `n_palavras`, que **é** o `str.split()` do Python. O
precedente é a collation `unicase`, que o schema v18 do Anki já exige registrar
em runtime. O custo está escrito no código: `SELECT * FROM v_quota_fala` no
shell do `sqlite3` falha com *"no such function"*. É o preço de ter uma
definição só, e ele é menor que o preço de ter duas.

`quota.por_bloco()` passou a **ler a view** em vez de fazer a conta. A direção
importa: antes, a UI teria de chamar `quota.py`, que lia tabela. Conferido nas
9 sessões do banco real antes de trocar — os dois caminhos davam o mesmo número
em todas, inclusive nos dois blocos da sessão 9.

### O teste que varre, e o controle dele

`test_a_camada_de_ui_nao_le_tabela_nenhuma` lê o **código-fonte** de
`tutor/ui/`, extrai todo `FROM x` e `JOIN x` de dentro de string de SQL via
`ast`, e exige que cada `x` seja uma view existente. Dois testes o protegem:
um verifica que ele **pegaria** `SELECT * FROM latency_marks` numa isca, e outro
que ele **não** confunde prosa com query — este módulo documenta as tabelas que
não pode ler, e um teste que proibisse falar delas seria um teste que proíbe
escrever a documentação.

O alcance é `tutor/ui/`. Os CLIs das fases 0 a 3 leem tabela e continuam lendo:
reescrevê-los seria quebrar código entregue em fase anterior, o que o §7 manda
perguntar antes de fazer. O que não acontece é a camada nova herdar o hábito.

### A lista de exceções virou dicionário com razão obrigatória

`NAO_SAO_EIXOS` era um conjunto. Virou `nome → razão`, com teste que exige
razão de **60 caracteres ou mais** e que nenhuma exceção comece com `v_eixo_` —
senão a saída mais fácil seria criar a view, chamá-la de eixo e pô-la na lista
de não-eixos. A lista de exceções é o único caminho para furar o C-F4-2; ela
tem de custar alguma coisa.

Zero chamadas de API neste bloco.

---

## F4.10 — o dashboard (bloco 10)

`tutor/ui/dashboard.py` · `tutor/cli/dash.py` ·
`migrations/0026_legenda_rede_modelo.sql` · `tests/test_dashboard.py` (14 testes)

`tutor dashboard` escreve `reports/dashboard.html`: **35 KB, uma página, zero
requisições externas.** Sem CDN, sem fonte remota, sem JavaScript, SVG gerado à
mão. Há teste que varre o HTML atrás de `<script`, `http://`, `https://`,
`@import` e `src=`.

### As cinco coisas que a página não consegue fazer

Não são convenções de estilo. São, uma a uma, código que quebra:

1. **Renderizar um dos seis sem a ressalva.** `_cartao()` levanta
   `LegendaAusente`. Há teste que apaga a legenda no banco e exige que a página
   **deixe de existir** — não que saia sem a nota.
2. **Sumir com a ressalva quando não há dado.** Banco vazio ainda mostra as
   legendas. No dia em que o primeiro ponto aparecer, ninguém volta para
   escrever a legenda; ela tem de já estar lá.
3. **Ligar os pontos de `rede_e_modelo`.** Uma faixa de pontos por rodada, e
   nada liga uma faixa à outra. O teste corta o HTML na seção e exige que não
   haja `<path>` lá dentro — a curva usa `path`, a faixa só usa `circle`.
4. **Mostrar alemão sem `--reveal`.** Só duas seções recebem a flag, e estar
   nessa lista é uma decisão explícita: qualquer seção nova é cega por
   construção. O teste contra o banco real puxa os lemas da agenda da sessão 6
   com `reveal=True` e exige que **nenhum** deles apareça na página cega.
5. **Esconder o `n`.** `Medida` não tem construtor sem `n`, e `_n_badge`
   destaca em vermelho abaixo de 5.

### A escala do gráfico da métrica-mestre começa em zero

O eixo Y vai de 0 ao **denominador congelado**, não ao máximo dos dados. Um eixo
ajustado faria 13 de 1 678 subir na diagonal e preencher a tela. É a mentira
mais barata que este gráfico poderia contar, e a única defesa contra ela é a
escala não ser escolhida em tempo de desenho.

### Duas coisas que a tela mostrou e o banco não dizia

**As sessões 1–4 apareciam como "0,0 % — falha do bloco".** Elas têm **zero**
turnos de usuário gravados: a instrumentação daquele dia estava incompleta.
`quota.controle()` já as excluía, e a tela as incluía — a tela contradizia o
módulo. Agora elas saem rotuladas *"instrumentação incompleta (< 5 turnos do
Bruno gravados) — não é medida de formato"*.

**A legenda de `rede_e_modelo` passou a subestimar.** Ela dizia "varia 3,7×
dentro da run 2". A rodada 3 dá **5,5×** (1 155 a 6 327 ms, 13 ciclos). A página
exibiria a legenda contradizendo o gráfico ao lado. A migration 0026 acrescenta
o 5,5× **sem tirar** o 3,7×: são fatos diferentes sobre a mesma incerteza, e o
espalhamento **cresceu** com a rodada nova — mais uma razão para não ligar os
pontos, não menos.

### O que a sessão 9 trouxe, e o que ela não decide

O Bruno rodou `tutor session run --dois-blocos` em 2026-08-07. **O braço de
tratamento do experimento do bloco 6 existe.**

| | controle (6, 7, 8) | tratamento (sessão 9) |
|---|---|---|
| quota de fala do Bruno | 33,5 % · 22,8 % · 28,8 % | **23,8 %** no bloco de gramática |
| | | 100 % no bloco de conversa, **de 6 palavras** |

**Isto não conclui nada, e a página diz por quê.** O bloco de gramática cobre
0–600 s e a sessão durou 686 s: o bloco de conversa quase não aconteceu. Os
100 % são 6 palavras dele contra 0 dela — a marca `n=6` aparece em vermelho ao
lado, que é exatamente o caso para o qual ela existe. **n=1 sessão, e o segundo
bloco não rodou.**

A rodada 3 de latência veio junto: `rede_e_modelo` mediana **1 271 ms**,
`fila_de_saida` **106 ms**, total até o dispositivo **1 385 ms** — contra o alvo
de 1 200 ms, folga de **−185 ms**.

A leitura tentadora é "o 3 047 ms da run 2 era carga de rede, não o estéreo".
**`tutor latency compare 2 3` recusa a comparação**: `out_sample_rate` mudou de
44 100 para 48 000. O C-F3-12 vale contra mim também, e o número fica registrado
sem conclusão pendurada nele.


---

# ⛔ PONTO DE PARADA 1 — fim da metade 1

Blocos 1 a 8 fechados. **Não sigo para o bloco 9 sem a palavra do Bruno.**

## 1. Os números do bloco 1 — as sessões 7 e 8 fecharam a dívida do eco?

**Fecharam, e do lado bom.**

| | sessão 6 | 7 | 8 |
|---|---|---|---|
| produzidos **com eco da tutora** | **2 de 7** | **0 de 5** | **0 de 5** |
| alvos mencionados pela tutora | 4 de 10 | 2 de 10 | 1 de 10 |
| `error_events` | 14 | 5 | 4 |

`vivos` **5 → 13**, denominador **1 678 intacto**.

A condição necessária do eco — a tutora dizer o alvo — caiu **4 → 2 → 1**. A
limpeza do `_einstieg_de()` funcionou.

**Duas ressalvas que não removo:** o detector de eco casa por token exato mais
prefixo de 5, e o alemão flexiona, então "0 de 5" é *nenhum eco que este
detector veja* — é piso. E a queda de `error_events` (14 → 5 → 4) **não** é
medição de melhora: com n=3 e sessões de tamanhos diferentes, é indício.

## 2. A sobreposição LT × avaliador do bloco 2

**82 achados do LT nas três sessões. Interseção com o avaliador: ZERO. Jaccard
0,00 nas três.**

O casamento é por trecho (contido conta) — a leitura generosa. Mesmo assim,
nunca os dois apontaram para o mesmo lugar. O "outro lugar" é identificável:
**76 dos 82 (93 %) são ruído de transcrição** — ortografia, maiúscula,
pontuação. Coisas que não existem em áudio. O LT foi escrito para texto redigido
e está lendo saída de ASR.

Isso **não** recomenda remover o LT (C-F4-10: ele preenche `source`, nunca
`confidence_tier`). Recomenda **não esperar corroboração dele**: nenhum
`error_event` vai ganhar `source='both'` com esta taxa.

## 3. Chamadas de API consumidas

| bloco | geração | `count_tokens` |
|---|---:|---:|
| 1 — avaliação das sessões 7 e 8 | **84** (43 Gemini, 41 Groq) | — |
| 2 — LanguageTool | 0 (self-hosted, local) | — |
| 3 — partição A × B | 0 | — |
| 4 — memória | **5** (3 úteis, **2 perdidas** por bug meu) | 12 (2 rodadas × 6; **1 rodada perdida**) |
| 5, 6, 7, 8 | **0** | — |
| **total** | **89** | **12** |

Contra as ~150 autorizadas no §2. O `--dry-run` do bloco 1 previu 35 e 49 e
acertou exato. **Nunca cheguei perto do gatilho de "avisar e esperar"** (§7:
~40 chamadas além do §2).

As três chamadas perdidas foram por erro meu, e as duas causas têm a mesma
forma: **o sintoma aparece depois do custo.** A CLI da memória conectava sem
rodar `migrate` e morria ao gravar; o script de calibração abria o console em
cp1252 e explodia na hora de imprimir a tabela, depois das contagens.

## 4. O que NÃO virou número nem invariante testável

Sete coisas. Nenhuma delas ganhou um critério inventado para preencher tabela.

1. **A variância de `rede_e_modelo`.** Continua não caracterizada — as N rodadas
   na mesma configuração não foram autorizadas (§2). O que fiz foi impedir que
   ela vire tendência: `v_eixo_rede_modelo` devolve ciclo a ciclo e há teste que
   falha se aparecer coluna de mediana. **É uma proibição testável, não um
   número.**
2. **A precisão da memória.** `v_memoria_precisao` existe, tem teste, e devolve
   **0/0**: ninguém adjudicou fato nenhum, porque nenhum fato foi apresentado ao
   Bruno numa sessão. Ausência de denominador, não fracasso.
3. **A taxa de promoção de fato.** 0/0 pelo mesmo motivo, e por um mais duro: a
   promoção exige o Bruno reafirmar numa sessão **posterior**, e as sessões 6–8
   aconteceram antes de a memória existir.
4. **O delta autoavaliação × veredito de gramática.** 0/0. Zero blocos dados.
5. **O braço de tratamento do experimento do bloco 6.** O controle está medido
   (33,5 %, 22,8 %, 28,8 % — as três reprovam o piso de 60 %). O tratamento
   está vazio: nenhuma sessão rodou em `--dois-blocos`, e rodar é decisão do
   Bruno, porque gasta cota e é ele quem fala.
6. **`lexical_gap` retroativo.** 0 de 0 — a tabela tem zero linhas desde a
   Fase 2. O gate agora a cobre e há teste, mas o número pedido não existe.
7. **O rastro `tutor::falado`.** Não implementado. Seria código de escrita no
   Anki que não pode rodar nesta fase, e o enunciado condicionou o rastro a
   caber inteiro dentro do C-3.

Dos sete, **cinco são o mesmo fato**: o eixo foi construído, tem teste ponta a
ponta e está **esperando uma sessão acontecer**. A CLI diz isso com essas
palavras em vez de mostrar tabela vazia — `memory list`, `grammar verdicts` e
`session quota` todos explicam por que o número não existe ainda.

## 5. A coleção

**6 904 notes. Nenhuma escrita nesta metade da fase.** Zero chamadas ao
AnkiConnect, zero `--escrever`. O critério de saída nº 24 está intacto.

## 6. Onde parei

Nove commits, `migrations/0019` a `0024`, cinco módulos novos e a suíte inteira
verde. O bloco 9 é a camada de leitura, e o contrato dele (C-F4-1) já está
valendo: as views que ele vai consumir nascidas, registradas e com legenda.

**Aguardo sua palavra para seguir.**

---

# Fase 4 — fechamento

Onze blocos, **nove commits** (um por bloco, com dois blocos agrupados em
`276f87e`), migrations `0019` a `0026`, e os módulos novos:
`planner/particao.py`, `memory/facts.py`, `planner/gramatica.py`,
`session/quota.py`, `ui/read.py`, `ui/dashboard.py`, mais três CLIs.
A metade 1 (pedagogia) está no ⛔ ponto de parada acima, com os quatro itens que
o enunciado pediu. Esta seção fecha a fase inteira.

## §1 — Critério de saída, item a item

Vinte e cinco critérios. **Vinte e um cumpridos, três cumpridos com ressalva
escrita, um que não pôde virar número.** Nenhum ganhou critério inventado para
preencher tabela.

| # | critério | resultado |
|---|---|---|
| 1 | testes ≥ 327, passando | **✅ 451**, todos verdes |
| 2 | denominador 1 678 intacto | **✅** `tutor cohort status` devolve 1 678; `vivos` = 13 |
| 3 | `produced` não andou para trás | **✅** `test_reavaliar_NUNCA_apaga` passa |
| 4 | sessões 7 e 8 avaliadas, tabela com a 6 | **✅** tabela do bloco 1 |
| 5 | dívida do eco fechada com número | **✅** 2 de 7 → **0 de 5** → **0 de 5** |
| 6 | LT 6.x no ar, `tutor lt check` verde | **✅** |
| 7 | sobreposição LT × avaliador como número | **✅ zero.** Jaccard 0,00 nas três |
| 8 | mapa de regra só com `rule_id` observado | **✅** `por_regra` vazio, com teste |
| 9 | A ∩ B = ∅, lema de B nunca gera `produced` | **✅** teste dedicado |
| 10 | teste de `_einstieg_de()` sem lemas passa | **✅** |
| 11 | fato nasce `provisorio`; promoção só depois | **✅** gatilho + teste |
| 12 | fato só de segmento que passa no gate | **✅** teste dedicado |
| 13 | revisitação por `last_confirmed ASC` | **✅** teste dedicado |
| 14 | prompt de abertura antes/depois, com N e custo | **✅** tabela do bloco 4 |
| 15 | tópicos = as 17 categorias, zero taxonomia nova | **✅** teste extrai da `CHECK` |
| 16 | intervalo por desfecho com projeção real | **✅** `grammar_interval_calibration.py` |
| 17 | palavras por bloco, com o piso de 60 % | **✅** e **as 4 medições reprovam** |
| 18 | `lexical_gap` no gate, com o retroativo | **⚠️ 0 de 0** — a tabela tem zero linhas |
| 19 | todo eixo declara denominador e monotonicidade | **✅** CHECK + varredura do `sqlite_master` |
| 20 | nenhum `FROM <tabela>` na camada de UI | **✅** varredura de AST, com dois testes de controle |
| 21 | UI começa cega; `--reveal` mostra | **✅** inclusive contra o banco real |
| 22 | os seis só renderizam com legenda | **✅** `LegendaAusente` |
| 23 | operação > 10 s mostra progresso | **⚠️** ver abaixo |
| 24 | **coleção em 6 904** | **✅ 6 904.** Zero chamadas ao AnkiConnect na fase inteira |
| 25 | fechamento + handoff + tag `fase-4` | **✅** |

**O 18** não é 0 % de reprovação: é ausência de denominador. `lexical_gaps` tem
zero linhas desde a Fase 2 porque o avaliador nunca a preencheu. O caminho
existe, tem teste, e o Bruno decidiu em 2026-08-06 seguir com a tabela vazia em
vez de fabricar dado para exercitá-la.

**O 23** está cumprido onde a operação existe: `push --escrever` mostra progresso
por deck desde o F3.12, e `tutor dashboard` tem gancho de progresso por seção.
Mas **a geração do dashboard leva menos de um segundo** — o critério não pôde ser
demonstrado numa operação nova de mais de 10 s, porque a fase não criou nenhuma.
Registro isso em vez de cronometrar algo lento de propósito.

**O 24 é o critério cuja falha significa dano de verdade, e ele está intacto.**

## §2 — O que está congelado

- **A coorte `2026-08-04`, denominador 1 678.** `vivos` = 13. Métrica-mestre.
- **`produced` append-only** (C-15) e `production_state` como view derivada.
- **As 17 categorias** do §7 são a taxonomia fechada, e agora também a lista de
  tópicos de gramática. Um teste extrai a `CHECK` da migration e compara.
- **Os invariantes I-1/I-2/I-3** e as decisões D1–D8, D-1–D-4.
- **O registro de eixos:** 12 eixos, 6 com legenda obrigatória por CHECK.
- **A separação das duas listas de host API** e a saída em WASAPI estéreo.

## §3 — Dívida, com número

| dívida | número |
|---|---|
| variância de `rede_e_modelo` | 3 rodadas, **nenhuma repetição de configuração** |
| tap acústico / KeepAliveMixer | não instrumentado (C-F3-8) |
| buffer do dispositivo até o endpoint | **NÃO MEDIDO** — aparece nomeado na view e na tela |
| `lexical_gaps` | **0 linhas** desde a Fase 2 |
| sobreposição LT × avaliador | **0**, Jaccard 0,00; 76 dos 82 achados são ruído de ASR |
| detector de eco | casa token exato + prefixo de 5; "0 de 5" é **piso** |
| gate de `pal/s` | recall 44 % — mais da metade da contaminação passa |
| `tutor::falado` | não implementado |
| quota de fala | **4 de 4 medições reprovam** o piso de 60 % |
| experimento de dois blocos | **n=1**, e nela o segundo bloco quase não rodou |
| memória, gramática, calibração | **0/0** — os eixos existem e esperam sessão |

## §4 — Os achados que valem mais que o código

**1. Uma view pode devolver zero linhas com dez testes verdes.**
`v_eixo_rede_modelo` filtrava por um `stage` que não existe, porque
`rede_e_modelo` é um delta derivado em Python e nunca gravado. Os testes
verificavam nomes de coluna. **Item nº 11 do placar de falha silenciosa**, e o
único da lista cujo sintoma seria um gráfico vazio — indistinguível de "ainda
não medimos". A regra: se a view alimenta tela, tem de haver teste que a rode
contra o banco real e exija `n > 0`.

**2. Só 8 das 17 categorias já produziram um `error_event`.** Isso derrubou o
desenho "reativo quando houver, rotativo quando não houver": ele deixaria 9
tópicos fora para sempre, sem sintoma. A escolha virou **alternância**.

**3. O 30/7 do deck não transpõe para 17 tópicos.** O intervalo só restringe se
for menor que 17/K dias. Transpor um limiar calibrado noutro denominador é o
erro que a calibração existia para evitar.

**4. `error_events.created_at` é hora da AVALIAÇÃO, não da fala.** As sessões 7
e 8 foram avaliadas com 2 minutos de diferença. Usá-lo como "recência" ordenaria
por quando eu rodei o avaliador.

**5. O controle do experimento já estava no banco.** Não era preciso esperar
sessão nova: tratar sessão sem `session_blocks` como um bloco `livre` faz o
controle sair pelo mesmo código do tratamento. E o piso de 60 % **reprova o
formato que está no ar** — não foi calibrado para o formato novo passar.

**6. A tela pode contradizer o módulo.** `quota.controle()` excluía as sessões
1–4 por instrumentação incompleta; o dashboard as mostrava como "0,0 % — falha
do bloco". Duas superfícies do mesmo número, discordando em silêncio.

**7. Uma legenda pode ficar menor que o dado.** A de `rede_e_modelo` dizia 3,7×;
a rodada nova deu 5,5×. Ressalva que envelheceu para baixo passa a tranquilizar.

## §5 — O que a Fase 5 assume

Está em `HANDOFF-tutor-alemao-fase5.md`, e a frase que abre o documento é a que
importa: **quase tudo que esta fase construiu está esperando sessões
acontecerem.** Cinco eixos devolvem `0/0` não por falha, mas por ausência de
denominador. A tentação será construir mais instrumento, porque instrumento é o
que se faz sozinho. O que falta é uso.

## §6 — A coleção

**6 904 notes.** Zero chamadas ao AnkiConnect nesta fase inteira, zero
`--escrever`, zero backups disparados. A note escrita em 2026-08-06 continua
sendo a única que o tutor pôs lá.
