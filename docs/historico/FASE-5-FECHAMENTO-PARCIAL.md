# Fase 5 — fechamento PARCIAL (blocos 1 a 10 do §B)

Data: **2026-08-08**. Ramo `fase-4-pedagogia-e-ui`, commits `81fbdf8`, `a3f4c71`,
`da98d4d`, `0149476` (e os do bloco 1 e 2 antes deles).

**Parcial é literal.** O §B mandou consertar o que a tela mente hoje e ligar o
que estava solto, tudo isso **antes da sessão 10**. Nada aqui foi validado por
uma sessão nova, porque não houve uma. O que este documento fecha é a
instrumentação; o que ela mede continua devendo dado.

---

## 1. O placar de falha silenciosa: **DOZE**

| # | fase | o que era |
|---|---|---|
| 1–3 | 2 | `collection.anki2` de 1 note dentro do `.apkg` · `exportPackage` lento confundido com travado · `concordam()` medindo a frase e não o áudio |
| 4–9 | 3 | loopback declarado inviável e não era · WASAPI + mono sem erro · estéreo cedo demais gravaria em velocidade errada · texto interrompido chegando inteiro · teto de hesitação inexistente · `push --escrever` com a tela em branco |
| 10 | 4 | o extrator de fatos transformando recitação de agenda em biografia |
| 11 | 4 | view que devolve zero linhas sem erro, com dez testes verdes |
| **12** | **5** | **erro fatal que vira `logger.warning` e deixa o loop vivo com o websocket morto** |

### A legenda invertida é o achado 7 da Fase 4, não o décimo terceiro

O achado 7 da Fase 4 é «uma legenda pode ficar menor que o dado». A legenda de
`v_quota_fala` dizia que o barge-in **subcontava o Bruno**, e o corte é
assimétrico: ele trunca só a tutora, que é o denominador. A afirmação estava
com o **sinal trocado**, não incompleta.

Decidi contá-la como **variação do 7**, e não como item novo, por uma razão
única: o mecanismo é o mesmo (a legenda envelhece separada do número que
descreve) e o conserto é o mesmo (auditoria de direção de erro com teste que a
exercite). Um item 13 sugeriria um modo de falha novo a vigiar, e não há um.

**O placar fica em doze.** E a lição da legenda invertida é mais dura que a do
7: *legenda errada é pior que legenda ausente*, porque a ausente faz perguntar
e a errada faz decidir.

---

## 2. A correção da §1 do handoff da Fase 5

O handoff abre com «quase tudo que a Fase 4 construiu está esperando sessões
acontecerem» e lista cinco eixos em 0/0. **Auditados um a um, isso é falso para
três, e o quinto nem 0/0 é.** A auditoria é código: `tests/test_eixos_zero_zero.py`.

| eixo | o handoff dizia | é |
|---|---|---|
| `memoria_precisao` | falta sessão | **fio desconectado** — `runner.py` montava o prompt sem `fatos`; a seção «Was du über ihn weißt» **nunca entrou em prompt nenhum**. Ligado no F5.3.4 |
| `memoria_promocao` | falta sessão | **mesma causa.** E o corolário importa: a instrução do §6.2 do handoff — «uma sessão depois de a memória existir» — não teria funcionado, porque a memória existia no banco e não chegava à boca |
| `gramatica_calibracao` | falta sessão | **fio desconectado** — `gramatica.autoavaliar()` não tinha chamador. A autoavaliação da sessão 9 foi **falada em voz alta** (turno 9 pergunta, turno 12 responde `sicher`) e gravada como NULL. Ligado no F5.3.4; depois do conserto passa a depender de sessão, e só então |
| `experimento_dois_blocos` | falta sessão | **verdadeiro.** n=1, e o número dela estava errado até o bloco 1 |
| `gramatica_cobertura` | 0/0 | **nem 0/0: é 1/17.** A sessão 9 deu um bloco de `kollokation` |

**Um eixo 0/0 por falta de sessão espera. Um eixo 0/0 por fio desconectado
espera para sempre**, e rodar a sessão 10 não teria mudado nada em três deles.

---

## 3. Eco velho × novo, e a dívida 7

`reports/bloco4_eco_velho_novo.md`, gerado contra o banco real. O v1 continua
existindo (`echo.ocorre_v1`) e continua dando o número velho — substituir em
silêncio é o que a §D proíbe.

| sessão | `n_eco` v1 → v2 | violações de A v1 → v2 | cobertura de B v1 → v2 |
|---|---|---|---|
| 5 | igual | igual | igual |
| 6 | igual | igual | igual |
| 7 | igual | **2 → 3** (`scheuen`) | igual |
| 8 | igual | igual | igual |
| 9 | igual | igual | **1/2 → 2/2** (`beabsichtigen`) |

