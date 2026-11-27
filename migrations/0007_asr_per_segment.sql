-- Fase 1, F1.5. Transcrição POR SEGMENTO de VAD, não por sessão.
--
-- A 0004 criou `asr_transcripts` com `UNIQUE (session_id, config_label)`: uma
-- transcrição por sessão por config. Isso era coerente com o teste do §10, em
-- que cada arquivo era uma frase. Não é coerente com o F1.5, que exige duas
-- engines **por segmento**: alinhar dois transcripts de 8 s é tratável, de
-- 10 min não é (R3), e é o alinhamento que dá erro ↔ região de áudio.
--
-- SQLite não remove constraint com ALTER, então a tabela é recriada. Os dados
-- existentes migram com `segment_idx = -1`, que significa "sessão inteira":
-- `asr_transcripts` está vazia hoje, mas a migration não pode depender disso.
--
-- `segment_idx` NÃO é FK para `vad_segments(idx)` porque a coluna referenciada
-- não é única sozinha (a unicidade lá é `(session_id, idx)`), e o SQLite exige
-- unicidade no alvo. A integridade fica na aplicação, que só corta o áudio a
-- partir das linhas de `vad_segments` da própria sessão.

PRAGMA foreign_keys = OFF;

CREATE TABLE asr_transcripts_novo (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   INTEGER NOT NULL REFERENCES sessions(id),

    -- Segmento de VAD que este transcript cobre. -1 = sessão inteira, que é o
    -- que as linhas herdadas do §10 significam.
    segment_idx  INTEGER NOT NULL DEFAULT -1,

    engine       TEXT    NOT NULL
        CHECK (engine IN ('groq', 'gemini', 'faster_whisper')),
    -- Rótulo da condição do baseline §10. Sem ele não dá para comparar uma
    -- rodada de sessão contra `baselines/asr_error_preservation/2026-08-04.json`.
    config_label TEXT    NOT NULL,
    -- Id EXATO do modelo, nunca alias. `-latest` produziu o 75% irreprodutível
    -- do C4 e está proibido em rodada de baseline.
    model        TEXT    NOT NULL,
    -- I-1: transcrição verbatim, com todo erro preservado. Não-vazia por CHECK.
    text         TEXT    NOT NULL CHECK (text <> ''),
    audio_path   TEXT    NOT NULL,
    raw          TEXT,

    -- A C3 (`faster_whisper`) é fallback de DISPONIBILIDADE, não de qualidade.
    -- Sem esta marca o avaliador pode achar que leu C2 tendo lido C3 — e a
    -- diferença medida em morfologia é 50% contra 25%.
    is_fallback  INTEGER NOT NULL DEFAULT 0 CHECK (is_fallback IN (0, 1)),

    created_at   TEXT    NOT NULL,
    UNIQUE (session_id, segment_idx, config_label)
);

INSERT INTO asr_transcripts_novo
    (id, session_id, segment_idx, engine, config_label, model, text,
     audio_path, raw, is_fallback, created_at)
SELECT id, session_id, -1, engine, config_label, model, text,
       audio_path, raw, 0, created_at
FROM asr_transcripts;

DROP TABLE asr_transcripts;
ALTER TABLE asr_transcripts_novo RENAME TO asr_transcripts;

CREATE INDEX idx_asr_session ON asr_transcripts(session_id, segment_idx);

-- ------------------------------------------------------- asr_divergences
-- A divergência agora é sempre dentro de UM segmento: é o que torna o trecho
-- isolado interpretável. Sem a coluna, duas divergências de segmentos
-- diferentes ficariam indistinguíveis na listagem do `session divergences`.
ALTER TABLE asr_divergences ADD COLUMN segment_idx INTEGER NOT NULL DEFAULT -1;

PRAGMA foreign_keys = ON;
