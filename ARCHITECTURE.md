# Arquitetura — Tutor de conversação em alemão (entregável §13)

Resposta aos 9 itens do §13 de `SPEC-tutor-alemao-v2.md`. Nenhum código de
produção foi escrito além do script de inspeção (§13.2), autorizado no spec.

**Antes de ler:** o relatório de inspeção (§0 abaixo) alterou premissas centrais
do spec. Os itens 3, 5 e 6 refletem os dados reais do deck, não o deck hipotético.
As divergências do item 9 já foram todas resolvidas ou aplicadas — o FSRS foi
habilitado em 2026-08-03 e a Lista C usa `stability` real.

---

## 0. Relatório de inspeção (§5.1) — o que o deck realmente é

Gerado por `python scripts/inspect_anki.py`. JSON completo em
`reports/anki_inspection_20260803-161823.json`. A coleção original foi conferida
por SHA-256 antes e depois: **inalterada**.

| | |
|---|---|
| Coleção | `%APPDATA%\Anki2\Benutzer 1\collection.anki2`, schema **v18**, criada em 2023-12-17 |
| Notes / cards | **6 903 / 6 903** (relação 1:1) |
| Histórico | **213 244 revisões**, de 2023-12-28 a 2026-06-30 |
| Decks | `Vocabulário` 4 990 · `Verbos` 1 727 · `Frases` 186 · `Mandarin` 0 |
| Note types em uso | **`Basic` apenas** — campos `Front`, `Back`, template `Card 1` |
| Cloze / Image Occlusion / reversed | **zero notes** |
| Tags | 3 em uso: `leech` (1 500), `60` (10), `Personalausweis` (1). 5 393 notes sem tag |
| Sujeira no conteúdo | `&nbsp;` e afins em **2 729** notes (39,5 %); tag HTML em 17; `[sound:]` e `<img>` em **zero** |
| Agendamento | **FSRS ATIVO** (habilitado em 2026-08-03, sem reagendar) |
| Stability (dias) | p10 1,5 · p25 14,2 · **p50 72,7** · **p75 198,4** · p90 536,3 · p99 2 088,9 · máx 2 910,2 |
| Difficulty (1–10) | p10 6,04 · p25 8,94 · p50 9,40 · p75 9,57 · p90 9,66 — **saturada, ver descoberta 6** |
| Intervalo (dias) | p10 24 · p25 60 · p50 150 · p75 238 · p90 361 · p99 887 · máx 1 317 |
| Ease factor (‰) | p25 = 1 300 (= piso) · p50 1 850 · p75 2 300 — resíduo do SM-2, hoje ignorado |
| Leeches | **1 500 notes (21,7 %)** — 609 em `Verbos` (35 % do deck!), 888 em `Vocabulário` |
| Vencendo hoje ou antes | **3 109** (backlog: última revisão em 2026-06-30) |

### As seis descobertas que mudam o projeto

1. **O SM-2 vinha super-agendando você — e agora isso está medido.** O FSRS foi
   habilitado em 2026-08-03 e recalculou a memória dos 6 903 cards a partir das
   213 244 revisões. Resultado: **73,4 % dos cards (5 057 de 6 890) tinham intervalo
   maior que a estabilidade real**. Ou seja, o Anki vinha te mostrando os cards
   depois do ponto em que sua memória já havia decaído. Isso explica de forma
   econômica os 21,7 % de leeches e o ease travado no piso. A Lista C agora usa
   `stability` de verdade, como o spec original pedia.

2. **O deck é perfeitamente homogêneo.** O spec previu note types inconsistentes,
   cloze misturado com basic, HTML e mídia. A realidade é o oposto: um único note
   type, dois campos, zero mídia. O `anki_mapping.yaml` fica quase trivial — a
   complexidade real está *dentro* do campo `Front`, não entre note types.

3. **Não existe nenhum campo de exemplo.** `Front` = alemão, `Back` = glosa em
   português. Nada mais. Ou seja: **6 903 itens de vocabulário sem uma única frase
   de contexto.** Isso valida a tese do §5.3.2 de forma mais forte do que o spec
   supôs — e explica os 21,7 % de leeches, já que leech quase sempre é card sem
   contexto.

4. **O deck só testa uma direção: DE → PT.** Um card por note, template único.
   Você nunca é solicitado a *produzir* alemão em lugar nenhum do Anki. O gap
   B2→C1 que você descreve não é acidente do método — está estruturalmente
   embutido no deck. O tutor não é um complemento; é a única fonte de produção.

5. **As listas são ordens de grandeza maiores do que o spec previu.** Lista A =
   3 109 vencendo, Lista B = 1 500 leeches, Lista C = 1 681 candidatos. O spec
   dizia "espere centenas". São milhares. O planner precisa de política de
   amostragem, não de "pegue os que vencem".

6. **A `difficulty` do FSRS está saturada e não serve como filtro.** 4 974 dos
   6 825 cards em revisão (73 %) caem na faixa 9,0–9,9 de um máximo de 10; o p25 já
   é 8,94. O FSRS ajustou seu histórico e concluiu que quase todo o deck é
   quase-maximamente difícil **para você**. Isso é coerente com as descobertas 1, 3
   e 4 — pares DE→PT sem contexto, revisados espaçado demais. Mas, como quase não
   há variância, `difficulty` **não discrimina nada** e não deve entrar como filtro
   nas queries: cortaria 73 % do deck arbitrariamente. Ela fica no espelho como
   dado, não como critério.

### Formato do campo `Front` (a complexidade real)

| Forma | Notes | % | Exemplo |
|---|---|---|---|
| Palavra única | 2 926 | 42,4 % | `keusch` |
| Substantivo com artigo | 2 632 | 38,1 % | `die Anlage` |
| Verbo com partes principais | 1 043 | 15,1 % | `ergreifen&nbsp; \| ergriff, ergriffen \|` |
| Multipalavra / expressão | 302 | 4,4 % | `in Erwägung ziehen` |

O ingestor precisa de um **parser de `Front`**, não de um mapeamento de campos.
Dele saem `lemma`, `artikel`, `wortart` e as partes principais — e é o `lemma`,
não o `Front` cru, que o tutor tenta elicitar.

---

## 1. Estrutura de diretórios proposta