**A dívida 7 da Fase 2 não é reaberta pelo detector novo** — e só por um
motivo, que precisa estar escrito: os alvos que o v2 encontrou a mais **nunca
foram `produced`**. Se um deles tivesse sido, o «0 de 5 → 0 de 5» que fechou a
dívida teria mudado, e ninguém teria visto. Isso é sorte, não mecanismo.

`echo_detector` carimba qual régua escreveu cada linha, e é o que impede a
próxima troca de régua de ser silenciosa.

Violação de A, série retroativa (v2): s5 **12,5 %** · s6 **37,5 %** · s7
**33,3 %** · s8 **12,5 %** · s9 **37,5 %**. As sessões 1–4 são 0/8 com detector
**NULL** — nunca avaliadas. NULL ≠ zero, e a view mantém a distinção.

---

## 4. A versão de formato de cada sessão

| sessões | formato | por quê |
|---|---|---|
| 1–8 | `livre/v1` | conversa livre com a agenda A × B, sem blocos declarados. É o **controle** |
| 9 | `dois_blocos/v1` | fronteira ALVO, sem orçamento de tarefas, sem aquecimento, sem marca |
| 10+ | `dois_blocos/v3` | v2 acrescentou o orçamento de tarefas e o fechamento obrigatório; v3 acrescentou o bloco de aquecimento |

Sessões 1–5 saem de qualquer braço por `instrumentacao_incompleta` (menos de 5
turnos de usuário gravados). **C-F5-1**: agregar versões diferentes é recusado
sem ressalva explícita, e a mensagem carrega **o que mudou** entre elas, lido de
`formato_versoes` — dizer «v1 ≠ v2» transferiria para quem lê o trabalho de
descobrir se a diferença importa.

**C-F5-2**: a legenda ao vivo entra na versão (`livre/v1+legenda`). Nenhuma
sessão a teve; ela nasceu desligada nesta fase.

---

## 5. O que cada bloco entregou, em uma linha

1. **Legenda invertida** consertada; a quota do bloco vira NULL com motivo
   enquanto a fronteira for alvo; auditoria de direção de erro com teste que
   verifica que cada ponteiro existe.
2. **Versão de formato** com changelog obrigatório de 40 caracteres, três
   gatilhos, e os dois furos do `trg_bloco_exige_formato` fechados.
3. **Cinco fios soltos** ligados — `ended_by` (com o quarto valor
   `pipeline_end`), os contadores de erro de pipeline, os dois de barge-in,
   `autoavaliar()`, `session_tasks` — e o item 12 do placar.
4. **Partição A × B medida**: detector v2 com o v1 preservado, eixo de violação
   de A, cobertura de B por menções e distribuição.
5. **Orçamento de tarefas** (10) no lugar da janela de 10 min, que virou teto;
   fechamento obrigatório de toda tarefa.
6. **Aquecimento** como bloco próprio, com marca própria.
7. **`tutor session transcript`** primeiro; legenda ao vivo desligada por
   default e dentro da versão de formato.
8. **Qualidade do card**: quatro defeitos mecânicos, ancoragem I-1 medida em
   100 %, e a causa de `lexical_gaps` vazia.
9. **Rejeição em lote** — só rejeição.
10. Este documento.

---

## 6. O que NÃO foi feito, e por quê

* **A sessão 10 não aconteceu.** Todo o §B é anterior a ela por instrução, e o
  que ele instrumentou continua sem denominador. Concretamente: `session_tasks`
  tem zero linhas, `v_orcamento_de_tarefas` tem uma linha com `tarefas_alvo`
  NULL (o bloco da sessão 9, que não tinha orçamento), e o braço de tratamento
  continua com **n = 1**.
* ~~**`evidence_de` não foi reavaliado.**~~ **Foi**, em 2026-08-08, com
  autorização do Bruno. Ver o §8 — e o número que eu anunciei estava errado.
* **Categoria errada continua não contada**, e é declaração, não pendência:
  `genus` e `kasus_rektion` se realizam na mesma terminação de artigo, e
  separá-los é juízo sobre a língua. Nenhum proxy foi fabricado.
* **A leitura (b) do bloco 9 continua parada**, como o enunciado pediu.
* **A quota de fala continua reprovando.** Controle 33,5 / 22,8 / 28,8 %,
  tratamento 23,8 % — e este último era o número errado: a janela declarada
  continha 534 s de conversa livre, e a quota do drill de fato é **13,1 %**. O
  piso é 60 %, e abaixo dele é falha do BLOCO, não do aluno.

## 7. Dívida nova que esta fase criou

