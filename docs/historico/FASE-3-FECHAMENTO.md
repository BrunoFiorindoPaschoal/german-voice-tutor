# Fase 3 — latência, barge-in e o fim da dívida da Fase 2

**Data:** 2026-08-06 · **Testes:** 327 · **Notes escritas pelo tutor:** 1

> **Atualizado em 2026-08-06, depois da sessão 8 e do PP-1.** O critério 9 está
> **cumprido** (§3.10) e **o PP-1 aconteceu** (§3.13): 1 note em
> `Tutor::Eingang`, autorizada pelo Bruno. A fase está completa.

---

## 1. O que esta fase descobriu, em quatro frases

1. **O alvo de 1,2 s não é alcançável por nada do nosso lado do websocket.**
   `rede_e_modelo` é 1 242 ms de um total de 1 328 ms — **94 %**. Tudo o que é
   código nosso soma ~92 ms: zerá-lo não cruza o alvo.
2. **A distorção da saída era de contagem de canais, não de host API.** WASAPI
   mono dá +25,6 dB de THD+N; WASAPI **estéreo** dá −72,2 dB e é o mais limpo
   dos quatro candidatos. O projeto emitia mono desde 2026-08-05.
3. **O texto da tutora numa resposta interrompida chegava inteiro ao
   avaliador**, e quem documenta isso é o próprio Pipecat.
4. **Um limiar que aparece na fórmula não é um teto.** Eu declarei que a
   hesitação intra-turno morava em [150, 280) ms; a sessão 7 devolveu p90 de
   413 ms e máxima de 544 ms.

---

## 2. Critério de saída, item a item

| # | critério | estado |
|---|---|---|
| 1 | testes ≥ 167 | **327** ✔ |
| 2 | denominador 1 678, `vivos` 5 | intactos ✔ |
| 3 | fixture V-3, 37 segmentos, 0 campos em branco | ✔ (bloco 0) |
| 4 | precisão/recall dos 3 candidatos, com o comando ao lado | `scripts/v3_score.py` ✔ |
| 5 | latência decomposta, mediana e p90 | `tutor latency report` ✔ |
| 8 | harness rodável por um comando | `tutor harness run` / `audio` ✔ |
| **9** | **as três medidas antes/depois de cada otimização aceita** | **CUMPRIDO** — sessão 8, §3.10 ✔ |
| 20 | deck principal 6 903 + só o que o Bruno aprovar no PP-1 | **6 904** ✔ — +1, aprovada e autorizada |
| 21 | fechamento + handoff + tag `fase-3` | ✔ |

Os demais critérios (barge-in, hesitação, LanguageTool, `--reveal`, gate)
estão cobertos pelos blocos 4 a 8 abaixo.

---

## 3. Bloco a bloco

### F3.1 — latência (baseline, run 1)

Sessão 7, commit `e06d9eb`, 10 ciclos, MME **mono** @44 100.

| etapa | n | mediana | p90 |
|---|---|---|---|
| piso_do_observador | 8 | 280 | 280 |
| **rede_e_modelo** | 8 | **1 242** | 1 644 |
| fila_de_saida | 10 | 70 | 118 |
| **total_ate_o_dispositivo** | 8 | **1 328** | 1 739 |
| duracao_da_fala_da_tutora | 10 | 12 022 | 18 482 |

Folga contra o alvo: **−112 ms**. Buffer do dispositivo, medido depois pelo
harness: ~22 ms em MME, ~6 ms em WASAPI estéreo.

**A conclusão que governa a fase:** 94 % do tempo está em `rede_e_modelo` —
rede, VAD do servidor e inferência juntos, sem fronteira exposta pela Live API.
Chegar a 1,2 s passa por modelo ou rede, e o C-F3-12 diz que trocar qualquer
um dos dois invalida o baseline inteiro. Não é decisão de implementação.

E o `stop_secs = 0,28` continua congelado por um motivo **novo**: quem decide o
fim do turno é o VAD do servidor do Gemini (medido no wheel), então cortá-lo
não compraria um milissegundo.

### F3.2 — contra-regressões (bloco 2)

