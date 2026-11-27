-- Fase 1, F1.3/F1.4. Segmentos de fala do Silero VAD local.
--
-- Tabela separada de `session_turns` de propósito: um turno de conversa pode
-- conter vários segmentos de fala (é exatamente isso que uma hesitação é), e
-- colapsar os dois tornaria `long_pause_count` impossível de calcular — que é
-- o mesmo erro que juntar `stop_secs` com `long_pause_ms` cometeria.
--
-- Estes limites são também o que o F1.5 usa para **cortar o áudio** em pedaços
-- de poucos segundos antes de mandar para as duas engines. Alinhar dois
-- transcripts de 8 s é tratável; de 10 min não é (R3).

PRAGMA foreign_keys = ON;

CREATE TABLE vad_segments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    idx         INTEGER NOT NULL,

    -- JÁ DESCONTADOS de `start_secs` e `stop_secs`. O `timestamp` do frame é o
    -- instante em que o VAD DECIDIU, não em que a fala começou ou terminou: o
    -- VAD confirma início após `start_secs` de fala e fim após `stop_secs` de
    -- silêncio. Sem o desconto, toda pausa medida sai deslocada em
    -- `start_secs + stop_secs` (~480 ms na config atual) — contra um limiar de
    -- 700 ms, é a diferença entre contar e não contar quase toda hesitação.
    t_start_ms  INTEGER NOT NULL CHECK (t_start_ms >= 0),
    t_end_ms    INTEGER NOT NULL,

    -- Os descontos aplicados, gravados por segmento. Sem isto, recalibrar
    -- `start_secs`/`stop_secs` depois invalidaria silenciosamente as sessões
    -- antigas em vez de permitir reprocessá-las.
    start_secs  REAL,
    stop_secs   REAL,

    UNIQUE (session_id, idx),
    CHECK (t_end_ms >= t_start_ms)
);
CREATE INDEX idx_vadseg_session ON vad_segments(session_id, idx);

-- ------------------------------------------------- fluency_metrics (ALTER)
-- Os dois denominadores do WPM, explícitos. `words_per_minute` é sobre TEMPO
-- DE FALA (soma dos segmentos de VAD), que é a métrica de fluência; o WPM sobre
-- tempo de parede é outra coisa e não pode se passar por esta — numa sessão com
-- muita escuta ele mede quanto o tutor falou, não quanto Bruno é fluente.
ALTER TABLE fluency_metrics ADD COLUMN speech_time_s REAL;
ALTER TABLE fluency_metrics ADD COLUMN wall_time_s   REAL;
ALTER TABLE fluency_metrics ADD COLUMN words_total   INTEGER;
ALTER TABLE fluency_metrics ADD COLUMN wpm_wall_clock REAL;
