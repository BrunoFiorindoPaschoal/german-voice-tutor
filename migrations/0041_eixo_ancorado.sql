-- Fase 6, decisão 1 — o eixo paralelo. Nem filtrar, nem ignorar.
--
-- ---------------------------------------------------------------------------
-- O número que obriga esta migration a existir
-- ---------------------------------------------------------------------------
-- F5.30, medido em 2026-08-09: **56 dos 77 `error_events`** de toda a história
-- estão ancorados em segmento cujo verbatim da C4 passa de 3,0 pal/s — o corte
-- do `anki/gate.py`, que nunca foi aplicado a erro, produção nem veredito. O
-- pior segmento chega a 67,0 pal/s (sessão 9).
--
-- A decisão do Bruno foi **eixo paralelo, nada apagado**. Então:
--
--   * `error_events`, `production_events`, `lexical_gaps` e o veredito ficam
--     INTEIROS. C-9 (mostra, nunca filtra) e C-15 (`produced` append-only)
--     continuam valendo, e `vivos` NÃO é recalculado para baixo.
--   * ao lado de cada um passa a existir a MESMA métrica restrita a segmentos
--     `<= 3,0 pal/s`, com denominador, monotonicidade e legenda próprios.
--   * as duas legendas nascem juntas, porque um eixo sozinho aqui é meia
--     verdade nas duas direções: o cheio esconde que mais da metade do corpus
--     se apoia em texto que o áudio não comporta, e o ancorado esconde que o
--     gate tem recall de 44 % e portanto NÃO é «os erros verdadeiros».
--
-- ---------------------------------------------------------------------------
-- Por que duas TABELAS derivadas e não só views
-- ---------------------------------------------------------------------------
-- `pal/s` precisa da duração do segmento FUNDIDO, e a fusão (`segments.fundir`)
-- é um fold sobre `vad_segments` com gap, piso e teto. Reescrevê-la em SQL
-- seria uma segunda definição de segmento — e a Fase 5 pagou o preço de duas
-- definições da mesma coisa mais de uma vez (mediana, palavra, contaminação).
-- Então a conta mora em `tutor/evaluator/ancoragem.py`, em Python, e o
-- resultado é materializado aqui.
--
-- As duas são DERIVADAS: `recalcular()` apaga e reescreve. Elas dependem de
-- `asr_transcripts` e por isso entram em `congelados.py` — uma tabela derivada
-- que sobrevive defasada a uma reavaliação é o modo de falha do `lt_matches`
-- (F5.14) repetido de propósito.
--
-- ---------------------------------------------------------------------------
-- Âncora ausente NUNCA vira âncora limpa
-- ---------------------------------------------------------------------------
-- Só `error_events` tem FK para a avaliação. `production_events` e
-- `lexical_gaps` não guardam de qual avaliação vieram, e a âncora deles é
-- RECONSTRUÍDA casando o par de campos exato do `raw_json`. Quando mais de um
-- segmento casa, a linha fica sem âncora com `metodo = 'ambiguo'` — nunca
-- dentro do eixo ancorado. Medido: a única linha de `lexical_gaps` casa em três
-- segmentos por substring e em um só por par de campos.
--
-- Por isso toda view daqui tem TRÊS estados, e não dois: `ancorado`,
-- `acima_do_corte` e `desconhecida`. Somar `desconhecida` a qualquer um dos
-- outros seria decidir por omissão o que ninguém mediu.

PRAGMA foreign_keys = ON;

-- ==================================================================== tabelas
CREATE TABLE segment_anchoring (
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    segment_idx INTEGER NOT NULL,
    -- Duração do segmento FUNDIDO, que é a que virou arquivo de áudio.
    dur_ms      INTEGER,
    n_palavras  INTEGER,
    pal_s       REAL NOT NULL CHECK (pal_s >= 0),
    computed_at TEXT NOT NULL,
    PRIMARY KEY (session_id, segment_idx)
);

