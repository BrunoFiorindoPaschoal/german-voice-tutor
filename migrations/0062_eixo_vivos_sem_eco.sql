-- Saída 2 da PROPOSTA-VAZAMENTO-DE-ALVO.md — o eixo paralelo do eco de alvo.
-- Decisão do Bruno, 2026-09-08, depois de o candidato v7 reprovar no swarm.
--
-- ---------------------------------------------------------------------------
-- O número que obriga esta migration a existir
-- ---------------------------------------------------------------------------
-- Três rodadas de swarm (2026-09-08) mediram que a tutora diz um alvo de
-- PRODUÇÃO antes do aluno em qualquer campo semântico que a conversa toque:
-- 6/8 numa sessão adversarial, 4/8 numa cooperativa. Nem o `_METODE` v6 nem o
-- candidato v7 seguraram — o vazamento é impulso do modelo, não resposta a
-- pedido, e texto de proibição não o toca.
--
-- Um alvo dito pela tutora primeiro QUEIMA o item: o aluno repeti-lo é eco,
-- não produção espontânea. A auditoria à mão das 20 sessões reais
-- (baselines/vazamento_de_alvo/2026-09-08_auditoria.yaml) achou 31 de 161
-- alvos vazados e 19 dos 63 `vivos` ditos pela tutora primeiro na mesma sessão
-- em que contaram.
--
-- ---------------------------------------------------------------------------
-- O que NÃO muda (mesmo molde do F6.1 / migration 0041)
-- ---------------------------------------------------------------------------
--   * `production_events` e `vivos` ficam INTEIROS. `produced` é append-only
--     (C-15), `vivos` continua a métrica-mestre, e NADA é recalculado para
--     baixo.
--   * ao lado passa a existir `v_eixo_vivos_sem_eco` com a MESMA conta,
--     restrita aos lemas cuja produção não é eco. Denominador congelado igual.
--   * três legendas nascem juntas: a do eixo novo, e a ressalva no `vivos`
--     cheio, porque um eixo sozinho aqui é meia verdade nas duas direções.
--
-- ---------------------------------------------------------------------------
-- Por que uma TABELA derivada e não só view
-- ---------------------------------------------------------------------------
-- O casamento é por prefixo de lema e precisa varrer `session_turns` turno a
-- turno comparando quem disse primeiro, com a janela de drill de
-- `session_blocks` por cima. É um fold, não um join — mora em
-- `tutor/evaluator/vazamento.py`, e `recalcular()` materializa aqui.
--
-- `producao_eco` é DERIVADA: `recalcular()` apaga e reescreve por sessão. MAS
-- ela depende de `session_turns` e `session_blocks`, que a reavaliação NÃO
-- toca — então, ao contrário de `event_anchor` (F5.14), ela NÃO entra em
-- `congelados.py` e não defasa por reavaliar.
--
-- ---------------------------------------------------------------------------
-- Quatro estados, nunca dois
-- ---------------------------------------------------------------------------
-- `espontaneo` · `eco` (conversa) · `eco_no_drill` (regra 0a: no drill ela
-- DEVE enunciar o item, e «o drill pode usar qualquer item» — decisão do
-- Bruno; sancionado, fica separado) · `desconhecida` (sessão sem `text_live`
-- do lado dela — não dá para saber, nunca vira espontâneo por omissão).

PRAGMA foreign_keys = ON;

CREATE TABLE producao_eco (
    session_id     INTEGER NOT NULL REFERENCES sessions(id),
    note_id        INTEGER NOT NULL,
    lemma          TEXT NOT NULL,
    estado         TEXT NOT NULL CHECK (estado IN (
        'espontaneo', 'eco', 'eco_no_drill', 'desconhecida')),
    -- Primeiro turno DELA com o lema; NULL quando espontâneo ou desconhecida.
    tutor_turn_idx INTEGER,
    -- Primeiro turno DELE com o lema.
    user_turn_idx  INTEGER,
    -- A forma flexionada que casou na fala dela.
    forma          TEXT,
    -- Lema da lista COMUNS: ela diria de qualquer jeito. A auditoria à mão os
    -- trata como falso positivo provável; a leitura desconta.
    comum          INTEGER NOT NULL DEFAULT 0 CHECK (comum IN (0, 1)),
    computed_at    TEXT NOT NULL,
    PRIMARY KEY (session_id, note_id),
    -- A regra dos estados como constraint: só há turno dela quando é eco.
    CHECK ((estado IN ('eco', 'eco_no_drill')) = (tutor_turn_idx IS NOT NULL))
);

CREATE INDEX ix_producao_eco_sessao ON producao_eco (session_id);
CREATE INDEX ix_producao_eco_estado ON producao_eco (estado);

-- ===================================================================== views
-- Listagem: uma linha por lema produzido, com o veredito de eco. Não é eixo.
CREATE VIEW v_producao_eco AS
SELECT session_id, note_id, lemma, estado, tutor_turn_idx, user_turn_idx,
       forma, comum, computed_at
  FROM producao_eco;