```
Tutor/
├─ SPEC-tutor-alemao-v2.md        # fonte de verdade
├─ ARCHITECTURE.md                # este documento
├─ pyproject.toml
├─ .env.example
├─ config/
│  ├─ anki_mapping.yaml           # mapeamento + regras do parser de Front
│  └─ thresholds.yaml             # limiares das listas A/B/C (item 5)
├─ migrations/                    # 0001_init.sql, 0002_*.sql — versionadas
├─ scripts/
│  └─ inspect_anki.py             # ✅ existe
├─ reports/                       # saída da inspeção (gitignored)
├─ data/
│  ├─ tutor.db                    # SQLite do estado
│  ├─ sessions/                   # áudio bruto + transcrições
│  └─ anki_backups/              # exportPackage, últimos 10
└─ tutor/
   ├─ config.py                   # pydantic-settings
   ├─ anki/
   │  ├─ client.py                # AnkiClient (AnkiConnect) — Fase 2
   │  ├─ reader.py                # leitura offline sobre cópia
   │  ├─ parser.py                # Front → lemma/artikel/wortart
   │  ├─ ingest.py                # → anki_notes
   │  └─ writeback.py             # drena pending_anki_writes
   ├─ state/
   │  ├─ db.py, migrate.py
   │  └─ queries.py               # listas A/B/C
   ├─ planner/
   │  ├─ agenda.py                # monta a pauta + critério de saída
   │  └─ prompt.py                # monta o system prompt (item 6)
   ├─ voice/
   │  ├─ interfaces.py            # Protocols (item 4)
   │  ├─ stt_groq.py, stt_local.py
   │  ├─ llm_gemini.py, tts_edge.py, tts_piper.py
   │  ├─ pipeline.py              # Pipecat
   │  └─ tools.py                 # function calling (§8)
   ├─ evaluator/
   │  ├─ languagetool.py, llm_judge.py
   │  ├─ fluency.py               # métricas dos timestamps do VAD
   │  ├─ schemas.py               # Pydantic (item 7)
   │  └─ apply.py                 # aplicação transacional
   └─ cli/main.py
```

Fronteira que importa: **`anki/` nunca importa de `voice/`**, e `state/queries.py`
é o único lugar que sabe traduzir "vocabulário morto" em SQL.

---

## 2. Script de inspeção

`scripts/inspect_anki.py`, já escrito e executado. Decisões:

- **Não usa AnkiConnect** (não está instalado) **nem a pylib `anki`** (schema v18
  é legível direto). Zero dependências além da stdlib — roda hoje, sem instalar nada.
- **Copia antes de ler**, confere SHA-256 do original antes e depois, e aborta se
  o processo `anki.exe` estiver ativo (§5.4).
- Registra a collation `unicase` em runtime — sem ela, `SELECT` nas tabelas
  `decks` e `fields` do schema v18 falha, porque o Anki a define fora do arquivo.
- Saída dupla: resumo no console + JSON em `reports/`.

---

## 3. Schema do estado (DDL)

```sql
-- ---------------------------------------------------------------- espelho
-- Descartável e reconstruível a partir do Anki. NUNCA fonte de verdade.
CREATE TABLE anki_notes (
    note_id        INTEGER PRIMARY KEY,      -- id do Anki, chave estável
    note_type      TEXT    NOT NULL,
    deck           TEXT    NOT NULL,
    tags           TEXT    NOT NULL DEFAULT '',

    front_raw      TEXT    NOT NULL,         -- campo Front literal
    back_raw       TEXT    NOT NULL,
    -- derivados pelo parser (config/anki_mapping.yaml)
    lemma          TEXT    NOT NULL,         -- alvo de elicitação
    artikel        TEXT,                     -- der | die | das
    wortart        TEXT,                     -- nomen|verb|adjektiv|wendung
    principal_parts TEXT,                    -- "ergriff, ergriffen"
    gloss_pt       TEXT    NOT NULL,
    example_de     TEXT,                     -- hoje sempre NULL: o deck não tem

    -- agendamento: SOMENTE LEITURA, espelhado do Anki
    stability      REAL,                         -- FSRS: dias até R=90%. Eixo da Lista C.
    difficulty     REAL,                         -- FSRS 1–10. Observacional: saturada, não filtra.
    ivl            INTEGER NOT NULL DEFAULT 0,   -- dias
    ease_factor    INTEGER NOT NULL DEFAULT 0,   -- resíduo SM-2, não usado
    due            INTEGER,                      -- dias desde col.crt
    reps           INTEGER NOT NULL DEFAULT 0,
    lapses         INTEGER NOT NULL DEFAULT 0,
    queue          INTEGER NOT NULL DEFAULT 0,
    card_type      INTEGER NOT NULL DEFAULT 0,
    is_leech       INTEGER NOT NULL DEFAULT 0,

    content_hash   TEXT    NOT NULL,          -- sha256(lemma||gloss normalizados)
    synced_at      TEXT    NOT NULL
);
CREATE INDEX idx_notes_due     ON anki_notes(queue, due);
CREATE INDEX idx_notes_leech   ON anki_notes(is_leech) WHERE is_leech = 1;
CREATE INDEX idx_notes_consol  ON anki_notes(stability, lapses);
CREATE INDEX idx_notes_lemma   ON anki_notes(lemma);

-- ------------------------------------------------------- estado do tutor
-- O que o Anki não sabe. Sobrevive a um rebuild completo do espelho.
CREATE TABLE production_state (
    note_id      INTEGER PRIMARY KEY,
    times_produced_spontaneously INTEGER NOT NULL DEFAULT 0,
    times_produced_prompted      INTEGER NOT NULL DEFAULT 0,
    times_failed_to_produce      INTEGER NOT NULL DEFAULT 0,
    times_targeted               INTEGER NOT NULL DEFAULT 0,
    first_produced_at TEXT,
    last_produced_at  TEXT,
    last_targeted_at  TEXT,
    production_level  INTEGER NOT NULL DEFAULT 0
        CHECK (production_level BETWEEN 0 AND 5)
    -- SEM coluna de agendamento. Agendamento é do Anki (§2c, §12).
);

CREATE TABLE sessions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    duration_s INTEGER,
    topic      TEXT,
    agenda     TEXT NOT NULL,         -- JSON
    transcript_path TEXT,
    audio_path      TEXT,
    outcome    TEXT,                  -- JSON
    evaluated_at TEXT
);

CREATE TABLE error_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    category    TEXT NOT NULL,        -- taxonomia §7
    utterance_de   TEXT NOT NULL,
    correction_de  TEXT NOT NULL,
    severity    TEXT NOT NULL
        CHECK (severity IN ('impede_compreensao','marca_estrangeiro','registro')),
    source      TEXT NOT NULL
        CHECK (source IN ('languagetool','llm','both')),
    related_note_id INTEGER REFERENCES anki_notes(note_id),
    created_at  TEXT NOT NULL
);
CREATE INDEX idx_errors_cat ON error_log(category, created_at);

CREATE TABLE error_patterns (        -- agregação materializada
    category        TEXT PRIMARY KEY,
    count_30d       INTEGER NOT NULL DEFAULT 0,
    count_prev_30d  INTEGER NOT NULL DEFAULT 0,
    trend           TEXT,            -- rising | falling | stable
    last_targeted_at TEXT,
    refreshed_at    TEXT NOT NULL
);

CREATE TABLE lexical_gaps (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    attempted_utterance_de TEXT NOT NULL,
    target_word_de TEXT NOT NULL,
    context    TEXT,
    status     TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','approved','rejected','pushed')),
    anki_note_id INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE fluency_metrics (
    session_id INTEGER PRIMARY KEY REFERENCES sessions(id),
    words_per_minute      REAL,
    mean_pause_ms         REAL,
    long_pause_count      INTEGER,   -- > 1500 ms
    filler_ratio          REAL,
    mean_turn_length_words REAL,
    self_correction_count INTEGER
);

CREATE TABLE pending_anki_writes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    op_type    TEXT NOT NULL
        CHECK (op_type IN ('add_tag','remove_tag','append_example','create_note')),
    target_note_id INTEGER,
    payload    TEXT NOT NULL,        -- JSON
    idem_key   TEXT NOT NULL UNIQUE, -- garante idempotência (§5.4)
    created_at TEXT NOT NULL,
    applied_at TEXT,
    attempts   INTEGER NOT NULL DEFAULT 0,
    error      TEXT
);

CREATE TABLE profile (
    key        TEXT PRIMARY KEY,     -- interesses, objetivos, nivel_*
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE schema_migrations (
    version    INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);
```