* **A faixa de custo por tarefa é n=1.** 12,0 s (drill de palavra única, 5
  tarefas) e 63,0 s (ciclo da conversa livre, 7 ciclos), ambos da sessão 9. O
  orçamento de 10 tarefas foi escolhido com essa faixa, e a sessão 10 é a
  primeira que pode contestá-la.
* **`morfologia_sem_nucleo` é piso**, como o gate de `pal/s`: um trecho
  truncado antes de uma preposição regente passa.
* **A marca de fronteira depende de o modelo dizer a frase literal.** Se ele
  parafrasear, nada é achado e a fronteira continua alvo — falhar em medir,
  nunca medir errado. Só a sessão 10 diz com que frequência ele obedece.
* **`AQUECIMENTO_MS = 4 min` é declarado, não medido.** Ele só decide onde caem
  os turnos de uma sessão em que a tutora não anunciou nada.

---

## 8. A reavaliação retroativa (F5.11 e F5.12), 2026-08-08

Autorizada pelo Bruno depois de eu anunciar o custo. **O número que eu anunciei
estava errado**: eu disse ~99 chamadas, e 99 era só o Groq. Com os dois
provedores o `--dry-run` das cinco sessões somava **203**. O erro foi ler uma
coluna e reportar as duas.

Gasto real: **203 chamadas** (Gemini 104, Groq 99), em duas etapas — as sessões
5, 7, 8, 9 primeiro; a 6 depois do conserto do F5.12.

### 8.1 O objetivo principal FALHOU, e agora está medido

**`lexical_gaps` continua em ZERO**, sobre 99 segmentos e 5 sessões.

O §8 desta fase dizia que a causa era o prompt: «ninguém nunca PEDIU o dado ao
modelo». Era metade da história. Pedimos — o array está na `INSTRUCAO_BASE`,
com `umschreibung_de` e `gemeint_de` — e o modelo devolveu zero em todos os
segmentos. O campo está no schema (`contract.py:111`), o runner grava
(`runner.py`, `INSERT INTO lexical_gaps`), a tabela tem a coluna desde a 0023.
**Pedir era necessário e não era suficiente.**

**Por que não vem: não dá para saber com o que existe.** Ou o Bruno não
circunlocuta nesses segmentos, ou a instrução não convence o modelo a separar
lacuna de erro. As duas são indistinguíveis daqui. Distinguir exige rótulo
humano sobre os segmentos — o que o V-3 fez para alucinação — e isso **não custa
cota**. Não gaste outra rodada esperando número diferente; `scripts/card_quality.py`
carrega esse aviso no §4 para que ninguém repita a compra.

### 8.2 O que mudou nos números

| | antes | depois |
|---|---|---|
| `error_events` (s5/6/7/8/9) | 3/14/5/4/3 = **29** | 1/17/3/3/9 = **33** |
| ancoragem I-1 | 29/29 = 100 % | **33/33 = 100 %** |
| `evidencia_curta` | 11 (38 %) | **7 (21 %)** |
| `correcao_e_comentario` | 3 | **0** |
| `correcao_ausente` | 1 | 1 |
| `morfologia_sem_nucleo` | 2 | 2 |
| sem aviso nenhum | 15 (52 %) | **25 (76 %)** |
| `lexical_gaps` | 0 | **0** |
| `production_events` | 109 | **117** |
| `vivos` | 13 | **18** ¹ |

¹ **Relido em 2026-08-08, no fim do dia: `tutor cohort status` devolve 19, não
18**, com os mesmos 117 `production_events` (o último gravado às 2026-08-08, e
nenhum depois). Não sei em que momento o 18 foi lido, e daqui não dá para
saber — `produced` é append-only (C-15), então 19 ≥ 18 é consistente com
qualquer leitura feita antes do fim da rodada. **A métrica-mestre é o comando,
não esta tabela**; o 18 fica registrado como o que eu escrevi, com o 19 ao
lado, porque apagá-lo esconderia que a tabela e o banco discordaram.

A ancoragem **segurou** em 100 %, que era a exigência — o contrato novo não
podia ser comprado quebrando a I-1. O `error_events#48`, o caso que abriu o
bloco 8, sumiu: o trecho novo não reproduz o defeito.

**A sessão 9 saltou de 3 para 9 erros e eu não sei explicar por quê.** Mesmo
áudio, mesmo commit de segmentação, prompt diferente. Registrado como fato, não
como conclusão.

### 8.3 O bug que a reavaliação encontrou gastando cota

A sessão 6 morreu em `IntegrityError: FOREIGN KEY constraint failed`, dentro de
`_limpar_derivados`. `bruno_facts.evidence_segment_id` aponta para
`asr_transcripts.id` — memória é da Fase 4, e a limpeza é da Fase 2.
**Reavaliar qualquer sessão com fatos extraídos era impossível.**

