# Fase 2 — fechamento

**Fechada em 2026-08-06.** Escrita no Anki existe, com as cinco condições do C-3
armadas, e a primeira escrita real **ainda não aconteceu** — ela é o ponto de
parada que só o Bruno abre.

Formato do `FASE-1-FECHAMENTO.md`, que funcionou.

---

## 1. O que existe agora

| comando | o que faz |
|---|---|
| `tutor anki connect-check` | confere o AnkiConnect e **falha alto** se o protocolo mudou |
| `tutor anki backup` | backup **verificado por leitura de volta**; `--por-copia` é o plano B, com o Anki fechado |
| `tutor anki queue --session N` | enfileira candidatos a card. **Não fala com o Anki.** Idempotente |
| `tutor anki review` | aprova/rejeita item a item, **com carimbo**. Mostra `pal/s` do segmento de origem |
| `tutor anki push` | escreve os aprovados no subdeck. **`--dry-run` é o default** |
| `scripts/segment_forensics.py` | palavras por segundo por segmento — o eixo físico |
| `scripts/cooldown_calibration.py` | quantos itens cada configuração de cooldown libera, projetando no tempo |
| `scripts/backfill_eval_run_id.py` | proveniência das linhas `produced` anteriores à 0012 |

Migrations novas: **0012** (`produced` append-only) e **0013** (fila de escrita).

---

## 2. Critério de saída, item a item

| # | critério | estado | como se verifica |
|---|---|---|---|
| 1 | testes passando | ✅ **161** | `pytest -q` |
| 2 | denominador 1678; `vivos` | ✅ 1678 / **5** | `tutor cohort status --name 2026-08-04` |
| 3 | reavaliar 2× não muda `vivos` | ⚠️ provado por teste e sobre o banco real **sem API**; a rodada completa custa 150 chamadas e não foi autorizada | `pytest -k metrica_mestre_nao_se_move` |
| 4 | reavaliação nunca apaga `produced` | ✅ | `pytest -k reavaliar_NUNCA_apaga` |
| 5 | proveniência gravada | ✅ | `provenance`, `eval_run_id`, `provenance_note` na 0012 |
| 6 | dois cooldowns, medidos no deck real | ✅ | `scripts/cooldown_calibration.py` |
| 7 | backup real lido de volta = 6 903 | ✅ | `tutor anki backup` |
| 8 | restauração provada em cópia | ✅ 6 903 reconstruídas | idem, `--restore-check` |
| 9 | backup corrompido aborta | ✅ | `pytest -k backup` |
| 10 | plano B implementado e documentado | ✅ | `backup_por_copia()`, 4 testes |
| 11 | fila idempotente | ✅ 9 novos → 0 novos | `tutor anki queue --session 6` duas vezes |
| 12 | rejeição registrada, não reaparece | ✅ | `pytest -k rejeitado_NAO_reaparece` |
| 13 | batch repetido escreve zero | ✅ | `pytest -k batch_repetido` |
| 14 | normalização de `&nbsp;` | ✅ | `pytest -k nbsp` |
| 15 | escrita mal-formada aborta o batch | ✅ | `pytest -k ABORTA_O_BATCH` |
| 16 | **deck principal inalterado: 6 903** | ✅ | nenhuma escrita aconteceu ainda |
| 17 | sem flag, nada escreve | ✅ | `pytest -k sem_flag_explicita` |
| 18 | fechamento + handoff + tag | ✅ | este arquivo |

O **16** é o critério cuja falha significaria dano de verdade. Ele está verde
pela razão mais forte possível: **a coleção não foi tocada.** `connect-check` e
`backup` são leitura; a escrita espera a palavra do Bruno.

---

## 3. O que está congelado

Mudar qualquer um destes exige dado novo, não preferência.

- **Definição D de acordo entre engines**, `agreement_min_ratio = 0,50`
  (`EvaluatorSettings`). I-2 pergunta se a segunda engine ouviu o mesmo áudio,
  não se grafou a frase igual.