Loopback viável pelo `soundcard` 0.4.6 (o `sounddevice` do projeto não expõe).
Duas armadilhas de ordem, ambas silenciosas e só no WASAPI: o gravador tem de
ficar na thread principal, e o `OutputStream` tem de abrir **antes** dele.

| candidato | pico | THD+N | fundamental | veredito |
|---|---|---|---|---|
| MME mono | 440,2 Hz | −64,7 dB | 100 % | limpo |
| MME estéreo | 440,3 Hz | −68,1 dB | 100 % | limpo |
| **WASAPI mono** | **903,4 Hz** | **+25,6 dB** | **0,3 %** | **DISTORCIDO** |
| **WASAPI estéreo** | 440,3 Hz | **−72,2 dB** | 100 % | **o mais limpo** |

`perda_de_silaba` **não satisfaz o C-F3-8**, e isso está dito no código, no CLI
e aqui: o loopback capta o endpoint, que fica *antes* do A2DP, e a perda que
motivou o `KeepAliveMixer` acontece quando o link Bluetooth adormece, *depois*
do tap. É um piso. O C-F3-8 continua exigindo um tap acústico.

Verbosidade da sessão 7 (o "antes" do critério 9): **9 falas, mediana 34
palavras, p90 64, min 17, max 101, 375 no total.**

### F3.3 — saída estéreo (PP-2)

Aprovado pelo Bruno. O pipeline inteiro continua **mono**; só o dispositivo é
estéreo, e a duplicação acontece no `write_audio_frame`, sobre uma cópia.
Qualquer ponto anterior está errado por três fatos do wheel — resampler
mono-only, `BaseOutputTransport` que nunca muda canais, e o
`AudioBufferProcessor` a jusante, que escreveria o `bot_raw.wav` em velocidade
errada sem levantar erro.

`devices.checar_saida()` recusa WASAPI+mono **antes** de a sessão começar,
porque o PortAudio não recusa. C-F3-6 intacto: duas listas, teste que falha se
alguém as unificar, MME selecionável por `.env`.

Custo declarado: o chunk da fila de saída dobra (10 → 20 ms de fala).

### F3.4 — barge-in (C-F3-7)

Três afirmações com três estados, e vale separá-las:

- **O barge-in já funcionava.** Quem interrompe é o servidor.
- **O áudio já estava correto, por POSIÇÃO no pipeline**, não por código: o
  `audio_buffer` fica depois do `transport.output()`, e numa interrupção a fila
  é esvaziada antes de ser escrita. Mover o `audio_buffer` para cima quebra o
  C-F3-7 sem erro nenhum — três testes leem a ordem do `Pipeline([...])`.
- **O texto estava errado**, e o Pipecat documenta: *"on an interruption our
  recorded context will contain some text that was actually never spoken."*

O corte usa como relógio o áudio recebido, e o **erro tem sinal declarado**: o
texto vem adiantado, então o corte preserva de leve *a mais*. Nunca corta fala
real — o lado certo de errar, porque a alternativa sumiria com produção.

### F3.5 — hesitação intra-turno

Duas passadas do mesmo Silero sobre o `user_raw.wav`, mesma grade de quadros,
dois `stop`. Sessão 7: **52 falas, 76 s de fala, 28 pausas, mediana 208 ms,
p90 413 ms, máxima 544 ms, 22,2 por minuto de fala.**

**A correção que a medição impôs:** declarei a faixa como [150, 280) ms
argumentando que acima de `stop_secs` o turno fecha. Errado. A passada grossa
exige **9 quadros consecutivos** abaixo do limiar; um blip de voz de 1 a 5
quadros zera esse contador sem reabrir a passada fina. **Não há teto.** 4 das
28 pausas passam de `stop_secs`.

`--min-ms=150` **não é calibrado**, e sai marcado como tal.

### F3.6 — LanguageTool

**A taxonomia já estava completa** — as 17 categorias da `CHECK` de
`error_events` batem com o §7 linha a linha. O que faltava era a ponte.

A decisão central: **o LanguageTool preenche `source`, nunca
`confidence_tier`.** Ele é determinístico sobre o *texto*, e o texto é
transcrição a 81,0 % de preservação. Um apontamento sobre palavra que o Whisper
inventou é um erro fantasma. I-2 continua inteiro.