CREATE TABLE event_anchor (
    kind        TEXT NOT NULL
        CHECK (kind IN ('error', 'production', 'lexical_gap')),
    event_id    INTEGER NOT NULL,
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    -- NULL = sem âncora. Nunca preenchido por desempate.
    segment_idx INTEGER,
    metodo      TEXT NOT NULL CHECK (metodo IN (
        'fk',                  -- evaluations.transcript_id, a única FK real
        'raw_json',            -- par de campos exato, e ÚNICO
        'ambiguo',             -- casou em mais de um segmento: fica sem âncora
        'sem_correspondencia'  -- não casou em nenhum
    )),
    computed_at TEXT NOT NULL,
    PRIMARY KEY (kind, event_id),
    -- A regra 2 do módulo como constraint: método que não identifica um
    -- segmento não pode aparecer com segmento preenchido.
    CHECK ((metodo IN ('fk', 'raw_json')) = (segment_idx IS NOT NULL))
);

CREATE INDEX ix_event_anchor_sessao ON event_anchor (session_id, kind);

-- ===================================================================== views
-- Listagem: uma linha por segmento. Não é eixo — cada linha é um segmento, não
-- uma medida com denominador. Declarada em NAO_SAO_EIXOS com a razão.
CREATE VIEW v_ancoragem_segmentos AS
SELECT session_id, segment_idx, dur_ms, n_palavras, pal_s,
       CASE WHEN pal_s > 3.0 THEN 1 ELSE 0 END AS acima_do_corte,
       3.0 AS corte, computed_at
  FROM segment_anchoring;

-- Listagem: uma linha por evento, com a procedência dele. É a tabela de junção
-- que as duas views de eixo usam, e é o que responde «e este erro específico,
-- em que áudio ele se apoia?».
CREATE VIEW v_ancoragem_eventos AS
SELECT a.kind, a.event_id, a.session_id, a.segment_idx, a.metodo,
       s.pal_s, s.dur_ms, s.n_palavras,
       CASE WHEN a.segment_idx IS NULL OR s.pal_s IS NULL THEN 'desconhecida'
            WHEN s.pal_s > 3.0 THEN 'acima_do_corte'
            ELSE 'ancorado' END AS procedencia
  FROM event_anchor a
  LEFT JOIN segment_anchoring s
         ON s.session_id = a.session_id AND s.segment_idx = a.segment_idx;

-- ------------------------------------------------------------------- erros
-- O paralelo de `erros_por_categoria`. Uma linha por sessão e categoria, com
-- as três procedências lado a lado — nunca só a limpa.
CREATE VIEW v_eixo_erros_ancorado AS
SELECT e.session_id, e.category,
       count(*) AS n_total,
       sum(CASE WHEN v.procedencia = 'ancorado'       THEN 1 ELSE 0 END) AS n_ancorado,
       sum(CASE WHEN v.procedencia = 'acima_do_corte' THEN 1 ELSE 0 END) AS n_acima,
       sum(CASE WHEN v.procedencia = 'desconhecida'
                  OR v.procedencia IS NULL            THEN 1 ELSE 0 END) AS n_desconhecida,
       3.0 AS corte,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'erros_ancorados') AS legenda
  FROM error_events e
  LEFT JOIN v_ancoragem_eventos v
         ON v.kind = 'error' AND v.event_id = e.id
 GROUP BY e.session_id, e.category;

-- -------------------------------------------------------------------- vivos
-- O paralelo da métrica-mestre. MESMO denominador congelado (1 678), e a conta
-- por LEMA: um lema conta como ancorado quando ao menos um dos `produced` dele
-- se apoia em segmento limpo. É a leitura permissiva, e está declarada — a
-- alternativa (exigir que TODOS estejam limpos) mediria quantas vezes o juiz
-- repetiu a evidência, não em que o lema se apoia.
CREATE VIEW v_eixo_vivos_ancorado AS
WITH evento AS (
    SELECT p.note_id, m.cohort_id,
           coalesce(v.procedencia, 'desconhecida') AS procedencia
      FROM production_events p
      JOIN cohort_members m ON m.note_id = p.note_id AND m.excluded_reason IS NULL
      LEFT JOIN v_ancoragem_eventos v
             ON v.kind = 'production' AND v.event_id = p.id
     WHERE p.event_type = 'produced'
),
por_lema AS (
    SELECT cohort_id, note_id,
           max(procedencia = 'ancorado')       AS tem_ancorado,
           max(procedencia = 'acima_do_corte') AS tem_acima
      FROM evento GROUP BY cohort_id, note_id
)
SELECT c.name AS coorte,
       (SELECT count(*) FROM cohort_members m
         WHERE m.cohort_id = c.id AND m.excluded_reason IS NULL) AS denominador,
       (SELECT count(*) FROM por_lema l WHERE l.cohort_id = c.id) AS vivos_total,
       (SELECT count(*) FROM por_lema l
         WHERE l.cohort_id = c.id AND l.tem_ancorado = 1) AS vivos_ancorados,
       (SELECT count(*) FROM por_lema l
         WHERE l.cohort_id = c.id AND l.tem_ancorado = 0
           AND l.tem_acima = 1) AS vivos_acima,
       (SELECT count(*) FROM por_lema l
         WHERE l.cohort_id = c.id AND l.tem_ancorado = 0
           AND l.tem_acima = 0) AS vivos_desconhecidos,
       3.0 AS corte,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'vivos_ancorados') AS legenda
  FROM cohorts c;

