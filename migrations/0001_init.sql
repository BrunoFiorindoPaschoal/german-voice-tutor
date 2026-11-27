-- Fase 0 — estado local do tutor.
-- Ver ARCHITECTURE.md item 3 para as justificativas.
-- Regra invariante: NENHUMA coluna de agendamento é escrita pelo tutor.
-- `anki_notes` é espelho descartável; tudo o mais é fonte de verdade nossa.

PRAGMA foreign_keys = ON;

-- ------------------------------------------------------------------ espelho
CREATE TABLE anki_notes (
    note_id         INTEGER PRIMARY KEY,
    card_id         INTEGER NOT NULL,
    note_type       TEXT    NOT NULL,
    deck            TEXT    NOT NULL,
    tags            TEXT    NOT NULL DEFAULT '',

    front_raw       TEXT    NOT NULL,
    back_raw        TEXT    NOT NULL,
    front_norm      TEXT    NOT NULL,
    lemma           TEXT    NOT NULL,
    artikel         TEXT,
    wortart         TEXT    NOT NULL,
    principal_parts TEXT,
    gloss_pt        TEXT    NOT NULL,
    example_de      TEXT,                       -- sempre NULL hoje (ARCH §9.3)
    parse_rule      TEXT    NOT NULL,           -- regra que casou, para auditoria

    -- agendamento: SOMENTE LEITURA, espelhado do Anki
    stability       REAL,                       -- FSRS: dias até R=90%
    difficulty      REAL,                       -- FSRS 1-10; observacional
    ivl             INTEGER NOT NULL DEFAULT 0,
    ease_factor     INTEGER NOT NULL DEFAULT 0,
    due             INTEGER,
    reps            INTEGER NOT NULL DEFAULT 0,
    lapses          INTEGER NOT NULL DEFAULT 0,
    queue           INTEGER NOT NULL DEFAULT 0,
    card_type       INTEGER NOT NULL DEFAULT 0,
    is_leech        INTEGER NOT NULL DEFAULT 0,

    content_hash    TEXT    NOT NULL,           -- sha256 do texto normalizado
    synced_at       TEXT    NOT NULL
);
CREATE INDEX idx_notes_due    ON anki_notes(queue, due);
CREATE INDEX idx_notes_leech  ON anki_notes(is_leech) WHERE is_leech = 1;
CREATE INDEX idx_notes_consol ON anki_notes(stability, lapses);
CREATE INDEX idx_notes_lemma  ON anki_notes(lemma);
CREATE INDEX idx_notes_deck   ON anki_notes(deck);

-- Metadados de cada sincronização, para saber quando o espelho envelheceu.
CREATE TABLE sync_runs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at     TEXT NOT NULL,
    finished_at    TEXT,
    collection_sha TEXT,
    notes_seen     INTEGER,
    notes_upserted INTEGER,
    notes_removed  INTEGER,
    fsrs_active    INTEGER,
    error          TEXT
);

-- ------------------------------------------------------------ estado do tutor
-- Sobrevive a um rebuild completo de anki_notes. Sem FK, de propósito.
CREATE TABLE production_state (
    note_id INTEGER PRIMARY KEY,
    times_produced_spontaneously INTEGER NOT NULL DEFAULT 0,
    times_produced_prompted      INTEGER NOT NULL DEFAULT 0,
    times_failed_to_produce      INTEGER NOT NULL DEFAULT 0,
    times_targeted               INTEGER NOT NULL DEFAULT 0,
    first_produced_at TEXT,
    last_produced_at  TEXT,
    last_targeted_at  TEXT,
    production_level  INTEGER NOT NULL DEFAULT 0
        CHECK (production_level BETWEEN 0 AND 5)
);

CREATE TABLE sessions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at      TEXT NOT NULL,
    duration_s      INTEGER,
    topic           TEXT,
    agenda          TEXT NOT NULL,
    transcript_path TEXT,
    audio_path      TEXT,
    outcome         TEXT,
    evaluated_at    TEXT
);

CREATE TABLE error_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id    INTEGER NOT NULL REFERENCES sessions(id),
    category      TEXT NOT NULL,
    utterance_de  TEXT NOT NULL,
    correction_de TEXT NOT NULL,
    severity      TEXT NOT NULL
        CHECK (severity IN ('impede_compreensao','marca_estrangeiro','registro')),
    source        TEXT NOT NULL
        CHECK (source IN ('languagetool','llm','both')),
    related_note_id INTEGER,
    created_at    TEXT NOT NULL
);
CREATE INDEX idx_errors_cat ON error_log(category, created_at);

CREATE TABLE error_patterns (
    category         TEXT PRIMARY KEY,
    count_30d        INTEGER NOT NULL DEFAULT 0,
    count_prev_30d   INTEGER NOT NULL DEFAULT 0,
    trend            TEXT,
    last_targeted_at TEXT,
    refreshed_at     TEXT NOT NULL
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
    session_id             INTEGER PRIMARY KEY REFERENCES sessions(id),
    words_per_minute       REAL,
    mean_pause_ms          REAL,
    long_pause_count       INTEGER,
    filler_ratio           REAL,
    mean_turn_length_words REAL,
    self_correction_count  INTEGER
);

CREATE TABLE pending_anki_writes (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    op_type        TEXT NOT NULL
        CHECK (op_type IN ('add_tag','remove_tag','append_example','create_note')),
    target_note_id INTEGER,
    payload        TEXT NOT NULL,
    idem_key       TEXT NOT NULL UNIQUE,
    created_at     TEXT NOT NULL,
    applied_at     TEXT,
    attempts       INTEGER NOT NULL DEFAULT 0,
    error          TEXT
);

CREATE TABLE profile (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
