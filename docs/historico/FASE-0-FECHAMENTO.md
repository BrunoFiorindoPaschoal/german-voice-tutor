# Fase 0 — fechamento

**2026-08-04.** Aprovada por Bruno. Critério de saída (§11): as três listas
consultáveis e a Lista C revisada item a item. Cumprido.

Decisões D1–D8 desta data são **finais — não reabrir sem dado novo.**

---

## 1. O que está CONGELADO

### Coorte `2026-08-04` — a métrica-mestre

| | |
|---|---|
| Pool no piso de 180 d, **sem teto** (D1) | 1 681 |
| Exclusões (D4) | 3 |
| **Denominador congelado** | **1 678** |
| Produziram até hoje | 0 (0,0%) |
| Em quarentena de lema (ficam na coorte, `elicitable=false`) | 8 |

`tutor cohort status --name 2026-08-04`. Migration `0003`.

**Sem teto de estabilidade** porque o teto existia para resolver "`der Tisch` no
topo", e isso a ordenação `stability ASC` já resolve: com a lista ordenada, item
de alta estabilidade nunca é puxado pelo planner. Um teto de 800 d cortaria o
denominador de 1 681 para 1 176 (−30%) sem ganho. `--max-stab` continua como
flag exploratória, fora do caminho padrão.

**A imutabilidade está no código, não só no doc** (D2 exigiu conferir):

- Duas únicas escritas em `cohort_members` no repo inteiro: o `INSERT` do freeze
  (`queries.py:281`) e o `UPDATE ... SET withdrawn_at` (`ingest.py:158`).
  **Nenhum `UPDATE` toca `stability_t0`.**
- `cohort_progress()` não referencia `anki_notes` em lugar nenhum — lê
  `stability_t0` da coorte. **Reotimizar o FSRS não pode mover a métrica-mestre.**
- Note apagada no Anki vira `withdrawn_at`, fica **dentro** do denominador e é
  reportada em separado. Faxina de deck não vira progresso.

### `production_events` — o log existe antes do primeiro evento

Criada agora, vazia, de propósito (D3): evento não registrado não volta.
`production_state` deixou de ser tabela e virou **view derivada** — não há mais
uma fonte de verdade paralela que possa divergir do log. A `CHECK` da tabela
recusa `event_type='produced'` sem `mode` e sem `evidence_de`: afirmar produção
sem trecho literal é afirmação sem prova, mesma disciplina de I-1.

O critério de "está vivo" é **função configurável em Python + `Thresholds`**, não
SQL congelado, e começa permissivo (`alive_free_min=1`,
`alive_distinct_sessions_min=1`).

### Baseline rev 2 — `baselines/asr_error_preservation/2026-08-04.json`

21 unidades de erro para 20 gravações (a frase 11 carrega dois erros e o fixture
manda pontuar em separado). C4 e C5 pareados em `gemini-3.5-flash-lite`:
**81,0% × 14,3%**, gap de 66,7 pp atribuível à emissão do transcript.

> **Com modelo concreto, nenhuma engine única passa de 70% em morfologia. O teto
> real medido é 50%.** O único 75% veio de `gemini-flash-latest`, alias móvel e
> irreprodutível. É isso que torna I-2 obrigatória — aritmética, não prudência.

### Invariantes do avaliador — `ARCHITECTURE.md` §7.1

**I-1** nenhum veredito sem transcrição verbatim no mesmo turno (vale para a Live
API) · **I-2** morfologia só vira correção categórica com concordância entre duas
engines · **I-3** divergência entre engines é preservada como sinal, com o trecho
isolado.

A refutação da saída de emergência está no **corpo do spec, §10.1** — não só numa
nota de divergência.

### Decisões do caminho de voz — `ARCHITECTURE.md` §7.2

**D-1** áudio bruto do usuário gravado sempre, via `AudioBufferProcessor` /
`on_track_audio_data` · **D-2** transcript da Live API é índice em tempo real
(produção de lema, tópico, WPM) e **nunca** insumo de veredito · **D-3** avaliação
continua batch, sobre o áudio bruto, com duas engines · **D-4** Silero VAD local é
**requisito** da Fase 1, não ressalva — sem ele `FluencyMetrics` não existe.

---

## 2. DÍVIDA CONHECIDA

### 2.1 Correções manuais pendentes no Anki

Nada disto foi escrito no deck. **Aplicar à mão.**
`tutor cohort exclusions --name 2026-08-04` e `tutor cohort quarantine`.

**Fora da coorte** (`excluded_reason`):

| lema | s(t0) | motivo | corrigir para |
|---|---|---|---|
| `das Essens` | 1 342,1 | genitivo gravado como lema | `das Essen` |
| `das Goldfishglas` | 1 040,1 | grafia | `das Goldfischglas` |
| `die Kürbis` | 2 108,5 | gênero errado | `der Kürbis` |

**Dentro da coorte, com `elicitable=false`** — a flag é derivada e **expira
sozinha** quando o lema mudar no espelho:

`aktuellen`→`aktuell` · `irgendeinen`→`irgendein` · `langweiligen`→`langweilig` ·
`letzten`→`letzt` · `nächsten`→`nächst` · `richtigen`→`richtig` · `süßesten`→`süß`
· `zahlen`→`die Zahlen`

**Cosmético, fica na coorte:** `dasEi` — o parser conserta para
`artikel=das, lemma=Ei`, que é o alvo de elicitação correto. Contamina só o
`Front` que você vê no Anki.

### 2.2 Checagem de gênero em compostos — **não entregue, heurística reprovada**

Implementada e medida, **não promovida a comando**. O resultado é a razão:

| | |
|---|---|
| Substantivos com artigo, palavra única | 2 614 |
| Com núcleo presente no deck (cobertura) | 488 — **18,7%** |
| Discordâncias sinalizadas | 34 |
| Dentro da coorte | 7 |
| **Erros de gênero reais, após triagem manual** | **3** |

**Precisão ≈ 9%.** A heurística casa sufixo *ortográfico*, não núcleo
*morfológico*: `Kontinent`/`Ente`, `Akzeptanz`/`Tanz`, `Distanz`/`Tanz`,
`Passagier`/`Gier`, `Phase`/`Hase`, `Waffe`/`Affe`. Não há como separar composto
real de coincidência de sufixo sem léxico externo — o mesmo muro que derrubou a
validação de lema do D4.4.

Conforme combinado: taxa de falso positivo alta, **eu digo e não insisto.**

Os 3 achados reais, que valem mesmo assim:

| lema | artigo atual | correto | s | na coorte? |
|---|---|---|---|---|
| `die Getränk` | die | **das** | 264 | **SIM** |
| `die Teller` | die | **der** | 92 | não |
| `der Schwiegertochter` | der | **die** | 14 | não |

Só um deles (`die Getränk`) está dentro da coorte. **Não o excluí**: as exclusões
do D4 foram declaradas finais em 3 itens, e mexer no denominador depois do freeze
contradiz a imutabilidade. Decisão sua — se quiser incluí-lo, o caminho honesto é
uma coorte nova, não uma edição da congelada.

### 2.3 Limiares não calibrados

Existem no código, com default explícito, marcados como **NÃO CALIBRADOS**. Não
os cite como se fossem medidos.

| onde | campo | default | o que falta |
|---|---|---|---|
| `Thresholds` | `alive_free_min` | 1 | dado real de sessão (D3) |
| `Thresholds` | `alive_distinct_sessions_min` | 1 | idem |
| `VadSettings` | `long_pause_ms` | 700 | fala espontânea real (D6) |

O `stop_secs = 0.28` continua sendo **fim de turno**, e agora é só isso.

### 2.4 Resíduos que ficam sem ação

- **12 advérbios/adjetivos rotulados como verbo** (`trocken`, `offen`, `gestern`,
  `deswegen`…): lema certo, rótulo errado, impacto zero fora de `--wortart`.
- **Fala espontânea nunca gravada** no teste §10. O harness existe
  (`record_regression.py spontaneous`); só fala lida foi medida.
- **AnkiConnect não instalado** — pré-requisito da Fase 2, não da 1.

---

## 3. O que a Fase 1 pode ASSUMIR como dado

1. **A coorte é 1 678 e não muda.** Não recalcule, não refaça, não "melhore" o
   denominador. Progresso é `tutor cohort status`.
2. **`production_events` existe e está vazia.** Toda produção observada vira
   evento com `session_id`, `mode` e trecho literal. Nada de escrever contador
   direto: `production_state` é view.
3. **O critério de "vivo" é configurável e vai mudar.** Não hardcode "uma vez
   basta" em lugar nenhum; leia de `Thresholds`.
4. **I-1, I-2, I-3 são contrato, não estilo.** Nenhum veredito sem transcript
   verbatim no mesmo turno; morfologia exige duas engines; divergência é
   preservada. Violação é bug de correção.
5. **O áudio bruto do usuário é obrigatório** (D-1). Falha ao gravar é falha da
   sessão, não degradação silenciosa. O transcript da Live API **não** substitui.
6. **Silero VAD local é condição de saída da Fase 1** (D-4), reamostrando 48 kHz
   → 16 kHz com `soxr` antes do analisador. Sem ele a tabela `fluency_metrics`
   fica vazia para sempre.
7. **`elicitable=false` é para respeitar.** O planner nunca pede produção isolada
   de item flagado — são formas que só existem dentro de um sintagma.
8. **O Anki continua dono do agendamento.** Nenhum segundo scheduler, nenhuma
   escrita automática no deck principal, `collection.anki2` nunca aberto com o
   Anki rodando.

---

## Como verificar este documento

```powershell
.venv\Scripts\tutor cohort status --name 2026-08-04      # 1678, 0 vivos
.venv\Scripts\tutor cohort exclusions --name 2026-08-04  # as 3 exclusões
.venv\Scripts\tutor cohort quarantine                    # os 8, todos ativos
.venv\Scripts\python scripts\dead_vocab_review.py        # regenera o relatório
```