Falhou **alto**, então não entra no placar; ele fica em doze. E falhar ali
economizou as 75 chamadas da sessão 6.

As duas saídas fáceis estavam as duas erradas: apagar `bruno_facts` junto
destruiria memória aprovada pelo Bruno, e deixar a âncora NULL tiraria do fato o
trecho literal que a I-1 exige. O conserto usa a **chave natural** do
transcript — `UNIQUE (session_id, segment_idx, config_label)` — que sobrevive à
troca de id: `_ancoras_de_fatos` guarda antes, `_religar_ancoras` refaz depois.
Segmentação diferente deixa o fato **sem âncora**, e isso é o resultado certo:
âncora chutada seria a I-1 afirmando procedência falsa.
Verificado nos dois fatos reais da sessão 6 (segmentos 2 e 38, C4).

### 8.4 A perda que eu previ e que aconteceu: 16 de 16

`anki_write_queue.origin_id` é polimórfico e **não tem foreign key**. Depois da
reavaliação, **todas as 16 linhas da fila apontam para o vazio** — 8 rejeições,
2 aprovações, 5 pendentes e a proveniência da única note escrita na coleção
(`1786031083313`, origin 46).

A note no Anki está intacta. O que se perdeu é o registro de **por que** ela foi
escrita, e os 8 «não» do Bruno deixaram de ter alvo: os mesmos erros voltam à
fila com ids novos.

Dois guardas, e nenhum dos dois desfaz a perda:

1. **`baselines/error_events/2026-08-08_pre_reavaliacao.json`** (F5.11), gravado
   e commitado **antes** de qualquer chamada. É o caminho de volta.
2. **`queue.orfaos_de_origem`**, com aviso no topo de `tutor anki review`. A
   perda passa a ser **vista** em vez de descoberta meses depois — que é a
   diferença entre este projeto e o placar de doze.

**Dívida:** a fila continua sem FK, e a próxima reavaliação repete isso. O
conserto real é `origin_kind` + `origin_id` virarem uma chave de conteúdo
estável, e ele não foi feito nesta sessão.

### 8.5 A terceira baixa, que eu não previ: a fixture do V-3

A suíte completa depois do F5.12 pegou o que eu não tinha antecipado.
`test_a_fixture_real_reflete_o_BANCO_e_nao_uma_rodada_antiga` falhou: a
reavaliação rodou a C2 de novo sobre o **mesmo áudio** e o Groq devolveu texto
diferente no `seg13` — a fixture tem `"Körgiere Häsitationen."` (rotulado
`alucinacao` por humano), o banco passou a ter `"Okay."`.

**1 de 37 segmentos.** Não é bug: é a C2 não sendo determinística. E é o mesmo
`seg13` que já tinha se movido em 2026-08-05, e que virou o exemplo na docstring
desse teste.

**A fixture NÃO foi regenerada, e isso é decisão.** Ela carrega rótulo humano, e
regenerar `c2_texto` sob um `rotulo_c2` já dado produziria um rótulo humano
apontando para texto que ninguém julgou — a versão de laboratório do «legenda
errada é pior que legenda ausente». Os números do V-3 (precisão 100 %, recall
44 %) continuam reproduzíveis porque o arquivo guarda o texto **junto** do
rótulo; é para isso que a exceção de dado pessoal do `baselines/README.md`
existe.

A divergência entrou em `DEFASADOS`, com data, texto dos dois lados e razão — e
com um segundo teste que **exige que a defasagem ainda seja real**, para que a
lista não vire depósito e esconda a próxima.

**Lição, e ela é do tamanho do resto:** reavaliar não move só o veredito. Move
tudo que foi congelado a partir do transcript. Eu previ duas baixas (a fila e os
fatos) e havia uma terceira. Antes da próxima reavaliação, a pergunta é «o que
mais foi congelado a partir de `asr_transcripts`?», e a resposta não é óbvia por
inspeção — foi um teste que a deu.

---

## 9. As pendências pagas em 2026-08-08, depois do fechamento (F5.13 a F5.15)

Três itens que este documento deixou abertos e que **não dependiam da sessão
10**. Zero chamadas de API nos três.

### 9.1 F5.13 — a fila ganhou chave de origem estável

O §8.4 fechou dizendo: «o conserto real é `origin_kind` + `origin_id` virarem
uma chave de conteúdo estável, e ele não foi feito nesta sessão.» Foi agora.

`anki_write_queue.origin_key` (migration 0034) é hash dos **campos da origem**
— categoria, trecho, correção — e não do card. Não é o `content_hash`, e a
distinção decide: o F3.10 inverteu frente e verso de todas as linhas e o F3.11
deu um `--regenerar` que reescreve o texto; uma chave que se move com o formato
do card não é chave de origem. `religar_origens` roda no fim de **toda**
reavaliação (`runner.avaliar`), pelo mesmo motivo que `_religar_ancoras`: a
propriedade tem de ser da reavaliação, não de quem lembrou do comando.

