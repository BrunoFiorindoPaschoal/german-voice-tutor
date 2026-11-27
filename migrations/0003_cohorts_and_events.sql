-- Fase 0, fechamento (2026-08-04). Decisões D2, D3 e D4.4.
--
-- Três mudanças, nesta ordem de importância:
--   1. Coorte congelada: a Lista C deixa de ser recalculada e passa a ser
--      medida contra um t0 imutável. Recalculada -> fixa é impossível depois
--      (a `stability` de uma data passada não é reconstruível), então o t0
--      custa esta migration hoje ou não existe nunca.
--   2. `production_events`: log de eventos, criado ANTES de haver evento.
--      Evento não registrado não volta.
--   3. `production_state` deixa de ser tabela e vira VIEW derivada dos eventos.
--      Deixa de existir uma fonte de verdade paralela que possa divergir do log.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------- coortes
CREATE TABLE cohorts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,      -- '2026-08-04'
    frozen_at   TEXT    NOT NULL,
    sync_run_id INTEGER,                      -- de qual espelho saiu
    definition  TEXT    NOT NULL,             -- JSON dos limiares usados
    note        TEXT
);

-- Sem FK para `anki_notes` DE PROPÓSITO: o espelho é descartável e é
-- reconstruído inteiro a cada sync. A coorte tem que sobreviver a isso.
CREATE TABLE cohort_members (
    cohort_id     INTEGER NOT NULL REFERENCES cohorts(id),
    note_id       INTEGER NOT NULL,

    -- Snapshot em t0. NADA no código escreve nestas colunas depois do freeze:
    -- é isso que faz reotimização do FSRS não mexer na coorte.
    lemma_t0      TEXT    NOT NULL,
    artikel_t0    TEXT,
    wortart_t0    TEXT    NOT NULL,
    deck_t0       TEXT    NOT NULL,
    stability_t0  REAL,
    note_created  TEXT,                       -- note_id é epoch ms

    excluded_reason TEXT,                     -- NULL = está na coorte
    withdrawn_at    TEXT,                     -- sumiu do Anki depois do freeze

    PRIMARY KEY (cohort_id, note_id)
);
CREATE INDEX idx_cohort_active ON cohort_members(cohort_id, excluded_reason);

-- ------------------------------------------------------- eventos de produção
-- Criada ANTES de existir evento, de propósito (D3). A regra de "está vivo"
-- é função configurável sobre esta tabela, em `queries.py` + `Thresholds`,
-- e NÃO está congelada aqui: o limiar se calibra na Fase 1 com dado real.
CREATE TABLE production_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id     INTEGER NOT NULL,
    session_id  INTEGER REFERENCES sessions(id),
    occurred_at TEXT    NOT NULL,
    event_type  TEXT    NOT NULL
        CHECK (event_type IN ('produced', 'targeted', 'failed')),
    mode        TEXT
        CHECK (mode IS NULL OR mode IN ('free', 'elicited')),
    evidence_de TEXT,

    -- Afirmar produção sem trecho literal é afirmação sem prova. Mesma
    -- disciplina de I-1: o veredito não existe sem a evidência ao lado.
    CHECK (event_type <> 'produced'
           OR (mode IS NOT NULL AND evidence_de IS NOT NULL AND evidence_de <> ''))
);
CREATE INDEX idx_prodev_note    ON production_events(note_id, event_type);
CREATE INDEX idx_prodev_session ON production_events(session_id);

-- ------------------------------------------- production_state: tabela -> view
-- A tabela original só tinha contadores e nenhuma ligação com `sessions`, o
-- que tornava "em quantas sessões distintas?" impossível de responder.
-- Estava zerada em 2026-08-04 (6.903 linhas, todas com contador 0): nada se
-- perde ao trocar por uma view.
DROP TABLE production_state;

CREATE VIEW production_state AS
SELECT
    note_id,
    SUM(event_type = 'produced' AND mode = 'free')      AS times_produced_spontaneously,
    SUM(event_type = 'produced' AND mode = 'elicited')  AS times_produced_prompted,
    SUM(event_type = 'failed')                          AS times_failed_to_produce,
    SUM(event_type = 'targeted')                        AS times_targeted,
    COUNT(DISTINCT CASE WHEN event_type = 'produced' AND mode = 'free'
                        THEN session_id END)            AS distinct_sessions_free,
    COUNT(DISTINCT CASE WHEN event_type = 'produced'
                        THEN session_id END)            AS distinct_sessions_any,
    MIN(CASE WHEN event_type = 'produced' THEN occurred_at END) AS first_produced_at,
    MAX(CASE WHEN event_type = 'produced' THEN occurred_at END) AS last_produced_at,
    MAX(CASE WHEN event_type = 'targeted' THEN occurred_at END) AS last_targeted_at,
    -- Nível permissivo por ora: uma produção livre = nível 1, teto 5.
    -- É o começo permissivo do D3, não a regra final.
    MIN(5, SUM(event_type = 'produced' AND mode = 'free'))      AS production_level
FROM production_events
GROUP BY note_id;

-- --------------------------------------------------------- quarentena de lema
-- `elicitable` DERIVADA, nunca marcação permanente (D4.4).
-- A flag vale enquanto o lema no espelho for IGUAL ao gravado aqui. Quando o
-- lema for corrigido no Anki, `lemma_at_flag <> anki_notes.lemma` e a flag
-- evapora sozinha, sem ninguém precisar lembrar de limpar a tabela.
--
-- Não é validação morfológica: não existe validação morfológica possível sem
-- léxico externo (medido — usar o próprio deck como léxico acerta 0 dos 8 e
-- produz 35 falsos positivos). É uma lista de casos conhecidos com
-- auto-expiração, e é honesta quanto a isso.
CREATE TABLE lemma_quarantine (
    note_id       INTEGER PRIMARY KEY,
    lemma_at_flag TEXT NOT NULL,
    reason        TEXT NOT NULL,
    suggested     TEXT,                       -- correção a aplicar no Anki à mão
    created_at    TEXT NOT NULL
);