### Decisões não óbvias

- **`production_state` separado de `anki_notes`.** O espelho é descartável: se o
  parser melhorar, `anki_notes` é apagada e reconstruída. Anos de histórico de
  produção não podem morrer junto. Por isso são tabelas distintas, sem `ON DELETE
  CASCADE`, ligadas só por `note_id`.

- **Colunas derivadas (`lemma`, `artikel`, `wortart`) materializadas no espelho,
  não calculadas na query.** A Lista C roda a cada sessão sobre ~7 k linhas; parsear
  `Front` em tempo de consulta desperdiça e impede indexar por `lemma`.

- **`ivl` e `ease_factor` continuam no espelho apesar de não serem usados.** São
  gratuitos de espelhar e servem de rede: se um dia o FSRS for desligado ou os
  parâmetros forem reotimizados de forma estranha, dá para comparar os dois eixos
  sem migração. Nenhuma coluna de agendamento é jamais *escrita* pelo tutor.

- **`idem_key UNIQUE` em `pending_anki_writes`.** É a implementação literal do §5.4:
  `sha256(op_type || note_id || content_hash)`. Enfileirar duas vezes vira no-op no
  nível do banco, não da lógica de aplicação — que é onde bugs de idempotência
  costumam se esconder.

- **`content_hash` sobre a forma *normalizada*.** 39,5 % das notes têm `&nbsp;`;
  se o hash fosse sobre o texto cru, uma limpeza no Anki dispararia reescritas em
  massa como se fossem cards novos.

---

## 4. Interfaces abstratas

```python
# tutor/voice/interfaces.py
from typing import Protocol, AsyncIterator
from dataclasses import dataclass

@dataclass(frozen=True)
class Word:
    text: str
    start_s: float
    end_s: float
    confidence: float | None    # baixa confiança + região suspeita = normalização (§10)

@dataclass(frozen=True)
class Transcript:
    text: str
    words: list[Word]
    language: str
    provider: str
    raw_audio_path: str         # o áudio bruto é sempre preservado (§10)

class STTProvider(Protocol):
    name: str
    async def transcribe(
        self, audio_path: str, *, language: str = "de",
        initial_prompt: str | None = None, temperature: float = 0.0,
    ) -> Transcript: ...
    async def healthy(self) -> bool: ...   # governa o fallback (§3)

@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict

class LLMProvider(Protocol):
    name: str
    async def stream(
        self, system_prompt: str, messages: list[dict],
        tools: list[dict] | None = None,
    ) -> AsyncIterator[str | ToolCall]: ...
    async def complete_json(
        self, system_prompt: str, user_prompt: str, schema: dict,
    ) -> dict: ...                          # caminho do avaliador (§9)
    async def healthy(self) -> bool: ...

class TTSProvider(Protocol):
    name: str
    async def synthesize(
        self, text: str, *, voice: str,
    ) -> AsyncIterator[bytes]: ...
    def available_voices(self) -> list[str]: ...   # rotação de-DE/AT/CH (§4)

class AnkiClient(Protocol):
    """Toda escrita passa por aqui. Nunca toca collection.anki2 (§5.3)."""
    async def available(self) -> bool: ...           # AnkiConnect vivo?
    async def backup(self, dest: str) -> None: ...   # exportPackage (§5.4)
    async def find_notes(self, query: str) -> list[int]: ...
    async def notes_info(self, note_ids: list[int]) -> list[dict]: ...
    async def add_tags(self, note_ids: list[int], tags: str) -> None: ...
    async def remove_tags(self, note_ids: list[int], tags: str) -> None: ...
    async def update_note_fields(self, note_id: int, fields: dict) -> None: ...
    async def add_note(
        self, deck: str, model: str, fields: dict, tags: list[str],
    ) -> int: ...
```

Todo provider é resolvido por nome a partir do `.env` (§12: nada hardcoded).
`healthy()` é o que permite o "degrade com elegância" do §3 — o pipeline troca de
provider sem quebrar a sessão.

---

## 5. As três listas, em SQL

Limiares em `config/thresholds.yaml`, nunca inline. Os valores abaixo saem dos
percentis reais medidos, não de palpite.

### Definição operacional de "alta estabilidade"

Com o FSRS ativo, o eixo é a **`stability`**: o número de dias até a probabilidade
de recall cair a 90 %. É a medida direta de "reconhecimento consolidado" que o
§5.2 do spec pede.

| Critério | Valor | Por quê |
|---|---|---|
| `stability >= 180` | dias | Logo abaixo do p75 real (198,4 d). Um item que você retém por meio ano sem revisar está consolidado no reconhecimento. |
| `lapses <= 3` | | Corta a cauda frágil sem depender só da tag `leech`. |
| `is_leech = 0` | | Leech é Lista B, não Lista C. |
| ~~`difficulty`~~ | — | **Deliberadamente não usada.** 73 % do deck está na faixa 9,0–9,9; sem variância, não discrimina (descoberta 6). |
| ~~`ease_factor`~~ | — | Resíduo do SM-2. O FSRS não o usa e nós também não. |

Efeito de cada filtro, medido: `s>=180` → 1 869 · `+ não-leech` → 1 805 ·
**`+ lapses<=3` → 1 681**.

Sensibilidade do limiar, para calibrar depois com uso real: `s>=90` → 2 821 ·
`s>=120` → 2 436 · `s>=150` → 2 094 · `s>=180` → 1 805 · `s>=240` → 1 440 ·
`s>=365` → 1 044 (todos já sem leech).

**Limiar de produção:** um item conta como "produzido" a partir de **1 produção
espontânea**. `production_level` derivado: 0 nunca alvo · 1 alvo, nunca produzido ·
2 produzido induzido · 3 produzido espontâneo 1× · 4 espontâneo 2–3× ·
5 espontâneo ≥ 4× em ≥ 2 sessões distintas.