**Das 16 órfãs, recuperadas: ZERO. Medido antes de escrever a migration.**
Nenhuma casa por conteúdo com nenhum dos 20 candidatos atuais, porque a
reavaliação de 2026-08-08 não renumerou os mesmos vereditos — ela produziu
vereditos **diferentes** (o contrato do F5.8 passou a exigir o núcleo no
`evidence_de`). A mais parecida é a fila#9, a proveniência da note escrita, a
**0,77** de razão de semelhança contra o candidato mais próximo. **Não foi
religada, e não religar é a decisão** — casar a 0,77 seria a âncora chutada que
o §8.3 recusou nos fatos, com o agravante de sustentar o «por quê» de uma note
que está na coleção.

O que as 16 ganharam foi **chave retroativa**, a partir do snapshot do F5.11
(`scripts/backfill_queue_origin_key.py`): a perda deixou de ser «origin_id 33,
que não existe» e passou a ser «este erro, com este texto, que o veredito atual
já não contém». `orfaos_de_origem` agora carimba **por que** cada linha é
órfã — `sem_chave`, `veredito_mudou` ou `religavel` — e as três pedem coisas
diferentes.

O modo de falha que isso fecha é o mais caro dos disponíveis: sem chave,
remontar a fila depois de reavaliar criaria linhas `pending` novas para erros
que o Bruno **já tinha rejeitado**. O "não" viraria "ainda não decidido", em
silêncio, a cada reavaliação.

### 9.2 F5.14 — a QUARTA baixa, que era a pergunta do §8.5

Feita a pergunta que este documento mandou fazer, a resposta tem quatro nomes,
e o quarto ninguém tinha olhado: **`lt_matches`**.

O LanguageTool congela `trecho`, `offset_chars` e `length_chars` sobre o texto
de um transcript, e a tabela **não está em `_DERIVADOS`** — reavaliar não a
apaga nem a avisa. Medido contra o banco real: das **82** linhas (sessões 6, 7
e 8, **as três reavaliadas**), **39 têm `trecho` que não ocorre em transcript
nenhum** e **41 têm offset que não recorta o próprio trecho**. Um offset que
aponta para outro lugar do texto é a versão de caractere da «legenda errada é
pior que ausente»: não falha, recorta a palavra errada e a mostra como achado
do LanguageTool.

**Decisão: marcar, não apagar** (migration 0035). Apagar destruiria a única
prova de que a defasagem existiu — mesma decisão que a fixture do V-3 recebeu.
A marca é **por sessão**, não pelas 39 que a busca por substring pegou: uma
linha que ainda casa pode estar casando por acaso em outro ponto do texto, e
falhar em medir é melhor que medir errado. Rodar o LT de novo custa **zero
cota** e limpa a marca.

**Isto não é o décimo terceiro item do placar.** É a quarta instância do mesmo
mecanismo do §8.5 — dado congelado a partir do transcript, defasado por
reavaliação. O placar fica em **doze**.

O que sobrou de estrutura: `tutor/evaluator/congelados.py` declara os oito
dependentes com o tratamento de cada um (`religado`, `apagado`, `marcado`,
`fora_do_banco`), `tutor eval run --dry-run` imprime a lista **com as contagens
da sessão antes de gastar**, e `tests/test_congelado_no_transcript.py` varre o
`sqlite_master` e reprova FK para `asr_transcripts` que não esteja declarada.
A quinta baixa vai ser achada por varredura, não por sorte.

### 9.3 F5.15 — a §1 do handoff foi reescrita

O `HANDOFF-tutor-alemao-fase5.md` estava com a §1 errada e com o placar em
onze; os dois foram corrigidos **no arquivo**, e não só aqui. O texto original
está preservado no §1.1 dele, porque o erro que ele cometeu é reincidível: um
texto de diagnóstico bem escrito, que soa certo, e que envelhece separado do
que descreve. A regra que ficou: diante de um eixo vazio, a pergunta não é
«falta sessão?» e sim **«esse número já teve chance de existir alguma vez?»** —
e ela se responde com `grep` pelo chamador.

### 9.4 O que continua aberto, e por quê

* **A sessão 10.** Tudo do §6 continua valendo: `session_tasks` com zero
  linhas, tratamento com n=1, orçamento de tarefas sem contestação.
* **A fila continua sem foreign key.** `origin_key` não é FK — o SQLite não
  expressa referência polimórfica. O que existe é chave verificável e um
  religamento que roda sozinho; a integridade continua sendo por convenção.
* **`lexical_gaps` em zero**, e o §8.1 já disse que a próxima rodada de cota
  não muda isso.