- **`produced` é append-only (C-15).** Reavaliar acrescenta, nunca remove. A
  chave é `(session_id, note_id)` em índice único parcial no banco.
- **`targeted` é gravado no PLANO** (semântica A): significa "entrou na pauta",
  produzido ou não.
- **Dois cooldowns, por desfecho**: 30 dias se produziu, 7 se não.
- **`--dry-run` é o default** de toda escrita. Não há variável de ambiente que o
  dispense, nem flag de sessão inteira.
- **Backup verificado por leitura de volta**, e "verificado" significa contar as
  notes **dentro** do arquivo e comparar com a coleção viva.
- **`_einstieg_de()` não recebe lema nenhum**, e não ganha uma terceira
  proibição — há teste que falha se alguém acrescentar.
- **`tutor session plan` não mostra lemas por default**; `--reveal` mostra, e
  `--prompt` exige `--reveal`.
- **Destino de escrita é `Tutor::Eingang` com tag `tutor::fase2`.** O deck
  principal não recebe escrita automática por caminho nenhum, inclusive teste.

---

## 4. Dívida conhecida, com número

1. **Variância do avaliador.** Mesmo áudio, mesmo commit, mesmo prompt:
   `error_events` 13→14, `asr_divergences` 52→49, e a composição por categoria
   mudou quase inteira. O F2.16 impede que isso derrube `vivos`; **não** impede
   que a contagem de erros oscile. Distribuição por categoria com n≈14 é ruído.
2. **`vivos` = 5, não 6.** `fortschreiten` não foi restaurado — §5, achado 2.
3. **Teto do filtro de `avg_logprob`.** Limiar −1,21 marca 10 de 37 segmentos,
   todos alucinação (precisão 10/10). Escapam pelo menos três:
   `seg12` "Vielen Dank." (−0,723), **`seg13` "Korscheidung." (−0,236)** e
   `seg15` "Schreibe Häsitationen" (−0,596). O `seg13` é o contraexemplo duro:
   alucinação com confiança altíssima.
4. **`pal/s` é candidato a filtro e ainda não é filtro.** Mede, mostra, não
   corta. Falta a fixture do V-3 rotulada pelo Bruno para se falar em precisão.
5. **V-3 sem fixture rotulada.** Preparada em
   `baselines/asr_hallucination/`, 37 segmentos, campos em branco.
6. **Recast ainda não medido** — o relatório continua com o rótulo MÉTRICA
   APROXIMADA, e continua correto que ele esteja lá.
7. **Eco não confirmado como resolvido.** Sessão 6: 2 de 7 produzidos com eco, 4
   de 10 alvos mencionados pela tutora. O `_einstieg_de()` foi limpo; só duas
   sessões novas dizem se resolveu.
8. **`session show` / `session list`** ainda revelam a pauta de sessões passadas.
   Proposta em §6, não implementada.
9. **Hesitação intra-turno é Fase 3.** O que existe mede silêncio ENTRE turnos,
   e o nome diz isso desde o F2.6 (`inter_turn_silence_ms`).
10. **A revisão da fila ainda é item a item pela CLI.** Nove candidatos deram
    trabalho; cinquenta darão mais. Fase 4.

---

## 5. Achados que valem mais que o código

### 1. Reavaliar movia a métrica-mestre — e para baixo

O achado da fase. Mesmo áudio, mesmo commit `15bb978`, mesmo prompt: `produced`
continuou 7, mas o conjunto mudou. `fortschreiten` saiu, `Streich` entrou, e
como só o primeiro é da coorte, **`vivos` caiu de 6 para 5**.

Nenhuma linha de código mudou entre as duas rodadas. Se isso tivesse passado
despercebido até a Fase 4, o dashboard estaria plotando uma curva que anda para
trás sozinha.