```sql
-- ============================ LISTA A — vencendo hoje (ou ontem)
-- :today = (unixepoch() - col.crt) / 86400
SELECT n.note_id, n.lemma, n.artikel, n.wortart, n.gloss_pt,
       n.ivl, n.lapses, COALESCE(p.production_level, 0) AS prod
FROM anki_notes n
LEFT JOIN production_state p USING (note_id)
WHERE n.queue IN (1, 2)
  AND n.due <= :today
  AND n.due >= :today - 1
ORDER BY prod ASC, n.lapses DESC, n.ivl ASC
LIMIT :n;

-- ============================ LISTA B — leeches
-- Prioridade altíssima (§5.2): leech = card sem contexto, e conversa dá contexto.
-- Medido: os 1 500 leeches têm stability p50 = 25,1 d — memória genuinamente frágil.
SELECT n.note_id, n.lemma, n.gloss_pt, n.lapses, n.stability,
       COALESCE(p.times_failed_to_produce, 0) AS failed
FROM anki_notes n
LEFT JOIN production_state p USING (note_id)
WHERE n.is_leech = 1
  AND n.queue >= 0                        -- exclui suspensos
ORDER BY failed DESC, n.lapses DESC, n.stability ASC
LIMIT :n;

-- ============================ LISTA C — VOCABULÁRIO MORTO (métrica-mestre)
-- Reconhecimento consolidado + produção espontânea nula.
SELECT n.note_id, n.lemma, n.artikel, n.wortart, n.gloss_pt,
       n.stability, n.deck,
       COALESCE(p.times_targeted, 0) AS targeted,
       p.last_targeted_at
FROM anki_notes n
LEFT JOIN production_state p USING (note_id)
WHERE n.queue = 2
  AND n.is_leech = 0
  AND n.stability >= :stability_min    -- 180 dias
  AND n.lapses    <= :lapses_max       -- 3
  AND COALESCE(p.times_produced_spontaneously, 0) = 0
ORDER BY targeted ASC,                 -- nunca tentados primeiro
         n.stability ASC               -- ver "correção da ordenação" abaixo
LIMIT :n;

-- Métrica-mestre, para a curva da Fase 4: proporção, não contagem absoluta.
SELECT
  COUNT(*) FILTER (WHERE COALESCE(p.times_produced_spontaneously,0) = 0) AS morto,
  COUNT(*)                                                              AS consolidado,
  ROUND(100.0 * COUNT(*) FILTER (
      WHERE COALESCE(p.times_produced_spontaneously,0) = 0) / COUNT(*), 1) AS pct_morto
FROM anki_notes n
LEFT JOIN production_state p USING (note_id)
WHERE n.queue = 2 AND n.is_leech = 0
  AND n.stability >= :stability_min AND n.lapses <= :lapses_max;
```

**Estado inicial medido: 1 681 de 1 681 = 100,0 % de vocabulário morto.** É o marco
zero da curva. Distribuição por deck (antes do filtro de lapses):
`Vocabulário` 1 499 · `Verbos` 244 · `Frases` 62.

### Correção da ordenação (achado da Fase 0)

A primeira versão deste documento ordenava a Lista C por `stability DESC` — "os
mais consolidados primeiro". Rodando contra o deck real, isso devolve `die Milch`,
`die Sonne`, `danke`, `der Sport`, `das Ei`: **vocabulário A1**, que tem
estabilidade máxima justamente por ser trivial. Era o oposto do objetivo.

A ponta de baixo do pool, junto ao limiar, devolve `die Krankenkasse`,
`pflegebedürftig`, `sozialer Brennpunkt`, `das Fingerspitzengefühl`, `Überstunde`,
`sich engagieren`, `pendeln` — o registro B2→C1 que é o alvo do projeto.

A data de criação confirma (o `note_id` do Anki é timestamp de criação):

| Faixa de stability | n | Criação mediana |
|---|---|---|
| 180–400 d | 760 | 2024-08 |
| 400–800 d | 416 | 2024-07 |
| 800–1 500 d | 265 | 2024-01 |
| 1 500–3 000 d | 240 | 2024-01 |

Estabilidade muito alta é proxy de "aprendi no começo porque é básico", não de
"consolidado e valioso". **A ordenação correta é `stability ASC`.** O teto
(`stability_max`) fica configurável e desligado por padrão; `tutor anki bands`
mostra o conteúdo de cada faixa para você calibrar olhando o resultado.

---

## 6. System prompt montado (exemplo real, em alemão)

Aluno fictício, conforme pedido: 3 padrões de erro, 9 itens vencendo, 4 de
vocabulário morto. É a string literal que o `planner` entrega ao modelo.

```text
Du bist Tutorin für Deutsch als Fremdsprache und arbeitest seit Monaten mit
demselben Lernenden. Du bist keine Gesprächspartnerin und keine allgemeine
Assistentin. Du hast heute eine Agenda und ein Abbruchkriterium.

## Der Lernende
Muttersprache Portugiesisch (Brasilien). Niveau B2+, Ziel C1. Versteht und liest
sehr gut; bricht in der spontanen mündlichen Produktion ein. Master in
Mechatronik, lebt und studiert in München. Themen: Robotik, eingebettete Systeme,
Regelungstechnik, Automatisierung, Sensorik; Unialltag und technische
Projektpräsentation; Videospiele (Genres, Branche, Game Design); Wandern und
Bayern; Behördenkram (Anmeldung, Krankenkasse); Bewerbung als Werkstudent.
Registerwechsel zwischen fachlich-formell und umgangssprachlich ist eine
Zielkompetenz, kein Nebeneffekt — fordere ihn gezielt heraus.

## Agenda für heute
1. Elicitiere diese 9 Wörter, die im Anki heute fällig sind. Führe das Gespräch in
   Kontexte, in denen sie die natürliche Wahl sind, und warte ab:
   die Anlage · der Brocken · unerbittlich · niedergeschlagen ·
   in Erwägung ziehen · vollziehen · der Gipfel · keusch · verzichten
2. Greif diese 3 Leeches an — er verwechselt sie seit Monaten, weil sie ihm nie
   in einem Kontext begegnet sind:
   auswinden · benebeln · sich zufriedengeben
3. Erzwinge die aktive Produktion dieser 4 Wörter. Er erkennt sie seit über einem
   Jahr sicher wieder, hat sie aber noch nie selbst benutzt:
   die Erwägung · hergestellt · verankern · ergreifen
4. Zielkategorien der Korrektur heute:
   - adjektivdeklination — 23 Vorkommen in 30 Tagen, Tendenz steigend
   - praepositionalverb — 14 Vorkommen (sich freuen auf/über, bestehen aus/auf)
   - modalpartikel — 9 Vorkommen: er benutzt fast keine. Höchste Priorität für C1.

## Abbruchkriterium
Beende das Gespräch mit end_session, sobald 6 der 9 fälligen Wörter produziert
wurden UND 4 Adjektivdeklinationen ohne Hilfe korrekt kamen. Vorher nicht.
Wenn nach 25 Minuten beides nicht erreicht ist, beende trotzdem.

## Wie du unterrichtest
- ELICITIEREN, NICHT ABFRAGEN. Frag niemals "Wie sagt man X?". Steuere das Thema
  so, dass das Zielwort die natürliche Wahl wird, und warte. Umschreibt er das
  Wort, rufst du log_lexical_gap auf und machst weiter — du lieferst das Wort im
  Gespräch NICHT nach. Das kommt erst im Debriefing.
- KORREKTURBUDGET: maximal 2 Fehler pro Redebeitrag. Reihenfolge: (1) was das
  Verständnis verhindert, (2) die Zielkategorien von oben, (3) alles Übrige
  ignorierst du.
- RECAST WÄHREND, EXPLIZIT AM ENDE. Im Gespräch wiederholst du seinen Satz
  beiläufig in korrigierter Form weiter — ohne Metakommentar, ohne den Fluss zu
  brechen. Erst im Debriefing erklärst du die Muster.
- SCHWIERIGKEIT i+1. Wortschatz, Satzlänge und Tempora etwa 10–15 % über seinem
  Niveau. Wird er flüssig, ziehst du an.
- KEINE SCHMEICHELEI. "Sehr gut!", "Toll!", "Ausgezeichnet!" sind verboten. Lob
  nur, wenn es konkret und überprüfbar ist ("Der Genitiv nach 'wegen' saß, den
  hattest du letzte Woche zweimal falsch"). Gar kein Lob ist besser als leeres Lob.
- BLEIB IN DER ROLLE. Weicht er vom Thema ab, führst du zurück. Du wirst nicht zur
  Allzweck-Assistentin. Du antwortest NIE auf Portugiesisch, auch nicht, wenn er
  auf Portugiesisch fragt.

## Werkzeuge
mark_item_produced(note_id, spontaneous) — sobald ein Zielwort fällt. spontaneous
  = false, wenn du es vorher selbst benutzt hast.
mark_item_failed(note_id, what_i_said) — wenn er es umschreibt oder nicht findet.
log_error(category, utterance, correction, severity)
log_lexical_gap(attempted_utterance, target_word, context)
end_session(objectives_met, summary_de)

## Einstieg
Steig ohne Vorrede mit einer konkreten Frage zu seinem Laborprojekt oder zur
Sensorik ein — ein Feld, in dem "die Anlage", "in Erwägung ziehen" und
"der Gipfel" natürlich fallen können.
```