* **As 16 órfãs continuam órfãs.** Nada as desfaz.

---

## §10 — A sessão 10 aconteceu (2026-08-09)

Ela é o primeiro dado real de quase tudo que o §B instrumentou, e o primeiro
uso é o que achou os dois defeitos abaixo. **A leitura de uma linha:** o
instrumento mediu, o bloco cumpriu o orçamento, e o formato continua não
elicitando fala.

### 10.1 O que a sessão mediu

| o que | número | contra o quê |
|---|---|---|
| duração | 1 056 s, `dois_blocos`, **`formato_versao` 3** | a 9 é versão **1** |
| aquecimento | **408,9 s** | `AQUECIMENTO_MS` declara 240 s — 70 % acima |
| bloco de gramática | 462,6 s, `adjektivdeklination` | 10 tarefas |
| **orçamento** | **10 de 10 · 100 %** | o F5.5 orçou 10 tarefas |
| custo por tarefa | **46,3 s** | faixa da 9 era 12,0–63,0 s (n=1) |
| fronteira | **as duas marcas ditas** (turnos 17 e 51) | 0 de 1 na sessão 9 |
| autoavaliação | **`unsicher`** | NULL em todas as anteriores |
| quota de fala | **23,4 / 19,5 / 26,4 %** | piso 60 % |
| avaliação | 35 segmentos, 19 erros, 8 sem concordância (I-2) | 72 chamadas |
| `vivos` | 19 → **25** | append-only (C-15) |
| `gramatica_cobertura` | 1/17 → **2/17** | denominador 17 |
| `lexical_gaps` | **0** | sexto zero seguido |

**O braço de tratamento continua em n=1, e isso é C-F5-1, não pessimismo.** A
sessão 9 é `formato_versao` 1 e a 10 é 3; misturá-las numa média é exatamente o
que a versão de formato existe para impedir. O n=2 chega com a **sessão 11 em
versão 3** — não com a próxima sessão qualquer.

**A quota é o número que menos mudou e o mais importante.** As três medições da
sessão 10 são as **primeiras com fronteira medida** em vez de janela declarada:
o 23,8 % da sessão 9 estava errado justamente porque a janela era `alvo`. Com
marca real, o bloco de gramática dá ao Bruno **19,5 %** das palavras. São 7
medições, 7 reprovações, e agora sem a saída de dizer que o recorte estava
errado. **Abaixo do piso é falha do BLOCO** — e o desenho que reprova é um em
que a tutora enuncia o item, corrige e enuncia o próximo.

### 10.2 F5.16 — a reemissão de tarefa

`tutor session pos 10` levantou `UNIQUE constraint failed`. O `idx` é o número
que a tutora diz, e ela **repetiu 6 dos 10 itens** — sempre verbatim, 4 vezes
porque o Bruno pediu («Kannst du das wiederholen, bitte?»). 10 tarefas viravam
16 linhas.

Relaxar o UNIQUE teria contado **160 % de um orçamento de 10**, na direção que
absolve o desenho. O extrator passa a tratar **repetição verbatim como o mesmo
evento**, e a regra vale para as duas marcas — porque a mais cara não era a
tarefa duplicada:

> No turno 26 o Bruno repete a resposta da tarefa 2 já corrigida, a tutora
> repete o `Richtig:` — e a **tarefa 3 já está aberta**. Sem a regra, a tarefa 3
> ficava com a forma correta de outro item e com `acertou = 0`, veredito sobre
> uma resposta que ninguém julgou. É «legenda errada é pior que ausente» dentro
> de uma linha do banco.

`reemissoes` e `turn_ultima_emissao` viram coluna (0036), e `n_reemitidas`
entra em `v_orcamento_de_tarefas`: achado que mora em relatório envelhece
separado do que descreve. O limite está escolhido e travado — **se ela
parafrasear ao repetir, volta a contar dobrado**, e o descarte é contado em vez
de silencioso.

### 10.3 F5.17 — o SEXTO fio solto, e ele é um laço

O Bruno relatou: «de novo começou perguntando do Praktikum, mas agora com a
memória corrigida isso vai melhorar ao longo das sessões.» **A primeira metade
está certa e a segunda estava errada.**

A memória funcionou. O F5.3.4 ligou o fio da injeção, e a sessão 10 é a
primeira em que «Was du über ihn weißt» entrou num prompt. A pergunta do
Praktikum **é** a memória: o fato 7 é `Er ist nicht auf der Suche nach einer
Werkstudentenstelle`, ele é `provisorio`, e o prompt manda **perguntar** sobre
provisório (C-F4-6). Ela estava obedecendo.