A resposta foi tornar `produced` fato histórico (C-15). O custo é declarado: a
métrica vira **monotônica por construção**, e um falso positivo do juiz nunca
mais sai sozinho. O que segura o custo é a âncora do I-1 — mais o fato, medido,
de que **36 dos 37 transcripts da C2 voltaram byte-idênticos**. O que oscila é o
juízo sobre o texto, não o texto.

### 2. O verbatim declara mais fala do que o áudio comporta

`fortschreiten` não foi restaurado, e o motivo é físico, não editorial.

A única menção sobrevivente é o verbatim da C4 no **segmento 14**: 16 palavras
em **2,8 s de áudio = 5,6 pal/s**, sem uma marca de hesitação, com três lemas da
agenda dentro, e com a C2 desqualificada a −1,331. Os **21 segmentos da sessão 6
sem nenhum lema da agenda** — os que o juiz não tinha como fabricar a partir da
lista de alvos — vão de **0,2 a 2,5 pal/s**.

E o eixo pega gente que o `avg_logprob` não pega: o segmento 15 declara **17,8
pal/s** e o 34, **26,1**. Ninguém fala 26 palavras por segundo.

Consequência prática, medida na fila: **3 dos 9 candidatos a card da sessão 6
vêm dos segmentos 15 e 34.** Um terço da fila seria card construído sobre fala
que não existiu, e só um dos três é pego pelo filtro atual. Por isso o `pal/s`
aparece na tela do `review`, em vermelho, sem filtrar nada.

### 3. `concordam()` media a frase, não o áudio

O F2.11. `engines_agree` era 0 em **13 de 13** erros da sessão 6. Não era
granularidade nem normalização: o critério exigia o `evidence_de` inteiro como
subsequência ordenada de tokens nos DOIS transcripts.

A prova é o `err 32`: Gemini `…in der Suche eine Werkstudentstelle`, Groq
`…in der Suche einer Werkstudensstelle`. As duas engines transcreveram
`in der Suche` — **o erro em si** — e o acordo morria em `eine`/`einer`, que não
é o erro. Seis dos treze eram artefato assim.

Com a definição D, acordo 0→7 e tier 10 alta / 3 baixa.

### 4. O prompt entregava os lemas, e a proibição perdia para a lista

`_einstieg_de()` injetava os três primeiros lemas da coorte na instrução de
abertura. `Tätigkeit` saiu da boca da tutora no **turno 0, aos 12,6 s**, e voltou
registrado como produção do Bruno. Duas proibições explícitas no prompt não
seguraram — o modelo obedece à lista que você dá antes de obedecer à ordem de
não usá-la.

Uma terceira proibição seria a mesma aposta pela terceira vez. Foi removida a
lista. Há teste que falha se alguém reintroduzir a proibição.

### 5. `exportPackage` é lento, e eu diagnostiquei errado

Em 2026-08-05 registrei que o `exportPackage` "pendurou o Anki", provavelmente
por diálogo modal, e baixei o timeout para 120 s. **Estava errado.** Os carimbos
dos arquivos provam que aquela rodada terminou inteira:

| deck | notes | duração |
|---|---:|---|
| Frases | 186 | ~11 s |
| Mandarin | 0 | ~3 s |
| Verbos | 1 727 | ~4 min 20 s |
| Vocabulário | 4 990 | ~8 min 50 s |

O AnkiConnect atende na mesma thread que o export ocupa: silêncio ali significa
**ocupado**, não morto. E um `ReadTimeout` do httpx **não cancela o trabalho do
servidor** — repetir a chamada enfileira um segundo export sobre o primeiro. O
travamento "inexplicável" da rodada 3 fui eu que causei, tentando de novo.

O conserto: timeout de 1 800 s, espera pelo arquivo parar de crescer antes de
declarar falha, e uma mensagem de erro que **proíbe repetir**.

### 6. O `collection.anki2` dentro do `.apkg` é um toco

