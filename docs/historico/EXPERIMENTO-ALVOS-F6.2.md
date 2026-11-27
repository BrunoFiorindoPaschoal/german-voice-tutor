# F6.2 — a lista de alvos no prompt do juiz: medida, não suposta

**Rodado em 2026-08-11.** 50 chamadas Gemini, 0 Groq. Nada foi escrito em
`error_events`, `production_events`, `asr_transcripts` nem `evaluations`; o banco
foi aberto somente-leitura e o resultado está em
`baselines/experimento_alvos/2026-08-11.json`.

Instrumento: `scripts/experimento_alvos.py`.

---

## 1. A hipótese que foi testada

O §1 do `FASE-5-FECHAMENTO.md` afirma que as frases confabuladas do verbatim são
montadas **com os alvos da agenda**, e que os alvos vão ao prompt do juiz
(`judge.INSTRUCAO_ALVOS`) por causa da detecção de produção. A leitura natural
disso é causal: *a lista provoca a confabulação*. Se for verdade, tirar a lista
faz a confabulação cair.

Desenho pareado, mesmo áudio, mesmo commit, mesmo modelo, `temperature=0`:

| braço | prompt |
|---|---|
| **A** `com_alvos` | `julgar(alvos=<agenda da sessão>)` — a condição de produção |
| **B** `sem_alvos` | `julgar(alvos=[])` — o mesmo prompt sem a seção `ZIELWÖRTER` |

20 casos (segmentos onde a C4 passa de 3,0 pal/s e a C2 do Groq **não** passa) e
5 controles (os dois abaixo do corte). O braço A é rodado **de novo**, e não lido
do banco: é ele que separa «a lista causa» de «o modelo varia».

---

## 2. Passo 0, custo zero — o que já estava no banco

A C2 é o Groq transcrevendo, e ela **nunca vê a agenda**. Sobre os 176 segmentos
com as duas transcrições:

| | segmentos acima de 3,0 pal/s |
|---|---:|
| C4 (juiz, vê a agenda) | **78** |
| C2 (Groq, não vê) | **12** |
| os dois | 7 |
| **só a C4** | **71** |

Setenta e um segmentos em que o juiz declara mais fala do que o áudio comporta e
o Groq, no mesmo áudio, não declara. Isso não fecha a pergunta — entre C2 e C4
mudam o modelo, o prompt e a tarefa — mas é o que justificou gastar as 50
chamadas.

---

## 3. O resultado: a hipótese forte MORREU, e o que sobrou é pior

### 3.1 Tirar a lista **não** para a confabulação

| casos (n=20) | acima do corte |
|---|---:|
| A, com alvos | 20 de 20 |
| B, sem alvos | **17 de 20** |
| viraram (A acima → B abaixo) | **3 de 20** |

Três viradas. O desenho lê 15 ou mais (teste de sinal, p < 0,05, bicaudal).
**A lista de alvos não é a causa da confabulação.** Sem ela o modelo continua
declarando mais fala do que o áudio comporta em 17 dos 20 segmentos.

### 3.2 Mas ela decide **o que** é confabulado, e isso é categórico

| palavras do verbatim que são alvo da agenda | |
|---|---:|
| A, com alvos | **56** |
| B, sem alvos | **0** |
| das 56, quantas o Groq também ouviu no mesmo áudio | **0** |

Zero e 56 não são uma diferença de grau. Com a lista, o verbatim inventado é
povoado de `Heimatort`, `Verkäufer`, `verderben`, `vereinbaren`, `Aufschub`,
`Fieber` — e **nenhuma dessas palavras aparece no que o Groq transcreveu do
mesmo áudio**. Sem a lista, o modelo continua inventando, mas inventa outra
coisa.

**A lista não faz o modelo alucinar: ela escolhe o vocabulário da alucinação.**
E o vocabulário da alucinação é exatamente o conjunto sobre o qual
`production_events` e os `error_events` de item de agenda são construídos. O
canal de detecção de produção fornece ao modelo as palavras cuja produção ele
depois reporta.

### 3.3 A lista também **infla** o volume

| | mediana pal/s |
|---|---:|
| C4 guardado no banco | 14,1 |
| A, com alvos | 12,2 |
| B, sem alvos | **5,4** |

B é menor que A em **16 dos 20** pares; a razão mediana B/A é **0,49**. Tirar a
lista corta o verbatim pela metade — só que metade de 12 ainda é 6, e 6 continua
acima do corte. Nos controles a queda é maior ainda (razão mediana 0,12), e ali
não havia nada para explicar.

### 3.4 O achado lateral que limita tudo o mais: `temperature=0` **não** é reprodutível