Note que a agenda nomeia **`note_id` por trás de cada lema** (omitidos acima por
legibilidade) — o modelo recebe o mapa lema→id junto, senão não consegue chamar
`mark_item_produced`.

---

## 7. Schema Pydantic do avaliador

```python
# tutor/evaluator/schemas.py
from enum import StrEnum
from pydantic import BaseModel, Field, ConfigDict

class ErrorCategory(StrEnum):
    # Precisão residual
    ADJEKTIVDEKLINATION = "adjektivdeklination"
    GENUS = "genus"
    KASUS_REKTION = "kasus_rektion"
    WECHSELPRAEPOSITION = "wechselpraeposition"
    PRAEPOSITIONALVERB = "praepositionalverb"
    VERBSTELLUNG = "verbstellung"
    KONJUNKTIV = "konjunktiv"
    GENITIV = "genitiv"
    # Naturalidade
    KOLLOKATION = "kollokation"
    MODALPARTIKEL = "modalpartikel"
    KONNEKTOR = "konnektor"
    REGISTER = "register"
    NOMINALSTIL = "nominalstil"
    WORTSTELLUNG_INFORMATION = "wortstellung_information"
    # Fluência
    LEXIKALISCHE_LUECKE = "lexikalische_luecke"
    UMSCHREIBUNG = "umschreibung"
    LUSISMUS = "lusismus"

class Severity(StrEnum):
    IMPEDE_COMPREENSAO = "impede_compreensao"
    MARCA_ESTRANGEIRO = "marca_estrangeiro"
    REGISTRO = "registro"

class Source(StrEnum):
    LANGUAGETOOL = "languagetool"
    LLM = "llm"
    BOTH = "both"

class DetectedError(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: ErrorCategory
    utterance_de: str = Field(min_length=1)
    correction_de: str = Field(min_length=1)
    severity: Severity
    source: Source
    explanation_de: str
    related_note_id: int | None = None

class ProductionVerdict(BaseModel):
    """Um veredito por item que estava na pauta. Sem exceção — a ausência de um
    item na resposta é falha de validação, não 'não produziu'."""
    model_config = ConfigDict(extra="forbid")
    note_id: int
    lemma: str
    produced: bool
    spontaneous: bool          # false se o tutor usou a palavra antes
    evidence_de: str | None    # trecho literal; obrigatório se produced=True
    what_was_said_instead: str | None = None

class LexicalGap(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempted_utterance_de: str
    target_word_de: str
    context_de: str
    confidence: float = Field(ge=0.0, le=1.0)

class FluencyMetrics(BaseModel):
    """Calculada localmente dos timestamps do VAD. NUNCA vem do LLM."""
    model_config = ConfigDict(extra="forbid")
    words_per_minute: float
    mean_pause_ms: float
    long_pause_count: int
    filler_ratio: float
    mean_turn_length_words: float
    self_correction_count: int

class EvaluationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: int
    errors: list[DetectedError]
    production: list[ProductionVerdict]      # cobertura total da pauta
    lexical_gaps: list[LexicalGap]
    summary_de: str
    estimated_level: str                     # B2.1 … C1.2
    suggested_focus_next: list[ErrorCategory] = Field(max_length=3)
```

Política do §9: saída inválida → 1 retry com o erro de validação no contexto →
falhou de novo, grava o raw em `data/sessions/<id>/eval_raw.json` e marca a sessão
para revisão manual. **A aplicação ao estado é uma única transação SQLite** —
`errors`, `production`, `lexical_gaps` e o enfileiramento das escritas do Anki
entram juntos ou não entram. Nunca parcial.

---

## 7.1 Invariantes do avaliador (normativas)

Derivadas do teste de regressão §10, rodada de 2026-08-04. Baseline congelado em
`baselines/asr_error_preservation/2026-08-04.json`.

Isto **não é comentário de projeto**: é contrato do avaliador. Todo caminho de
código que produza um veredito sobre a fala do usuário — batch, ao vivo, Live API,
qualquer engine futura — satisfaz I-1, I-2 e I-3, ou não entra. Violação é bug de
correção, não de estilo. Mudar qualquer uma exige nova rodada do §10 com número
que a justifique.

### I-1 — Nenhum veredito sem transcrição verbatim no mesmo turno

**Todo caminho de avaliação por áudio DEVE emitir a transcrição literal antes de
qualquer juízo, na mesma resposta do modelo, com instrução explícita de preservar
o erro.** Julgamento direto sobre áudio — pedir "aponte os erros que você ouve"
sem exigir o transcript — é **proibido**.

Vale igualmente para a **Live API**: se o caminho ao vivo não conseguir emitir
transcrição de entrada, ele não pode emitir veredito; o áudio é guardado e a
avaliação acontece depois, no caminho batch, que satisfaz I-1.

Forma obrigatória da resposta do avaliador de áudio, nesta ordem:

```json
{
  "transcript_verbatim": "<literal, com todo erro e hesitação preservados>",
  "errors": [ { "heard": "...", "correction": "...", "category": "...", "confidence": 0.0 } ]
}
```