O caso mais limpo de falha silenciosa da fase. O `.apkg` do Anki 25.09.2 traz
duas coleções; a de nome antigo é um placeholder de compatibilidade com
**exatamente 1 note de mentira**.

Eu preferia a errada. O backup real de 6 903 notes verificou como **4**:

| arquivo | `collection.anki2` | `collection.anki21` |
|---|---:|---:|
| Frases | 1 | 186 |
| Mandarin | 1 | 0 |
| Verbos | 1 | 1 727 |
| Vocabulário | 1 | 4 990 |
| | **4** | **6 903** |

Os quatro arquivos abriam. Todos tinham tabela `notes` legível. Qualquer
verificação que perguntasse "abre?" teria dado o backup por bom. **O que pegou
foi comparar com a contagem viva** — que é literalmente para isso que existe.

### 7. O cooldown único punia o fracasso

Item não produzido sumia da pauta pelo mesmo mês que o produzido. Falhar em
produzir é o sinal de que o item precisa de mais exposição, não de menos.

Com 30/7, projetando 8 dias à frente: elegíveis vão de 1 636 para 1 667 na
coorte, e 4 dos 10 slots voltam com alvo não produzido — **saindo das cotas `due`
e `leech`, com os 6 slots da coorte ainda em item novo**. Não sufoca o que move
a métrica-mestre, e quem garante é o `ORDER BY targeted ASC` que já existia.

---

## 6. Proposta pendente (F2.15.d): `session show` / `session list`

Depois do conserto do cooldown, ver a pauta da sessão 6 não é mais ver a pauta
de hoje — os alvos não se repetem. Sobra um vazamento menor: os alvos **não
produzidos** voltam em 7 dias, e podem ser consultados antes.

Proposta: esconder atrás do mesmo `--reveal` do `plan`, por consistência. Não é
urgente. **Não implementado** — é decisão do Bruno.

---

## 7. A aritmética da coorte, refeita com o dado real (F2.18.d)

A projeção antiga usava 10 alvos por sessão e não sabia de eco nem de recitação.
Refazendo com o que foi medido:

- **6 alvos de coorte por sessão** (cota 0,6 de 10), não 10.
- Da sessão 6: **6 dos 6 alvos da coorte** foram marcados produzidos pelo juiz,
  mas **5 sobrevivem** ao que se sabe hoje — `fortschreiten` cai por pal/s.
- Desses, **2 de 7 produzidos tinham eco** da tutora. Aplicando a mesma taxa,
  ~1,4 dos 5 é eco, e sobram **~3,6 produções limpas por sessão**.

| meta | itens | sessões, a 5/sessão | a 3,6/sessão |
|---|---:|---:|---:|
| 10% | 168 | 34 | 47 |
| 50% | 839 | 168 | 233 |
| 100% | 1 678 | 336 | 466 |

**n=1.** Uma sessão avaliada. E a cauda **achata**: a coorte é ordenada por
`stability_t0 ASC`, então os primeiros alvos são os mais difíceis de dizer, mas
também os que o Bruno mais precisa. Item que falha volta em 7 dias e consome
slot sem mover o numerador — quanto, ninguém sabe ainda.

Uma sessão por dia coloca 100% em algo entre **11 meses e 15 meses**, com barra
de erro grande o bastante para que o número certo seja "não sei ainda, e a
próxima meia dúzia de sessões diz".

---

## 8. O que a Fase 3 pode assumir como dado

- Denominador **1 678**, congelado. `vivos` **5**.
- `produced` não anda para trás. A métrica é monotônica.
- Existe backup verificado e restauração provada. `exportPackage` leva ~13 min
  para a coleção inteira; planeje em cima disso.
- A escrita no Anki existe e está armada, mas **nenhuma note foi escrita**. A
  primeira vez continua sendo evento com aprovação humana.
- O verbatim da C4 não é confiável como medida de fala sem olhar o `pal/s`.
- Erros de tier `baixa` não viram card. I-2 vale também no caminho da escrita.