O que não existia era a saída. `reafirmar()`, `registrar_pergunta()` e
`desmentir()` — a camada inteira do C-F4-6 — tinham **zero chamadores**.
Reencontrar um fato gravava o evento `extracted` e parava ali. Logo nada nunca
saía de `provisorio`, logo a tutora refaria a mesma pergunta **em toda sessão
para sempre**. Não é um eixo vazio: é um laço, e ele consumiria a abertura de
cada sessão futura.

Ligado o gatilho que **não exige julgar alemão**: mesma `fact_key` normalizada
numa sessão posterior à de origem. **É estreito, e o estreito está declarado:**
o fato 7 diz `Werkstudentenstelle` e o Bruno reafirmou com `Praktikum` — chave
diferente, fato novo, nada promovido. Quantas vezes dispara na prática é
**desconhecido**; a sessão 11 é o primeiro dado. Por isso o CLI passa a
imprimir reencontrados **e** promovidos: «não reencontrou nada» e «reencontrou
e não promoveu» têm consertos diferentes e seriam idênticos com um número só.

`registrar_pergunta` e `desmentir` continuam sem chamador **de propósito** —
ligá-los exige casar paráfrase e reconhecer negação, que é heurística de língua
e só entra com taxa de erro medida. Há teste que falha se alguém os ligar sem
atualizar esta declaração.

### 10.4 O que a sessão 10 NÃO destravou

* **O veredito de gramática.** Vem da sessão **seguinte** e exige
  `status = 'evaluated'`. `adjektivdeklination` está `pendente`; a calibração
  segue com denominador 0.
* **A promoção de fato.** O fio está ligado, o gatilho nunca disparou ainda.
* **`lexical_gaps`.** Sexto zero. Continua precisando de rótulo humano.
* **O braço de tratamento.** n=1 por versão de formato (10.1).

---

## §11 — A auditoria à mão das 10 tarefas (2026-08-09)

Os dados de `session_tasks` da sessão 10 são os **primeiros da história do
projeto**, e nasceram contaminados. O F5.16 consertou a duplicação por
reemissão; o que sobrou só aparece lendo o transcript linha a linha, como o
diagnóstico da sessão 9 fez com as cinco tarefas dele.

**Nenhum número desta sessão entrou em documento antes desta auditoria.** Os
dois que estavam em risco — «10 de 10» e «46,3 s por tarefa» — **sobreviveram**;
um terceiro, que ninguém tinha olhado, estava errado.

### 11.1 A tabela

`emit` é a primeira emissão, `últ.` a última (depois de reemitir), `fech.` o
turno em que a tutora fechou, `resp.` o turno da resposta do Bruno.

| # | item | emit | últ. | fech. | resp. | quem chegou primeiro | veredito |
|---|---|---|---|---|---|---|---|
| 1 | bieten / für / der Kunde | 17 | 19 | 21 | 20 | Bruno | errou |
| 2 | schreiben / an / der Chef | 21 | 23 | 25 | 24 | Bruno | errou |
| 3 | warten / auf / der Bus | 25 | 27 | 29 | 28 | Bruno | errou |
| 4 | kaufen / bei / der Bäcker | 29 | 29 | **30** | — | **a tutora** | **não julgado** |
| 5 | sprechen / über / das Problem | 30 | 30 | 33 | **32** | Bruno | errou |
| 6 | fahren / mit / der Zug | 33 | 33 | 35 | 34 | Bruno | errou |
| 7 | denken / an / die Prüfung | 35 | 37 | 39 | 38 | Bruno | errou |
| 8 | schenken / der Freundin | 39 | 39 | 41 | 40 | Bruno | errou |
| 9 | spielen / mit / das Kind | 41 | 44 | **45** | — | **a tutora** | **não julgado** |
| 10 | erzählen / von / die Reise | 45 | 48 | 50 | 49 | Bruno | errou |

### 11.2 O que mudou, e o que não mudou

**Confirmados:** as 10 tarefas foram mesmo emitidas — **10 de 10, 100 %**. A
janela do bloco é 462 563 ms, logo **46,3 s por tarefa**. As 6 reemissões são 6,
em 6 tarefas distintas (1, 2, 3, 7, 9, 10), e 4 delas vieram de o Bruno pedir
(turnos 22, 36, 42/43, 47).

**Corrigido:** a **tarefa 5 estava com a resposta da tarefa 4.** O turno 31
(«bei den Bäcker frischen Brötchen») é a resposta atrasada da 4, e foi gravado
como resposta da 5 porque 31 > 30 e a regra posicional só perguntava isso. A
resposta real da 5 é o turno 32, e ela tinha sumido. Depois do F5.20 a linha 5
aponta para o 32.