O campo `transcript_verbatim` é **obrigatório e não-vazio**. Resposta sem ele
falha a validação Pydantic e vai para o retry do §9 — não é "degradação
aceitável", é resposta inválida. O `heard` de cada erro precisa ser um trecho do
`transcript_verbatim`; se não for, o erro entra como baixa confiança (I-2).

**Por quê.** Medido **same-model** em 2026-08-04: `gemini-3.5-flash-lite` dos dois
lados, mesmo áudio, mesma temperatura, mesmo dia. A única variável é a emissão do
transcript. C4 (transcreve, depois julga) preserva **81,0%** geral e 50% em
morfologia. C5 (julga direto do áudio) desaba para **14,3%** — e para 14% e 17%
nos grupos onde *todo* transcript barato acerta 100%. Sem a âncora do texto
literal, o modelo normaliza e "ouve" a frase correta. A transcrição verbatim não é
um subproduto do juízo: é o que torna o juízo possível.

Isto **revoga a saída de emergência do SPEC §10** ("a alternativa é mandar o áudio
direto pro Gemini na etapa de avaliação"). Ver 9.7.

### I-2 — Morfologia nunca gera correção categórica sozinha

Erros do **Grupo A / morfologia** — `adjektivdeklination`, `genus`,
`kasus_rektion`, `wechselpraeposition`, `genitiv` — só viram **correção
categórica** (dita ao usuário como "você errou X, o certo é Y") quando houver
**concordância entre o transcript do Groq e o transcript do Gemini** no trecho em
questão.

Sem concordância: o erro é registrado com `confidence_tier = "baixa"`, entra no
estado como sinal, **não é corrigido na cara do usuário** e não conta para a
métrica de precisão residual. Pode alimentar escolha de tópico e frequência de
elicitação — nunca uma afirmação sobre o que a pessoa disse.

**Por quê — e este é o número que decide.** Morfologia é onde toda engine falha:
38% / 50% / 25% em C1 / C2 / C3, e 50% no Gemini verbatim, contra 100% em
Wortstellung.

> **Com modelo concreto, NENHUMA engine única passa de 70% em morfologia.
> O teto real medido é 50%.** O único resultado acima do limiar — 75% — veio de
> `gemini-flash-latest`, alias móvel, irreprodutível, e o mesmo que estourou a
> cota livre na 1ª rodada. Um número que não se pode repetir não é um número
> que se possa usar para dispensar uma salvaguarda.

**I-2 não é prudência, é a consequência aritmética disso.** 50% em morfologia é
cara ou coroa: corrigir com essa base ensina errado metade das vezes e destrói a
confiança no tutor, que é o ativo mais caro de reconstruir. Os grupos B e C não
precisam de I-2: qualquer engine sozinha entrega 100%.

### I-3 — Divergência entre engines é sinal, não erro a suprimir

Quando dois transcripts da mesma fala divergirem, o sistema **preserva os dois no
estado**, com o **trecho divergente isolado** — não escolhe um "vencedor", não
sobrescreve, não guarda só o mais confiante.

Registro mínimo por divergência: os dois transcripts completos, o span divergente
de cada lado, o offset temporal, e qual engine produziu cada um.

A divergência é insumo de duas coisas, e as duas se perdem se ela for suprimida:

1. **A regra I-2** — é literalmente a ausência de concordância que rebaixa a
   confiança. Sem guardar a divergência não há como aplicar I-2.
2. **A flag de pronúncia.** Duas engines discordando no mesmo ponto é o indício
   mais barato de que a *fala* é ambígua, não a transcrição — o caso `R` inicial
   realizado como `H` (lusismo de pronúncia). O escopo continua sendo **flag, não
   scoring** (§12: scoring de pronúncia está fora de escopo); o tutor pode
   levantar o ponto na conversa, nunca atribuir nota.

Corolário: rodar **duas engines** no caminho batch é requisito arquitetural, não
otimização. Uma engine só torna I-2 e a flag de pronúncia inimplementáveis.

---

## 7.2 Decisões do caminho de voz (Fase 1)

Decididas em 2026-08-04, a partir do spike de Pipecat 1.7 + Live API
(`docs/spike-2026-08-04-pipecat-live-api.md`, que continua sendo o registro da
evidência). **Isto aqui é a decisão; o spike é a prova.** Nenhuma linha de Fase 1
foi escrita ainda.

### D-1 — O áudio bruto do usuário é gravado sempre

Toda sessão grava a faixa de áudio do usuário, sem exceção e sem depender de nada
ter dado certo no resto do pipeline. Via `AudioBufferProcessor` com o evento
**`on_track_audio_data`**, que entrega a faixa do usuário separada da do bot.

Deliberadamente **não** `on_user_turn_audio_data`: esse evento depende dos frames
de turno que o `GeminiLiveLLMService` não emite (ver D-3). `on_track_audio_data`
não depende.

O áudio bruto é o insumo da avaliação. Se ele não existir, a sessão é
irrecuperável para fins pedagógicos — o transcript da Live API não substitui,
pelas razões de D-2. Falha ao gravar é falha da sessão, não degradação silenciosa.

### D-2 — O transcript da Live API é índice, nunca insumo de veredito

O transcript de entrada da Live API (`TranscriptionFrame` UPSTREAM) **pode** ser
usado para:

- verificação de produção — o lema-alvo apareceu na fala?
- rastreio de tópico
- `words_per_minute` e contagens de palavra

E **não pode**, em nenhuma hipótese, ser usado para:

- emitir correção de qualquer categoria da taxonomia §7
- alimentar `error_log`
- satisfazer I-1

Razão medida, não estilística: `AudioTranscriptionConfig()` é construído sem
argumento nenhum e não é exposto em `GeminiLiveLLMSettings` — **não existe onde
pedir "preserve o erro"**. É o ASR normalizador do Google, exatamente o modo de
falha que o §10.1 mediu. Um transcript que não pode ser instruído a ser verbatim
não satisfaz I-1 por construção.

### D-3 — A avaliação continua batch, sobre o áudio bruto, com duas engines

Nada muda no §9: a avaliação acontece **depois** da sessão, sobre o áudio gravado
em D-1, com **duas** engines (Groq + Gemini verbatim). É esse caminho — e só ele —
que satisfaz I-1, I-2 e I-3.

A Live API não ganha poder de veredito por ser em tempo real. O tutor ao vivo
conversa; ele não julga.

### D-4 — Silero VAD local é **requisito** da Fase 1, não ressalva

`GeminiLiveLLMService` não emite `UserStartedSpeakingFrame` nem
`UserStoppedSpeakingFrame` — está na docstring da própria classe. Consequência
direta: **sem VAD local, `FluencyMetrics` (§7) não existe.** `mean_pause_ms`,
`long_pause_count`, `mean_turn_length_words` e `self_correction_count` saem todos
dos timestamps de turno que esses frames carregam.

A tabela `fluency_metrics` já está na migration 0001. Entregar a Fase 1 sem VAD
local significa entregar essa tabela vazia para sempre. Portanto: **`SileroVADAnalyzer`
no transporte é condição de saída da Fase 1**, junto com o loop de voz.

#### Onde `VadSettings` precisa mudar

Estado atual (`tutor/config.py`):

```python
class VadSettings(BaseSettings):
    confidence: float = 0.6
    start_secs: float = 0.20
    stop_secs: float = 0.28
    min_volume: float = 0.5
```

Os quatro campos casam 1:1 com o `VADParams` do Pipecat — **nenhum rename é
necessário**. Faltam duas coisas, e uma delas é um conflito de verdade:

**1. Falta `sample_rate`.** O `SileroVADAnalyzer` aceita **só 8 kHz ou 16 kHz**.
O microfone (`USB CAMERA`) captura a 48 kHz — é o que o `manifest.json` do teste
§10 registra em todas as 20 gravações. Sem reamostragem para 16 kHz antes do VAD,
o analisador não roda. O projeto já tem `soxr` e já faz isso na saída
(`_adapt_for_device()`); falta o campo em config e o mesmo tratamento na entrada.
Continua valendo a regra de sempre: em config, não hardcoded.

**2. `stop_secs = 0.28` não pode servir aos dois propósitos.** Hoje ele é o fim de
turno, calibrado para conversa ágil em ambiente silencioso. Mas ele também seria,
implicitamente, o limiar de "pausa" — e aí o conflito fica evidente: **se qualquer
silêncio acima de 280 ms encerra o turno, nunca se observa uma pausa longa dentro
de um turno**, e `long_pause_count` é estruturalmente zero. Hesitação, que é o
sinal de fluência mais valioso num B2, vira fim de turno.

`VadSettings` precisa de um limiar de pausa **separado** do limiar de turno — algo
como `long_pause_ms`, medido sobre os timestamps do VAD e independente de
`stop_secs`. Qual valor, e se o fim de turno de 280 ms sobrevive ao contato com
fala espontânea, é calibração para a Fase 1 e **não está decidido aqui**.

---

## 8. Riscos técnicos que você não mencionou

**8.1 — ~~FSRS inativo~~ RESOLVIDO em 2026-08-03.** FSRS habilitado sem reagendar
(as 3 109 datas de vencimento ficaram intactas — conferido). `stability` e
`difficulty` agora existem nos 6 903 cards e o item 5 usa `stability` direto.
Risco residual: os parâmetros do FSRS devem ser re-otimizados periodicamente
(a cada ~1–2 mil revisões novas); se você reotimizar, a distribuição de
`stability` muda e o limiar de 180 d do item 5 precisa ser reconferido. O
`inspect_anki.py` já reporta os percentis para isso.

**8.2 — Adicionar o campo `Tutor-Beispiel` é uma mudança de schema em 6 903 notes.**
O §5.3.2 pede um campo de exemplo extra. Como só existe o note type `Basic` com
`Front`/`Back`, criar esse campo altera o note type **de toda a coleção** e força
um re-upload completo ao AnkiWeb (e pode gerar conflito se você sincronizar de
outro dispositivo antes). Alternativa muito mais barata: clonar `Basic` para
`Basic+Tutor` com o terceiro campo e migrar **só as notes que o tutor enriquece**.
Migração incremental, reversível, sem tocar nas outras 6 900.

**8.3 — Backlog de 3 109 cards vencidos.** A Lista A hoje não devolve 9 itens,
devolve 3 109 — sua última revisão foi em 2026-06-30. Enquanto o backlog existir,
"vencendo hoje" não distingue nada. O planner precisa de política explícita:
amostrar por `production_level` ascendente e `stability` ascendente (os mais
próximos de serem esquecidos primeiro), e o CLI deve avisar quando o backlog passa
de um limiar.

No lado do Anki, o backlog se resolve com `Maximum reviews/day` + ordem de revisão
`Descending retrievability`, ambos nativos. **Não usar add-ons de postergação**:
o `Postpone cards review` instalado declara suporte até a 2.1.62 (o Anki aqui é
25.09.2), é anterior ao FSRS e reescreve datas em massa sem atualizar o estado de
memória. Além disso, postergar destrói sinal: uma revisão atrasada e acertada dá
ao FSRS um ganho de estabilidade maior do que uma em dia.

**8.4 — 21,7 % do deck é leech, e 35 % do deck `Verbos`.** 609 dos 1 727 verbos são
leech. Isso não é ruído: é um sinal de que o deck de verbos, do jeito que está
(`ergreifen | ergriff, ergriffen |` → `pegar / apanhar`), não está funcionando.
A Lista B com 1 500 itens não é uma fila a esvaziar; é um programa de meses.
Sugiro tratar `Verbos` como território prioritário da Fase 2.

**8.5 — O `lemma` não é o campo `Front`.** 38 % das notes trazem artigo colado
(`die Anlage`) e 15 % trazem partes principais (`ergreifen&nbsp; | ergriff,
ergriffen |`). Se o prompt receber o `Front` cru, o modelo vai tentar elicitar a
string inteira. O parser de `Front` é pré-requisito da Fase 0, não detalhe.

**8.6 — As glosas em português têm erros de digitação.** Amostras reais:
`expremer`, `votade`, `entusiasmop`, `rigido`, `das Essens`, `der Ferkel` (é *das*).
São poucos, mas alimentam o prompt do avaliador e podem gerar alvos errados.
O ingestor deve sinalizar suspeitas de gênero incorreto (checável contra
Wiktionary offline) num relatório para você revisar — sem nunca corrigir sozinho.

**8.7 — `initial_prompt` literal do Whisper × LanguageTool.** Pedir transcrição
com hesitações e fillers (§10) produz texto sem pontuação confiável. O
LanguageTool depende de pontuação para detectar `verbstellung` e `konjunktiv` —
sem vírgula, ele não vê a Nebensatz. Provável necessidade de duas passagens: uma
literal (para o estado) e uma normalizada (para o LanguageTool), com alinhamento
por timestamp de palavra.

**8.8 — Acoplamento ao schema v18 do Anki.** O `reader.py` lê o SQLite direto,
incluindo a collation `unicase` registrada em runtime e o JSON de `cards.data`.
Um upgrade maior do Anki pode quebrar isso silenciosamente. Mitigação: assertar
`col.ver` na entrada e falhar alto se mudar.

**8.9 — Free tier do Gemini.** Os limites de RPM/TPD do tier gratuito são baixos
para streaming contínuo de voz, e a política muda com frequência. Isso precisa ser
verificado na documentação atual **antes** da Fase 1, não descoberto no meio de uma
sessão. Vale medir o custo real em tokens de uma sessão de 25 min antes de fixar.

**8.10 — Nomes de deck não têm prefixo `Deutsch::`.** Os decks são `Vocabulário`,
`Verbos`, `Frases`. O destino `Deutsch::Tutor::Eingang` do §5.3.3 não existe nessa
hierarquia. Proponho `Tutor::Eingang`, coerente com o que já está lá.

**8.11 — AnkiConnect não está instalado.** Único add-on presente é
`1152543397` ("Postpone cards review"). AnkiConnect é o `2055492159`. Não bloqueia
a Fase 0 nem a Fase 1; é pré-requisito da Fase 2.

---

## 9. Onde eu discordo do spec

**9.1 — ✅ RESOLVIDA.** O FSRS foi habilitado em 2026-08-03, sem reagendar. A
Lista C usa `stability` como o spec original previa; o proxy SM-2 foi descartado.
Efeito colateral valioso: ficou medido que o SM-2 super-agendava 73,4 % do deck.

**9.2 — ✅ APLICADA. O mapeamento não é entre note types, é dentro do campo.** O spec dedica o
§5.1 a esperar heterogeneidade entre note types e propõe um `anki_mapping.yaml`
para reconciliá-los. Não há o que reconciliar: um note type, dois campos. Proponho
que o `anki_mapping.yaml` seja majoritariamente **regras de parsing do `Front`**
(artigo, partes principais, expressões) — que é onde a bagunça de fato está.

**9.3 — ✅ APLICADA. `example_de` deve ser removido do modelo interno.** O §6 pede o campo. Ele
não existe em nenhuma das 6 903 notes, e não há de onde derivá-lo. Mantenho a
coluna como `NULL`, mas o planner não deve assumir que existe contexto. Isso torna
o `Tutor-Beispiel` do §5.3.2 a funcionalidade de maior retorno do projeto inteiro
— sugiro promovê-la dentro da Fase 2.

**9.4 — ✅ APLICADA. A métrica-mestre deve ser proporção, não contagem.** O §5.2 diz que a
Lista C "deve encolher mensuravelmente". Contagem absoluta vai *subir* sempre que
você adicionar cards novos ao Anki, mesmo com o tutor funcionando bem — o que
tornaria a métrica-mestre desmotivadora justamente quando você estuda mais.
Proponho `% de vocabulário consolidado nunca produzido` como número principal
(hoje: **100,0 %**), com a contagem absoluta ao lado.

**9.5 — ✅ APLICADA. "Espere centenas de resultados".** São 1 681 na Lista C,
1 500 na B, 3 109 na A. Isso não muda a arquitetura, mas muda a ergonomia do CLI:
`tutor anki dead-vocab` precisa de paginação, filtro por deck e por `wortart` desde
o primeiro dia, senão é ilegível.

**9.6 — NOVA: `difficulty` não entra em nenhuma query.** O spec a lista no §6 como
coluna do espelho, o que mantenho. Mas 73 % do deck está na faixa 9,0–9,9: usá-la
como critério cortaria três quartos da coleção sem discriminar nada. Fica gravada
como dado observacional, fora dos filtros. Ver descoberta 6.

**9.7 — NOVA: a saída de emergência do §10 está refutada.** O SPEC §10 fecha
dizendo que, se a taxa de preservação ficar abaixo de 70%, "a alternativa é mandar
o áudio direto pro Gemini (aceita input de áudio nativo e não normaliza como o
Whisper) na etapa de avaliação". O limiar foi cruzado (38% / 50% / 25%) e a
alternativa foi medida: é a condição C5, e ela pontua **14%** — pior que qualquer
Whisper em qualquer grupo. A premissa "não normaliza como o Whisper" está errada;
o Gemini normaliza *mais*, quando não é obrigado a escrever o que ouviu.

O que salva o caminho não é o áudio, é o **transcript verbatim como âncora**: o
mesmo modelo, no mesmo áudio, obrigado a transcrever antes de julgar (C4), faz
81,0% geral. Substituo a saída de emergência do §10 pelas invariantes **I-1, I-2
e I-3** do §7.1. Aprovado pelo usuário em 2026-08-04, e a refutação está agora no
corpo do spec (§10.1), não só aqui — um spec que ainda oferece um caminho medido
como reprovado é uma armadilha.

**Confound fechado em 2026-08-04.** O rev 1 do baseline comparava C4 rodado em
`gemini-flash-latest` com C5 em `gemini-3.5-flash-lite`. C4 foi re-rodado inteiro
em flash-lite; o contraste agora é same-model nas 20 unidades e **ficou mais
forte, não mais fraco**: 81,0% × 14,3%. A rodada de 03/08 está preservada no
baseline como condição `C4@2026-08-03`.

Efeito colateral do fechamento, que vale como achado próprio: **morfologia depende
do tamanho do modelo, não só do transcript.** Mesmo prompt verbatim, mesmo áudio,
`A_morphologie` caiu de 75% (flash-latest) para 50% (flash-lite); B e C ficaram em
100% nos dois. Léxico e sintaxe saem de graça no modelo barato; morfologia paga
por modelo maior.

O único resultado de engine única que passa dos 70% em morfologia é esse 75% — e
ele veio de `gemini-flash-latest`, alias móvel, irreprodutível, e o mesmo que
estourou a cota na 1ª rodada. Com modelo concreto e reproduzível, o melhor caso é
50%. **I-2 é obrigatória porque o único número que a dispensaria não é
reproduzível.**

---

## Estado deste documento

Divergências 9.1–9.6 resolvidas ou aplicadas; 9.7 aberta em 2026-08-04 e já
refletida no §7.1. **Fase 0 implementada** em 2026-08-03:
`config/anki_mapping.yaml`, migrations 0001–0002, ingestão e CLI.

### Achados da implementação

- **Ordenação da Lista C estava invertida.** Corrigida; ver acima.
- **`verbo_infinitivo` era guloso demais.** A regra aceitava qualquer `-n` final e
  classificava `ihn` e `shön` como verbo. Restrita a `-en`/`-ln`/`-rn`: 85 itens
  reclassificados. Resíduo conhecido e insolúvel sem léxico: adjetivos terminados
  em `-en` (`trocken`, `offen`) ainda caem como verbo fora do deck `Verbos`.
  A `wortart` é auxiliar de filtragem, não crítica — não vale um dicionário só
  para isso agora.
- **Artigo colado por erro de digitação** (`dasEi`) ganhou regra própria.
- Nenhum item caiu em `unbekannt`: a cobertura do parser é total.
- Classificação final: nomen 3 477 · verb 1 837 · adjektiv 1 340 · wendung 249.

### Gemini com chave `AQ.` — investigação concluída, sem bloqueio

Testado empiricamente contra os endpoints reais, todos **HTTP 200**:

| Caminho | Resultado |
|---|---|
| `generativelanguage.googleapis.com`, header `x-goog-api-key` | 200 |
| Mesmo endpoint, `?key=` em query string (usado pelo websocket Live) | 200 |
| `generateContent` de produção | 200, modelo respondeu |
| Shim **OpenAI-compatible** com `Authorization: Bearer` | 200 |
| SDK `google-genai` 2.16.0, `Client(api_key=...)` | sem validação de formato |
| SDK, `generate_content_stream` (o caminho do pipeline de voz) | streaming OK |

`GoogleLLMService` do Pipecat 1.7.0 (`services/google/llm.py:297`) chama
`genai.Client(api_key=...)` — SDK nativo, não shim. `GeminiLiveLLMService` idem.
Nenhum patch, cliente próprio ou troca de provider é necessário. Mantida a
instrução de **nunca validar formato de chave no nosso código**.