**O mapa por regra está vazio de propósito.** O LT não roda aqui: Java
1.8.0_212, e o LT 6.x exige 17+. Sem servidor não há saída real contra a qual
conferir um `rule_id`, e siglas de memória produziriam um arquivo que *parece*
mapeamento e não casa com nada. `--regras` lista o que falta por frequência.

A sobreposição LT × avaliador está escrita e testada; o **número não existe**
sem servidor.

### F3.7 — `--reveal`

O `run` imprimia a tabela completa — os pares `die Tätigkeit` / `atividade` —
**segundos antes de o Bruno falar**. Era o pior dos três lugares. `show` também
entrou, porque os alvos não produzidos voltam à pauta em 7 dias. `list` **não**
ganhou a flag: auditado, não imprime uma palavra de alemão, e uma flag que não
esconde nada tornaria as outras duas decorativas.

### F3.8 — o gate de `pal/s`

C-9 satisfeito: `pal/s >= 3,0` tem **precisão 100 %, 0 falsos positivos**,
recall amplo **44 %**.

**É PISO, não garantia.** Mais da metade da contaminação passa. Quem protege a
coleção continua sendo a aprovação humana do C-3.

3,0 e não 2,5 porque a fala real do Bruno vai de 0,2 a **2,5** pal/s — cortar
em 2,5 é cortar no teto observado. Custo: o **seg 13** (2,88 pal/s) é
alucinação confirmada e passa. Continua sem solução automática.

`tutor anki queue --session 6 --reavaliar` moveu **3 dos 9** candidatos para
`rejected`: #4 (17,8), #5 (17,8), #6 (26,1 pal/s). **Fila: 9 → 6 pendentes.**
Sem isso eles chegariam ao PP-1 pedindo aprovação.

### F3.10 — a sessão 8, e o critério 9 fechado

Sessão 8, commit `65ccd56`, 515 s, run 2 de latência: **WASAPI estéreo @44 100,
`out_channels=2`**. É a medição "depois" que o C-F3-5 exigia.

**As três contra-regressões, antes e depois:**

| medida | run 1 (MME mono) | run 2 (WASAPI estéreo) | veredito |
|---|---|---|---|
| verbosidade, palavras/fala | 34 (p90 64, n=9) | **48** (p90 57, n=10) | subiu — não houve laconização |
| inteligibilidade, THD+N | −64,7 dB | **−71,7 dB** | melhorou ~7 dB |
| perda_de_silaba (piso) | 17 ms com mixer, 0 sem | idem | empate, como antes |

O −71,7 dB reproduz o −72,2 medido no F3.2 e confirma o inverso na mesma
tabela: **WASAPI mono continua em +25,3 dB, com pico em 940 Hz e 0,3 % da
energia na fundamental.** O ganho de qualidade do PP-2 está medido duas vezes,
em dias diferentes, no caminho real.

**A latência, e a parte honesta dela.** Ela piorou, e vale separar o que é
atribuível ao estéreo do que não é:

| parcela | run 1 | run 2 | o estéreo toca? |
|---|---|---|---|
| `fila_de_saida` | 70 ms | **147 ms** | **sim** — o chunk dobra (10 → 20 ms), custo declarado no F3.3 |
| `rede_e_modelo` | 1 242 ms | **3 047 ms** (min 1 441, max 5 402) | **não, por construção da medição** |
| total | 1 328 ms | **3 202 ms** | |

`rede_e_modelo` mede do fim de fala real até o 1º byte chegar pelo websocket:
rede, VAD do servidor e inferência. O **dispositivo de saída não participa
dessa parcela**, e a entrada não mudou (WASAPI 48 kHz nos dois). Os +77 ms da
`fila_de_saida` são o custo previsto do estéreo; os outros +1 805 ms estão onde
o estéreo não alcança.

**Isto é uma inferência da decomposição, não um controle.** Duas rodadas não
separam "a rede estava pior naquela hora" de um efeito indireto que eu não
previ — e o C-F3-12 impede a comparação direta de qualquer jeito, por isso o
`tutor latency compare 1 2` recusa. O que a run 2 mostra sem ambiguidade é a
variância: `rede_e_modelo` vai de **1 441 a 5 402 ms na mesma sessão**, um
espalhamento de 3,7× que a run 1 não tinha (1 242 / p90 1 644). Se o número
importar, o que ele pede é mais rodadas na mesma config — não uma conclusão
tirada de duas.