-- ================================================================== registro
INSERT INTO metric_axes
    (axis, view_name, denominador, denominador_congelado, monotonico,
     legenda_obrigatoria, legenda, fonte) VALUES

('erros_ancorados', 'v_eixo_erros_ancorado',
 'error_events da sessao, os MESMOS do eixo cheio — nada foi removido', 0, 0, 1,
 'SUBCONJUNTO CONSERVADOR, NAO "os erros verdadeiros". Conta so os error_events cuja evidencia se apoia em segmento com verbatim da C4 em ate 3,0 pal/s. O corte e o do gate de card, medido contra a fixture do V-3 com precisao 100 % e ZERO falsos positivos, mas com recall amplo de apenas 44 %: MAIS DA METADE da contaminacao passa e continua contada aqui dentro. Ler `n_ancorado` como "erro real" e o erro simetrico de ler o eixo cheio como limpo. A coluna `n_desconhecida` NUNCA e somada as outras duas — evento sem ancora reconstruivel nao vira evento limpo.',
 'F6.1'),

('vivos_ancorados', 'v_eixo_vivos_ancorado',
 '1 678 lemas da coorte congelada 2026-08-04, o MESMO de `vivos`', 1, 0, 1,
 'NAO substitui `vivos`, que continua sendo a metrica-mestre e continua append-only (C-15). Este eixo NAO e monotonico e PODE CAIR: a ancora e reconstruida a cada `recalcular()`, e reavaliar troca a segmentacao debaixo dela. Um lema conta como ancorado quando AO MENOS UM dos `produced` dele se apoia em segmento de ate 3,0 pal/s — leitura permissiva, declarada. `vivos_desconhecidos` sao os lemas cuja ancora nao pode ser reconstruida porque `production_events` nao guarda de qual avaliacao veio; eles nao sao limpos nem sujos, sao nao medidos. Ver F5.30: 56 dos 77 error_events da historia estao acima do corte.',
 'F6.1');

-- ----------------------------------------------- as legendas do lado CHEIO
-- O eixo cheio ganha a ressalva que faltava. Sem isto o paralelo seria a meia
-- verdade da outra direção: quem lê `vivos` ou o mapa de erros continuaria sem
-- saber em que o número se apoia.
UPDATE metric_axes SET
    legenda = legenda || ' | PROCEDENCIA (F5.30, medido em 2026-08-09): 56 dos 77 error_events de toda a historia se apoiam em segmento cujo verbatim da C4 passa de 3,0 pal/s — o corte do gate de card, que NUNCA foi aplicado a erro, producao nem veredito. O pior chega a 67,0 pal/s. Nada foi filtrado (C-9); o eixo `erros_ancorados` mostra o subconjunto que o audio comporta, e ele e conservador (recall 44 %).'
 WHERE axis = 'erros_por_categoria';

UPDATE metric_axes SET
    legenda = legenda || ' | PROCEDENCIA (F5.30): parte deste crescimento se apoia em verbatim acima de 3,0 pal/s, e `produced` e append-only, logo nao ha volta por recalculo. O eixo paralelo `vivos_ancorados` diz quantos dos lemas vivos tem ao menos uma evidencia que o audio comporta, e quantos nao tem ancora reconstruivel.'
 WHERE axis = 'vivos';