**Novo, e é o achado desta auditoria:** **2 de 10 tarefas foram fechadas antes
de a resposta chegar.** Na 4 a tutora deu «Richtig: Ich kaufe bei dem Bäcker
frische Brötchen» no turno 30 sem que o Bruno tivesse falado desde o 29. Na 9
ela disse **«Korrekt.»** no turno 45 — um elogio sobre coisa nenhuma — e ele
respondeu no 46, com a frase **certa** (`Ich spiele mit dem Kind in dem
Garten`). Nas duas ele respondeu no turno **imediatamente** seguinte: não é o
aluno calado, é o desenho não esperando.

Isso agora é métrica com nome: `n_fechada_antes_da_resposta` em
`v_orcamento_de_tarefas`, separada de `n_sem_resposta`. As duas eram o mesmo
número antes, e mandam consertar coisas diferentes — uma é o Bruno, a outra é o
bloco.

### 11.3 O que ficou sabido e não virou número

* **O turno 26 é uma segunda tentativa da tarefa 2**, depois de a tarefa 3 já
  ter sido emitida. Não está atribuído a nada e não deve estar: dizer que ele
  «pertence» à tarefa 2 é ler alemão. O que ele causou está medido — foi por
  causa dele que a tutora repetiu o `Richtig:` da 2 e reemitiu a 3.
* **A forma «correta» da tarefa 1 não é correta.** A tutora respondeu «Ein
  Kunde bietet für den Kunden einen Rabatt», que repete `Kunde` e não é o que o
  item pedia. Isso é qualidade do que ela ensina, não pareamento, e não há
  instrumento para medir — `evaluator/qualidade.py` mede defeito de **card**.
  Fica registrado como observação de uma sessão, n=1.
* **Quantos turnos do Bruno no bloco não são resposta de tarefa nenhuma.**
  Dá para contá-los (18, 22, 26, 36, 42, 43, 47), mas separar «pedido de
  repetição» de «tentativa» exige ler o conteúdo. Não foi fabricado número.

---

## §12 — Pré-voo da sessão 11 (2026-08-09)

`scripts/preflight_sessao.py`, zero chamadas de API, contra o banco real.
**18 ok · 0 aviso · 0 falha.** Ele não é lista de prosa: onde dá, roda o caminho
e exige resultado.

| instrumento | verificado |
|---|---|
| `session_tasks` | gatilho de pareamento instalado no INSERT **e** no UPDATE; `turn_fechamento` presente; e o caso 29–33 da sessão 10 **rodado**, com a resposta atrasada da tarefa 4 não vazando para a 5 |
| promoção de fato | `reafirmar()` com chamador em `facts.extrair`; **4 fatos provisórios** elegíveis; contador de candidatos a reencontro ativo |
| `self_assessment` | já gravou: `s10/adjektivdeklination = unsicher` |
| veredito | sessão 10 está `evaluated`, `adjektivdeklination` está `pendente` — que é o esperado |
| marcas de fronteira | **as duas** no prompt montado com `topico_gramatica` |
| memória no prompt | seção «Was du über ihn weißt» com 4 fatos |
| versão de formato | `dois_blocos/v3`, **inalterada** |
| `ended_by` · barge-in · latência · VAD | `pipeline_end` · 0 truncados · 249 marcas · 60 segmentos |

### 12.1 Duas coisas que o pré-voo mostrou e não estavam no plano

**O tópico da sessão 11 será `genus`, não `adjektivdeklination`.** A escolha
híbrida já rodou: `adjektivdeklination` acabou de ser dado e sai do elegível.
Isso não atrapalha o veredito — ele é julgado pelos `error_events` da sessão
seguinte, seja qual for o tópico dela. Mas quer dizer que a sessão 11 **não
repete** o item difícil; quem quiser repetição precisa pedir.

**`session plan --prompt` mostrava um prompt que nenhuma sessão usa.** Ele não
passava `fatos`, enquanto o `runner` passa desde o F5.3.4. O comando existe
justamente para conferir o prompt antes de gastar uma sessão, e conferir ali por
que a tutora perguntou do Praktikum não encontraria a memória — a conclusão
natural seria que ela está desligada. Corrigido (F5.24).

### 12.2 O que a sessão 11 responde, e o que não responde

**Responde:** se a promoção de fato dispara alguma vez (primeiro dado); o
veredito de `adjektivdeklination`; o segundo ponto da série do aquecimento; a
quota de um segundo bloco `v3`; se o pareamento novo se comporta ao vivo.

**Não responde:** nada sobre o formato. n=2 no braço de tratamento é n=2 — dois
pontos não separam efeito de variação, e o documento final não pode dizer que
separam. As propostas de `PROPOSTAS-DE-RITMO-DO-BLOCO.md` continuam não
implementadas, e a escolha entre «o bloco deixa de ser drill» e «o drill tem
piso próprio» continua sendo do Bruno.