-- O paralelo da métrica-mestre. MESMO denominador congelado (1 678), conta por
-- LEMA, e a leitura é PERMISSIVA: um lema é `espontaneo` quando AO MENOS UM dos
-- `produced` dele, em qualquer sessão, é espontâneo — se ele já disse a palavra
-- sozinho uma vez, é dele. `eco` só quando NENHUM produced é espontâneo e ao
-- menos um é eco de conversa. Idem `eco_no_drill`. `desconhecida` é o resto.
CREATE VIEW v_eixo_vivos_sem_eco AS
WITH por_lema AS (
    SELECT m.cohort_id, e.note_id,
           max(e.estado = 'espontaneo')   AS tem_espontaneo,
           max(e.estado = 'eco')          AS tem_eco,
           max(e.estado = 'eco_no_drill') AS tem_eco_drill,
           max(e.comum)                   AS algum_comum
      FROM producao_eco e
      JOIN cohort_members m
        ON m.note_id = e.note_id AND m.excluded_reason IS NULL
     GROUP BY m.cohort_id, e.note_id
)
SELECT c.name AS coorte,
       (SELECT count(*) FROM cohort_members m
         WHERE m.cohort_id = c.id AND m.excluded_reason IS NULL) AS denominador,
       (SELECT count(*) FROM por_lema l WHERE l.cohort_id = c.id) AS vivos_total,
       (SELECT count(*) FROM por_lema l
         WHERE l.cohort_id = c.id AND l.tem_espontaneo = 1) AS vivos_espontaneos,
       (SELECT count(*) FROM por_lema l
         WHERE l.cohort_id = c.id AND l.tem_espontaneo = 0
           AND l.tem_eco = 1) AS vivos_eco_conversa,
       (SELECT count(*) FROM por_lema l
         WHERE l.cohort_id = c.id AND l.tem_espontaneo = 0
           AND l.tem_eco = 0 AND l.tem_eco_drill = 1) AS vivos_eco_drill,
       (SELECT count(*) FROM por_lema l
         WHERE l.cohort_id = c.id AND l.tem_espontaneo = 0
           AND l.tem_eco = 0 AND l.tem_eco_drill = 0) AS vivos_desconhecidos,
       -- Dos `vivos_eco_conversa`, quantos são de lema COMUM (ela diria de
       -- qualquer jeito): a auditoria à mão os desconta como falso positivo.
       (SELECT count(*) FROM por_lema l
         WHERE l.cohort_id = c.id AND l.tem_espontaneo = 0
           AND l.tem_eco = 1 AND l.algum_comum = 1) AS eco_conversa_comum,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'vivos_sem_eco') AS legenda
  FROM cohorts c;

-- ================================================================== registro
INSERT INTO metric_axes
    (axis, view_name, denominador, denominador_congelado, monotonico,
     legenda_obrigatoria, legenda, fonte) VALUES

('vivos_sem_eco', 'v_eixo_vivos_sem_eco',
 '1 678 lemas da coorte congelada 2026-08-04, o MESMO de `vivos`', 1, 0, 1,
 'NAO substitui `vivos`, que continua sendo a metrica-mestre e append-only (C-15). Este eixo tira os lemas cuja producao e ECO: a tutora disse o lema, ela mesma, ANTES do aluno na mesma sessao. O detector e FROUXO de proposito (prefixo de lema, `faszinieren` -> `faszinier`): acusa de sobra, nunca esconde. A auditoria a mao das 20 sessoes reais (baselines/vazamento_de_alvo/2026-09-08_auditoria.yaml) refinou 41 sinalizados para 31 confirmados; o eixo imprime o numero CRU. `vivos_eco_drill` e SANCIONADO (regra 0a: no drill ela DEVE enunciar o item, e o drill pode usar qualquer item) e NAO e somado a `vivos_eco_conversa`. `eco_conversa_comum` sao os que a auditoria trata como falso positivo (lema que ela diria em qualquer conversa). `vivos_desconhecidos` = sessao sem `text_live` do lado dela: nao medido, nunca espontaneo por omissao. Este eixo PODE CAIR: e recalculado a cada avaliacao. Ao contrario de `vivos_ancorados`, NAO depende de asr_transcripts, entao reavaliar nao o defasa.',
 'Saida-2-vazamento');

-- ----------------------------------------------- a legenda do lado CHEIO
UPDATE metric_axes SET
    legenda = legenda || ' | ECO (Saida 2 do vazamento, 2026-09-08): parte de `vivos` e eco — a tutora disse o alvo antes do aluno na mesma sessao. Auditoria a mao: 19 dos 63 `vivos` da coorte. O eixo paralelo `vivos_sem_eco` tira os ecos de conversa (nao os de drill, que sao sancionados) e o detector frouxo imprime o numero cru.'
 WHERE axis = 'vivos';