E a conclusão da fase não muda: o alvo de 1,2 s não é alcançável por nada do
nosso lado do websocket.

### F3.11 — o card invertido, a pedido do Bruno

**`Front` passa a ser o ERRO; `Back`, a correção.** A tarefa do card é achar o
que está errado e enunciar a forma certa. Antes era o contrário, com este
argumento no código: *«pedir que ele produza o erro seria treinar o erro»*. O
argumento não some por ter sido vencido — a frente do card passa mesmo a expor
forma errada. O que o torna aceitável é que a tarefa é de **detecção**: ele lê o
errado para marcá-lo como errado, e o que produz em voz alta é a correção.

`lexical_gap` inverte junto e pelo mesmo motivo: na frente o contorno que ele
fez por não ter a palavra, no verso a palavra.

**A fila que já existia foi regenerada** (`tutor anki queue -s 6 --regenerar`):
9 linhas reescritas. E **a única aprovação foi ANULADA**, voltando a `pending`
com o motivo gravado — o C-3 exige aprovação do card que *será* escrito, e o
card mudou de forma. Herdar o "sim" escreveria na coleção algo que ninguém
aprovou, com o carimbo dizendo que alguém aprovou. Rejeitado **não** reabre: o
"não" foi sobre o conteúdo, e inverter frente e verso não o torna bom.

### F3.12 — o "travamento" da escrita, que não era travamento

O Bruno rodou `tutor anki push --escrever`, o Anki parou de responder, nada
aconteceu, e ele matou o comando. **A coleção continua com 6 903 notes e não
existe `Tutor::Eingang`** — nenhuma escrita chegou a ser tentada.

O que aconteceu está em disco, em `data/anki_backups/20260806-163228`:

```
Frases.apkg      127 659 bytes   16:32:38   ok
Mandarin.apkg     18 032 bytes   16:32:43   ok
Verbos.apkg               0 bytes   16:32:48   ← criado e nunca preenchido
Verbos.anki2 / .anki2-wal        16:35:31   ← temporários do Anki, export VIVO
Vocabulário.apkg     (não existe)            ← nem começou
```

O `--escrever` faz backup verificado antes de qualquer escrita (C-3), e o
backup é um `exportPackage` por deck: `Verbos` leva **4 min 35 s** e
`Vocabulário` **8 min 50 s**, ~13 min no total, com o Anki **congelado o tempo
todo** porque o AnkiConnect atende na mesma thread que exporta. Ele matou o
comando aos ~3 min, no meio do `Verbos`.

**O código estava certo e a tela não dizia nada** — o que, para quem está
olhando, é indistinguível de um travamento. É o nono item do placar de falha
silenciosa, e o primeiro em que o silêncio é da *interface*, não do sistema.

Conserto: `fazer_backup` aceita um callback de progresso, e os dois comandos que
o chamam passam um. O `push --escrever` agora avisa **antes** de começar que
leva ~13 min, que o Anki vai congelar, que isso é esperado, e que repetir o
comando enfileira um segundo export sobre o primeiro — que é o que trava de
verdade.

### 3.13 O PP-1 — a primeira escrita real, e a tentativa que reprovou antes

**2026-08-06 17:44. Note `1786031083313`, deck `Tutor::Eingang`, tag
`tutor::fase2`, note type `Basic`.** `Front` = `Suche eine Werkstudentstelle`,
`Back` = `Suche nach einer Werkstudentenstelle — kasus_rektion`. Aprovada pelo
Bruno na fila às 17:13, autorizada por ele no comando às 17:44.

Verificado de fora do caminho de escrita, depois:

```
notes na coleção          6904   (eram 6903)
tag:tutor::fase2          [1786031083313]
deck:Tutor::Eingang       [1786031083313]
tag:... -deck:Tutor::...  []      ← nada escapou do subdeck
push (dry-run) de novo    0 notes ← idempotente
```