|C4 guardado − A| tem mediana de **5,9 pal/s** e máximo de **34,2**. Mesmo áudio,
mesmo prompt, mesmo modelo, temperatura zero — e o segmento 4 da sessão 9 saiu a
67,0 pal/s no banco e a 46,6 hoje.

Consequência prática: **nenhuma comparação verbatim-contra-verbatim entre duas
rodadas pode ser lida como efeito de configuração sem pareamento.** É a mesma
lição do `rede_e_modelo` (proibido virar linha de tendência), agora no avaliador.
Foi por isso que o braço A foi rodado de novo em vez de lido do banco; se ele
tivesse sido lido, este documento estaria atribuindo à lista de alvos uma queda
de 14,1 para 5,4 da qual **1,9 é só o modelo mudando de ideia**.

### 3.5 O caso que mostra o mecanismo inteiro

Sessão 9, segmento 1. **0,76 segundos de áudio.**

| fonte | texto |
|---|---|
| C4 guardado | «Ah, hallo doc. Ähm, ich habe das Gefühl, mein Hals tut sehr weh, besonders beim Schlucken, und ich habe auch ein bisschen **Fieber**, glaube ich, seit gestern. Ich fühle mich total ähm **verbissen** und müde…» |
| A, com alvos | «ähm ja ich habe äh seit gestern äh Halsschmerzen und ich weiß nicht, was ich machen soll, vielleicht eine **Verwirrung** oder so.» |
| B, sem alvos | «ähm» |
| C2, Groq | «Entra.» |

Em 0,76 s cabe «ähm». O braço B escreveu «ähm». O braço A escreveu uma frase
inteira com um alvo da agenda dentro. A linha do banco escreveu um parágrafo com
dois.

---

## 4. O que isto decide, e o que ele NÃO decide

**Decide:**

- A frase «as frases confabuladas são feitas com os alvos da agenda» está
  **confirmada** — 56 contra 0, e nenhuma delas no áudio segundo a segunda
  engine.
- A frase «a lista de alvos causa a confabulação» está **refutada** — 3 viradas
  em 20.
- Portanto **tirar a lista do prompt não conserta o verbatim**, e propor isso
  como conserto seria trocar um problema conhecido por um desconhecido: sem a
  lista não há detecção de produção nenhuma, e a confabulação fica.

**Não decide** (e não foi medido):

- se a confabulação some com segmentos maiores. Todos os casos têm menos de 4,3 s
  e a maioria menos de 2 s; a hipótese «o modelo não suporta segmento curto» é
  **indistinguível** desta daqui com os dados atuais, e ela tem um teste barato.
- se o I-1 continua valendo. Ele mede **preservação de erro** sobre fala real
  (81,0 % contra 14,3 %), e nada aqui o contradiz — o que este experimento mostra
  é um modo de falha que o §10 não tinha como ver, porque as 20 frases do
  baseline eram lidas, longas e sem agenda ao lado.
- o que fazer. **Nada foi implementado**, e nada deve ser antes de o Bruno
  decidir: mexer no prompt do juiz é mudança de formato de avaliação e o eixo
  ancorado (F6.1) acabou de nascer.

---

## 5. As saídas, listadas e não escolhidas

1. **Não mexer.** O eixo paralelo do F6.1 já mostra em que cada linha se apoia, e
   o Bruno lê os dois números. Custo: 56 de 77 erros continuam se apoiando em
   texto inventado, e `vivos` continua contando 15 lemas cuja evidência está
   acima do corte.
2. **Gate de `pal/s` no caminho do juiz**, não no do card: uma avaliação cujo
   verbatim passe de 3,0 pal/s entra em `evaluations` com `valid=0` e motivo, e
   não gera erro nem produção. Custo: recall 44 % (mais da metade passa), e o
   veredito passa a depender de um proxy mecânico. Isto **filtra**, e portanto
   contradiz o C-9 — precisa de decisão explícita, não de implementação.
3. **Segmento mínimo maior.** `MIN_DURACAO_MS` é 700 ms hoje. Se a confabulação
   for efeito de segmento curto, subir o piso resolve sem tocar no prompt — e é
   a única saída que pode ser **medida antes de ser adotada**, com áudio que já
   está em disco.
4. **Duas chamadas: transcrever e depois julgar.** Proibido pelo I-1 (81,0 % →
   14,3 %). Listada para ficar registrado que foi considerada e por que não é
   opção.

A saída 3 é a única com experimento barato pendente, e ela não estava no prompt
da Fase 6. Ela é a próxima medição óbvia, e continua **não autorizada**.
