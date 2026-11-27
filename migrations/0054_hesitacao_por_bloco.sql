-- 0054 — Fase 7, bloco 2.3. `hesitation_metrics` ganha granularidade de bloco.
--
-- Até aqui `hesitation_metrics` tinha `session_id` como PK só — uma linha por
-- sessão, a sessão inteira como uma janela única. `session/hesitation.py`
-- passa a poder medir por `session_blocks.kind` também (aquecimento, drill,
-- conversa livre), sobre a MESMA passada do Silero — `medir_por_blocos()`
-- fatia o array de confiança já calculado, não roda o modelo de novo.
--
-- A PK vira `(session_id, kind)`, `kind` default `'sessao'` nas linhas
-- existentes — elas continuam significando exatamente o que significavam.
--
-- `v_eixo_hesitacao` (migration 0024) é refeita para carregar `kind`: sem
-- isso o dashboard leria linhas de bloco misturadas com a de sessão, sob o
-- mesmo `session_id`, sem como distinguir uma agregação da outra.

DROP VIEW v_eixo_hesitacao;

ALTER TABLE hesitation_metrics RENAME TO hesitation_metrics_0017;

CREATE TABLE hesitation_metrics (
    session_id         INTEGER NOT NULL REFERENCES sessions(id),
    kind               TEXT    NOT NULL DEFAULT 'sessao',
    n_pausas           INTEGER NOT NULL,
    mediana_ms         REAL,
    p90_ms             REAL,
    fala_total_ms      INTEGER NOT NULL,
    n_falas            INTEGER NOT NULL,
    por_minuto_de_fala REAL,
    config             TEXT    NOT NULL,
    computed_at        TEXT    NOT NULL,
    PRIMARY KEY (session_id, kind)
);

INSERT INTO hesitation_metrics
    (session_id, kind, n_pausas, mediana_ms, p90_ms, fala_total_ms, n_falas,
     por_minuto_de_fala, config, computed_at)
SELECT session_id, 'sessao', n_pausas, mediana_ms, p90_ms, fala_total_ms,
       n_falas, por_minuto_de_fala, config, computed_at
  FROM hesitation_metrics_0017;

DROP TABLE hesitation_metrics_0017;

CREATE VIEW v_eixo_hesitacao AS
SELECT session_id, kind, n_pausas, mediana_ms, p90_ms, fala_total_ms,
       por_minuto_de_fala, config,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'hesitation_por_minuto')
           AS legenda
  FROM hesitation_metrics;