**A primeira tentativa, às 17:28, abortou** com "o Anki recusou 1 de 1 notes
(duplicata, ou deck/modelo inexistente)". Não era duplicata: `createDeck` estava
**depois** do `canAddNotes`, e `Tutor::Eingang` ainda não existia. O
`canAddNotes` do add-on monta a note de verdade para responder, e montar exige
resolver o deck. Medido contra a coleção real, mesma note:

| deck | `canAddNotes` |
|---|---|
| `Tutor::Eingang` (não existia) | `[False]` |
| `Frases` (existe) | `[True]` |

O teste novo trava a **ordem**, não o resultado — o falso só responde `True`
depois de ver o `createDeck`. Travar o resultado passaria em qualquer máquina
onde o deck já existisse, e a primeira vez é a única em que ele não existe.

Duas coisas para levar: **o F2.5.e funcionou** (uma recusa derrubou o batch
inteiro, zero escritas parciais — é para isso que ele existe), e **uma mensagem
de erro com duas hipóteses ordenadas é uma escolha de diagnóstico**, porque quem
lê investiga a primeira.

### 3.14 O backup deixou de ser refeito a cada escrita

O C-3 exigia backup verificado **feito nesta execução**, e o preço era ~13 min
por escrita, sempre — inclusive quando um backup completo de 15 minutos atrás
estava em disco. O Bruno aprovou a troca depois de ver as três opções e o custo
de cada uma.

Agora: backup com menos de **12 h** (`VALIDADE_H`) é reaproveitado, **mas
reaberto e recontado contra a coleção viva no momento do uso**. Nada é dado por
bom por estar anotado num arquivo ou por carimbo de data — é a mesma
verificação por leitura de volta que pegou o `.apkg` de 4 notes na Fase 2, e é
só ela que sustenta a mudança.

**O que se perde, e está escrito no módulo:** a contagem de notes não detecta
revisão nem edição de note existente. Um backup de 11 h que "confere" perderia
11 h de revisões se fosse restaurado. **O TTL curto é o único guarda contra
isso** — aumentá-lo é trocar tempo de espera por revisões do Bruno, e quem for
fazer isso precisa saber que é essa a troca.

Seis testes: reaproveita o que confere; recusa o velho; recusa o que não
confere; backup corrompido vira `None` e não exceção (o desfecho seguro é o
backup completo, não a escrita abortada); sem backup nenhum vira `None`; e
**não cai para trás** — se o mais recente não serve, não se procura um mais
velho que "confere", porque isso daria idade maior com aparência de validade.

---

## 4. O que ficou aberto

### 4.1 Bloqueia a tag — **nada. A fase está completa.**

1. ~~Sessão 8~~ — **feita**, §3.10. O critério 9 está cumprido.
2. ~~PP-1~~ — **feito**, §3.13. 1 note, aprovada e autorizada. A fila está
   vazia: 8 rejeitadas, 1 escrita.

### 4.2 Dívida declarada

- **C-F3-8 sem tap acústico.** A `perda_de_silaba` é piso. Medir a perda real
  de primeira sílaba exige microfone diante do fone — o único ponto a jusante
  do A2DP. **O `KeepAliveMixer` não foi tocado**, por decisão do Bruno.
- **LanguageTool sem servidor.** Duas saídas: Java 17+ (o LT 6.x pede) ou
  LanguageTool 5.x, que roda no Java 8 já instalado. Nenhuma foi tomada —
  instalar runtime é decisão do Bruno.
- **`lexical_gap` fora do gate.** Não guarda vínculo com transcript, logo não
  há `pal/s` a consultar. Resolver exige mudar o que o avaliador grava.
- **`seg 13`.** Alucinação que nenhum limiar razoável pega.
- **A latência não melhorou, e não vai melhorar por aqui.** 94 % está em
  `rede_e_modelo`. A conversa sobre 1,2 s é sobre modelo e rede.
- **A variância de `rede_e_modelo` não está caracterizada.** Run 2: 1 441 a
  5 402 ms na mesma sessão. Duas rodadas não distinguem carga de rede de efeito
  de config, e o C-F3-12 proíbe comparar configs diferentes. Caracterizar exige
  N rodadas na MESMA config — não foi feito.
